#! /usr/bin/env python
# coding=utf-8
# ================================================================
#   Copyright (C) 2026 * Ltd. All rights reserved.
#
#   Editor      : EMACS
#   File name   : pdfgen.py
#   Author      : slgao
#   Created date: Sun Mar 08 2026 18:21:21
#   Description :
#
# ================================================================

from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                HRFlowable, KeepTogether)
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.enums import TA_RIGHT, TA_LEFT, TA_CENTER
from datetime import date, timedelta
from io import BytesIO as _BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from currencies import sym as _sym

PDF_DIR = Path("pdf")
PDF_DIR.mkdir(exist_ok=True)

# ── Palette ────────────────────────────────────────────────────────────────────
C_NAVY    = colors.HexColor("#1e2d3d")   # main dark
C_BLUE    = colors.HexColor("#3a7fc1")   # accent blue
C_LBLUE   = colors.HexColor("#deedf8")   # light-blue row highlight
C_SECBG   = colors.HexColor("#f3f8fd")   # section background
C_LGRAY   = colors.HexColor("#f8f9fa")   # alternating row / box bg
C_MGRAY   = colors.HexColor("#dde3ea")   # subtle separator
C_TEXT    = colors.HexColor("#2d3436")   # body text
C_MUTED   = colors.HexColor("#8395a7")   # muted / caption text
C_HDRFG   = colors.HexColor("#9ec5e8")   # header subtitle / date
C_RED     = colors.HexColor("#e74c3c")   # Nachzahlung / overdue
C_DARKRED = colors.HexColor("#7b241c")   # Mahnung banner
C_REDBG   = colors.HexColor("#fdf2f1")   # light red box background
C_GREEN   = colors.HexColor("#27ae60")   # Guthaben
C_WHITE   = colors.white

# Usable content width: A4(595.27pt) − leftMargin(25mm=70.87pt) − rightMargin(20mm=56.69pt)
W = 468


# ── Styles ─────────────────────────────────────────────────────────────────────

def _styles():
    s = {}
    s["body"]       = ParagraphStyle("body",       fontName="Helvetica",       fontSize=10, leading=15, textColor=C_TEXT)
    s["small"]      = ParagraphStyle("small",      fontName="Helvetica",       fontSize=8,  leading=12, textColor=C_MUTED)
    s["hdr_title"]  = ParagraphStyle("hdr_title",  fontName="Helvetica-Bold",  fontSize=18, leading=22, textColor=C_WHITE)
    s["hdr_sub"]    = ParagraphStyle("hdr_sub",    fontName="Helvetica",       fontSize=8,  leading=13, textColor=C_HDRFG)
    s["hdr_right"]  = ParagraphStyle("hdr_right",  fontName="Helvetica-Bold",  fontSize=10, leading=14, alignment=TA_RIGHT, textColor=C_WHITE)
    s["hdr_date"]   = ParagraphStyle("hdr_date",   fontName="Helvetica",       fontSize=8,  leading=13, alignment=TA_RIGHT, textColor=C_HDRFG)
    s["date_right"] = ParagraphStyle("date_right", fontName="Helvetica",       fontSize=10, leading=15, alignment=TA_RIGHT, textColor=C_MUTED)
    s["section"]    = ParagraphStyle("section",    fontName="Helvetica-Bold",  fontSize=11, leading=15, textColor=C_NAVY)
    s["caption"]    = ParagraphStyle("caption",    fontName="Helvetica",       fontSize=9,  leading=13, textColor=C_MUTED)
    return s


def _salutation(gender, name):
    if gender == "male":
        return f"Sehr geehrter Herr {name},"
    elif gender == "female":
        return f"Sehr geehrte Frau {name},"
    else:
        return f"Sehr geehrte/r {name},"


def _salutation_multi(primary_name, primary_gender, co_tenants):
    """Gender-aware salutation for one or more tenants."""
    persons = [{"name": primary_name, "gender": primary_gender}] + list(co_tenants)
    if len(persons) >= 3:
        return "Sehr geehrte Damen und Herren,"
    parts = []
    for p in persons:
        g, n = p["gender"], p["name"]
        if g == "male":
            parts.append(f"sehr geehrter Herr {n}")
        elif g == "female":
            parts.append(f"sehr geehrte Frau {n}")
        else:
            parts.append(f"sehr geehrte/r {n}")
    salutation = ", ".join(parts) + ","
    return salutation[0].upper() + salutation[1:]


# ── Shared building blocks ──────────────────────────────────────────────────────

def _header_banner(title, subtitle, sender, today_str, accent=None):
    """Full-width dark banner: title + subtitle left, sender + date right."""
    if accent is None:
        accent = C_NAVY
    s = _styles()
    left_cells = [Paragraph(title, s["hdr_title"])]
    if subtitle:
        left_cells.append(Spacer(1, 3))
        left_cells.append(Paragraph(subtitle, s["hdr_sub"]))
    right_cells = [
        Paragraph(sender, s["hdr_right"]),
        Spacer(1, 3),
        Paragraph(today_str, s["hdr_date"]),
    ]
    t = Table([[left_cells, right_cells]], colWidths=[320, 148])
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), accent),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 18),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 18),
        ("LEFTPADDING",   (0, 0), (0, -1),  18),
        ("LEFTPADDING",   (1, 0), (1, -1),  4),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 18),
    ]))
    return t


def _accent_line(color=None, thickness=3):
    if color is None:
        color = C_BLUE
    return HRFlowable(width="100%", thickness=thickness, color=color, spaceAfter=0, spaceBefore=0)


def _honorific(gender):
    """German salutation honorific for the address block."""
    if gender == "male":
        return "Herr "
    if gender == "female":
        return "Frau "
    return ""


def _address_block(name, address_lines, today_str, s, co_tenants=None, gender="diverse"):
    """Recipient address left, date right."""
    left = [Paragraph(f"<b>{_honorific(gender)}{name}</b>", s["body"])]
    for ct in (co_tenants or []):
        left.append(Paragraph(f"<b>{_honorific(ct.get('gender'))}{ct['name']}</b>", s["body"]))
    for ln in address_lines:
        left.append(Paragraph(ln, s["body"]))
    right = [Spacer(1, 2), Paragraph(today_str, s["date_right"])]
    t = Table([[left, right]], colWidths=[310, 158])
    t.setStyle(TableStyle([
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",   (0, 0), (-1, -1), 0),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 0),
        ("TOPPADDING",    (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return t


def _section_header(num, title, s):
    """Numbered section title with a left accent strip and tinted background."""
    t = Table([["", Paragraph(f"{num}.  {title}", s["section"])]], colWidths=[5, W - 5])
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (0, -1), C_BLUE),
        ("BACKGROUND",    (1, 0), (1, -1), C_SECBG),
        ("TOPPADDING",    (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("LEFTPADDING",   (0, 0), (0, -1),  0),
        ("LEFTPADDING",   (1, 0), (1, -1),  12),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 0),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return t


def _info_box(text, s):
    """Subtle caption row below a section header."""
    t = Table([[Paragraph(text, s["caption"])]], colWidths=[W])
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), C_SECBG),
        ("LINEBELOW",     (0, 0), (-1, -1), 0.5, C_MGRAY),
        ("LEFTPADDING",   (0, 0), (-1, -1), 17),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 14),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def _calc_table(data, col_widths=None):
    """
    Clean calculation table: navy header, alternating rows,
    highlighted last row, no vertical grid lines.
    Default col_widths sums to W=468.
    """
    if col_widths is None:
        col_widths = [190, 200, 78]
    t = Table(data, colWidths=col_widths)
    t.setStyle(TableStyle([
        # Header row
        ("BACKGROUND",     (0, 0), (-1, 0),  C_NAVY),
        ("TEXTCOLOR",      (0, 0), (-1, 0),  C_WHITE),
        ("FONTNAME",       (0, 0), (-1, 0),  "Helvetica-Bold"),
        # Body rows
        ("FONTSIZE",       (0, 0), (-1, -1), 9),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [C_WHITE, C_LGRAY]),
        ("LINEBELOW",      (0, 0), (-1, -2), 0.4, C_MGRAY),
        # Highlighted last row (Nachzahlung)
        ("BACKGROUND",     (0, -1), (-1, -1), C_LBLUE),
        ("FONTNAME",       (0, -1), (-1, -1), "Helvetica-Bold"),
        # Alignment
        ("ALIGN",          (2, 0), (2, -1),  "RIGHT"),
        ("ALIGN",          (1, 0), (1, -1),  "LEFT"),
        # Padding
        ("TOPPADDING",     (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 7),
        ("LEFTPADDING",    (0, 0), (-1, -1), 10),
        ("RIGHTPADDING",   (0, 0), (-1, -1), 10),
    ]))
    return t


def _signed_eur(v: float) -> str:
    """An amount with its direction shown, for the lines that can go either way.

    A credit is written with a true minus (U+2212) and a space, as the
    Kautionsverrechnung rows already do, rather than the hyphen `:.2f` emits:
    at 9 pt a hyphen in front of a figure is easy to miss, and missing it
    inverts the line.
    """
    return f"− {abs(v):.2f} €" if v < 0 else f"{v:.2f} €"


def _result_sentence(total: float, extra_subtotal: float = 0.0,
                     account_below: bool = False) -> str:
    """The closing paragraph of an Abrechnung that is not offset against a deposit.

    `extra_subtotal` is what „Zusätzliche Positionen“ came to. It only matters
    when the result is a Guthaben: the standard sentence credits the
    Vorauszahlungen for it, which is true when the metered sections produced
    it and false when an agreed credit did — furniture taken over at the
    handover, a reduction. Stating the wrong reason puts a claim in the
    tenant's letter that the table above it contradicts.
    """
    if total > 0:
        konto = "das unten genannte Konto" if account_below else "das Ihnen bekannte Konto"
        return (f"Wir bitten Sie, den Nachzahlungsbetrag von <b>{total:.2f} €</b> innerhalb von "
                f"<b>7 Tagen</b> nach Erhalt dieses Schreibens auf {konto} zu "
                "überweisen. Bei Fragen zur Abrechnung stehen wir Ihnen gerne zur Verfügung.")
    if abs(total) < 0.005:
        # Reachable as soon as a credit cancels a charge exactly. Promising to
        # refund a Guthaben of 0,00 € would be nonsense.
        return ("Diese Abrechnung schließt ausgeglichen ab: es ergibt sich weder eine "
                "Nachzahlung noch ein Guthaben. Bei Fragen zur Abrechnung stehen wir Ihnen "
                "gerne zur Verfügung.")
    lead = ("Ihre Vorauszahlungen haben die tatsächlichen Kosten vollständig gedeckt. "
            "Es ergibt sich ein Guthaben von" if extra_subtotal >= 0
            else "Aus dieser Abrechnung ergibt sich ein Guthaben von")
    return f"{lead} <b>{abs(total):.2f} €</b>, das wir Ihnen in Kürze erstatten werden."


def _format_iban(iban: str) -> str:
    """`DE89370400440532013000` → `DE89 3704 0044 0532 0130 00`, as banks print it."""
    raw = "".join(str(iban).split()).upper()
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def _payment_details(amount: float, bank_account: dict, reference: str, s) -> list:
    """Where to send a Nachzahlung: what a tenant copies into a transfer, two
    fields to a row so the letter's ending still fits on its page."""
    lbl = ParagraphStyle("pay_lbl", parent=s["small"], leading=10)
    val = ParagraphStyle("pay_val", parent=s["body"], fontName="Helvetica-Bold",
                         fontSize=9.5, leading=12, spaceAfter=0, spaceBefore=0)

    def cell(label, value):
        return [Paragraph(label, lbl), Paragraph(escape(str(value or "—")), val)]

    rows = [cell("Kontoinhaber", bank_account.get("holder")) + cell("Bank", bank_account.get("bank")),
            cell("IBAN", _format_iban(bank_account["iban"])) + cell("Betrag", f"{amount:.2f} €"),
            cell("Verwendungszweck", reference) + ["", ""]]
    t = Table(rows, colWidths=[92, 190, 50, 136])
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), C_LGRAY),
        ("LINEBEFORE",    (0, 0), (0, -1),  2.0, C_BLUE),
        ("SPAN",          (1, 2), (3, 2)),
        ("TOPPADDING",    (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING",    (0, 0), (-1, 0),  7),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
        ("LEFTPADDING",   (0, 0), (-1, -1), 10),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return [Spacer(1, 8), t]


def _total_box(items):
    """
    Summary box: item rows on light gray, total row on dark navy
    with colored amount (red = Nachzahlung, green = Guthaben).
    """
    total    = sum(v for _, v in items)
    is_nach  = total > 0
    t_color  = C_RED if is_nach else C_GREEN
    t_label  = "Gesamtbetrag nachzuzahlen" if is_nach else "Guthaben (wird erstattet)"

    body_lbl = ParagraphStyle("_bl", fontName="Helvetica",      fontSize=10, leading=15, textColor=C_TEXT)
    body_amt = ParagraphStyle("_ba", fontName="Helvetica",      fontSize=10, leading=15, alignment=TA_RIGHT, textColor=C_TEXT)
    tot_lbl  = ParagraphStyle("_tl", fontName="Helvetica-Bold", fontSize=12, leading=16, textColor=C_WHITE)
    tot_amt  = ParagraphStyle("_ta", fontName="Helvetica-Bold", fontSize=15, leading=19, alignment=TA_RIGHT, textColor=t_color)

    rows = []
    for label, val in items:
        # A section can subtract from the result (an agreed credit under
        # „Zusätzliche Positionen“), so an item row carries its own sign.
        rows.append([Paragraph(label, body_lbl), Paragraph(_signed_eur(val), body_amt)])
    rows.append([Paragraph(t_label, tot_lbl), Paragraph(f"{abs(total):.2f} €", tot_amt)])

    # Wider than the 78 pt the other tables use. This is the one column that
    # carries the result at 15 pt bold, and 78 pt less its padding left room
    # for five characters: every amount from 100 € up wrapped, putting the
    # figure on one line and its „€“ alone on the next. The row still spans
    # the same 468 pt, so it stays flush with the tables above it.
    t = Table(rows, colWidths=[358, 110])
    t.setStyle(TableStyle([
        # Item rows
        ("BACKGROUND",    (0, 0), (-1, -2), C_LGRAY),
        ("LINEBELOW",     (0, 0), (-1, -2), 0.5, C_MGRAY),
        ("TOPPADDING",    (0, 0), (-1, -2), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -2), 9),
        ("LEFTPADDING",   (0, 0), (-1, -2), 14),
        ("RIGHTPADDING",  (0, 0), (-1, -2), 14),
        # Total row
        ("BACKGROUND",    (0, -1), (-1, -1), C_NAVY),
        ("LINEABOVE",     (0, -1), (-1, -1), 2,   C_BLUE),
        ("TOPPADDING",    (0, -1), (-1, -1), 13),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 13),
        ("LEFTPADDING",   (0, -1), (-1, -1), 14),
        ("RIGHTPADDING",  (0, -1), (-1, -1), 14),
    ]))
    return t


def _signature_block(landlord_name, signature_path, s):
    from reportlab.platypus import Image as RLImage
    from reportlab.lib.pagesizes import A4
    story = []
    story.append(Spacer(1, 24))
    story.append(Paragraph("Mit freundlichen Grüßen,", s["body"]))
    story.append(Spacer(1, 10))

    img = None
    if signature_path:
        # A signature file that will not decode must not take every letter,
        # Abrechnung and Bilanz down with it; the document goes out with a
        # blank line to sign by hand instead.
        try:
            probe = RLImage(signature_path)
            nat_w, nat_h = probe.imageWidth, probe.imageHeight
            max_w, max_h = 110.0, 45.0
            scale = min(max_w / nat_w, max_h / nat_h, 1.0)
            img = RLImage(signature_path, width=nat_w * scale, height=nat_h * scale)
        except Exception:
            img = None
    if img is not None:
        usable_w = A4[0] - 25 * mm - 20 * mm
        tbl = Table([[img]], colWidths=[usable_w])
        tbl.setStyle(TableStyle([
            ("ALIGN",         (0, 0), (0, 0), "LEFT"),
            ("LEFTPADDING",   (0, 0), (0, 0), 0),
            ("RIGHTPADDING",  (0, 0), (0, 0), 0),
            ("TOPPADDING",    (0, 0), (0, 0), 0),
            ("BOTTOMPADDING", (0, 0), (0, 0), 0),
        ]))
        story.append(tbl)
    else:
        story.append(Spacer(1, 48))

    story.append(Paragraph(f"<b>{landlord_name}</b>", s["body"]))
    return story


# ── Multi-billing helpers ───────────────────────────────────────────────────────

def _as_billing_list(x):
    """Normalise a utility section param to a list of billing dicts. Accepts
    None (→ []), a single dict (one billing → [dict]), or an existing list.
    A utility may now carry several billing periods (e.g. one bill per year)."""
    if not x:
        return []
    return x if isinstance(x, list) else [x]


def _subtotal_line(label, value, s):
    """Bold per-utility total line, shown when a section has >1 billing."""
    lbl = ParagraphStyle("_sl", fontName="Helvetica-Bold", fontSize=10, leading=14, textColor=C_TEXT)
    amt = ParagraphStyle("_sa", fontName="Helvetica-Bold", fontSize=10, leading=14,
                         alignment=TA_RIGHT, textColor=C_TEXT)
    t = Table([[Paragraph(label, lbl), Paragraph(f"{value:.2f} €", amt)]], colWidths=[390, 78])
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), C_LBLUE),
        ("LINEABOVE",     (0, 0), (-1, -1), 1.0, C_BLUE),
        ("TOPPADDING",    (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING",   (0, 0), (-1, -1), 12),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 12),
    ]))
    return t


def _estimate_note(d, s):
    """A billing period the provider has not billed yet: the tenant lived past
    the last Abrechnung and this stretch is estimated. It has to say so — an
    Abrechnung is owed on actual costs, so an estimated block stands under
    the final bill for that period."""
    if not d.get("is_estimate"):
        return []
    return [
        _info_box("<b>Geschätzter Zeitraum</b> — für diesen Zeitraum liegt noch keine "
                  "Abrechnung des Versorgers vor. Die Kosten sind auf Basis des "
                  "vorangegangenen Abrechnungszeitraums geschätzt; die Abrechnung "
                  "erfolgt <b>vorbehaltlich der endgültigen Abrechnung</b>.", s),
        Spacer(1, 8),
    ]


def _sum_billing_flowables(d, s):
    """Render one SUM-mode billing: the provider's bill already states the
    total cost for the flat, so we prorate that directly with no meter rows."""
    n = d["num_tenants"]
    pt = d.get("prepay_tenants", n)  # prepay divisor (original count during a vacancy)
    pauschale = d.get("is_pauschale", False)
    vz = "Pauschale" if pauschale else "Vorauszahlung"
    return [
        _info_box(
            f"Abrechnungszeitraum: {d['bill_period']}  ·  {d['bill_days']} Tage  |  "
            f"Ihr Zeitraum: {d['period']}  ·  {d['days']} Tage  ·  "
            f"{vz}: {d['monthly_limit']:.2f} €/Monat  ·  {pt} Mieter"
            + ("  ·  Keine Erstattung bei Unterschreitung" if pauschale else "")
            + "  ·  Gesamtbetrag laut Rechnung", s),
        Spacer(1, 8),
        _calc_table([
            ["Position", "Berechnung", "Betrag"],
            ["Gesamtkosten Wohnung", "Rechnungsbetrag (Gesamt)", f"{d['cost_flat']:.2f} €"],
            ["Ihr Anteil (Zeitraum)", f"× {d['days']} ÷ {d['bill_days']} Tage ÷ {n} Mieter",
             f"{d['cost']:.2f} €"],
            [f"{vz} Zeitraum", f"{d['monthly_limit']:.2f} €/Mon × 12 ÷ 365 × {d['days']} Tage ÷ {pt} Mieter",
             f"{d['limit']:.2f} €"],
            ["Nachzahlung", f"Ihr Anteil − {vz}" + (" (mind. 0 €)" if pauschale else ""),
             f"{d['nach']:.2f} €"],
        ], col_widths=[175, 215, 78]),
        Spacer(1, 18),
    ]


# ── Nebenkostenabrechnung ──────────────────────────────────────────────────────

def invoice_pdf(
    tenant,
    address,
    landlord_name="Ihr Vermieter",
    gender="diverse",
    signature_path=None,
    strom=None,
    gas=None,
    water=None,
    warmwater=None,
    bk=None,
    heizung=None,
    extra=None,
    kaution_info=None,
    landlord_info=None,
    co_tenants=None,
    contract_period=None,
    bank_account=None,
):
    """
    bank_account: {"holder", "iban", "bank"} — named in the letter whenever the
                  tenant has money to transfer; without an IBAN the letter keeps
                  "auf das Ihnen bekannte Konto".
    strom / gas / water dict keys: bill_period, bill_days, period, days,
                                   cost, limit, nach, monthly_limit, num_tenants
    bk dict keys: bill_period, num_months, period, months, total_cost,
                  cost, limit, nach, monthly_limit, num_tenants
    Pass None to omit a section entirely.
    """
    s = _styles()
    # Built in memory, not written to disk under the tenant's name.
    #
    # It used to go to pdf/Abrechnung_<tenant>.pdf, a path shared by every
    # landlord using the deployment: two of them with a tenant of the same
    # name wrote to the same file, and since the endpoint builds the PDF and
    # then reads that path back, one could be handed the other's letter —
    # with the other tenancy's address and figures in it. A long name failed
    # outright (OSError: File name too long), and a NUL byte in one raised
    # before anything was written. A buffer has no name to collide.
    buf = _BytesIO()
    story = []
    today_str = date.today().strftime("%d.%m.%Y")

    # Period subtitle for header (show tenant's effective periods). Each utility
    # may have several billings, so join their periods.
    def _periods(x):
        return " / ".join(f"{b['period']} ({b['days']} Tage)" for b in _as_billing_list(x))
    period_parts = []
    if strom:     period_parts.append(f"Strom: {_periods(strom)}")
    if gas:       period_parts.append(f"Gas: {_periods(gas)}")
    if water:     period_parts.append(f"Kaltwasser: {_periods(water)}")
    if warmwater: period_parts.append(f"Warmwasser: {_periods(warmwater)}")
    if heizung:   period_parts.append(f"Heizung: {_periods(heizung)}")
    if bk:        period_parts.append("BK: " + " / ".join(f"{b['period']} ({b['months']} Monate)" for b in _as_billing_list(bk)))
    period_str = "  ·  ".join(period_parts)

    # ── Header banner ──────────────────────────────────────────────
    story.append(_header_banner("NEBENKOSTENABRECHNUNG", period_str, landlord_name, today_str))
    story.append(_accent_line(C_BLUE))
    story.append(Spacer(1, 22))

    # ── Address block ──────────────────────────────────────────────
    addr_lines = []
    if address:
        for line in address.replace(",", "\n").split("\n"):
            l = line.strip()
            if l:
                addr_lines.append(l)
    story.append(_address_block(tenant, addr_lines, today_str, s, co_tenants=co_tenants, gender=gender))
    if contract_period:
        story.append(Spacer(1, 10))
        story.append(Paragraph(f"<b>Mietzeitraum:</b> {contract_period}", s["body"]))
    story.append(Spacer(1, 18))
    story.append(_accent_line(C_MGRAY, thickness=0.5))
    story.append(Spacer(1, 14))

    # ── Salutation + intro ─────────────────────────────────────────
    story.append(Paragraph(_salutation_multi(tenant, gender, co_tenants or []), s["body"]))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "anbei erhalten Sie Ihre Nebenkostenabrechnung für den oben genannten Zeitraum. "
        "Die folgende Aufstellung zeigt die angefallenen Kosten, Ihre geleisteten Vorauszahlungen "
        "sowie den sich daraus ergebenden Nachzahlungsbetrag.",
        s["body"]
    ))
    story.append(Spacer(1, 22))

    section_num = 1
    total_items = []

    # ── Strom ──────────────────────────────────────────────────────
    _strom_list = _as_billing_list(strom)
    if _strom_list:
        story.append(_section_header(section_num, "Stromkosten", s))
        _multi = len(_strom_list) > 1
        _sub = 0.0
        for _bi, d in enumerate(_strom_list, 1):
            n = d["num_tenants"]
            pt = d.get("prepay_tenants", n)  # prepay divisor (original count during a vacancy)
            if _multi:
                # A billing split by a Tarifwechsel is one price period of the same
                # bill, not a separate bill — name it accordingly.
                _hdr = d.get("tariff_label") or f"Abrechnung {_bi}"
                story.append(Paragraph(f"<b>{_hdr}</b> — {d['bill_period']}", s["body"]))
                story.append(Spacer(1, 4))
            story.extend(_estimate_note(d, s))
            if d.get("mode") == "sum":
                story.extend(_sum_billing_flowables(d, s))
            else:
                daily_gp = d["grundpreis_monthly"] * 12 / 365
                pauschale_s = d.get("is_pauschale", False)
                vz_label_s  = "Pauschale" if pauschale_s else "Vorauszahlung"
                meter_line_s = ""
                if d.get("meter_serial"):
                    meter_line_s = f"Stromzähler: {d['meter_serial']}"
                    if d.get("meter_description"):
                        meter_line_s += f" ({d['meter_description']})"
                    meter_line_s += "  |  "
                story.append(_info_box(
                    f"{meter_line_s}"
                    f"Abrechnungszeitraum: {d['bill_period']}  ·  {d['bill_days']} Tage  |  "
                    f"Ihr Zeitraum: {d['period']}  ·  {d['days']} Tage  ·  "
                    f"{vz_label_s}: {d['monthly_limit']:.2f} €/Monat  ·  {pt} Mieter"
                    + ("  ·  Keine Erstattung bei Unterschreitung" if pauschale_s else ""), s
                ))
                story.append(Spacer(1, 8))
                # A reading at a Tarifwechsel date that nobody measured is derived
                # zeitanteilig; name the readings it came from, so the tenant can
                # tell a computed Zählerstand from a real one and check it.
                def _zs(estimated_key, note_key):
                    note = d.get(note_key) or ""
                    if d.get(estimated_key):
                        return note or "rechnerisch ermittelt (zeitanteilig)"
                    return note or "—"
                story.append(_calc_table([
                    ["Position", "Berechnung", "Betrag"],
                    ["Anfang Zählerstand",       _zs("start_estimated", "start_note"),
                     f"{d['start_kwh']:.2f} kWh"],
                    ["Ende Zählerstand",         _zs("end_estimated", "end_note"),
                     f"{d['end_kwh']:.2f} kWh"],
                    ["Gesamtverbrauch Wohnung",  f"{d['end_kwh']:.2f} − {d['start_kwh']:.2f}",
                     f"{d['verbrauch']:.2f} kWh"],
                    ["Ihr Verbrauchsanteil",     f"× {d['days']} ÷ {d['bill_days']} Tage ÷ {n} Mieter",
                     f"{d['verbrauch_tenant']:.2f} kWh"],
                    ["Arbeitskosten",            f"{d['verbrauch_tenant']:.2f} kWh × {d['arbeitspreis']:.3f} €/kWh",
                     f"{d['arbeitskosten']:.2f} €"],
                    ["Grundpreis (täglich)",     f"{d['grundpreis_monthly']:.2f} €/Mon × 12 ÷ 365",
                     f"{daily_gp:.3f} €/Tag"],
                    ["Grundpreis Ihr Anteil",    f"{daily_gp:.3f} € × {d['days']} Tage ÷ {n} Mieter",
                     f"{d['grundkosten']:.2f} €"],
                    ["Gesamtkosten Ihr Anteil",  "Arbeitskosten + Grundpreis",
                     f"{d['cost']:.2f} €"],
                    [f"{vz_label_s} Zeitraum",   f"{d['monthly_limit']:.2f} €/Mon × 12 ÷ 365 × {d['days']} Tage ÷ {pt} Mieter",
                     f"{d['limit']:.2f} €"],
                    [f"Nachzahlung Strom",       f"Ihr Anteil − {vz_label_s}" + (" (mind. 0 €)" if pauschale_s else ""),
                     f"{d['nach']:.2f} €"],
                ], col_widths=[175, 215, 78]))
                story.append(Spacer(1, 18))
            _sub += d["nach"]
        if _multi:
            story.append(_subtotal_line("Nachzahlung Strom (gesamt)", _sub, s))
            story.append(Spacer(1, 18))
        total_items.append(("Nachzahlung Strom", round(_sub, 2)))
        section_num += 1

    # ── Gas ────────────────────────────────────────────────────────
    _gas_list = _as_billing_list(gas)
    if _gas_list:
        story.append(_section_header(section_num, "Gaskosten", s))
        _multi = len(_gas_list) > 1
        _sub = 0.0
        for _bi, d in enumerate(_gas_list, 1):
            n = d["num_tenants"]
            pt = d.get("prepay_tenants", n)  # prepay divisor (original count during a vacancy)
            if _multi:
                story.append(Paragraph(f"<b>Abrechnung {_bi}</b> — {d['bill_period']}", s["body"]))
                story.append(Spacer(1, 4))
            story.extend(_estimate_note(d, s))
            if d.get("mode") == "sum":
                story.extend(_sum_billing_flowables(d, s))
            else:
                daily_gp = d["grundpreis_monthly"] * 12 / 365
                pauschale_g = d.get("is_pauschale", False)
                vz_label_g  = "Pauschale" if pauschale_g else "Vorauszahlung"
                story.append(_info_box(
                    f"Abrechnungszeitraum: {d['bill_period']}  ·  {d['bill_days']} Tage  |  "
                    f"Ihr Zeitraum: {d['period']}  ·  {d['days']} Tage  ·  "
                    f"{vz_label_g}: {d['monthly_limit']:.2f} €/Monat  ·  {pt} Mieter"
                    + ("  ·  Keine Erstattung bei Unterschreitung" if pauschale_g else ""), s
                ))
                story.append(Spacer(1, 8))
                story.append(_calc_table([
                    ["Position", "Berechnung", "Betrag"],
                    ["Anfang Gaszählerstand",    "—",
                     f"{d['start_m3']:.3f} m³"],
                    ["Ende Gaszählerstand",      "—",
                     f"{d['end_m3']:.3f} m³"],
                    ["Verbrauch (m³)",           f"{d['end_m3']:.3f} − {d['start_m3']:.3f}",
                     f"{d['verbrauch_m3']:.3f} m³"],
                    ["Verbrauch (kWh)",          f"{d['verbrauch_m3']:.3f} m³ × {d['umrechnungsfaktor']:.3f} kWh/m³",
                     f"{d['verbrauch_kwh']:.2f} kWh"],
                    ["Ihr Verbrauchsanteil",     f"× {d['days']} ÷ {d['bill_days']} Tage ÷ {n} Mieter",
                     f"{d['verbrauch_kwh_t']:.2f} kWh"],
                    ["Arbeitskosten",            f"{d['verbrauch_kwh_t']:.2f} kWh × {d['arbeitspreis']:.3f} €/kWh",
                     f"{d['arbeitskosten']:.2f} €"],
                    ["Grundpreis (täglich)",     f"{d['grundpreis_monthly']:.2f} €/Mon × 12 ÷ 365",
                     f"{daily_gp:.3f} €/Tag"],
                    ["Grundpreis Ihr Anteil",    f"{daily_gp:.3f} € × {d['days']} Tage ÷ {n} Mieter",
                     f"{d['grundkosten']:.2f} €"],
                    ["Gesamtkosten Ihr Anteil",  "Arbeitskosten + Grundpreis",
                     f"{d['cost']:.2f} €"],
                    [f"{vz_label_g} Zeitraum",   f"{d['monthly_limit']:.2f} €/Mon × 12 ÷ 365 × {d['days']} Tage ÷ {pt} Mieter",
                     f"{d['limit']:.2f} €"],
                    ["Nachzahlung Gas",          f"Ihr Anteil − {vz_label_g}" + (" (mind. 0 €)" if pauschale_g else ""),
                     f"{d['nach']:.2f} €"],
                ], col_widths=[175, 215, 78]))
                story.append(Spacer(1, 18))
            _sub += d["nach"]
        if _multi:
            story.append(_subtotal_line("Nachzahlung Gas (gesamt)", _sub, s))
            story.append(Spacer(1, 18))
        total_items.append(("Nachzahlung Gas", round(_sub, 2)))
        section_num += 1

    # ── Kaltwasser ─────────────────────────────────────────────────
    _water_list = _as_billing_list(water)
    if _water_list:
        story.append(_section_header(section_num, "Kaltwasser", s))
        _multi = len(_water_list) > 1
        _sub = 0.0
        for _bi, d in enumerate(_water_list, 1):
            n = d["num_tenants"]
            pt = d.get("prepay_tenants", n)  # prepay divisor (original count during a vacancy)
            if _multi:
                story.append(Paragraph(f"<b>Abrechnung {_bi}</b> — {d['bill_period']}", s["body"]))
                story.append(Spacer(1, 4))
            story.extend(_estimate_note(d, s))
            if d.get("mode") == "sum":
                story.extend(_sum_billing_flowables(d, s))
            else:
                pauschale_w = d.get("is_pauschale", False)
                vz_label_w  = "Pauschale" if pauschale_w else "Vorauszahlung"
                meter_line_w = ""
                if d.get("meter_serial"):
                    meter_line_w = f"Kaltwasserzähler: {d['meter_serial']}"
                    if d.get("meter_description"):
                        meter_line_w += f" ({d['meter_description']})"
                    meter_line_w += "  |  "
                story.append(_info_box(
                    f"{meter_line_w}"
                    f"Abrechnungszeitraum: {d['bill_period']}  ·  {d['bill_days']} Tage  |  "
                    f"Ihr Zeitraum: {d['period']}  ·  {d['days']} Tage  ·  "
                    f"{vz_label_w}: {d['monthly_limit']:.2f} €/Monat  ·  {pt} Mieter"
                    + ("  ·  Keine Erstattung bei Unterschreitung" if pauschale_w else ""), s
                ))
                story.append(Spacer(1, 8))
                story.append(_calc_table([
                    ["Position", "Berechnung", "Betrag"],
                    ["Anfang Wasserzählerstand",  "—",
                     f"{d['start_m3']:.3f} m³"],
                    ["Ende Wasserzählerstand",    "—",
                     f"{d['end_m3']:.3f} m³"],
                    ["Verbrauch",                 f"{d['end_m3']:.3f} − {d['start_m3']:.3f}",
                     f"{d['verbrauch_m3']:.3f} m³"],
                    ["Frischwasser",              f"{d['frischwasser_per_m3']:.3f} €/m³",
                     f"{d['frischwasser_per_m3']:.3f} €/m³"],
                    ["Abwasser",                  f"{d['abwasser_per_m3']:.3f} €/m³",
                     f"{d['abwasser_per_m3']:.3f} €/m³"],
                    ["Gesamtpreis je m³",         "Frischwasser + Abwasser",
                     f"{d['cost_per_m3']:.3f} €/m³"],
                    ["Gesamtkosten Wohnung",      f"{d['verbrauch_m3']:.3f} m³ × {d['cost_per_m3']:.3f} €/m³",
                     f"{d['cost_flat']:.2f} €"],
                    ["Ihr Anteil",                f"× {d['days']} ÷ {d['bill_days']} Tage ÷ {n} Mieter",
                     f"{d['cost']:.2f} €"],
                    [f"{vz_label_w} Zeitraum",    f"{d['monthly_limit']:.2f} €/Mon × 12 ÷ 365 × {d['days']} Tage ÷ {pt} Mieter",
                     f"{d['limit']:.2f} €"],
                    ["Nachzahlung Kaltwasser",    f"Ihr Anteil − {vz_label_w}" + (" (mind. 0 €)" if pauschale_w else ""),
                     f"{d['nach']:.2f} €"],
                ], col_widths=[175, 215, 78]))
                story.append(Spacer(1, 18))
            _sub += d["nach"]
        if _multi:
            story.append(_subtotal_line("Nachzahlung Kaltwasser (gesamt)", _sub, s))
            story.append(Spacer(1, 18))
        total_items.append(("Nachzahlung Kaltwasser", round(_sub, 2)))
        section_num += 1

    # ── Warmwasser ─────────────────────────────────────────────────
    _warm_list = _as_billing_list(warmwater)
    if _warm_list:
        story.append(_section_header(section_num, "Warmwasser", s))
        _multi = len(_warm_list) > 1
        _sub = 0.0
        for _bi, d in enumerate(_warm_list, 1):
            n = d["num_tenants"]
            pt = d.get("prepay_tenants", n)  # prepay divisor (original count during a vacancy)
            if _multi:
                story.append(Paragraph(f"<b>Abrechnung {_bi}</b> — {d['bill_period']}", s["body"]))
                story.append(Spacer(1, 4))
            story.extend(_estimate_note(d, s))
            if d.get("mode") == "sum":
                story.extend(_sum_billing_flowables(d, s))
            else:
                pauschale_ww = d.get("is_pauschale", False)
                vz_label_ww  = "Pauschale" if pauschale_ww else "Vorauszahlung"
                meters_ww    = d.get("meter_details", [])
                story.append(_info_box(
                    f"Abrechnungszeitraum: {d['bill_period']}  ·  {d['bill_days']} Tage  |  "
                    f"Ihr Zeitraum: {d['period']}  ·  {d['days']} Tage  ·  "
                    f"{vz_label_ww}: {d['monthly_limit']:.2f} €/Monat  ·  {pt} Mieter"
                    + ("  ·  Keine Erstattung bei Unterschreitung" if pauschale_ww else ""), s
                ))
                story.append(Spacer(1, 8))
                rows_ww = [["Position", "Berechnung", "Betrag"]]
                for m in meters_ww:
                    label = f"Zähler {m['serial'] or '—'}"
                    if m.get("description"):
                        label += f" ({m['description']})"
                    rows_ww.append([
                        label,
                        f"{m['end']:.3f} − {m['start']:.3f} m³",
                        f"{m['verbrauch']:.3f} m³",
                    ])
                rows_ww.append([
                    "Verbrauch (Summe)",
                    "Σ alle Zähler" if len(meters_ww) > 1 else "—",
                    f"{d['verbrauch_m3']:.3f} m³",
                ])
                rows_ww.append(["Frischwasser",  f"{d['frischwasser_per_m3']:.3f} €/m³",
                                f"{d['frischwasser_per_m3']:.3f} €/m³"])
                rows_ww.append(["Abwasser",      f"{d['abwasser_per_m3']:.3f} €/m³",
                                f"{d['abwasser_per_m3']:.3f} €/m³"])
                rows_ww.append(["Heizenergie",   f"{d['heizenergie_per_m3']:.3f} €/m³",
                                f"{d['heizenergie_per_m3']:.3f} €/m³"])
                rows_ww.append(["Gesamtpreis je m³",
                                "Frischwasser + Abwasser + Heizenergie",
                                f"{d['cost_per_m3']:.3f} €/m³"])
                rows_ww.append(["Gesamtkosten Wohnung",
                                f"{d['verbrauch_m3']:.3f} m³ × {d['cost_per_m3']:.3f} €/m³",
                                f"{d['cost_flat']:.2f} €"])
                rows_ww.append(["Ihr Anteil",
                                f"× {d['days']} ÷ {d['bill_days']} Tage ÷ {n} Mieter",
                                f"{d['cost']:.2f} €"])
                rows_ww.append([f"{vz_label_ww} Zeitraum",
                                f"{d['monthly_limit']:.2f} €/Mon × 12 ÷ 365 × {d['days']} Tage ÷ {pt} Mieter",
                                f"{d['limit']:.2f} €"])
                rows_ww.append(["Nachzahlung Warmwasser",
                                f"Ihr Anteil − {vz_label_ww}"
                                + (" (mind. 0 €)" if pauschale_ww else ""),
                                f"{d['nach']:.2f} €"])
                story.append(_calc_table(rows_ww, col_widths=[175, 215, 78]))
                story.append(Spacer(1, 18))
            _sub += d["nach"]
        if _multi:
            story.append(_subtotal_line("Nachzahlung Warmwasser (gesamt)", _sub, s))
            story.append(Spacer(1, 18))
        total_items.append(("Nachzahlung Warmwasser", round(_sub, 2)))
        section_num += 1

    # ── Betriebskosten ─────────────────────────────────────────────
    _bk_list = _as_billing_list(bk)
    if _bk_list:
        story.append(_section_header(section_num, "Betriebskosten", s))
        _multi = len(_bk_list) > 1
        _sub = 0.0
        for _bi, d in enumerate(_bk_list, 1):
            n = d["num_tenants"]
            pt = d.get("prepay_tenants", n)  # prepay divisor (original count during a vacancy)
            cost_per_tenant_full = d["total_cost"] / n if n else d["total_cost"]
            bk_limit_month = d["monthly_limit"] / pt if pt else 0
            if _multi:
                story.append(Paragraph(f"<b>Abrechnung {_bi}</b> — {d['bill_period']}", s["body"]))
                story.append(Spacer(1, 4))
            story.extend(_estimate_note(d, s))
            story.append(_info_box(
                f"Abrechnungszeitraum: {d['bill_period']}  ·  {d['num_months']} Monate  |  "
                f"Ihr Zeitraum: {d['period']}  ·  {d['months']} Monate  ·  "
                f"Vorauszahlung gesamt: {d['monthly_limit']:.2f} €/Monat  ·  {pt} Mieter", s
            ))
            story.append(Spacer(1, 8))
            story.append(_calc_table([
                ["Position", "Berechnung", "Betrag"],
                ["Gesamte Betriebskosten", f"Abrechnungszeitraum {d['num_months']} Monate", f"{d['total_cost']:.2f} €"],
                ["Ihr Anteil (gesamt)", f"÷ {n} Mieter", f"{cost_per_tenant_full:.2f} €"],
                ["Ihr Anteil (Nutzungsdauer)", f"÷ {d['num_months']} × {d['months']} Monate", f"{d['cost']:.2f} €"],
                ["Monatliche Vorauszahlung (Ihr Anteil)", f"{d['monthly_limit']:.2f} € gesamt ÷ {pt} Mieter", f"{bk_limit_month:.2f} €"],
                ["Vorauszahlung Zeitraum", f"{bk_limit_month:.2f} € × {d['months']} Monate", f"{d['limit']:.2f} €"],
                ["Nachzahlung Betriebskosten", "Ihr Anteil − Vorauszahlung", f"{d['nach']:.2f} €"],
            ]))
            story.append(Spacer(1, 18))
            _sub += d["nach"]
        if _multi:
            story.append(_subtotal_line("Nachzahlung Betriebskosten (gesamt)", _sub, s))
            story.append(Spacer(1, 18))
        total_items.append(("Nachzahlung Betriebskosten", round(_sub, 2)))
        section_num += 1

    # ── Heizkosten ─────────────────────────────────────────────────
    _heiz_list = _as_billing_list(heizung)
    if _heiz_list:
        story.append(_section_header(section_num, "Heizkosten (Heizkostenverteiler)", s))
        _multi = len(_heiz_list) > 1
        _sub = 0.0
        for _bi, d in enumerate(_heiz_list, 1):
            n = d["num_tenants"]
            pt = d.get("prepay_tenants", n)  # prepay divisor (original count during a vacancy)
            if _multi:
                story.append(Paragraph(f"<b>Abrechnung {_bi}</b> — {d['bill_period']}", s["body"]))
                story.append(Spacer(1, 4))
            story.extend(_estimate_note(d, s))
            if d.get("mode") == "sum":
                story.extend(_sum_billing_flowables(d, s))
            else:
                unit  = d.get("unit_label", "Einheiten")
                pauschale_h = d.get("is_pauschale", False)
                vz_label_h  = "Pauschale" if pauschale_h else "Vorauszahlung"
                price_kwh = d.get("price_kwh", 0.0)
                story.append(_info_box(
                    f"Abrechnungszeitraum: {d['bill_period']}  ·  {d['bill_days']} Tage  |  "
                    f"Ihr Zeitraum: {d['period']}  ·  {d['days']} Tage  |  "
                    f"Preis: {price_kwh:.4f} €/kWh  ·  "
                    f"{vz_label_h}: {d['monthly_limit']:.2f} €/Monat  ·  {pt} Mieter"
                    + ("  ·  Keine Erstattung bei Unterschreitung" if pauschale_h else ""), s
                ))
                story.append(Spacer(1, 8))

                # ── Per-meter breakdown table ─────────────────────────────
                meter_style  = ParagraphStyle("_ms",  fontName="Helvetica",      fontSize=8, leading=11, textColor=C_TEXT)
                meter_hdr    = ParagraphStyle("_mh",  fontName="Helvetica-Bold", fontSize=8, leading=11, textColor=C_WHITE)
                meter_right  = ParagraphStyle("_mr",  fontName="Helvetica",      fontSize=8, leading=11, textColor=C_TEXT, alignment=TA_RIGHT)
                meter_hdr_r  = ParagraphStyle("_mhr", fontName="Helvetica-Bold", fontSize=8, leading=11, textColor=C_WHITE, alignment=TA_RIGHT)
                meter_tot    = ParagraphStyle("_mt",  fontName="Helvetica-Bold", fontSize=8, leading=11, textColor=C_TEXT)
                meter_tot_r  = ParagraphStyle("_mtr", fontName="Helvetica-Bold", fontSize=8, leading=11, textColor=C_TEXT, alignment=TA_RIGHT)

                # Check if any meter uses a conversion factor ≠ 1
                any_factor = any(abs(m.get("conversion_factor", 1.0) - 1.0) > 1e-6
                                 for m in d.get("meter_details", []))

                if any_factor:
                    # Einheiten → ×factor (per meter) → kWh → ×€/kWh (shared) → Kosten
                    mw = [100, 105, 45, 45, 52, 50, 71]
                    m_rows = [[
                        Paragraph("Seriennummer",        meter_hdr),
                        Paragraph("Beschreibung",        meter_hdr),
                        Paragraph(f"Start ({unit})",     meter_hdr_r),
                        Paragraph(f"Ende ({unit})",      meter_hdr_r),
                        Paragraph(f"Verbr. ({unit})",    meter_hdr_r),
                        Paragraph("kWh (×Faktor)",       meter_hdr_r),
                        Paragraph("Kosten",              meter_hdr_r),
                    ]]
                    for m in d.get("meter_details", []):
                        fac = m.get("conversion_factor", 1.0)
                        kwh = m.get("kwh", round(m["units"] * fac, 3))
                        m_rows.append([
                            Paragraph(m["serial"],                       meter_style),
                            Paragraph(m["description"],                  meter_style),
                            Paragraph(f"{m['start']:.3f}",               meter_right),
                            Paragraph(f"{m['end']:.3f}",                 meter_right),
                            Paragraph(f"{m['units']:.3f}",               meter_right),
                            Paragraph(f"{kwh:.3f} (×{fac:.4f})",        meter_right),
                            Paragraph(f"{m['cost']:.2f} €",             meter_right),
                        ])
                    m_rows.append([
                        Paragraph("Gesamt",                        meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph(f"{d['total_cost_flat']:.2f} €", meter_tot_r),
                    ])
                else:
                    # Meters already read in kWh (factor = 1.0 for all)
                    mw = [120, 130, 50, 50, 60, 58]
                    m_rows = [[
                        Paragraph("Seriennummer",    meter_hdr),
                        Paragraph("Beschreibung",    meter_hdr),
                        Paragraph("Start (kWh)",     meter_hdr_r),
                        Paragraph("Ende (kWh)",      meter_hdr_r),
                        Paragraph("Verbr. (kWh)",    meter_hdr_r),
                        Paragraph("Kosten",          meter_hdr_r),
                    ]]
                    for m in d.get("meter_details", []):
                        m_rows.append([
                            Paragraph(m["serial"],          meter_style),
                            Paragraph(m["description"],     meter_style),
                            Paragraph(f"{m['start']:.3f}",  meter_right),
                            Paragraph(f"{m['end']:.3f}",    meter_right),
                            Paragraph(f"{m['units']:.3f}",  meter_right),
                            Paragraph(f"{m['cost']:.2f} €", meter_right),
                        ])
                    m_rows.append([
                        Paragraph("Gesamt",                        meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph("",                              meter_tot),
                        Paragraph(f"{d['total_cost_flat']:.2f} €", meter_tot_r),
                    ])
                mt = Table(m_rows, colWidths=mw)
                mt.setStyle(TableStyle([
                    ("BACKGROUND",    (0, 0), (-1, 0),   C_NAVY),
                    ("ROWBACKGROUNDS",(0, 1), (-1, -2),  [C_WHITE, C_LGRAY]),
                    ("LINEBELOW",     (0, 0), (-1, -2),  0.4, C_MGRAY),
                    ("BACKGROUND",    (0, -1),(-1, -1),  C_LBLUE),
                    ("VALIGN",        (0, 0), (-1, -1),  "TOP"),
                    ("TOPPADDING",    (0, 0), (-1, -1),  5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1),  5),
                    ("LEFTPADDING",   (0, 0), (-1, -1),  6),
                    ("RIGHTPADDING",  (0, 0), (-1, -1),  6),
                ]))
                story.append(mt)
                story.append(Spacer(1, 8))

                # ── Proration calculation table ───────────────────────────
                story.append(_calc_table([
                    ["Position", "Berechnung", "Betrag"],
                    ["Gesamtkosten Wohnung",    f"Σ ({unit} × Faktor × {price_kwh:.4f} €/kWh)",
                     f"{d['total_cost_flat']:.2f} €"],
                    ["Ihr Anteil (Zeitraum)",   f"× {d['days']} ÷ {d['bill_days']} Tage ÷ {n} Mieter",
                     f"{d['cost']:.2f} €"],
                    [f"{vz_label_h} Zeitraum",  f"{d['monthly_limit']:.2f} €/Mon × 12 ÷ 365 × {d['days']} Tage ÷ {pt} Mieter",
                     f"{d['limit']:.2f} €"],
                    [f"Nachzahlung Heizkosten", f"Ihr Anteil − {vz_label_h}" + (" (mind. 0 €)" if pauschale_h else ""),
                     f"{d['nach']:.2f} €"],
                ], col_widths=[175, 215, 78]))
                story.append(Spacer(1, 18))
            _sub += d["nach"]
        if _multi:
            story.append(_subtotal_line("Nachzahlung Heizkosten (gesamt)", _sub, s))
            story.append(Spacer(1, 18))
        total_items.append(("Nachzahlung Heizkosten", round(_sub, 2)))
        section_num += 1

    # ── Zusätzliche Positionen ─────────────────────────────────────
    # Kept for the closing paragraph: a Guthaben that an agreed credit produced
    # has a different explanation from one the Vorauszahlungen produced.
    extra_subtotal = 0.0
    if extra:
        # `extra` may arrive as a bare list of items or as a dict
        # {"items": [...]} (legacy). Normalise to a list either way.
        _extra_items = extra.get("items", []) if isinstance(extra, dict) else extra
        items = [i for i in (_extra_items or []) if i.get("description")]
        if items:
            subtotal = sum(i["amount"] for i in items)
            story.append(_section_header(section_num, "Zusätzliche Positionen / Vereinbarte Abzüge", s))
            _note = ("Die folgenden Positionen wurden zwischen Mieter und Vermieter vereinbart "
                     "und sind Teil dieser Abrechnung.")
            # An item can be a credit to the tenant — furniture left behind and
            # taken over, an agreed reduction. The tenant is told what the minus
            # in front of it means rather than left to work it out.
            if any(i["amount"] < 0 for i in items):
                _note += (" Positionen mit Minuszeichen werden Ihnen gutgeschrieben und "
                          "vom Abrechnungsergebnis abgezogen.")
            story.append(_info_box(_note, s))
            story.append(Spacer(1, 8))

            cell_style = ParagraphStyle("_ec", fontName="Helvetica", fontSize=9,
                                        leading=13, textColor=C_TEXT)
            hdr_style  = ParagraphStyle("_eh", fontName="Helvetica-Bold", fontSize=9,
                                        leading=13, textColor=C_WHITE)
            tot_style  = ParagraphStyle("_et", fontName="Helvetica-Bold", fontSize=9,
                                        leading=13, textColor=C_TEXT)
            amt_style  = ParagraphStyle("_ea", fontName="Helvetica", fontSize=9,
                                        leading=13, textColor=C_TEXT, alignment=TA_RIGHT)
            tot_amt_style = ParagraphStyle("_eta", fontName="Helvetica-Bold", fontSize=9,
                                           leading=13, textColor=C_TEXT, alignment=TA_RIGHT)

            rows = [[Paragraph("Bezeichnung", hdr_style), Paragraph("Betrag", hdr_style)]]
            for item in items:
                rows.append([
                    Paragraph(item["description"], cell_style),
                    Paragraph(_signed_eur(item["amount"]), amt_style),
                ])
            rows.append([Paragraph("Gesamt", tot_style),
                         Paragraph(_signed_eur(subtotal), tot_amt_style)])

            col_w = [390, 78]
            t = Table(rows, colWidths=col_w)
            t.setStyle(TableStyle([
                ("BACKGROUND",    (0, 0), (-1, 0),   C_NAVY),
                ("ROWBACKGROUNDS",(0, 1), (-1, -2),  [C_WHITE, C_LGRAY]),
                ("LINEBELOW",     (0, 0), (-1, -2),  0.4, C_MGRAY),
                ("BACKGROUND",    (0, -1),(-1, -1),  C_LBLUE),
                ("VALIGN",        (0, 0), (-1, -1),  "TOP"),
                ("TOPPADDING",    (0, 0), (-1, -1),  7),
                ("BOTTOMPADDING", (0, 0), (-1, -1),  7),
                ("LEFTPADDING",   (0, 0), (-1, -1),  10),
                ("RIGHTPADDING",  (0, 0), (-1, -1),  10),
            ]))
            story.append(t)
            story.append(Spacer(1, 18))
            total_items.append(("Zusätzliche Positionen", subtotal))
            extra_subtotal = subtotal
            section_num += 1

    # ── Summary box ────────────────────────────────────────────────
    story.append(_accent_line(C_MGRAY, thickness=0.5))
    story.append(Spacer(1, 10))
    story.append(_total_box(total_items))
    story.append(Spacer(1, 26))

    # ── Kautionsverrechnung block (optional) ───────────────────────
    total = sum(v for _, v in total_items)
    # What the tenant still has to transfer, and whether the letter can say where.
    has_account = bool(bank_account and str(bank_account.get("iban") or "").strip())
    to_transfer = 0.0

    if kaution_info and total > 0:
        k_amt      = kaution_info["kaution_amount"]
        k_curr     = _sym(kaution_info.get("kaution_currency", "EUR"))
        remaining  = k_amt - total
        still_owed = max(0.0, -remaining)
        k_return   = max(0.0, remaining)

        lbl  = ParagraphStyle("_kl", fontName="Helvetica",      fontSize=10, leading=15, textColor=C_TEXT)
        lbl_b= ParagraphStyle("_klb",fontName="Helvetica-Bold", fontSize=10, leading=15, textColor=C_TEXT)
        amt  = ParagraphStyle("_ka", fontName="Helvetica",      fontSize=10, leading=15, alignment=TA_RIGHT, textColor=C_TEXT)
        amt_g= ParagraphStyle("_kg", fontName="Helvetica-Bold", fontSize=11, leading=15, alignment=TA_RIGHT, textColor=C_GREEN)
        amt_r= ParagraphStyle("_kr", fontName="Helvetica-Bold", fontSize=11, leading=15, alignment=TA_RIGHT, textColor=C_RED)

        k_rows = [
            [Paragraph("Kautionsverrechnung", lbl_b), Paragraph("", amt)],
            [Paragraph("Hinterlegte Kaution", lbl),   Paragraph(f"{k_amt:.2f} {k_curr}", amt)],
            [Paragraph("Abzug (diese Abrechnung)", lbl), Paragraph(f"− {total:.2f} {k_curr}", amt)],
        ]
        if k_return > 0:
            k_rows.append([
                Paragraph("Verbleibende Kaution (wird erstattet)", lbl_b),
                Paragraph(f"{k_return:.2f} {k_curr}", amt_g),
            ])
        else:
            k_rows.append([
                Paragraph("Verbleibende Kaution", lbl_b),
                Paragraph(f"0.00 {k_curr}", amt),
            ])
        if still_owed > 0:
            k_rows.append([
                Paragraph("Noch zu zahlen (Kaution nicht ausreichend)", lbl_b),
                Paragraph(f"{still_owed:.2f} {k_curr}", amt_r),
            ])

        kt = Table(k_rows, colWidths=[390, 78])
        kt.setStyle(TableStyle([
            ("BACKGROUND",    (0, 0), (-1, 0),   C_SECBG),
            ("LINEBELOW",     (0, 0), (-1, 0),   1.0, C_BLUE),
            ("BACKGROUND",    (0, 1), (-1, -1),  C_LGRAY),
            ("LINEBELOW",     (0, 1), (-1, -2),  0.4, C_MGRAY),
            ("BACKGROUND",    (0, -1),(-1, -1),  C_SECBG),
            ("LINEABOVE",     (0, -1),(-1, -1),  1.0, C_MGRAY),
            ("TOPPADDING",    (0, 0), (-1, -1),  8),
            ("BOTTOMPADDING", (0, 0), (-1, -1),  8),
            ("LEFTPADDING",   (0, 0), (-1, -1),  12),
            ("RIGHTPADDING",  (0, 0), (-1, -1),  12),
            ("VALIGN",        (0, 0), (-1, -1),  "MIDDLE"),
        ]))
        story.append(Spacer(1, 10))
        story.append(kt)
        story.append(Spacer(1, 20))

        # Closing paragraph for Kautionsverrechnung mode
        if still_owed > 0:
            closing = (
                f"Der Nachzahlungsbetrag von <b>{total:.2f} €</b> übersteigt die hinterlegte Kaution. "
                f"Die Kaution von {k_amt:.2f} € wird vollständig verrechnet. "
                f"Den verbleibenden Betrag von <b>{still_owed:.2f} €</b> bitten wir Sie innerhalb von "
                f"<b>7 Tagen</b> auf {'das unten genannte' if has_account else 'das Ihnen bekannte'} "
                "Konto zu überweisen."
            )
            to_transfer = still_owed
        else:
            closing = (
                f"Der Nachzahlungsbetrag von <b>{total:.2f} €</b> wird mit Ihrer Kaution verrechnet. "
                f"Die verbleibende Kaution in Höhe von <b>{k_return:.2f} €</b> "
                "wird Ihnen in Kürze zurückerstattet. "
                "Bei Fragen zur Abrechnung stehen wir Ihnen gerne zur Verfügung."
            )
    else:
        closing = _result_sentence(total, extra_subtotal, account_below=has_account)
        to_transfer = total if total > 0.005 else 0.0
    # An estimated stretch changes what the letter is: a Nachzahlung on
    # estimated costs is provisional, and the tenant has to be told.
    if any(b.get("is_estimate")
           for sec in (strom, gas, water, warmwater, heizung, bk)
           for b in _as_billing_list(sec)):
        closing += ("<br/><br/>Für einen Teil des Abrechnungszeitraums liegt noch keine "
                    "Abrechnung des Versorgers vor. Dieser Teil ist geschätzt und wird "
                    "nach Erhalt der endgültigen Abrechnung berichtigt.")
    # The request to pay and the account it points to ("unten genannt") stay on
    # one page; so do the greeting and the signature.
    ending = [Paragraph(closing, s["body"])]
    if has_account and to_transfer > 0.005:
        ending.extend(_payment_details(to_transfer, bank_account,
                                       f"Nebenkostenabrechnung {tenant}", s))
    story.append(KeepTogether(ending))
    story.append(Spacer(1, 18 if len(ending) > 1 else 30))
    story.append(KeepTogether(_signature_block(landlord_name, signature_path, s)))

    # ── Optional landlord info footer ──────────────────────────────
    if landlord_info:
        parts = []
        if landlord_info.get("address"):
            parts.append(f"Adresse: {landlord_info['address']}")
        if landlord_info.get("iban"):
            parts.append(f"IBAN: {landlord_info['iban']}")
        if landlord_info.get("bank"):
            parts.append(f"Bank: {landlord_info['bank']}")
        if parts:
            story.append(Spacer(1, 16))
            info_t = Table([[Paragraph("  ·  ".join(parts), s["small"])]], colWidths=[W])
            info_t.setStyle(TableStyle([
                ("BACKGROUND",    (0, 0), (-1, -1), C_SECBG),
                ("LINEABOVE",     (0, 0), (-1, -1), 0.5, C_MGRAY),
                ("TOPPADDING",    (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING",   (0, 0), (-1, -1), 12),
                ("RIGHTPADDING",  (0, 0), (-1, -1), 12),
            ]))
            story.append(info_t)

    doc = SimpleDocTemplate(
        buf, pagesize=A4, title=f"Abrechnung_{tenant}",
        leftMargin=25*mm, rightMargin=20*mm, topMargin=20*mm, bottomMargin=20*mm
    )
    doc.build(story)
    # The result the tenant is told, so the caller can record the settlement
    # with the same figure the letter states.
    return buf.getvalue(), round(total, 2)


# ── Mahnung ────────────────────────────────────────────────────────────────────

def generate_mahnung(tenant_name, amount, address=None, gender="diverse", signature_path=None, co_tenants=None):
    # In memory for the same reason as invoice_pdf above: pdf/Mahnung_<name>
    # .pdf was one path for every landlord on the deployment.
    buf = _BytesIO()
    s = _styles()
    today_str = date.today().strftime("%d.%m.%Y")
    due_str   = (date.today() + timedelta(days=7)).strftime("%d.%m.%Y")
    story = []

    # ── Header banner (red theme) ──────────────────────────────────
    story.append(_header_banner(
        "ZAHLUNGSERINNERUNG", "Ausstehende Mietzahlung",
        "Ihre Vermieter", today_str, accent=C_DARKRED
    ))
    story.append(_accent_line(C_RED))
    story.append(Spacer(1, 22))

    # ── Address block ──────────────────────────────────────────────
    addr_lines = []
    if address:
        for line in address.replace(",", "\n").split("\n"):
            l = line.strip()
            if l:
                addr_lines.append(l)
    story.append(_address_block(tenant_name, addr_lines, today_str, s, co_tenants=co_tenants, gender=gender))
    story.append(Spacer(1, 18))
    story.append(_accent_line(C_MGRAY, thickness=0.5))
    story.append(Spacer(1, 14))

    # ── Salutation ─────────────────────────────────────────────────
    story.append(Paragraph(_salutation_multi(tenant_name, gender, co_tenants or []), s["body"]))
    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "für den oben genannten Abrechnungszeitraum ergibt sich folgender ausstehender Betrag:",
        s["body"]
    ))
    story.append(Spacer(1, 16))

    # ── Outstanding amount box ─────────────────────────────────────
    lbl_style  = ParagraphStyle("_ml", fontName="Helvetica",      fontSize=9,  leading=13, alignment=TA_CENTER, textColor=C_MUTED)
    amt_style  = ParagraphStyle("_ma", fontName="Helvetica-Bold", fontSize=26, leading=30, alignment=TA_CENTER, textColor=C_RED)
    due_style  = ParagraphStyle("_md", fontName="Helvetica",      fontSize=9,  leading=13, alignment=TA_CENTER, textColor=C_MUTED)

    amt_cell = [
        Paragraph("Offener Betrag", lbl_style),
        Spacer(1, 4),
        Paragraph(f"{amount:.2f} €", amt_style),
        Spacer(1, 4),
        Paragraph(f"Fällig bis: {due_str}", due_style),
    ]
    amt_t = Table([[amt_cell]], colWidths=[W])
    amt_t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), C_REDBG),
        ("BOX",           (0, 0), (-1, -1), 1.5, C_RED),
        ("TOPPADDING",    (0, 0), (-1, -1), 18),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 18),
        ("LEFTPADDING",   (0, 0), (-1, -1), 20),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 20),
        ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(amt_t)
    story.append(Spacer(1, 18))

    # ── Body paragraphs ────────────────────────────────────────────
    story.append(Paragraph(
        f"Wir bitten Sie, den ausstehenden Betrag bis spätestens <b>{due_str}</b> "
        "auf das Ihnen bekannte Konto zu überweisen.",
        s["body"]
    ))
    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Sollte die Zahlung bis zu diesem Datum nicht bei uns eingehen, sehen wir uns leider gezwungen, "
        "weitere rechtliche Schritte einzuleiten. Dies kann zusätzliche Kosten verursachen, "
        "die wir gerne vermeiden möchten.",
        s["body"]
    ))
    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Falls Sie der Meinung sind, dass diese Erinnerung irrtümlich erfolgt ist, oder falls Sie Fragen "
        "zu Ihrem Zahlungsstand haben, stehen wir Ihnen gerne zur Verfügung.",
        s["body"]
    ))
    story.append(Spacer(1, 30))
    story.extend(_signature_block("Ihre Vermieter", signature_path, s))

    doc = SimpleDocTemplate(
        buf, pagesize=A4, title=f"Mahnung_{tenant_name}",
        leftMargin=25*mm, rightMargin=20*mm, topMargin=20*mm, bottomMargin=20*mm
    )
    doc.build(story)
    return buf.getvalue()


# ── Balance Sheet Annual Report ────────────────────────────────────────────────

def balance_sheet_pdf(year, snapshot, props, landlord_name="Hausverwaltung", signature_path=None,
                      include_one_off=False):
    """
    Generate a balance sheet annual report and return PDF bytes.

    year     : int  — the fiscal year
    snapshot : [{name, expected, costs, net}]  — current-month per-property figures
    props    : [{name, monthly_rows, tot_expected, tot_actual, tot_costs,
                 flat_rows, insights}]
    include_one_off : whether `props` costs already fold in the one-off
                 expenses. Only printed — the caller has done the arithmetic —
                 but a report of costs has to say which costs it counted.
    """
    import io as _io
    import re as _re

    buf = _io.BytesIO()
    s   = _styles()
    today_str = date.today().strftime("%d.%m.%Y")
    story     = []

    recv_key = f"Received {year} (€)"
    coll_key = f"Collection {year} (%)"

    # ── Cell helpers ──────────────────────────────────────────────────────────
    def _ph(text, right=False, bold=False, color=None, size=9):
        fn  = "Helvetica-Bold" if bold else "Helvetica"
        clr = colors.HexColor(color) if color else C_TEXT
        aln = TA_RIGHT if right else TA_LEFT
        return Paragraph(str(text), ParagraphStyle(
            "_ph", fontName=fn, fontSize=size,
            leading=int(size * 1.4), textColor=clr, alignment=aln,
        ))

    def _net_cell(val, size=9):
        clr = "#27ae60" if val >= 0 else "#e74c3c"
        return _ph(f"{val:+,.2f} €", right=True, bold=True, color=clr, size=size)

    def _eur_cell(val, size=9):
        return _ph(f"{val:,.2f} €", right=True, size=size)

    hdr   = ParagraphStyle("_h",  fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=C_WHITE)
    hdr_r = ParagraphStyle("_hr", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=C_WHITE, alignment=TA_RIGHT)

    # Metric "card" cell + the 5-column financing table (reused in the snapshot
    # summary and per-property sections).
    def _mc(label, value, sub=None, vc=None):
        lbl_s = ParagraphStyle("_mcl", fontName="Helvetica",      fontSize=7,  leading=10, textColor=C_MUTED)
        val_s = ParagraphStyle("_mcv", fontName="Helvetica-Bold", fontSize=10, leading=13,
                               textColor=colors.HexColor(vc) if vc else C_TEXT)
        sub_s = ParagraphStyle("_mcs", fontName="Helvetica",      fontSize=7,  leading=10, textColor=C_MUTED)
        cells = [Paragraph(label, lbl_s), Paragraph(value, val_s)]
        if sub:
            cells.append(Paragraph(sub, sub_s))
        return cells

    def _fin_metric_table(row5):
        t = Table(row5, colWidths=[94, 94, 94, 93, 93])
        t.setStyle(TableStyle([
            ("BACKGROUND",    (0, 0), (-1, -1), C_SECBG),
            ("BOX",           (0, 0), (-1, -1), 0.5, C_MGRAY),
            ("INNERGRID",     (0, 0), (-1, -1), 0.5, C_MGRAY),
            ("TOPPADDING",    (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ("LEFTPADDING",   (0, 0), (-1, -1), 10),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 10),
            ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    # The current year is only simulated up to the current month, so its
    # interest/Tilgung are figures to date — a past year is complete.
    _ytd = " (bis heute)" if int(year) == date.today().year else ""

    def _fin_row(p, prefix=""):
        return [[
            _mc("Restschuld",             f"€ {p.get('debt_remaining', 0):,.2f}", vc="#e74c3c"),
            _mc(f"Zinsen {year}{_ytd}",   f"€ {p.get('interest_paid', 0):,.2f}"),
            _mc(f"Tilgung {year}{_ytd}",  f"€ {p.get('equity_paid', 0):,.2f}", vc="#27ae60"),
            _mc("Zinsen seit Kauf",  f"€ {p.get('interest_since_acq', 0):,.2f}"),
            _mc("Tilgung seit Kauf", f"€ {p.get('equity_since_acq', 0):,.2f}", vc="#27ae60"),
        ]]

    def _is_financed(p):
        return bool(p.get("debt_remaining", 0) or p.get("interest_since_acq", 0) or p.get("equity_since_acq", 0))

    # ── Header banner ─────────────────────────────────────────────────────────
    story.append(_header_banner(
        f"JAHRESABSCHLUSS {year}",
        f"Finanzbericht  ·  Erstellt am {today_str}",
        landlord_name,
        today_str,
    ))
    story.append(_accent_line(C_BLUE))
    story.append(Spacer(1, 10))
    # Two different documents share this layout; which costs are in the figures
    # is the difference between them, so it is stated rather than implied.
    story.append(_info_box(
        "Kostenbasis: laufende Kosten <b>und einmalige Ausgaben</b> "
        "(Hausgeldabrechnungen, Reparaturen) im Monat ihrer Zahlung, "
        "verrechnet mit den Nebenkostenabrechnungen der Mieter."
        if include_one_off else
        "Kostenbasis: <b>nur laufende Kosten</b>. Einmalige Ausgaben "
        "(Hausgeldabrechnungen, Reparaturen) sind nicht enthalten.", s))
    story.append(Spacer(1, 14))

    # ═════════════════════════════════════════════════════════════════════════
    # SECTION 1 — Current monthly snapshot
    # ═════════════════════════════════════════════════════════════════════════
    story.append(_section_header(1, "Aktueller Monatsüberblick", s))
    story.append(Spacer(1, 6))

    snap_rows = [[
        Paragraph("Objekt",         hdr),
        Paragraph("Soll-Miete (€)", hdr_r),
        Paragraph("Kosten (€)",     hdr_r),
        Paragraph("Netto (€)",      hdr_r),
    ]]
    for item in snapshot:
        snap_rows.append([
            _ph(item["name"], bold=True),
            _eur_cell(item["expected"]),
            _eur_cell(item["costs"]),
            _net_cell(item["net"]),
        ])
    total_exp  = sum(i["expected"] for i in snapshot)
    total_cost = sum(i["costs"]    for i in snapshot)
    total_net  = sum(i["net"]      for i in snapshot)
    snap_rows.append([
        _ph("Gesamt", bold=True),
        _ph(f"{total_exp:,.2f} €",  right=True, bold=True),
        _ph(f"{total_cost:,.2f} €", right=True, bold=True),
        _net_cell(total_net),
    ])

    snap_t = Table(snap_rows, colWidths=[200, 89, 89, 90])
    snap_t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0),   C_NAVY),
        ("ROWBACKGROUNDS",(0, 1), (-1, -2),  [C_WHITE, C_LGRAY]),
        ("LINEBELOW",     (0, 0), (-1, -2),  0.4, C_MGRAY),
        ("BACKGROUND",    (0, -1),(-1, -1),  C_LBLUE),
        ("TOPPADDING",    (0, 0), (-1, -1),  7),
        ("BOTTOMPADDING", (0, 0), (-1, -1),  7),
        ("LEFTPADDING",   (0, 0), (-1, -1),  10),
        ("RIGHTPADDING",  (0, 0), (-1, -1),  10),
        ("VALIGN",        (0, 0), (-1, -1),  "MIDDLE"),
    ]))
    story.append(snap_t)
    story.append(Spacer(1, 22))

    # ── Financing summary (mortgages) — totals across all objects, "as of now" ──
    if any(_is_financed(p) for p in props):
        _tot = {k: sum(p.get(k, 0) for p in props)
                for k in ("debt_remaining", "interest_paid", "equity_paid",
                          "interest_since_acq", "equity_since_acq")}
        cap_s = ParagraphStyle("_fincap", fontName="Helvetica-Bold", fontSize=10,
                               leading=13, textColor=C_TEXT)
        story.append(Paragraph("Finanzierung (alle Objekte)", cap_s))
        story.append(Spacer(1, 6))
        story.append(_fin_metric_table(_fin_row(_tot)))
        story.append(Spacer(1, 22))

    # ═════════════════════════════════════════════════════════════════════════
    # SECTIONS 2+ — Per-property annual detail
    # ═════════════════════════════════════════════════════════════════════════
    for sec_num, prop in enumerate(props, start=2):

        # ── Property section header ───────────────────────────────────────
        story.append(_section_header(sec_num, prop["name"], s))
        story.append(Spacer(1, 8))

        # ── Monthly table ─────────────────────────────────────────────────
        # Month | Soll | Ist | Diff | Kosten | S-Netto | I-Netto  (sum=468)
        mo_w = [68, 70, 70, 63, 60, 68, 69]

        mo_rows = [[
            Paragraph("Monat",       hdr),
            Paragraph("Soll (€)",    hdr_r),
            Paragraph("Ist (€)",     hdr_r),
            Paragraph("Diff. (€)",   hdr_r),
            Paragraph("Kosten (€)",  hdr_r),
            Paragraph("S-Netto (€)", hdr_r),
            Paragraph("I-Netto (€)", hdr_r),
        ]]
        for row in prop["monthly_rows"]:
            mo_rows.append([
                _ph(row["Month"]),
                _eur_cell(row["Expected rent (€)"]),
                _eur_cell(row["Actual received (€)"]),
                _net_cell(row["Variance (€)"]),
                _eur_cell(row["Costs (€)"]),
                _net_cell(row["Expected net (€)"]),
                _net_cell(row["Actual net (€)"]),
            ])
        te, ta, tc = prop["tot_expected"], prop["tot_actual"], prop["tot_costs"]
        mo_rows.append([
            _ph("Gesamt", bold=True),
            _ph(f"{te:,.2f} €", right=True, bold=True),
            _ph(f"{ta:,.2f} €", right=True, bold=True),
            _net_cell(ta - te),
            _ph(f"{tc:,.2f} €", right=True, bold=True),
            _net_cell(te - tc),
            _net_cell(ta - tc),
        ])

        mo_t = Table(mo_rows, colWidths=mo_w)
        mo_t.setStyle(TableStyle([
            ("BACKGROUND",    (0, 0), (-1, 0),   C_NAVY),
            ("ROWBACKGROUNDS",(0, 1), (-1, -2),  [C_WHITE, C_LGRAY]),
            ("LINEBELOW",     (0, 0), (-1, -2),  0.4, C_MGRAY),
            ("BACKGROUND",    (0, -1),(-1, -1),  C_LBLUE),
            ("TOPPADDING",    (0, 0), (-1, -1),  6),
            ("BOTTOMPADDING", (0, 0), (-1, -1),  6),
            ("LEFTPADDING",   (0, 0), (-1, -1),  8),
            ("RIGHTPADDING",  (0, 0), (-1, -1),  8),
            ("VALIGN",        (0, 0), (-1, -1),  "MIDDLE"),
        ]))
        story.append(mo_t)
        story.append(Spacer(1, 12))

        # ── Annual metrics row (4 cards) ──────────────────────────────────
        net_act = ta - tc
        net_exp = te - tc
        nc = "#27ae60" if net_act >= 0 else "#e74c3c"
        dc = "#27ae60" if (ta - te) >= 0 else "#e74c3c"

        metrics_row = [[
            _mc("Soll-Miete",    f"€ {te:,.2f}"),
            _mc("Ist-Einnahmen", f"€ {ta:,.2f}", sub=f"{ta - te:+.2f} € vs. Soll", vc=dc),
            _mc("Gesamtkosten",  f"€ {tc:,.2f}"),
            _mc("Netto (Ist)",   f"€ {net_act:,.2f}", sub=f"Soll: {net_exp:+.2f} €", vc=nc),
        ]]
        mt = Table(metrics_row, colWidths=[117, 117, 117, 117])
        mt.setStyle(TableStyle([
            ("BACKGROUND",    (0, 0), (-1, -1), C_SECBG),
            ("BOX",           (0, 0), (-1, -1), 0.5, C_MGRAY),
            ("INNERGRID",     (0, 0), (-1, -1), 0.5, C_MGRAY),
            ("TOPPADDING",    (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ("LEFTPADDING",   (0, 0), (-1, -1), 10),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 10),
            ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(mt)
        story.append(Spacer(1, 14))

        # ── Financing row (mortgages) — only when the property is financed ──
        if _is_financed(prop):
            story.append(_fin_metric_table(_fin_row(prop)))
            story.append(Spacer(1, 14))

        # ── Per-flat breakdown table ──────────────────────────────────────
        if prop.get("flat_rows"):
            fl_hdr   = ParagraphStyle("_fh",  fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=C_WHITE)
            fl_hdr_r = ParagraphStyle("_fhr", fontName="Helvetica-Bold", fontSize=8, leading=10,
                                      textColor=C_WHITE, alignment=TA_RIGHT)

            # Flat|Type|Tenant|Rent/mo|Received|Costs/mo|Net/mo|Net/yr|Quote (sum=468)
            fl_w = [65, 37, 96, 44, 47, 44, 44, 47, 44]
            fl_rows = [[
                Paragraph("Wohnung",          fl_hdr),
                Paragraph("Typ",              fl_hdr),
                Paragraph("Mieter",           fl_hdr),
                Paragraph("Miete/Mo",         fl_hdr_r),
                Paragraph(f"Einnahm. {year}", fl_hdr_r),
                Paragraph("Kosten/Mo",        fl_hdr_r),
                Paragraph("Netto/Mo",         fl_hdr_r),
                Paragraph("Netto/Jahr",       fl_hdr_r),
                Paragraph("Quote",            fl_hdr_r),
            ]]
            for fr in prop["flat_rows"]:
                coll = fr.get(coll_key)
                if coll is not None:
                    coll_str = f"{coll:.0f}%"
                    coll_clr = ("#27ae60" if coll >= 95 else "#e74c3c" if coll < 80 else "#f39c12")
                else:
                    coll_str, coll_clr = "—", None

                ten = fr["Tenant(s)"]
                if len(ten) > 28:
                    ten = ten[:26] + "…"

                fl_rows.append([
                    _ph(fr["Flat"],                             bold=True,          size=8),
                    _ph(fr["Type"],                                                 size=8),
                    _ph(ten,                                                        size=8),
                    _ph(f"{fr['Rent / mo (€)']:,.2f}",         right=True,         size=8),
                    _ph(f"{fr.get(recv_key, 0):,.2f}",         right=True,         size=8),
                    _ph(f"{fr['Costs / mo (€)']:,.2f}",        right=True,         size=8),
                    _net_cell(fr["Net / mo (€)"],                                  size=8),
                    _net_cell(fr["Net / yr  (€)"],                                 size=8),
                    _ph(coll_str, right=True, bold=bool(coll_clr), color=coll_clr, size=8),
                ])

            fl_t = Table(fl_rows, colWidths=fl_w)
            fl_t.setStyle(TableStyle([
                ("BACKGROUND",    (0, 0), (-1, 0),   C_NAVY),
                ("ROWBACKGROUNDS",(0, 1), (-1, -1),  [C_WHITE, C_LGRAY]),
                ("LINEBELOW",     (0, 0), (-1, -1),  0.4, C_MGRAY),
                ("TOPPADDING",    (0, 0), (-1, -1),  5),
                ("BOTTOMPADDING", (0, 0), (-1, -1),  5),
                ("LEFTPADDING",   (0, 0), (-1, -1),  5),
                ("RIGHTPADDING",  (0, 0), (-1, -1),  5),
                ("VALIGN",        (0, 0), (-1, -1),  "MIDDLE"),
            ]))
            story.append(Paragraph("Wohnungsübersicht", s["section"]))
            story.append(Spacer(1, 6))
            story.append(fl_t)
            story.append(Spacer(1, 14))

        # ── Performance insights ──────────────────────────────────────────
        if prop.get("insights"):
            story.append(Paragraph("Hinweise & Empfehlungen", s["section"]))
            story.append(Spacer(1, 6))
            _ins_bg = {
                "success": ("#eafaf1", "#27ae60"),
                "warning": ("#fef9e7", "#f39c12"),
                "error":   ("#fdf2f1", "#e74c3c"),
                "info":    ("#eaf4fc", "#3a7fc1"),
            }
            _ins_icon = {"success": "✓", "warning": "⚠", "error": "✗", "info": "ℹ"}
            for level, msg in prop["insights"]:
                bg, border = _ins_bg.get(level, ("#f8f9fa", "#8395a7"))
                icon       = _ins_icon.get(level, "·")
                xml_msg    = _re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', msg)
                ins_p = Paragraph(
                    f"{icon}  {xml_msg}",
                    ParagraphStyle("_ins", fontName="Helvetica", fontSize=8, leading=12, textColor=C_TEXT),
                )
                ins_t = Table([[ins_p]], colWidths=[W])
                ins_t.setStyle(TableStyle([
                    ("BACKGROUND",    (0, 0), (-1, -1), colors.HexColor(bg)),
                    ("LINEBELOW",     (0, 0), (-1, -1), 0.5, colors.HexColor(border)),
                    ("LEFTPADDING",   (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING",  (0, 0), (-1, -1), 10),
                    ("TOPPADDING",    (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]))
                story.append(ins_t)
                story.append(Spacer(1, 3))
            story.append(Spacer(1, 6))

        story.append(HRFlowable(width="100%", thickness=0.5, color=C_MGRAY, spaceBefore=4, spaceAfter=14))

    # ── Closing signature ─────────────────────────────────────────────────────
    story.extend(_signature_block(landlord_name, signature_path, s))

    # ── Build with page footer ────────────────────────────────────────────────
    def _page_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColorRGB(0.514, 0.584, 0.655)
        pw = A4[0]
        canvas.drawString(25 * mm, 10 * mm, f"Jahresabschluss {year}  ·  {landlord_name}")
        canvas.drawRightString(pw - 20 * mm, 10 * mm, f"Seite {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        title=f"Jahresabschluss_{year}",
        leftMargin=25 * mm, rightMargin=20 * mm,
        topMargin=20 * mm, bottomMargin=20 * mm,
    )
    doc.build(story, onFirstPage=_page_footer, onLaterPages=_page_footer)
    return buf.getvalue()


# ─────────────────────────────────────────────────────────────────────────────
# Anlage V Ausfüllhilfe (tax module — docs/PRD-tax-module.md)
# ─────────────────────────────────────────────────────────────────────────────

def generate_tax_report(year, blocks):
    """Per-property Anlage-V helper: income, Werbungskosten by category, result.
    `blocks` is the output of api.routers.tax.build_report. Returns PDF bytes."""
    import io as _io

    buf = _io.BytesIO()
    s = _styles()
    today_str = date.today().strftime("%d.%m.%Y")
    story = []

    def _cell(text, right=False, bold=False, color=None, size=9):
        return Paragraph(str(text), ParagraphStyle(
            "_tc", fontName="Helvetica-Bold" if bold else "Helvetica",
            fontSize=size, leading=int(size * 1.4),
            textColor=colors.HexColor(color) if isinstance(color, str) else (color or C_TEXT),
            alignment=TA_RIGHT if right else TA_LEFT))

    def _eur(v, bold=False, color=None):
        return _cell(f"{v:,.2f} €", right=True, bold=bold, color=color)

    story.append(_header_banner(
        f"ANLAGE V AUSFÜLLHILFE {year}",
        f"Einkünfte aus Vermietung und Verpachtung  ·  Erstellt am {today_str}",
        "Dachly", today_str,
    ))
    story.append(_accent_line(C_BLUE))
    story.append(Spacer(1, 18))
    story.append(Paragraph(
        "Ausfüllhilfe — keine Steuerberatung. Beträge vor Übernahme in ELSTER gegen "
        "Kontoauszüge/Belege prüfen. Eine Anlage V je Objekt.", s["small"]))
    story.append(Spacer(1, 14))

    hdr = ParagraphStyle("_th", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=C_WHITE)
    hdr_r = ParagraphStyle("_thr", fontName="Helvetica-Bold", fontSize=9, leading=12,
                           textColor=C_WHITE, alignment=TA_RIGHT)

    SOURCE_LABEL = {
        "payments": "aus erfassten Zahlungen", "estimate": "GESCHÄTZT aus Verträgen — prüfen!",
        "override": "manuell erfasst", "manual": "manuell erfasst (Bankauszug)",
        "computed": "berechnet (Annuität) — gegen Jahreskontoauszug prüfen",
        "none": "—", "contracts": "aus Verträgen", "incomplete": "Kaufdaten unvollständig",
    }

    for b in blocks:
        wk = b["werbungskosten"]
        story.append(Paragraph(b["property_name"], s["section"]))
        story.append(Spacer(1, 6))

        rows = [[Paragraph("Position", hdr), Paragraph("Hinweis", hdr), Paragraph(f"Betrag {year}", hdr_r)]]
        inc = b["income"]
        if inc.get("nk_known") and inc.get("kaltmiete") is not None:
            rows.append([_cell("Mieteinnahmen (Kaltmiete)", bold=True),
                         _cell(SOURCE_LABEL.get(inc["source"], ""), size=8),
                         _eur(inc["kaltmiete"], bold=True)])
            settled = inc.get("nk_settlements") or 0
            rows.append([_cell("Umlagen (NK-Vorauszahlungen"
                               + (" + Abrechnungen)" if settled else ")"), bold=True),
                         _cell(SOURCE_LABEL.get(inc.get("split_source") or "contracts", ""), size=8),
                         _eur(inc["umlagen"], bold=True)])
            if settled:
                # Nachzahlungen and Erstattungen are Umlagen of the year the
                # money moved, whichever year they settle (§11 EStG).
                rows.append([_cell("  davon NK-Abrechnungen"),
                             _cell("Nachzahlungen − Erstattungen, im Jahr gezahlt", size=8),
                             _eur(settled)])
            rows.append([_cell("Einnahmen gesamt"), _cell(""), _eur(inc["final"])])
        else:
            rows.append([_cell("Einnahmen (Miete inkl. Umlagen)", bold=True),
                         _cell(SOURCE_LABEL.get(inc["source"], "") +
                               " · NK-Anteil je Vertrag nicht gepflegt", size=8),
                         _eur(inc["final"], bold=True)])
        # Rent kept from the deposit is inside the figures above, split or not.
        if inc.get("rent_from_deposit"):
            rows.append([_cell("  davon Miete aus der Kaution verrechnet"),
                         _cell("Mietrückstand / Abwohnen, im Jahr der Verrechnung", size=8),
                         _eur(inc["rent_from_deposit"])])
        afa_src = wk["afa"].get("source") or ("computed" if wk["afa"].get("complete") else "incomplete")
        afa_items = wk["afa"].get("items") or []
        afa_hint = "" if afa_src == "computed" else SOURCE_LABEL.get(afa_src, "")
        if len(afa_items) > 1:
            for it in afa_items:
                rows.append([_cell(f"AfA — {it['label']}"),
                             _cell(afa_hint, size=8),
                             _eur(it["amount"])])
            rows.append([_cell("AfA gesamt", bold=True),
                         _cell(""),
                         _eur(wk["afa"]["afa"], bold=True)])
        else:
            rows.append([_cell("AfA (Gebäude-Abschreibung)"),
                         _cell(afa_hint, size=8),
                         _eur(wk["afa"]["afa"])])
        rows.append([_cell("Schuldzinsen"),
                     _cell(SOURCE_LABEL.get(wk["schuldzinsen"]["source"], ""), size=8),
                     _eur(wk["schuldzinsen"]["final"])])
        if wk.get("recurring_source") == "override":
            rows.append([_cell("Laufende Kosten (Summe)"),
                         _cell(f"manuell erfasst (berechnet: {wk.get('recurring_computed', 0):,.2f} €)", size=8),
                         _eur(wk["recurring_total"])])
        else:
            for rc in wk["recurring"]:
                if rc["deductible"]:
                    rows.append([_cell(f"{rc['cost_type']} (laufend)"),
                                 _cell(f"{rc['months']} × {rc['monthly']:,.2f} €", size=8),
                                 _eur(rc["total"])])
        for e in wk["one_off"]:
            note = e["expense_date"]
            if e["distribute_years"] > 1:
                note += f" · §82b über {e['distribute_years']} J."
            if e.get("source_file"):
                note += f" · Beleg: {Path(e['source_file']).name}"
            rows.append([_cell(f"{e['category']}" + (f" — {e['vendor']}" if e["vendor"] else "")),
                         _cell(note, size=8), _eur(e["share_this_year"])])
        rows.append([_cell("Summe Werbungskosten", bold=True), _cell(""),
                     _eur(wk["total"], bold=True)])
        res_color = "#27ae60" if b["result"] >= 0 else "#e74c3c"
        rows.append([_cell("Überschuss / Verlust", bold=True), _cell(""),
                     _eur(b["result"], bold=True, color=res_color)])

        t = Table(rows, colWidths=[78 * mm, 52 * mm, 35 * mm], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), C_NAVY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -3), [C_WHITE, C_LGRAY]),
            ("BACKGROUND", (0, -2), (-1, -1), C_SECBG),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, C_MGRAY),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t)
        story.append(Spacer(1, 16))

    def _tax_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColorRGB(0.514, 0.584, 0.655)
        canvas.drawString(25 * mm, 10 * mm,
                          f"Anlage V Ausfüllhilfe {year}  ·  keine Steuerberatung")
        canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, f"Seite {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        title=f"Anlage_V_Ausfuellhilfe_{year}",
        leftMargin=25 * mm, rightMargin=20 * mm,
        topMargin=20 * mm, bottomMargin=20 * mm,
    )
    doc.build(story, onFirstPage=_tax_footer, onLaterPages=_tax_footer)
    return buf.getvalue()


def generate_expense_inventory(year, groups, grand_total):
    """Belegliste: all bills of a tax year, grouped per property, with
    per-property subtotals and a grand total. `groups` is
    [{property_name, rows: [{expense_date, category, vendor, apartment_name,
    source_file, amount, share_this_year, distribute_years}], subtotal}]."""
    import io as _io

    buf = _io.BytesIO()
    s = _styles()
    today_str = date.today().strftime("%d.%m.%Y")
    story = []

    def _cell(text, right=False, bold=False, color=None, size=9):
        return Paragraph(str(text), ParagraphStyle(
            "_ic", fontName="Helvetica-Bold" if bold else "Helvetica",
            fontSize=size, leading=int(size * 1.4),
            textColor=color or C_TEXT, alignment=TA_RIGHT if right else TA_LEFT))

    def _eur(v, bold=False):
        return _cell(f"{v:,.2f} €", right=True, bold=bold)

    story.append(_header_banner(
        f"BELEGLISTE {year}",
        f"Rechnungen und Belege je Objekt  ·  Erstellt am {today_str}",
        "Dachly", today_str,
    ))
    story.append(_accent_line(C_BLUE))
    story.append(Spacer(1, 16))

    hdr = ParagraphStyle("_ih", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=C_WHITE)
    hdr_r = ParagraphStyle("_ihr", fontName="Helvetica-Bold", fontSize=8.5, leading=11,
                           textColor=C_WHITE, alignment=TA_RIGHT)

    for g in groups:
        story.append(Paragraph(g["property_name"], s["section"]))
        story.append(Spacer(1, 5))
        rows = [[Paragraph("Datum", hdr), Paragraph("Kategorie", hdr), Paragraph("Firma", hdr),
                 Paragraph("Wohnung / Beleg", hdr), Paragraph("Betrag", hdr_r)]]
        for e in g["rows"]:
            wo = e.get("apartment_name") or ""
            beleg = Path(e["source_file"]).name if e.get("source_file") else ""
            sub = " · ".join(x for x in (wo, beleg) if x)
            note = ""
            if e.get("distribute_years", 1) > 1:
                note = f" (§82b: {e['share_this_year']:,.2f} €/J. über {e['distribute_years']} J.)"
            rows.append([_cell(e["expense_date"], size=8),
                        _cell(e["category"] + note, size=8),
                        _cell(e.get("vendor") or "—", size=8),
                        _cell(sub or "—", size=8),
                        _eur(e["amount"])])
        rows.append([_cell(""), _cell(""), _cell(""),
                     _cell(f"Zwischensumme ({len(g['rows'])} Belege)", bold=True),
                     _eur(g["subtotal"], bold=True)])
        t = Table(rows, colWidths=[20 * mm, 38 * mm, 32 * mm, 47 * mm, 28 * mm], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), C_NAVY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -2), [C_WHITE, C_LGRAY]),
            ("BACKGROUND", (0, -1), (-1, -1), C_SECBG),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, C_MGRAY),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(t)
        story.append(Spacer(1, 14))

    n_total = sum(len(g["rows"]) for g in groups)
    tot = Table([[_cell(f"Gesamt alle Objekte ({n_total} Belege)", bold=True, color=C_WHITE),
                  _cell(f"{grand_total:,.2f} €", right=True, bold=True, color=C_WHITE)]],
                colWidths=[137 * mm, 28 * mm])
    tot.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_NAVY),
        ("TEXTCOLOR", (0, 0), (-1, -1), C_WHITE),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(tot)

    def _inv_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColorRGB(0.514, 0.584, 0.655)
        canvas.drawString(25 * mm, 10 * mm, f"Belegliste {year}  ·  Dachly")
        canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, f"Seite {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf, pagesize=A4, title=f"Belegliste_{year}",
        leftMargin=25 * mm, rightMargin=20 * mm,
        topMargin=20 * mm, bottomMargin=20 * mm,
    )
    doc.build(story, onFirstPage=_inv_footer, onLaterPages=_inv_footer)
    return buf.getvalue()


# ─────────────────────────────────────────────────────────────────────────────
# Wohnungsübergabeprotokoll (handover protocol)
# ─────────────────────────────────────────────────────────────────────────────

# Condition vocabulary. The wording matters: "normale Abnutzung" is the phrase
# that says the landlord may not charge for it, and printing it next to every
# such finding is what makes the signed sheet worth having in a dispute.
_COND_DE = {
    "ok":     ("in Ordnung",        C_GREEN),
    "wear":   ("normale Abnutzung", C_MUTED),
    "defect": ("Mangel",            C_RED),
}

_METER_DE = {"strom": "Strom", "gas": "Gas", "wasser": "Wasser", "heizung": "Heizung"}


def _prot_table(data, col_widths, right_cols=(), total_row=False):
    """Findings table for the protocol.

    Deliberately not _calc_table: that one is shaped for a Nebenkostenabrechnung
    and highlights its last row as the Nachzahlung total. Here the last row is
    just the last finding, and shading it like a sum implies an arithmetic that
    is not there. Only the keys table opts into a real total row.

    repeatRows=1 because a findings list can run over a page break and a headerless
    continuation column of bare numbers is unreadable on a sheet being signed.
    """
    t = Table(data, colWidths=col_widths, repeatRows=1)
    style = [
        ("BACKGROUND",     (0, 0), (-1, 0),  C_NAVY),
        ("TEXTCOLOR",      (0, 0), (-1, 0),  C_WHITE),
        ("FONTNAME",       (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1, -1), 9),
        ("VALIGN",         (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [C_WHITE, C_LGRAY]),
        ("LINEBELOW",      (0, 0), (-1, -1), 0.4, C_MGRAY),
        ("TOPPADDING",     (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 7),
        ("LEFTPADDING",    (0, 0), (-1, -1), 10),
        ("RIGHTPADDING",   (0, 0), (-1, -1), 10),
    ]
    for c in right_cols:
        style.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    if total_row:
        style += [("BACKGROUND", (0, -1), (-1, -1), C_LBLUE),
                  ("FONTNAME",   (0, -1), (-1, -1), "Helvetica-Bold")]
    t.setStyle(TableStyle(style))
    return t


def _reading_str(v):
    """Meter reading for print. Stored as Numeric(12,3) because gas and water
    meters have decimal digits, but an electricity meter reads a whole number —
    printing it as 12345.000 on a sheet someone signs looks like a typo, so
    trailing zeros go."""
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return str(v or "")
    txt = f"{f:.3f}".rstrip("0").rstrip(".")
    return txt or "0"


def uebergabeprotokoll_pdf(protocol, tenant_name, co_tenant_names, apartment_name,
                           property_name, address, conditions, keys, readings,
                           landlord_name="Hausverwaltung"):
    """Signable Einzugs-/Auszugsprotokoll. Returns PDF bytes.

    protocol   : {kind, date, time, present_persons, note, signed, ...}
    conditions : [{area, condition, estimated_cost, note}]
    keys       : [{area, quantity, note}]
    readings   : [{meter_type, reading, serial_number, description, note}]
    """
    import io as _io

    buf = _io.BytesIO()
    s = _styles()
    story = []

    is_in = protocol.get("kind") == "move_in"
    kind_de = "Einzugsprotokoll" if is_in else "Auszugsprotokoll"
    prot_date = protocol.get("date") or ""
    try:
        date_de = date.fromisoformat(prot_date).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        date_de = prot_date

    # ── Header ───────────────────────────────────────────────────────────────
    where = " · ".join(x for x in [property_name, apartment_name] if x)
    story.append(_header_banner("Wohnungsübergabeprotokoll", where,
                                landlord_name, date_de,
                                accent=C_NAVY))
    story.append(_accent_line())
    story.append(Spacer(1, 16))

    # ── 1. Die Übergabe ──────────────────────────────────────────────────────
    story.append(_section_header(1, kind_de, s))
    story.append(Spacer(1, 8))

    parties = tenant_name or ""
    if co_tenant_names:
        parties = ", ".join([parties] + list(co_tenant_names))

    facts = [
        ("Art der Übergabe", "Einzug (Wohnungsübernahme)" if is_in
                             else "Auszug (Wohnungsrückgabe)"),
        ("Datum", date_de + (f", {protocol['time']} Uhr" if protocol.get("time") else "")),
        ("Objekt", where or "—"),
    ]
    if address:
        facts.append(("Anschrift", address))
    facts.append(("Mieter", parties or "—"))
    facts.append(("Vermieter", landlord_name))
    if protocol.get("present_persons"):
        facts.append(("Anwesend", protocol["present_persons"]))

    t = Table([[Paragraph(f"<b>{k}</b>", s["body"]), Paragraph(str(v), s["body"])]
               for k, v in facts], colWidths=[120, W - 120])
    t.setStyle(TableStyle([
        ("VALIGN",         (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [C_WHITE, C_LGRAY]),
        ("LINEBELOW",      (0, 0), (-1, -2), 0.4, C_MGRAY),
        ("TOPPADDING",     (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 6),
        ("LEFTPADDING",    (0, 0), (-1, -1), 8),
    ]))
    story.append(t)
    story.append(Spacer(1, 16))

    # ── 2. Zählerstände ──────────────────────────────────────────────────────
    story.append(_section_header(2, "Zählerstände", s))
    story.append(_info_box(
        "Abgelesen am Tag der Übergabe. Diese Stände sind die Grundlage der "
        "Nebenkostenabrechnung.", s))
    story.append(Spacer(1, 8))

    if readings:
        data = [["Zähler", "Zählernummer", "Stand"]]
        for r in readings:
            label = _METER_DE.get(r.get("meter_type"), r.get("meter_type") or "")
            if r.get("description"):
                label = f"{label} — {r['description']}"
            data.append([
                Paragraph(label, s["body"]),
                Paragraph(r.get("serial_number") or "—", s["body"]),
                Paragraph(f"<b>{_reading_str(r.get('reading'))}</b>", s["body"]),
            ])
        story.append(_prot_table(data, [228, 140, 100], right_cols=(2,)))
    else:
        # Blank rows so the sheet can still be filled in by hand on site.
        data = [["Zähler", "Zählernummer", "Stand"]] + [["", "", ""] for _ in range(4)]
        story.append(_prot_table(data, [228, 140, 100], right_cols=(2,)))
    story.append(Spacer(1, 16))

    # ── 3. Zustand der Wohnung ───────────────────────────────────────────────
    story.append(_section_header(3, "Zustand der Wohnung", s))
    story.append(_info_box(
        "Normale Abnutzung durch vertragsgemäßen Gebrauch geht zu Lasten des "
        "Vermieters und wird dem Mieter nicht in Rechnung gestellt.", s))
    story.append(Spacer(1, 8))

    if conditions:
        data = [["Bereich", "Zustand", "Bemerkung", "geschätzt"]]
        for c in conditions:
            label, col = _COND_DE.get(c.get("condition") or "ok", ("—", C_TEXT))
            cost = c.get("estimated_cost")
            data.append([
                Paragraph(c.get("area") or "—", s["body"]),
                Paragraph(f'<font color="{col.hexval()}"><b>{label}</b></font>', s["body"]),
                Paragraph(c.get("note") or "", s["body"]),
                Paragraph(f"{float(cost):,.2f} €" if cost else "", s["body"]),
            ])
        story.append(_prot_table(data, [115, 120, 158, 75], right_cols=(3,)))

        defects = [c for c in conditions if c.get("condition") == "defect"]
        if defects:
            total = sum(float(c.get("estimated_cost") or 0) for c in defects)
            story.append(Spacer(1, 8))
            story.append(_info_box(
                f"<b>{len(defects)} {'Mangel' if len(defects) == 1 else 'Mängel'} festgestellt</b>"
                + (f" · geschätzter Aufwand {total:,.2f} €" if total else "")
                + ". Über eine Verrechnung mit der Kaution wird gesondert "
                  "abgerechnet.", s))
    else:
        data = [["Bereich", "Zustand", "Bemerkung", "geschätzt"]] + \
               [["", "", "", ""] for _ in range(6)]
        story.append(_prot_table(data, [115, 120, 158, 75], right_cols=(3,)))
    story.append(Spacer(1, 16))

    # ── 4. Schlüssel ─────────────────────────────────────────────────────────
    story.append(_section_header(4, "Schlüssel", s))
    story.append(Spacer(1, 8))
    handed = "übergeben an den Mieter" if is_in else "zurückgegeben an den Vermieter"
    if keys:
        data = [["Schlüssel", "Anzahl", "Bemerkung"]]
        for k in keys:
            data.append([
                Paragraph(k.get("area") or "—", s["body"]),
                Paragraph(f"<b>{int(k.get('quantity') or 0)}</b>", s["body"]),
                Paragraph(k.get("note") or "", s["body"]),
            ])
        total_keys = sum(int(k.get("quantity") or 0) for k in keys)
        data.append([Paragraph("<b>Gesamt</b>", s["body"]),
                     Paragraph(f"<b>{total_keys}</b>", s["body"]),
                     Paragraph(handed, s["caption"])])
        story.append(_prot_table(data, [188, 80, 200], right_cols=(1,), total_row=True))
    else:
        data = [["Schlüssel", "Anzahl", "Bemerkung"]] + [["", "", ""] for _ in range(4)]
        story.append(_prot_table(data, [188, 80, 200], right_cols=(1,)))
    story.append(Spacer(1, 16))

    # ── 5. Sonstige Vereinbarungen ───────────────────────────────────────────
    if protocol.get("note"):
        story.append(_section_header(5, "Sonstige Vereinbarungen", s))
        story.append(Spacer(1, 8))
        for para in str(protocol["note"]).split("\n"):
            story.append(Paragraph(para or "&nbsp;", s["body"]))
        story.append(Spacer(1, 16))

    # ── Unterschriften ───────────────────────────────────────────────────────
    # Two real signature lines, not a closing greeting: this sheet is only worth
    # anything once both parties have signed the same finding list.
    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Beide Parteien bestätigen mit ihrer Unterschrift die Richtigkeit und "
        "Vollständigkeit der vorstehenden Feststellungen.", s["caption"]))
    story.append(Spacer(1, 40))

    line = "_" * 34
    sig = Table([
        [Paragraph(line, s["body"]), "", Paragraph(line, s["body"])],
        [Paragraph(f"Ort, Datum, Unterschrift Vermieter<br/>{landlord_name}", s["small"]), "",
         Paragraph(f"Ort, Datum, Unterschrift Mieter<br/>{parties or ''}", s["small"])],
    ], colWidths=[214, 40, 214])
    sig.setStyle(TableStyle([
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",   (0, 0), (-1, -1), 0),
        ("TOPPADDING",    (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(sig)

    def _page_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColorRGB(0.514, 0.584, 0.655)
        canvas.drawString(25 * mm, 10 * mm,
                          f"Übergabeprotokoll {'Einzug' if is_in else 'Auszug'}  ·  "
                          f"{where}  ·  {date_de}")
        canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, f"Seite {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        title=f"Uebergabeprotokoll_{'Einzug' if is_in else 'Auszug'}",
        leftMargin=25 * mm, rightMargin=20 * mm,
        topMargin=20 * mm, bottomMargin=20 * mm,
    )
    doc.build(story, onFirstPage=_page_footer, onLaterPages=_page_footer)
    return buf.getvalue()
