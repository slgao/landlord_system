"""„Zusätzliche Positionen“ in both directions.

The section is headed „Zusätzliche Positionen / Vereinbarte Abzüge“, and the
Abzüge half only works if an item may be negative. A tenant who leaves
furniture behind that the landlord takes over, or who has agreed a reduction,
holds a credit against the Abrechnung — so the item is entered as a minus and
comes off the result, exactly as a charge is added to it.

What is pinned here is that the sign survives the whole way to the figure the
letter states, and that a credit big enough turns a Nachzahlung into a
Guthaben rather than a negative amount to pay.
"""
import pytest

pytest.importorskip("reportlab")

from pdfgen import _result_sentence, _signed_eur, invoice_pdf


def result_of(*items):
    """The result `invoice_pdf` states, with no utility sections at all.

    The arithmetic of the utilities has its own tests in test_logic.py; what
    matters here is what the extra positions do to the total on their own.
    """
    pdf, total = invoice_pdf(tenant="Max Müller",
                             address="Musterstr. 1, 10115 Berlin",
                             extra=list(items))
    assert pdf.startswith(b"%PDF")
    return total


def item(description="Position", amount=0.0):
    return {"description": description, "amount": amount}


# ── the sign reaches the result ───────────────────────────────────────────

def test_a_charge_is_added_to_what_the_tenant_owes():
    assert result_of(item("Schlüsselverlust", 50.0)) == 50.0


def test_a_credit_comes_off_what_the_tenant_owes():
    # The 49,53 € of furniture taken over is money the landlord owes back, so
    # it reduces the Nachzahlung rather than adding to it.
    assert result_of(item("Nachzahlung", 200.0),
                     item("Übernahme Mobiliar", -49.53)) == 150.47


def test_a_credit_larger_than_the_charge_leaves_a_guthaben():
    # Negative is the convention the rest of the application already uses for
    # a Guthaben (see nk_settlement_logic.settlement_state), and the letter
    # reads the sign to decide between asking for money and promising it.
    assert result_of(item("Nachzahlung", 100.0),
                     item("Übernahme Mobiliar", -400.0)) == -300.0


def test_credits_alone_are_a_guthaben():
    assert result_of(item("Übernahme Mobiliar", -250.0)) == -250.0


def test_a_credit_and_a_charge_that_cancel_leave_nothing_owed():
    assert result_of(item("Nachzahlung", 80.0), item("Gutschrift", -80.0)) == 0.0


def test_an_item_with_no_description_is_not_in_the_arithmetic():
    # The PDF skips those rows, so they must not reach the total either —
    # otherwise the letter states a figure its own table does not account for.
    assert result_of(item("Nachzahlung", 200.0),
                     {"amount": -50.0}) == 200.0


def test_the_legacy_items_wrapper_carries_credits_too():
    pdf, total = invoice_pdf(tenant="Max Müller", address="Musterstr. 1",
                             extra={"items": [item("Nachzahlung", 200.0),
                                              item("Mobiliar", -49.53)]})
    assert pdf.startswith(b"%PDF")
    assert total == 150.47


# ── what the letter says the result is ────────────────────────────────────

def test_a_guthaben_from_the_meters_is_the_prepayments_covering_the_costs():
    assert "Vorauszahlungen" in _result_sentence(-120.0, extra_subtotal=0.0)


def test_a_guthaben_from_an_agreed_credit_does_not_blame_the_prepayments():
    # The prepayments did not cover the costs here — a credit outweighed a
    # Nachzahlung. Saying otherwise would contradict the table above it.
    said = _result_sentence(-280.0, extra_subtotal=-400.0)
    assert "Vorauszahlungen" not in said
    assert "Guthaben von <b>280.00 €</b>" in said


def test_a_result_of_nothing_promises_nothing():
    # A credit that cancels a charge exactly leaves zero. "Ein Guthaben von
    # 0,00 €, das wir Ihnen erstatten werden" is a promise of nothing.
    said = _result_sentence(0.0, extra_subtotal=-80.0)
    assert "Guthaben von" not in said
    assert "ausgeglichen" in said


def test_a_nachzahlung_still_asks_for_the_money():
    said = _result_sentence(150.47, extra_subtotal=-49.53)
    assert "150.47 €" in said and "7 Tagen" in said


# ── how the amount is written ─────────────────────────────────────────────

def test_a_credit_is_written_with_a_minus_the_reader_can_see():
    # A true minus and a space, as the Kautionsverrechnung rows already use: a
    # 9 pt hyphen tight against a figure is easy to miss, and missing it
    # inverts the line.
    assert _signed_eur(-49.53) == "− 49.53 €"


def test_a_charge_is_written_without_a_sign():
    assert _signed_eur(49.53) == "49.53 €"
    assert _signed_eur(0.0) == "0.00 €"
