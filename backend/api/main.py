import base64
import binascii
import logging
import os
import psycopg2
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from db import migrate_to_head
from auth import (
    require_auth, create_access_token, verify_startup_config, verify_access_token,
    active_user, invalidate_user,
)
import users_db
import auth_throttle
from api.errors import client_detail, db_error_response, log_and_reference
from api.strict_json import RejectNonFiniteNumbers
from api.routers import (
    properties, buildings, apartments, tenants, contracts, payments,
    dashboard, flat_costs, meters, config, reports,
    co_tenants, kaution, billing_profiles, rag, tax, assistant, handover,
    nk_settlements,
    valuation,
    insights,
    export,
)


def _warn_unencrypted_secrets() -> None:
    """FERNET_KEY is optional and set_secret_config silently stores plaintext
    without it, so a password can sit in the clear in `config` for years with
    nothing ever saying so. Checked at boot rather than trusted to memory."""
    if os.environ.get("FERNET_KEY"):
        return
    try:
        from db import fetch
        rows = fetch("SELECT COUNT(*) FROM config WHERE key LIKE '%password%' "
                     "AND value IS NOT NULL AND value <> ''")
    except Exception:
        return                      # never let a diagnostic stop the app booting
    if rows and rows[0][0]:
        logging.getLogger("uvicorn.error").warning(
            "config: %s stored password(s) are NOT encrypted — FERNET_KEY is unset. "
            "Set it and re-save the password in Settings to encrypt it at rest.",
            rows[0][0])


def _warn_unindexed_fks() -> None:
    """An unindexed foreign key does not fail, it just makes a page slow in
    proportion to how much data everyone else has entered — which is invisible
    on a developer's small database and only shows up in production. Checked at
    boot so the next one says so in the log instead of waiting to be profiled."""
    try:
        from db import unindexed_foreign_keys, describe_unindexed_fks
        msg = describe_unindexed_fks(unindexed_foreign_keys())
    except Exception:
        return                      # never let a diagnostic stop the app booting
    if msg:
        logging.getLogger("uvicorn.error").warning("schema: %s", msg)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail fast on insecure production config, then bring the schema to head
    # once, before serving requests.
    verify_startup_config()
    migrate_to_head()
    _warn_unencrypted_secrets()
    _warn_unindexed_fks()
    yield


app = FastAPI(
    title="Dachly API",
    description="REST API for Dachly — self-hosted property management.",
    version="2.0.0",
    lifespan=lifespan,
)

# Allowed browser origins. Defaults to the Next.js dev server; in a deployed
# multi-tenant SaaS set CORS_ORIGINS to the frontend's real origin(s),
# comma-separated (e.g. "https://app.dachly.de,https://dachly.de").
_cors_origins = [
    o.strip()
    for o in os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")
    if o.strip()
]

# Added before CORS, so CORS stays the outermost layer and still answers
# preflights and stamps its headers on errors. Reports and lists are JSON that
# compresses roughly ten to one; below a kilobyte it is not worth the CPU.
#
# Starlette makes the last-added middleware the outermost, so what is added
# first here runs closest to the routes — which is where the body check wants
# to be: its 422 has to pass back out through CORS to be readable in a browser.
app.add_middleware(RejectNonFiniteNumbers)
app.add_middleware(GZipMiddleware, minimum_size=1000)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # The Nebenkostenabrechnung PDF reports its result here, so the page can
    # offer to record the settlement without re-deriving the total.
    expose_headers=["X-NK-Total",
                    # Set when a PDF went out without a signature (none on file).
                    "X-Signature"],
)

_log = logging.getLogger("uvicorn.error")


def _error_json(request: Request, exc: Exception) -> JSONResponse:
    """A crash as JSON, saying what the caller can act on and nothing more.

    What it must NOT do is repeat the exception text: these routes include
    unauthenticated ones, and a psycopg2 error carries the database host and
    user, so an outage would have answered an anonymous login with them.
    """
    # A value the schema will not take is the caller's mistake, and saying so
    # is more use than a reference id they cannot act on.
    client = db_error_response(exc)
    if client:
        status, detail = client
        return JSONResponse(status_code=status, content={"detail": detail})
    ref = log_and_reference(exc, f"{request.method} {request.url.path}")
    return JSONResponse(status_code=500, content={"detail": client_detail(ref)})


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    """Last resort for a crash, for callers that are not a browser.

    Registering a handler against bare `Exception` does NOT put it inside the
    middleware stack: Starlette routes that one through ServerErrorMiddleware,
    which is the outermost layer of all — above CORSMiddleware. So the
    response it writes still carries no Access-Control-Allow-Origin, and a
    browser reports "blocked by CORS policy" with the real status invisible.
    `_db_error` below is what browsers actually get; this stays for everything
    else, and for the handful of exceptions that are not database errors.
    """
    return _error_json(request, exc)


@app.exception_handler(psycopg2.Error)
async def _db_error(request: Request, exc: psycopg2.Error):
    """The same answer, but reachable from a browser.

    A handler registered against a specific class is dispatched by
    ExceptionMiddleware, which sits *below* CORSMiddleware — so this response
    passes back out through it and arrives with the CORS headers on it. That
    is the whole point: a unique-violation 409 that says "That record already
    exists" is worth nothing if the browser can only see a CORS error, which
    sends the reader hunting through the API log for a cause the API was
    willing to state all along.
    """
    return _error_json(request, exc)


_auth = [Depends(require_auth)]

app.include_router(properties.router, prefix="/api", dependencies=_auth)
app.include_router(buildings.router,  prefix="/api", dependencies=_auth)
app.include_router(apartments.router, prefix="/api", dependencies=_auth)
app.include_router(tenants.router,    prefix="/api", dependencies=_auth)
app.include_router(contracts.router,  prefix="/api", dependencies=_auth)
app.include_router(payments.router,   prefix="/api", dependencies=_auth)
app.include_router(dashboard.router,  prefix="/api", dependencies=_auth)
app.include_router(flat_costs.router, prefix="/api", dependencies=_auth)
app.include_router(meters.router,     prefix="/api", dependencies=_auth)
app.include_router(config.router,           prefix="/api", dependencies=_auth)
app.include_router(reports.router,          prefix="/api", dependencies=_auth)
app.include_router(co_tenants.router,       prefix="/api", dependencies=_auth)
app.include_router(kaution.router,          prefix="/api", dependencies=_auth)
app.include_router(kaution.payments_router, prefix="/api", dependencies=_auth)
app.include_router(kaution.returns_router,  prefix="/api", dependencies=_auth)
app.include_router(handover.router,         prefix="/api", dependencies=_auth)
app.include_router(handover.items_router,   prefix="/api", dependencies=_auth)
app.include_router(nk_settlements.router,   prefix="/api", dependencies=_auth)
app.include_router(billing_profiles.router, prefix="/api", dependencies=_auth)
app.include_router(rag.router,              prefix="/api", dependencies=_auth)
app.include_router(tax.router,              prefix="/api", dependencies=_auth)
app.include_router(assistant.router,        prefix="/api", dependencies=_auth)
app.include_router(valuation.router,        prefix="/api", dependencies=_auth)
app.include_router(insights.router,         prefix="/api", dependencies=_auth)
app.include_router(export.router,           prefix="/api", dependencies=_auth)


# ── Auth ──────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    # `username` carries the email (kept as the field name for API compatibility
    # with the existing frontend login form).
    username: str
    password: str


class RegisterRequest(BaseModel):
    email: str
    password: str
    display_name: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MeResponse(BaseModel):
    id: int
    email: str
    display_name: str | None = None


@app.post("/api/auth/token", response_model=TokenResponse, tags=["Auth"])
def login(body: LoginRequest, request: Request):
    keys = auth_throttle.keys_for(body.username, request)
    if auth_throttle.too_many_attempts(keys):
        # Refused before the hash is verified, so a locked-out caller cannot
        # use the attempt as a way to make the server do bcrypt work either.
        raise HTTPException(status_code=429, detail="Too many failed attempts. "
                                                   "Wait a few minutes and try again.",
                            headers={"Retry-After": str(int(auth_throttle.WINDOW_S))})
    user = users_db.get_user_by_email(body.username)
    # The verify runs even when there is no such user, against a decoy hash.
    # Returning early here is what made a login 270 ms for an address with an
    # account and 2 ms for one without, which answers "who has an account
    # here?" for anyone willing to time it.
    hashed = user["password_hash"] if user else auth_throttle.decoy_hash()
    ok = users_db.verify_password(body.password, hashed)
    if not user or not user["is_active"] or not ok:
        auth_throttle.record_attempt(keys)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    auth_throttle.clear(keys)
    return TokenResponse(access_token=create_access_token(user["id"]))


@app.post("/api/auth/register", response_model=TokenResponse, status_code=201, tags=["Auth"])
def register(body: RegisterRequest, request: Request):
    # Counted on the same budget as failed logins, per address: registration is
    # unauthenticated, writes a row and runs a bcrypt hash, so without a limit
    # one caller can fill the users table and keep the CPU busy doing it.
    ip_key = [f"ip:{auth_throttle.client_ip(request)}"]
    if auth_throttle.too_many_attempts(ip_key):
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a few "
                                                   "minutes and try again.",
                            headers={"Retry-After": str(int(auth_throttle.WINDOW_S))})
    email = body.email.strip().lower()
    if "@" not in email or len(body.password) < 8:
        raise HTTPException(status_code=400,
                            detail="A valid email and a password of 8+ characters are required")
    if users_db.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    # Every registration counts against the address, successful or not: the
    # budget here is on creating accounts, not on getting them wrong.
    auth_throttle.record_attempt(ip_key)
    uid = users_db.create_user(email, body.password, body.display_name)
    # Ids are handed out by the database and could re-use one whose negative
    # result is still cached from before the row existed.
    invalidate_user(uid)
    return TokenResponse(access_token=create_access_token(uid))


@app.get("/api/auth/me", response_model=MeResponse, tags=["Auth"])
def me(owner: int = Depends(require_auth)):
    user = users_db.get_user_by_id(owner)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return MeResponse(id=user["id"], email=user["email"], display_name=user["display_name"])


# ── Signature ────────────────────────────────────────────────────────────────

_SIGNATURE_PAD_HTML = """<!DOCTYPE html>
<html>
<head>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; padding: 4px; font-family: sans-serif; background: #fff;
         height: 100vh; overflow: hidden; }
  #wrap { display: flex; flex-direction: column; gap: 6px; height: 100%; }
  canvas {
    display: block; width: 100%; flex: 1; min-height: 60px;
    border: 1px solid #ccc; border-radius: 4px;
    background: #fff; cursor: crosshair; touch-action: none;
  }
  .btns { display: flex; gap: 8px; flex-wrap: wrap; flex-shrink: 0; }
  button { padding: 6px 14px; border: none; border-radius: 4px; cursor: pointer; font-size: 13px; }
  #btn-save  { background: #4CAF50; color: #fff; }
  #btn-undo  { background: #2196F3; color: #fff; }
  #btn-clear { background: #e0e0e0; color: #333; }
  #btn-undo:disabled, #btn-clear:disabled { opacity: 0.4; cursor: default; }
  #msg { font-size: 13px; min-height: 18px; flex-shrink: 0; }
</style>
</head>
<body>
<div id="wrap">
  <canvas id="sig" width="600" height="160"></canvas>
  <div class="btns">
    <button id="btn-save">Save Signature</button>
    <button id="btn-undo" disabled>Undo</button>
    <button id="btn-clear">Clear</button>
  </div>
  <div id="msg"></div>
</div>
<script>
// Both filled in by the frontend before this document is mounted with srcDoc,
// so the token never appears in a URL (and so never in an access log).
const TOKEN = "__SIG_TOKEN__";
const API_BASE = "__API_BASE__";
const canvas = document.getElementById('sig');
const ctx    = canvas.getContext('2d');
ctx.lineWidth = 2; ctx.lineCap = 'round'; ctx.strokeStyle = '#000';

const MAX_HIST = 30;
const history  = [];

function snapshot() {
  history.push(ctx.getImageData(0, 0, canvas.width, canvas.height));
  if (history.length > MAX_HIST) history.shift();
  document.getElementById('btn-undo').disabled = history.length <= 1;
}

function undo() {
  if (history.length <= 1) return;
  history.pop();
  ctx.putImageData(history[history.length - 1], 0, 0);
  document.getElementById('btn-undo').disabled = history.length <= 1;
}

function fillWhite() {
  ctx.save();
  ctx.globalCompositeOperation = 'destination-over';
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.restore();
}
fillWhite();
snapshot();

let drawing = false;

function pos(e) {
  const r = canvas.getBoundingClientRect();
  const sx = canvas.width / r.width, sy = canvas.height / r.height;
  const src = e.touches ? e.touches[0] : e;
  return [(src.clientX - r.left) * sx, (src.clientY - r.top) * sy];
}

canvas.addEventListener('mousedown',  e => { drawing = true; ctx.beginPath(); ctx.moveTo(...pos(e)); });
canvas.addEventListener('mousemove',  e => { if (!drawing) return; ctx.lineTo(...pos(e)); ctx.stroke(); });
canvas.addEventListener('mouseup',    () => { if (drawing) { drawing = false; snapshot(); } });
canvas.addEventListener('mouseleave', () => { if (drawing) { drawing = false; snapshot(); } });
canvas.addEventListener('touchstart', e => { e.preventDefault(); drawing = true; ctx.beginPath(); ctx.moveTo(...pos(e)); }, {passive: false});
canvas.addEventListener('touchmove',  e => { e.preventDefault(); if (!drawing) return; ctx.lineTo(...pos(e)); ctx.stroke(); }, {passive: false});
canvas.addEventListener('touchend',   () => { if (drawing) { drawing = false; snapshot(); } });

document.getElementById('btn-undo').addEventListener('click', undo);
document.getElementById('btn-clear').addEventListener('click', () => {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  fillWhite();
  history.length = 0;
  snapshot();
  document.getElementById('msg').textContent = '';
});

function cropDataUrl() {
  const w = canvas.width, h = canvas.height;
  const d = ctx.getImageData(0, 0, w, h).data;
  let x0 = w, x1 = 0, y0 = h, y1 = 0;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      if (d[i] < 245 || d[i+1] < 245 || d[i+2] < 245) {
        if (x < x0) x0 = x; if (x > x1) x1 = x;
        if (y < y0) y0 = y; if (y > y1) y1 = y;
      }
    }
  }
  if (x1 < x0) return canvas.toDataURL('image/png');
  const pad = 12;
  x0 = Math.max(0, x0 - pad); y0 = Math.max(0, y0 - pad);
  x1 = Math.min(w, x1 + pad); y1 = Math.min(h, y1 + pad);
  const tmp = document.createElement('canvas');
  tmp.width = x1 - x0; tmp.height = y1 - y0;
  const tc = tmp.getContext('2d');
  tc.fillStyle = '#fff'; tc.fillRect(0, 0, tmp.width, tmp.height);
  tc.drawImage(canvas, x0, y0, tmp.width, tmp.height, 0, 0, tmp.width, tmp.height);
  return tmp.toDataURL('image/png');
}

document.getElementById('btn-save').addEventListener('click', async () => {
  const msg = document.getElementById('msg');
  msg.style.color = '#333';
  msg.textContent = 'Saving…';
  try {
    // Absolute: under srcDoc a relative path would resolve against the
    // frontend's origin, not the API's.
    const res = await fetch(API_BASE + '/api/signature', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + TOKEN},
      body: JSON.stringify({data_url: cropDataUrl()}),
    });
    if (res.ok) {
      msg.style.color = 'green';
      msg.textContent = 'Saved!';
    } else {
      msg.style.color = 'red';
      msg.textContent = 'Error ' + res.status + ': ' + await res.text();
    }
  } catch (err) {
    msg.style.color = 'red';
    msg.textContent = 'Request failed: ' + err.message;
  }
});
</script>
</body>
</html>"""


def _signature_owner(request: Request) -> int:
    """Guard the signature endpoints and return the owner id.

    Header only. These used to accept `?token=` as well, because <img> and
    <iframe> cannot set an Authorization header — but uvicorn's access log
    records the full query string, so every load wrote a week-long session JWT
    into the log. The frontend now fetches both the image and the pad with a
    normal authenticated request and hands the result to the element (a blob
    URL, and srcDoc), which needs no token in a URL at all.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    uid = verify_access_token(auth_header[7:])  # raises 401 if invalid/expired
    if active_user(uid) is None:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    return uid


def _signature_path(owner: int) -> Path:
    return Path(f"pdf/signature_{owner}.png")


@app.get("/api/signature", tags=["Files"])
def get_signature(request: Request):
    owner = _signature_owner(request)
    dest = _signature_path(owner)
    if not dest.exists():
        raise HTTPException(status_code=404, detail="No signature on file")
    return FileResponse(dest, media_type="image/png")


@app.get("/api/signature-pad", tags=["Files"], response_class=HTMLResponse)
def signature_pad(request: Request):
    """The pad's markup, with __SIG_TOKEN__ and __API_BASE__ left in place.

    The frontend fills those in and mounts the result with srcDoc, so the token
    lives in the document rather than in a URL. It knows the API's public base
    and this process does not — behind a proxy the request's own host is not it.
    """
    _signature_owner(request)
    return HTMLResponse(_SIGNATURE_PAD_HTML)


class SignaturePayload(BaseModel):
    # A 600×160 pad crops to a few KB; the cap only has to stop a runaway
    # upload from landing on disk under the signature's name.
    data_url: str = Field(max_length=2_000_000)


@app.post("/api/signature", tags=["Files"])
def save_signature(body: SignaturePayload, request: Request):
    owner = _signature_owner(request)
    _, _, b64 = body.data_url.partition(",")
    if not b64:
        raise HTTPException(status_code=400, detail="Invalid data URL")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="Invalid data URL")
    # The file is served back as image/png and drawn into every PDF, so it has
    # to be a PNG that actually decodes — a truncated one would fail inside
    # reportlab later, on every letter, long after the upload said "Saved".
    try:
        from io import BytesIO
        from PIL import Image
        with Image.open(BytesIO(raw)) as img:
            fmt = img.format
            img.verify()
        if fmt != "PNG":
            raise ValueError(fmt)
    except Exception:
        raise HTTPException(status_code=400, detail="Signature must be a valid PNG image")
    dest = _signature_path(owner)
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(raw)
    return {"status": "saved"}


@app.get("/", tags=["Health"])
def root():
    return {"status": "ok", "docs": "/docs"}


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok"}
