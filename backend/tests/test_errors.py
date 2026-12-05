"""An unexpected exception must reach the browser without carrying the server's
internals with it: these routes include unauthenticated ones, and a psycopg2
failure names the database host and user."""
import logging

import pytest

from api.errors import client_detail, log_and_reference


def test_reference_is_short_stable_and_says_nothing():
    exc = RuntimeError("could not connect to db.internal:5432 as neondb_owner")
    ref = log_and_reference(exc, "POST /api/auth/token")
    assert len(ref) == 8 and ref.isalnum()
    detail = client_detail(ref)
    assert ref in detail
    for secret in ("db.internal", "5432", "neondb_owner", "RuntimeError"):
        assert secret not in detail


def test_the_traceback_still_reaches_the_log(caplog):
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        ref = log_and_reference(ValueError("boom at db.internal"), "GET /x")
    logged = caplog.text
    assert ref in logged and "boom at db.internal" in logged and "ValueError" in logged


def test_two_failures_get_different_references():
    a = log_and_reference(ValueError("a"), "GET /x")
    b = log_and_reference(ValueError("a"), "GET /x")
    assert a != b


def test_surface_errors_passes_a_deliberate_httpexception_through():
    # A message the endpoint wrote itself is meant for the user and survives;
    # only unexpected exceptions are reduced to a reference.
    from fastapi import HTTPException
    from api.routers.reports import _surface_errors

    @_surface_errors
    def deliberate():
        raise HTTPException(status_code=404, detail="No expenses recorded for 2031")

    with pytest.raises(HTTPException) as exc:
        deliberate()
    assert exc.value.status_code == 404
    assert exc.value.detail == "No expenses recorded for 2031"


def test_surface_errors_reduces_an_unexpected_one():
    from fastapi import HTTPException
    from api.routers.reports import _surface_errors

    @_surface_errors
    def crashes():
        raise KeyError("host=db.internal user=neondb_owner")

    with pytest.raises(HTTPException) as exc:
        crashes()
    assert exc.value.status_code == 500
    assert "db.internal" not in exc.value.detail
    assert "neondb_owner" not in exc.value.detail
    assert "error " in exc.value.detail


# ── a database refusal has to be readable in a browser ────────────────────

def test_a_unique_violation_is_a_409_the_caller_can_act_on():
    # The database already says exactly what is wrong; the only job here is to
    # pass that on as a status without the host and user that come with it.
    from api.errors import db_error_response

    class Refused(Exception):
        pgcode = "23505"

    status, detail = db_error_response(Refused("duplicate key ... db.internal"))
    assert status == 409
    assert "already exists" in detail
    for secret in ("db.internal", "duplicate key", "Refused"):
        assert secret not in detail


def test_a_database_error_is_handled_below_the_cors_middleware():
    """Registering only against bare `Exception` is not enough.

    Starlette dispatches the catch-all through ServerErrorMiddleware, which
    sits *above* CORSMiddleware, so its response reaches the browser with no
    Access-Control-Allow-Origin and is reported as "blocked by CORS policy" —
    the status and detail invisible. A handler registered against a concrete
    class goes through ExceptionMiddleware instead, which is below CORS.

    This is how a 409 saying "That record already exists" came out as a CORS
    error, sending the reader to the container log for a cause the API had
    been willing to state all along.
    """
    import psycopg2
    from api.main import app

    assert psycopg2.Error in app.exception_handlers, (
        "psycopg2.Error must have its own handler, or database failures "
        "reach browsers stripped of their CORS headers")
    assert Exception in app.exception_handlers
