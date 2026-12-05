"""Which provider bills an Abrechnung covers, against a real PostgreSQL.

These run the statement `_set_bills` actually emits, on a real server, because
the bug they exist for was invisible to anything less. The old version cleared
the links and re-inserted them in one statement:

    WITH cleared AS (DELETE FROM nk_settlement_bills WHERE settlement_id=?)
    INSERT INTO nk_settlement_bills SELECT ?, e, ? FROM unnest(?::int[]) AS e

A data-modifying CTE and the query around it read the *same snapshot*, so the
INSERT never saw the DELETE. Every bill that was being kept collided with its
own still-visible row and the whole request died on
`duplicate key ... nk_settlement_bills_pkey`. A first save worked and a
wholesale swap worked; only *adding* a bill to a settlement that already had
one failed — which is the ordinary way a WG flat's Abrechnung grows, one
tenant at a time.

A mocked `execute` records the SQL and proves nothing about it. So does a
SQLite stand-in, which has no such snapshot rule. Hence a real server.
"""
import os

import pytest

psycopg2 = pytest.importorskip("psycopg2")

# The compose `db` service, which publishes 5433 on the host. Override with
# TEST_DATABASE_URL to point somewhere else.
DSN = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://{u}:{p}@localhost:5433/{d}".format(
        u=os.environ.get("POSTGRES_USER", "landlord"),
        p=os.environ.get("POSTGRES_PASSWORD", "secret"),
        d=os.environ.get("POSTGRES_DB", "landlord_dev")))


@pytest.fixture
def conn():
    """A connection whose work is rolled back, on a temp table of the real shape."""
    try:
        c = psycopg2.connect(DSN, connect_timeout=2)
    except psycopg2.Error as exc:                       # pragma: no cover
        pytest.skip(f"no PostgreSQL to test against ({type(exc).__name__})")
    c.autocommit = False
    with c.cursor() as cur:
        cur.execute("""
            CREATE TEMP TABLE nk_settlement_bills (
                settlement_id int NOT NULL,
                expense_id    int NOT NULL,
                owner_id      int,
                PRIMARY KEY (settlement_id, expense_id)
            )
        """)
    yield c
    c.rollback()
    c.close()


@pytest.fixture
def set_bills(conn, monkeypatch):
    """`_set_bills` with its `execute` pointed at the throwaway table."""
    from db import _adapt
    import api.routers.nk_settlements as mod

    def execute(sql, params=()):
        with conn.cursor() as cur:
            cur.execute(_adapt(sql), params)

    monkeypatch.setattr(mod, "execute", execute)
    return mod._set_bills


def links(conn, settlement_id=1):
    with conn.cursor() as cur:
        cur.execute("SELECT expense_id FROM nk_settlement_bills "
                    "WHERE settlement_id=%s ORDER BY expense_id", (settlement_id,))
        return [r[0] for r in cur.fetchall()]


# ── the regression ────────────────────────────────────────────────────────

def test_a_second_bill_can_be_added_to_a_settlement_that_already_has_one(set_bills, conn):
    # The Strom bill was linked when the Abrechnung was recorded; the
    # Betriebskosten bill arrives later and is ticked alongside it.
    set_bills(1, [93], 7)
    set_bills(1, [93, 97], 7)
    assert links(conn) == [93, 97]


def test_saving_the_same_bills_again_changes_nothing(set_bills, conn):
    # Re-saving an Abrechnung to fix a typo in the amount must not fall over
    # on the links it is not touching.
    set_bills(1, [93, 97], 7)
    set_bills(1, [93, 97], 7)
    assert links(conn) == [93, 97]


def test_a_bill_listed_twice_is_stored_once(set_bills, conn):
    set_bills(1, [93, 93, 97], 7)
    assert links(conn) == [93, 97]


# ── the cases that always worked, kept so the fix cannot lose them ────────

def test_the_first_save_links_what_was_picked(set_bills, conn):
    set_bills(1, [93, 97], 7)
    assert links(conn) == [93, 97]


def test_unticking_a_bill_removes_only_that_link(set_bills, conn):
    set_bills(1, [93, 97], 7)
    set_bills(1, [97], 7)
    assert links(conn) == [97]


def test_a_wholesale_swap_replaces_every_link(set_bills, conn):
    set_bills(1, [93, 97], 7)
    set_bills(1, [11, 12], 7)
    assert links(conn) == [11, 12]


def test_unticking_everything_clears_the_links(set_bills, conn):
    set_bills(1, [93, 97], 7)
    set_bills(1, [], 7)
    assert links(conn) == []


def test_another_settlements_links_are_left_alone(set_bills, conn):
    # One provider bill is passed on to every tenant of the flat, so the same
    # expense hangs off several settlements. Saving one must not touch another.
    set_bills(1, [97], 7)
    set_bills(2, [97], 7)
    set_bills(1, [93, 97], 7)
    assert links(conn, 1) == [93, 97]
    assert links(conn, 2) == [97]
