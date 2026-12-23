"""Creates the 20 demo documents and the expected answers. All companies are fictional.

Run it only when the set has to change; the results are committed:
    docker compose run --rm tests python /eval/generate.py
"""

import io
import json
from dataclasses import dataclass, field
from decimal import Decimal as D
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

HERE = Path(__file__).parent
FONTS = "/usr/share/fonts/truetype/dejavu/DejaVu"
WIDTH, HEIGHT = A4

WORDS = {
    "uk": dict(
        invoice="Рахунок на оплату № {number} від {date}",
        act="Акт наданих послуг № {number} від {date}",
        supplier="Постачальник:",
        contractor="Виконавець:",
        buyer="Покупець:",
        customer="Замовник:",
        tax="ЄДРПОУ",
        columns=["№", "Найменування", "Кількість", "Ціна", "Сума"],
        due="Сплатити до:",
        subtotal="Разом без ПДВ:",
        vat="ПДВ {rate}%:",
        total="Всього до сплати:",
        no_vat="Без ПДВ",
        bank="IBAN: UA00 0000 0000 0000 0000 0000 00000",
        included="у т.ч. ПДВ {rate}%:",
    ),
    "en": dict(
        invoice="INVOICE",
        number="Invoice No:",
        date="Invoice date:",
        supplier="From:",
        buyer="Bill to:",
        tax="VAT ID:",
        columns=["#", "Description", "Qty", "Unit price", "Amount"],
        due="Due date:",
        subtotal="Subtotal",
        vat="VAT {rate}%",
        total="Total due",
        bank="Please quote the invoice number when paying.",
    ),
    "de": dict(
        invoice="Rechnung",
        number="Rechnungsnummer:",
        date="Rechnungsdatum:",
        supplier="Lieferant:",
        buyer="Kunde:",
        tax="USt-IdNr.:",
        columns=["Pos.", "Beschreibung", "Menge", "Einzelpreis", "Betrag"],
        due="Fällig am:",
        subtotal="Nettobetrag",
        vat="MwSt. {rate}%",
        total="Gesamtbetrag",
        bank="Zahlbar ohne Abzug.",
    ),
    "pl": dict(
        invoice="Faktura",
        number="Numer faktury:",
        date="Data wystawienia:",
        supplier="Sprzedawca:",
        buyer="Nabywca:",
        tax="NIP:",
        columns=["Lp.", "Nazwa", "Ilość", "Cena netto", "Wartość"],
        due="Termin płatności:",
        subtotal="Razem netto",
        vat="VAT {rate}%",
        total="Do zapłaty",
        bank="Dziękujemy za terminową płatność.",
    ),
}
SUFFIX = {"UAH": " грн", "EUR": " €", "PLN": " zł", "USD": " USD", "GBP": " GBP"}
MONTHS_UK = [
    "січня",
    "лютого",
    "березня",
    "квітня",
    "травня",
    "червня",
    "липня",
    "серпня",
    "вересня",
    "жовтня",
    "листопада",
    "грудня",
]


@dataclass
class Case:
    name: str
    lang: str
    supplier: str
    tax_id: str | None
    buyer: str
    number: str | None
    date: str
    currency: str
    items: list[tuple[str, str, str]]  # description, quantity, unit price
    vat: int | None = 20
    type: str = "invoice"
    included: bool = False  # prices already contain VAT
    photo: str | None = None  # None = PDF with text, otherwise the quality of the photo
    # Mistakes made by the supplier. They are printed, so they are also expected.
    wrong: dict[str, str] = field(default_factory=dict)
    layout: str = "a"


CASES = [
    Case("01-uk-office", "uk", "ТОВ «Паперовий Світ»", "40123456", "ТОВ «Приклад»", "СФ-1024", "2026-03-05", "UAH",
         [("Папір офісний А4, 500 арк.", "20", "185.00"), ("Папка-реєстратор 70 мм", "15", "92.50"),
          ("Ручка кулькова синя", "50", "12.40")]),
    Case("02-en-software", "en", "Brightwater Software Ltd", "GB123456789", "Example Trade LLC", "INV-2026-0417",
         "2026-04-17", "GBP", [("Annual licence, 25 seats", "25", "48.00"), ("Onboarding session", "2", "350.00")]),
    Case("03-de-werkzeug", "de", "Nordlicht Werkzeuge GmbH", "DE123456789", "Beispiel Handel GmbH", "RE-2026-118",
         "2026-02-11", "EUR", [("Akkuschrauber 18 V", "6", "129.90"), ("Bohrer-Set HSS", "10", "24.50"),
                               ("Versand", "1", "18.00")], vat=19),
    Case("04-pl-druk", "pl", "Drukarnia Zielony Liść Sp. z o.o.", "PL5250001111", "Przykład Sp. z o.o.",
         "FV/2026/05/33", "2026-05-22", "PLN", [("Ulotki A5, kolor", "2000", "0.38"),
                                                 ("Projekt graficzny", "1", "450.00")], vat=23),
    Case("05-uk-wrong-subtotal", "uk", "ТОВ «Техно Острів»", "39876543", "ТОВ «Приклад»", "215", "2026-06-02", "UAH",
         [("Монітор 27 дюймів", "3", "8450.00"), ("Кабель HDMI 2 м", "3", "245.00")],
         wrong={"subtotal": "27085.00", "vat_amount": "5417.00", "total": "32502.00"}),
    Case("06-uk-act-no-vat", "uk", "ФОП Вигаданий Петро Іванович", "3012345678", "ТОВ «Приклад»", "17", "2026-04-30",
         "UAH", [("Розробка вебсайту", "1", "42000.00"), ("Налаштування аналітики", "4", "950.00")], vat=None,
         type="act"),
    Case("07-en-long", "en", "Harbour Kitchen Supplies", "GB987654321", "Example Trade LLC", "HK-55012", "2026-01-29",
         "GBP", [(f"{name}", str(q), p) for name, q, p in [
             ("Chef knife 20 cm", 12, "34.50"), ("Paring knife", 24, "9.80"), ("Cutting board, beech", 10, "27.25"),
             ("Mixing bowl 3 l", 16, "14.10"), ("Mixing bowl 5 l", 8, "19.90"), ("Whisk, steel", 20, "6.45"),
             ("Ladle", 14, "7.30"), ("Stock pot 12 l", 4, "88.00"), ("Frying pan 28 cm", 9, "41.75"),
             ("Baking tray", 30, "5.60"), ("Oven gloves, pair", 18, "8.95"), ("Apron, black", 25, "11.20"),
             ("Digital scale 5 kg", 6, "23.40"), ("Timer", 10, "6.99"), ("Storage box 2 l", 40, "3.85"),
             ("Storage box 5 l", 30, "5.15"), ("Label printer", 1, "139.00"), ("Labels, 1000 pcs", 5, "12.50"),
             ("Thermometer", 7, "17.60"), ("Tongs 30 cm", 15, "6.10"), ("Colander", 6, "15.75"),
             ("Grater", 8, "10.40"), ("Peeler", 20, "3.20"), ("Rolling pin", 6, "12.95")]]),
    Case("08-de-hosting", "de", "Wolkenreich Hosting AG", "DE998877665", "Beispiel Handel GmbH", "2026-00731",
         "2026-07-01", "EUR", [("Server Paket M, Juli 2026", "3", "79.00"), ("Backup-Speicher 500 GB", "3", "12.50")],
         vat=19, layout="b"),
    Case("09-uk-vat-included", "uk", "ТОВ «Кавова Гавань»", "41230987", "ТОВ «Приклад»", "КГ-88/26", "2026-05-14",
         "UAH", [("Кава в зернах 1 кг", "10", "720.00"), ("Фільтри паперові, 100 шт", "6", "114.00")], included=True),
    Case("10-en-usd", "en", "Cedar & Finch Design Studio", None, "Example Trade LLC", "CF-309", "2026-08-06", "USD",
         [("Logo and brand guide", "1", "2400.00"), ("Landing page design", "1", "1850.00"),
          ("Extra revision hours", "3.5", "85.00")], vat=None, layout="b"),
    Case("11-pl-wrong-total", "pl", "Hurtownia Pod Kasztanem", "PL7770002222", "Przykład Sp. z o.o.", "128/06/2026",
         "2026-06-18", "PLN", [("Krzesło biurowe", "8", "379.00"), ("Biurko 140 cm", "4", "640.00")], vat=23,
         wrong={"total": "6798.46"}),
    Case("12-en-no-number", "en", "Milltown Courier Services", "GB112233445", "Example Trade LLC", None, "2026-03-27",
         "GBP", [("Same-day delivery", "14", "12.50"), ("Return pickup", "3", "9.00")]),
    Case("13-uk-photo", "uk", "ТОВ «Чиста Вода»", "38765432", "ТОВ «Приклад»", "ЧВ-512", "2026-07-09", "UAH",
         [("Вода питна 19 л", "24", "135.00"), ("Оренда кулера", "2", "250.00")], photo="good"),
    Case("14-en-photo", "en", "Oak Street Printing", "GB556677889", "Example Trade LLC", "OSP-7741", "2026-02-24",
         "GBP", [("Business cards, 500 pcs", "4", "38.00"), ("Poster A2", "12", "9.75")], photo="good"),
    Case("15-de-photo", "de", "Bergmann Elektrotechnik", "DE445566778", "Beispiel Handel GmbH", "BE-20260", "2026-09-03",
         "EUR", [("Montage Beleuchtung", "7.5", "62.00"), ("LED-Panel 60x60", "12", "44.90")], vat=19, photo="tilted"),
    Case("16-uk-photo-wrong-row", "uk", "ТОВ «Будівельний Двір»", "37654321", "ТОВ «Приклад»", "1893", "2026-08-21",
         "UAH", [("Фарба біла 10 л", "5", "1240.00"), ("Валик малярний", "8", "165.00")], photo="good",
         wrong={"row": "6700.00", "subtotal": "8020.00", "vat_amount": "1604.00", "total": "9624.00"}),
    Case("17-pl-photo", "pl", "Kwiaciarnia Polana", "PL6660003333", "Przykład Sp. z o.o.", "KP/77/2026", "2026-05-08",
         "PLN", [("Bukiet okolicznościowy", "3", "145.00"), ("Dostawa", "1", "35.00")], vat=23, photo="shadow"),
    Case("18-uk-act-photo", "uk", "ФОП Умовна Олена Сергіївна", "2987654321", "ТОВ «Приклад»", "9", "2026-09-30", "UAH",
         [("Бухгалтерські послуги, вересень", "1", "12500.00")], vat=None, type="act", photo="tilted"),
    Case("19-en-poor-photo", "en", "Riverside Garden Centre", "GB667788990", "Example Trade LLC", "RG-2208",
         "2026-04-03", "GBP", [("Compost 50 l", "30", "6.40"), ("Lavender, pot", "45", "3.95"),
                               ("Delivery", "1", "25.00")], photo="poor"),
    Case("20-de-poor-photo", "de", "Bäckerei Sonnenkorn", "DE332211009", "Beispiel Handel GmbH", "SK-4410",
         "2026-10-12", "EUR", [("Brötchen gemischt", "120", "0.55"), ("Kuchenplatte", "3", "34.00")], vat=7,
         photo="poor"),
]  # fmt: skip


def money(value: D, lang: str) -> str:
    text = f"{value:,.2f}"
    return {
        "en": text,
        "uk": text.replace(",", " ").replace(".", ","),
        "pl": text.replace(",", " ").replace(".", ","),
        "de": text.replace(",", "_").replace(".", ",").replace("_", "."),
    }[lang]


def quantity(value: str, lang: str) -> str:
    return value if lang == "en" else value.replace(".", ",")


def printed_date(iso: str, lang: str, layout: str) -> str:
    year, month, day = iso.split("-")
    if lang == "uk":
        return f"{day} {MONTHS_UK[int(month) - 1]} {year} р."
    if lang == "en":
        names = [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ]
        return f"{int(day)} {names[int(month) - 1]} {year}" if layout == "a" else iso
    return f"{day}.{month}.{year}"


def answer(case: Case) -> dict:
    """What a careful person would type in: exactly what is printed, mistakes included."""
    items = [
        {"description": d, "quantity": q, "unit_price": p, "amount": str((D(q) * D(p)).quantize(D("0.01")))}
        for d, q, p in case.items
    ]
    if "row" in case.wrong:
        items[0]["amount"] = case.wrong["row"]
    rows = sum(D(item["amount"]) for item in items)
    if case.vat is None:
        subtotal, vat, total = None, None, rows
    elif case.included:
        total = rows
        vat = (rows * case.vat / (100 + case.vat)).quantize(D("0.01"))
        subtotal = None
    else:
        subtotal = rows
        vat = (rows * case.vat / 100).quantize(D("0.01"))
        total = subtotal + vat
    values = {"subtotal": subtotal, "vat_amount": vat, "total": total}
    values = {key: case.wrong.get(key, None if value is None else str(value)) for key, value in values.items()}
    return {
        "document_type": case.type,
        "supplier_name": case.supplier,
        "supplier_tax_id": case.tax_id,
        "number": case.number,
        "issue_date": case.date,
        "currency": case.currency,
        **values,
        "items": items,
    }


def draw(case: Case, data: dict) -> bytes:
    words, buffer = WORDS[case.lang], io.BytesIO()
    pdf = Canvas(buffer, pagesize=A4, invariant=True)
    left, right, y = 50, WIDTH - 50, HEIGHT - 60

    def text(x: float, value: str, size: float = 10, bold: bool = False, align: str = "left") -> None:
        pdf.setFont("Bold" if bold else "Sans", size)
        (pdf.drawRightString if align == "right" else pdf.drawString)(x, y, value)

    def amount(value: str) -> str:
        return money(D(value), case.lang)

    shown_date = printed_date(case.date, case.lang, case.layout)
    if case.lang == "uk":
        text(left, words[case.type].format(number=case.number, date=shown_date), 14, True)
        y -= 34
    else:
        text(left, words["invoice"], 20, True)
        y -= 34
        for label, value in [(words["number"], case.number), (words["date"], shown_date)]:
            if value:
                text(left, label)
                text(left + 120, value, bold=True)
                y -= 16
        text(left, words["due"])
        text(left + 120, printed_date("2026-12-31", case.lang, case.layout))
        y -= 30

    supplier_label = words["contractor"] if case.type == "act" else words["supplier"]
    buyer_label = words["customer"] if case.type == "act" else words["buyer"]
    tax_line = f"{words['tax']} {case.tax_id}" if case.tax_id else ""
    buyer_tax = (
        f"{words['tax']} "
        + {"uk": "00000001", "en": "GB000000001", "de": "DE000000001", "pl": "PL0000000001"}[case.lang]
    )
    if case.layout == "b":  # supplier and buyer side by side
        text(left, supplier_label)
        text(320, buyer_label)
        y -= 16
        text(left, case.supplier, bold=True)
        text(320, case.buyer, bold=True)
        y -= 16
        text(left, tax_line)
        text(320, buyer_tax)
        y -= 34
    else:
        for label, name, tax in [
            (supplier_label, case.supplier, tax_line),
            (buyer_label, case.buyer, buyer_tax),
        ]:
            text(left, label)
            text(left + 95, name, bold=True)
            y -= 15
            if tax:
                text(left + 95, tax)
                y -= 15
            y -= 9
        y -= 6

    edges = [left, left + 32, 345, 440, right]

    def header() -> None:
        nonlocal y
        for index, title in enumerate(words["columns"]):
            text(edges[index], title, 9, True, "left" if index < 2 else "right")
        y -= 7
        pdf.line(left, y, right, y)
        y -= 15

    header()
    for position, item in enumerate(data["items"], start=1):
        if y < 140:
            pdf.showPage()
            y = HEIGHT - 60
            header()
        text(edges[0], str(position))
        text(edges[1], item["description"])
        text(edges[2], quantity(item["quantity"], case.lang), align="right")
        text(edges[3], amount(item["unit_price"]), align="right")
        text(edges[4], amount(item["amount"]), align="right")
        y -= 19
    pdf.line(left, y + 10, right, y + 10)
    y -= 10

    rows = []
    if data["subtotal"]:
        rows.append((words["subtotal"], data["subtotal"]))
    if data["vat_amount"] and not case.included:
        rows.append((words["vat"].format(rate=case.vat), data["vat_amount"]))
    rows.append((words["total"], data["total"]))
    if case.included:
        rows.append((words["included"].format(rate=case.vat), data["vat_amount"]))
    for label, value in rows:
        is_total = value == data["total"]
        text(edges[3], label, 11 if is_total else 10, is_total, "right")
        text(edges[4], amount(value) + SUFFIX[case.currency], 11 if is_total else 10, is_total, "right")
        y -= 19
    if case.vat is None and case.lang == "uk":
        text(left, words["no_vat"])
    y -= 30
    text(left, words["bank"], 9)
    pdf.save()
    return buffer.getvalue()


def photograph(pdf: bytes, quality: str, seed: int) -> bytes:
    """Makes the page look like a phone photo: tilt, uneven light, blur, noise and JPEG compression."""
    angle, blur, noise, shade, jpeg, dpi = {
        "good": (0.8, 0.4, 4, 0.15, 85, 200),
        "tilted": (-3.4, 0.5, 5, 0.2, 80, 200),
        "shadow": (1.6, 0.5, 6, 0.55, 80, 200),
        "poor": (2.3, 1.35, 16, 0.4, 45, 140),
    }[quality]
    page = pdfium.PdfDocument(pdf)[0].render(scale=dpi / 72).to_pil().convert("RGB")
    page = page.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(205, 200, 192))
    page = page.filter(ImageFilter.GaussianBlur(blur))
    pixels = np.asarray(page, dtype=np.float32)
    rows, columns = np.mgrid[0 : pixels.shape[0], 0 : pixels.shape[1]]
    light = 1 - shade * (columns / pixels.shape[1] * 0.7 + rows / pixels.shape[0] * 0.3)
    grain = np.random.default_rng(seed).normal(0, noise, pixels.shape[:2])
    pixels = pixels * light[..., None] * np.array([1.0, 0.985, 0.95]) + grain[..., None]
    buffer = io.BytesIO()
    Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8)).save(buffer, "JPEG", quality=jpeg)
    return buffer.getvalue()


def main() -> None:
    pdfmetrics.registerFont(TTFont("Sans", f"{FONTS}Sans.ttf"))
    pdfmetrics.registerFont(TTFont("Bold", f"{FONTS}Sans-Bold.ttf"))
    expected = {}
    (HERE / "documents").mkdir(exist_ok=True)
    for index, case in enumerate(CASES):
        data = answer(case)
        content = draw(case, data)
        name = f"{case.name}.pdf"
        if case.photo:
            content, name = photograph(content, case.photo, index), f"{case.name}.jpg"
        (HERE / "documents" / name).write_bytes(content)
        # The document itself is wrong or incomplete, so a person has to see it.
        expected[name] = {"must_review": bool(case.wrong) or case.number is None, "data": data}
    (HERE / "expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=2) + "\n")
    print(f"{len(expected)} documents created")


if __name__ == "__main__":
    main()
