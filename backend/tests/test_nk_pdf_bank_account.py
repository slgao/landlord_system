"""The account a Nachzahlung is paid to, named in the Abrechnung."""
import pytest

pytest.importorskip("reportlab")

import pdfgen
from pdfgen import _format_iban, _result_sentence, invoice_pdf

ACCOUNT = {"holder": "Erika Muster", "iban": "DE89370400440532013000", "bank": "Commerzbank"}


def _boxes(monkeypatch, **kw):
    """Builds the letter and returns the amounts a payment box was drawn for."""
    seen = []
    real = pdfgen._payment_details

    def spy(amount, bank_account, reference, s):
        seen.append((round(amount, 2), reference))
        return real(amount, bank_account, reference, s)

    monkeypatch.setattr(pdfgen, "_payment_details", spy)
    pdf, _ = invoice_pdf(tenant="Max Müller", address="Musterstr. 1, 10115 Berlin", **kw)
    assert pdf.startswith(b"%PDF")
    return seen


def test_the_iban_is_printed_in_groups_of_four():
    assert _format_iban("de89 3704 0044 0532 0130 00") == "DE89 3704 0044 0532 0130 00"


def test_a_nachzahlung_names_the_account_below():
    assert "das unten genannte Konto" in _result_sentence(120.0, account_below=True)
    assert "das Ihnen bekannte Konto" in _result_sentence(120.0)


def test_a_nachzahlung_gets_the_payment_details(monkeypatch):
    seen = _boxes(monkeypatch, extra=[{"description": "Nachberechnung", "amount": 120.0}],
                  bank_account=ACCOUNT)
    assert seen == [(120.0, "Nebenkostenabrechnung Max Müller")]


def test_a_guthaben_has_nothing_to_transfer(monkeypatch):
    assert _boxes(monkeypatch, extra=[{"description": "Gutschrift", "amount": -80.0}],
                  bank_account=ACCOUNT) == []


def test_without_an_iban_the_letter_stays_as_it_was(monkeypatch):
    assert _boxes(monkeypatch, extra=[{"description": "Nachberechnung", "amount": 120.0}],
                  bank_account={"holder": "Erika Muster", "iban": "  ", "bank": None}) == []


def test_only_what_the_deposit_does_not_cover_is_asked_for(monkeypatch):
    seen = _boxes(monkeypatch, extra=[{"description": "Nachberechnung", "amount": 300.0}],
                  kaution_info={"kaution_amount": 200.0, "kaution_currency": "EUR"},
                  bank_account=ACCOUNT)
    assert [a for a, _ in seen] == [100.0]


def test_a_deposit_that_covers_it_needs_no_transfer(monkeypatch):
    assert _boxes(monkeypatch, extra=[{"description": "Nachberechnung", "amount": 150.0}],
                  kaution_info={"kaution_amount": 200.0, "kaution_currency": "EUR"},
                  bank_account=ACCOUNT) == []
