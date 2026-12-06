"""PDF generation, calculation, and report endpoints."""
import functools
from datetime import date
from decimal import Decimal
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Path as PathParam
from fastapi.responses import Response
from pydantic import BaseModel
from typing import Optional, Any
from db import get_config, get_configs, fetch, execute, execute_returning
from auth import require_auth
from api.errors import client_detail, db_error_response, log_and_reference
from api.schemas.common import IsoDate

router = APIRouter(prefix="/reports", tags=["Reports"])


def _surface_errors(fn):
    """Convert an unhandled exception into an HTTPException(500) the browser can
    actually read. An HTTPException is rendered *below* the CORS middleware, so
    the response keeps its Access-Control-Allow-Origin header — without this the
    browser sees a CORS-less 500 as an opaque "NetworkError". Endpoints stay
    synchronous.

    The message is a reference, not the exception text: see api/errors.py. A
    deliberate HTTPException raised inside the endpoint still speaks for itself.
    """
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except HTTPException:
            raise
        except Exception as e:
            # A value the database refuses is the caller's mistake; only the
            # rest is ours to apologise for with a reference id.
            client = db_error_response(e)
            if client:
                status, detail = client
                raise HTTPException(status_code=status, detail=detail)
            ref = log_and_reference(e, f"reports.{fn.__name__}")
            raise HTTPException(status_code=500, detail=client_detail(ref))
    return wrapper

def _sig(owner: int) -> str | None:
    """Per-user signature file (matches the /api/signature endpoints)."""
    p = f"pdf/signature_{owner}.png"
    return p if Path(p).exists() else None


def _signature_header(owner: int) -> dict:
    """Tells the page a letter went out unsigned. Without a signature on file
    the PDFs simply leave it off, which nobody notices until the letter has
    been sent."""
    return {} if _sig(owner) else {"X-Signature": "missing"}


def _bank_account() -> dict:
    """The account a Nachzahlung is paid to, from Settings: one round trip."""
    c = get_configs(["landlord_name", "landlord_iban", "landlord_bank"])
    return {"holder": c["landlord_name"], "iban": c["landlord_iban"], "bank": c["landlord_bank"]}


def _landlord_name() -> str:
    return get_config("landlord_name", "Hausverwaltung")


def _tenant_gender(name: str, contract_id: int | None, owner: int) -> str:
    """The salutation's gender. By the contract when one is given — two tenants
    can share a name, and a lookup by name alone picked whichever came first —
    and only by name for the free-form letters that carry no contract."""
    if contract_id:
        rows = fetch("SELECT t.gender FROM contracts c JOIN tenants t ON t.id = c.tenant_id "
                     "WHERE c.id=? AND c.owner_id=?", (contract_id, owner))
        if rows and rows[0][0]:
            return rows[0][0]
    from db import get_tenant_gender
    return get_tenant_gender(name) or "diverse"


# Years outside this range are typos; date(year, ...) would throw on them.
_Year = PathParam(ge=1900, le=2200)


# ── Balance Sheet ─────────────────────────────────────────────────────────────

@router.get("/balance-sheet/{year}")
def balance_sheet_data(year: int = _Year, include_one_off: bool = False,
                       owner: int = Depends(require_auth)):
    """`include_one_off` folds the one-off expenses from Tax Setup into each
    month's costs — real money out, but lumpy, so the caller chooses."""
    from balance_compute import _compute_snapshot
    snapshot, props = _compute_snapshot(year, owner, include_one_off)
    # Decimal does not serialise to JSON, so the money becomes float here.
    #
    # Only the Decimals. This used to try float(v) on every value of every row
    # and keep whatever came back, which quietly reinterpreted text: a flat
    # named "12" was returned as the number 12, and one named "NaN" or "inf" —
    # float() accepts both — became a non-finite float that took the whole
    # response down with a 500 on serialisation. The name of a flat is a name.
    def _f(v):
        return float(v) if isinstance(v, Decimal) else v
    props_clean = []
    for p in props:
        rows_clean = [{k: _f(vv) for k, vv in row.items()} for row in p["monthly_rows"]]
        props_clean.append({**p, "monthly_rows": rows_clean,
                             "tot_expected": _f(p["tot_expected"]),
                             "tot_actual": _f(p["tot_actual"]),
                             "tot_costs": _f(p["tot_costs"]),
                             "tot_one_off": _f(p["tot_one_off"]),
                             "tot_settlements": _f(p["tot_settlements"])})
    snap_clean = [{k: _f(v) for k, v in s.items()} for s in snapshot]
    # Echoed back so the page can label what its figures actually contain.
    return {"year": year, "include_one_off": include_one_off,
            "snapshot": snap_clean, "properties": props_clean}


@router.get("/balance-sheet/{year}/pdf")
def balance_sheet_pdf(year: int = _Year, include_one_off: bool = False,
                      owner: int = Depends(require_auth)):
    from balance_compute import _compute_snapshot
    from pdfgen import balance_sheet_pdf as gen_pdf
    snapshot, props = _compute_snapshot(year, owner, include_one_off)
    pdf_bytes = gen_pdf(year, snapshot, props, landlord_name=_landlord_name(),
                        signature_path=_sig(owner), include_one_off=include_one_off)
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="Bilanz_{year}.pdf"',
                             **_signature_header(owner)})


# ── Nebenkostenabrechnung calculation ─────────────────────────────────────────

class NKCalcRequest(BaseModel):
    strom: Optional[Any] = None
    gas: Optional[Any] = None
    water: Optional[Any] = None
    warmwater: Optional[Any] = None
    heizung: Optional[Any] = None
    bk: Optional[Any] = None


def _norm_billings(x, label="A utility section"):
    """A utility section may arrive as a single billing dict or a list of
    billing dicts (multiple yearly bills for the same metering). Normalise to
    a list so the rest of the code is uniform.

    The sections are typed `Any`, because each utility has its own keys and
    several are optional — which means the only thing standing between a
    string here and `"text".get("eff_days")` further down is this function.
    That crashed with a 500 on `{"strom": -1}`; it is a 422 now.
    """
    if not x:
        return []
    items = x if isinstance(x, list) else [x]
    for item in items:
        if not isinstance(item, dict):
            raise HTTPException(422, f"{label}: expected the billing figures as an "
                                     f"object, or a list of them, not "
                                     f"{type(item).__name__}.")
    return items


# Every utility prorates the flat's cost as cost × eff_days / bill_days: the
# share of the billing period the tenant lived there. A living period longer
# than the billing period would charge them more than the flat's whole cost
# for it — days outside the bill are not in the bill. Betriebskosten does the
# same with months.
def _check_period(label: str, part, whole, unit: str) -> None:
    try:
        part_f, whole_f = float(part or 0), float(whole or 0)
    except (TypeError, ValueError):
        return
    if whole_f > 0 and part_f > whole_f + 1e-6:
        raise HTTPException(422, f"{label}: „Ihr Zeitraum“ is {part_f:g} {unit} but the "
                                 f"Abrechnungszeitraum is only {whole_f:g}. The tenant's period "
                                 "has to lie inside the billing period.")


def _check_extra(extra) -> None:
    """The „Zusätzliche Positionen“ section: a list of items, or the legacy
    {"items": [...]} wrapper around one. Each item needs a description and an
    amount, both of which the PDF reads straight off the dict."""
    if not extra:
        return
    items = extra.get("items") if isinstance(extra, dict) else extra
    if items is None:
        return
    if not isinstance(items, list):
        raise HTTPException(422, "Zusätzliche Positionen: expected a list of items, "
                                 f"not {type(items).__name__}.")
    for item in items:
        if not isinstance(item, dict):
            raise HTTPException(422, "Zusätzliche Positionen: each item has to be an "
                                     f"object, not {type(item).__name__}.")
        if item.get("description") and not isinstance(item.get("amount"), (int, float)):
            raise HTTPException(422, f"Zusätzliche Positionen: „{item['description']}“ "
                                     "needs an amount.")


def _check_billings(body) -> None:
    for label, key in (("Strom", "strom"), ("Gas", "gas"), ("Kaltwasser", "water"),
                       ("Warmwasser", "warmwater"), ("Heizung", "heizung")):
        for b in _norm_billings(getattr(body, key, None), label):
            _check_period(label, b.get("eff_days"), b.get("bill_days"), "days")
    for b in _norm_billings(getattr(body, "bk", None), "Betriebskosten"):
        try:
            bk_start = date.fromisoformat(b["bk_start"])
            bk_end = date.fromisoformat(b["bk_end"])
        except (KeyError, TypeError, ValueError):
            continue
        num_months = ((bk_end.year - bk_start.year) * 12
                      + (bk_end.month - bk_start.month + 1))
        _check_period("Betriebskosten", b.get("months"), num_months, "months")


@router.post("/nebenkostenabrechnung/calculate")
@_surface_errors
def nk_calculate(body: NKCalcRequest, owner: int = Depends(require_auth)):
    _check_billings(body)
    from logic import (strom_calc_detail, gas_calc_detail, water_calc_detail,
                       warmwasser_calc_detail, heizung_calc_detail,
                       betriebskosten_calc, sum_cost_calc)

    def _sum(d):
        return sum_cost_calc(
            d["cost_flat"], d["num_tenants"], d["bill_days"], d["eff_days"],
            d["prepay_monthly"], d.get("is_pauschale", False))

    # Each utility returns a LIST of results (one per billing period). A billing
    # with mode == "sum" uses the direct total-cost calc; otherwise meters.
    result = {}

    def _calc_list(items, meter_fn):
        out = []
        for d in items:
            out.append(_sum(d) if d.get("mode") == "sum" else meter_fn(d))
        return out

    if body.strom:
        result["strom"] = _calc_list(_norm_billings(body.strom), lambda s: strom_calc_detail(
            s["start_kwh"], s["end_kwh"], s["arbeitspreis"], s["grundpreis_monthly"],
            s["num_tenants"], s["bill_days"], s["eff_days"], s["prepay_monthly"],
            s.get("is_pauschale", False)))
    if body.gas:
        result["gas"] = _calc_list(_norm_billings(body.gas), lambda g: gas_calc_detail(
            g["start_m3"], g["end_m3"], g["umrechnungsfaktor"], g["arbeitspreis"],
            g["grundpreis_monthly"], g["num_tenants"], g["bill_days"],
            g["eff_days"], g["prepay_monthly"], g.get("is_pauschale", False)))
    if body.water:
        result["water"] = _calc_list(_norm_billings(body.water), lambda w: water_calc_detail(
            w["start_m3"], w["end_m3"], w["frischwasser_per_m3"], w["abwasser_per_m3"],
            w["num_tenants"], w["bill_days"], w["eff_days"],
            w["prepay_monthly"], w.get("is_pauschale", False)))
    if body.warmwater:
        result["warmwater"] = _calc_list(_norm_billings(body.warmwater), lambda ww: warmwasser_calc_detail(
            ww["meters"], ww["frischwasser_per_m3"], ww["abwasser_per_m3"],
            ww["heizenergie_per_m3"], ww["num_tenants"], ww["bill_days"],
            ww["eff_days"], ww["prepay_monthly"], ww.get("is_pauschale", False)))
    if body.heizung:
        result["heizung"] = _calc_list(_norm_billings(body.heizung), lambda h: heizung_calc_detail(
            h["meters"], h["num_tenants"], h["bill_days"],
            h["eff_days"], h["prepay_monthly"], h.get("is_pauschale", False)))
    if body.bk:
        from datetime import date as _date

        def _bk(bk):
            bk_start = _date.fromisoformat(bk["bk_start"])
            bk_end = _date.fromisoformat(bk["bk_end"])
            ct, pc, lp, nach = betriebskosten_calc(
                bk["cost_flat"], bk["tenants"], bk["months"], bk_start, bk_end,
                bk.get("limit_per_month", 206))
            return {"cost_per_tenant": round(float(ct), 2),
                    "period_cost": round(float(pc), 2),
                    "limit_period": round(float(lp), 2),
                    "nach": round(float(nach), 2)}

        # Betriebskosten may now hold several yearly bills, like the utilities.
        result["bk"] = [_bk(b) for b in _norm_billings(body.bk)]
    return result


# ── Nebenkostenabrechnung PDF ─────────────────────────────────────────────────

class NKRequest(BaseModel):
    tenant: str
    address: str
    gender: str = "diverse"
    contract_id: Optional[int] = None
    strom: Optional[Any] = None
    gas: Optional[Any] = None
    water: Optional[Any] = None
    warmwater: Optional[Any] = None
    heizung: Optional[Any] = None
    bk: Optional[Any] = None
    extra: Optional[Any] = None
    kaution_info: Optional[Any] = None
    landlord_info: Optional[Any] = None
    # When true, offset the Nachzahlung against the still-held deposit (Kaution).
    deduct_kaution: bool = False


@router.post("/nebenkostenabrechnung/pdf")
@_surface_errors
def nebenkostenabrechnung_pdf(body: NKRequest, owner: int = Depends(require_auth)):
    # The PDF is built from figures the caller already computed, so it is
    # checked here too rather than trusting them.
    for label, key in (("Strom", "strom"), ("Gas", "gas"), ("Kaltwasser", "water"),
                       ("Warmwasser", "warmwater"), ("Heizung", "heizung")):
        for b in _norm_billings(getattr(body, key, None), label):
            _check_period(label, b.get("days"), b.get("bill_days"), "days")
    for b in _norm_billings(getattr(body, "bk", None), "Betriebskosten"):
        _check_period("Betriebskosten", b.get("months"), b.get("num_months"), "months")
    # `extra` is the one section that is a list of items rather than a billing,
    # and it is read as `item.get("description")` further down — so the same
    # rule applies: anything that is not an object is a 422, not a 500.
    _check_extra(getattr(body, "extra", None))
    from pdfgen import invoice_pdf
    # Resolve the primary tenant's gender for the salutation/honorific (the
    # frontend sends a placeholder "diverse").
    gender = _tenant_gender(body.tenant, body.contract_id, owner)
    # Co-tenants in the contract appear in the salutation/address block
    co_tenants = None
    address = (body.address or "").strip()
    contract_period = None
    if body.contract_id:
        rows = fetch("SELECT name, gender FROM co_tenants WHERE contract_id=? AND in_contract=1 "
                     "AND owner_id=? ORDER BY id", (body.contract_id, owner))
        co_tenants = [{"name": r[0], "gender": r[1]} for r in rows] or None
        # Resolve the full property address (street + postcode + city) and the
        # tenant's contract period from the contract, mirroring the Mahnung flow.
        meta = fetch(
            "SELECT p.address, c.start_date, c.end_date FROM contracts c "
            "JOIN apartments a ON a.id = c.apartment_id "
            "JOIN properties p ON p.id = a.property_id WHERE c.id = ? AND c.owner_id = ?",
            (body.contract_id, owner))
        if meta:
            full_addr, c_start, c_end = meta[0]
            if not address:
                address = (full_addr or "") or ""
            def _de(d):
                try:
                    return date.fromisoformat(str(d)).strftime("%d.%m.%Y")
                except (TypeError, ValueError):
                    return None
            s = _de(c_start)
            e = _de(c_end) if (c_end and str(c_end) != "None") else "unbefristet"
            if s:
                contract_period = f"{s} – {e}"

    # Optionally offset against the deposit. What can be offset is the money
    # still with the landlord — the agreed amount less deductions already
    # booked and any part already paid back — not the figure on the contract.
    # Offsetting against the full deposit after a Teilrückzahlung would promise
    # the tenant money that has already gone back.
    kaution_info = body.kaution_info
    if body.deduct_kaution and body.contract_id and not kaution_info:
        krow = fetch("""
            SELECT c.kaution_amount, COALESCE(c.kaution_currency,'EUR'), c.kaution_returned_date,
                   COALESCE((SELECT SUM(amount) FROM kaution_deductions d WHERE d.contract_id=c.id), 0),
                   COALESCE((SELECT SUM(amount) FROM kaution_returns r WHERE r.contract_id=c.id), 0)
            FROM contracts c WHERE c.id=? AND c.owner_id=?
        """, (body.contract_id, owner))
        if krow and krow[0][0]:
            amount, currency, returned_date, deducted, returned = krow[0]
            settled = bool(returned_date) and str(returned_date) != "None"
            still_held = round(float(amount) - float(deducted) - float(returned), 2)
            if not settled and still_held > 0.005:
                kaution_info = {"kaution_amount": still_held, "kaution_currency": currency}
    # invoice_pdf returns the document itself and the result it states
    pdf_bytes, total = invoice_pdf(
        tenant=body.tenant, address=address,
        landlord_name=_landlord_name(), gender=gender,
        signature_path=_sig(owner), strom=body.strom, gas=body.gas,
        water=body.water, warmwater=body.warmwater, heizung=body.heizung,
        bk=body.bk, extra=body.extra, kaution_info=kaution_info,
        landlord_info=body.landlord_info, co_tenants=co_tenants,
        contract_period=contract_period, bank_account=_bank_account(),
    )
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="Nebenkostenabrechnung.pdf"',
                             # + Nachzahlung / − Guthaben, before any Kaution offset
                             "X-NK-Total": f"{total:.2f}",
                             **_signature_header(owner)})


# ── Mahnung ───────────────────────────────────────────────────────────────────

class MahnungRequest(BaseModel):
    tenant_name: str
    address: Optional[str] = None  # optional manual override
    amount_due: float
    contract_id: Optional[int] = None


@router.post("/mahnung/pdf")
@_surface_errors
def mahnung_pdf(body: MahnungRequest, owner: int = Depends(require_auth)):
    from pdfgen import generate_mahnung
    gender = _tenant_gender(body.tenant_name, body.contract_id, owner)
    # Resolve the full property address (street + postcode + city) from the
    # contract. A non-empty body.address is treated as a manual override.
    address = (body.address or "").strip()
    co_tenants = None
    if body.contract_id:
        if not address:
            addr_row = fetch(
                "SELECT p.address FROM contracts c "
                "JOIN apartments a ON a.id = c.apartment_id "
                "JOIN properties p ON p.id = a.property_id WHERE c.id = ? AND c.owner_id = ?",
                (body.contract_id, owner))
            address = (addr_row[0][0] if addr_row and addr_row[0][0] else "") or ""
        # Fetch co-tenants (in_contract only) for the salutation / recipients
        rows = fetch("SELECT name, gender FROM co_tenants WHERE contract_id=? AND in_contract=1 "
                     "AND owner_id=? ORDER BY id", (body.contract_id, owner))
        co_tenants = [{"name": r[0], "gender": r[1]} for r in rows] or None
    pdf_bytes = generate_mahnung(
        body.tenant_name, body.amount_due, address,
        gender=gender, signature_path=_sig(owner), co_tenants=co_tenants,
    )
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="Mahnung.pdf"',
                             **_signature_header(owner)})


# ── Payment Reminders ─────────────────────────────────────────────────────────

@router.get("/payment-reminders")
def payment_reminders(owner: int = Depends(require_auth)):
    from logic import detect_overdue
    # detect_overdue returns a cumulative-balance view already enriched with the
    # property name, currency and per-month breakdown — no extra queries here.
    return [{
        "contract_id":        item["contract_id"],
        "tenant_name":        item["tenant"],
        "tenant_email":       item.get("email", ""),
        "apartment_name":     item["apartment"],
        "property_name":      item.get("property_name", ""),
        "currency":           item.get("currency", "EUR"),
        "rent":               item["rent"],
        "settled_until":      item.get("settled_until"),
        "months_due":         item["months_due"],
        "amount_due":         item["amount_due"],
        "balance":            item["balance"],
        "expected_total":     item["expected_total"],
        "paid_total":         item["paid_total"],
        "paid_from_deposit":  item.get("paid_from_deposit", 0.0),
        "current_month_paid": item["current_month_paid"],
        "first_month":        item.get("first_month"),
        "last_month":         item.get("last_month"),
        "months":             item["months"],
    } for item in detect_overdue(default_months_back=12, owner=owner)]


class ReminderIn(BaseModel):
    contract_id: int
    sent_date: IsoDate
    months_due: str
    amount_due: float
    channel: str = "manual"
    note: Optional[str] = None


class ReminderOut(BaseModel):
    id: int
    contract_id: int
    sent_date: str
    months_due: str
    amount_due: float
    channel: str
    note: Optional[str] = None


@router.get("/reminders/history")
def reminder_history(owner: int = Depends(require_auth)):
    rows = fetch("""
        SELECT r.id, t.name, a.name, r.sent_date, r.months_due,
               r.amount_due, r.channel, r.note
        FROM reminders r
        JOIN contracts c ON r.contract_id = c.id
        JOIN tenants t ON c.tenant_id = t.id
        JOIN apartments a ON c.apartment_id = a.id
        WHERE r.owner_id = ?
        ORDER BY r.sent_date DESC
        LIMIT 200
    """, (owner,))
    return [{"id": r[0], "tenant_name": r[1], "apartment_name": r[2],
             "sent_date": r[3], "months_due": r[4], "amount_due": float(r[5]),
             "channel": r[6], "note": r[7]} for r in rows]


@router.get("/reminders")
def list_reminders(contract_id: int | None = None, owner: int = Depends(require_auth)):
    if contract_id:
        rows = fetch("""
            SELECT r.id, r.contract_id, r.sent_date, r.months_due, r.amount_due, r.channel, r.note
            FROM reminders r WHERE r.contract_id=? AND r.owner_id=? ORDER BY r.sent_date DESC
        """, (contract_id, owner))
    else:
        rows = fetch("""
            SELECT r.id, r.contract_id, r.sent_date, r.months_due, r.amount_due, r.channel, r.note
            FROM reminders r WHERE r.owner_id=? ORDER BY r.sent_date DESC LIMIT 100
        """, (owner,))
    return [{"id": r[0], "contract_id": r[1], "sent_date": r[2],
             "months_due": r[3], "amount_due": float(r[4]),
             "channel": r[5], "note": r[6]} for r in rows]


@router.post("/reminders", status_code=201)
def create_reminder(body: ReminderIn, owner: int = Depends(require_auth)):
    if not fetch("SELECT id FROM contracts WHERE id=? AND owner_id=?", (body.contract_id, owner)):
        raise HTTPException(status_code=404, detail="Contract not found")
    new_id = execute_returning("""
        INSERT INTO reminders (contract_id,sent_date,months_due,amount_due,channel,note,owner_id)
        VALUES (?,?,?,?,?,?,?) RETURNING id
    """, (body.contract_id, body.sent_date, body.months_due,
          body.amount_due, body.channel, body.note, owner))[0][0]
    return {"id": new_id, "contract_id": body.contract_id, "sent_date": body.sent_date,
            "months_due": body.months_due, "amount_due": body.amount_due,
            "channel": body.channel, "note": body.note}
