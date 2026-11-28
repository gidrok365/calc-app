"""Реквізити ФОП, спільна шапка документів, рахунок на оплату і договір у PDF."""
import io
import os
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.fonts import addMapping
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from pricing import fmt, specs

_FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
if "DV" not in pdfmetrics.getRegisteredFontNames():
    pdfmetrics.registerFont(TTFont("DV", os.path.join(_FONTS, "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DV-B", os.path.join(_FONTS, "DejaVuSans-Bold.ttf")))
for _b, _i, _f in ((0, 0, "DV"), (1, 0, "DV-B"), (0, 1, "DV"), (1, 1, "DV-B")):
    addMapping("DV", _b, _i, _f)  # щоб <b> у Paragraph брав жирний шрифт

INK = colors.HexColor("#1A1C1E")
MUTED = colors.HexColor("#5A5F66")
LINE = colors.HexColor("#DAD7CF")
ACCENT = colors.HexColor("#C2410C")
BLANK = "____________________"


def st(**k) -> ParagraphStyle:
    return ParagraphStyle("x", fontName=k.pop("fontName", "DV"), textColor=k.pop("textColor", INK), **k)


# ---------- реквізити ФОП (з .env, змінні FOP_*) ----------

def fop() -> dict:
    g = lambda k, d="": os.environ.get("FOP_" + k, d).strip()
    return {
        "name": g("NAME", "ФОП Прізвище Ім'я По батькові"),
        "short": g("SHORT"),  # підпис: Прізвище І.П.
        "code": g("CODE"),  # РНОКПП (ІПН)
        "iban": g("IBAN"),
        "bank": g("BANK"),
        "address": g("ADDRESS"),
        "phone": g("PHONE"),
        "email": g("EMAIL"),
        "site": g("SITE", "gidrok.com.ua"),
        "tax": g("TAX", "Платник єдиного податку, не є платником ПДВ"),
        "city": g("CITY"),  # місто укладення договору
    }


def short_name(f: dict) -> str:
    if f["short"]:
        return f["short"]
    parts = f["name"].replace("ФОП", "").split()
    if len(parts) >= 3:
        return f"{parts[0]} {parts[1][0]}.{parts[2][0]}."
    return " ".join(parts)


def fop_lines(f: dict) -> list[str]:
    """Рядки реквізитів (без назви) — для шапки й блоку підписів."""
    out = []
    if f["code"]:
        out.append(f"РНОКПП {f['code']}")
    if f["iban"]:
        out.append(f"IBAN {f['iban']}" + (f" в {f['bank']}" if f["bank"] else ""))
    if f["address"]:
        out.append(f["address"])
    contacts = " · ".join(x for x in (f["phone"], f["email"]) if x)
    if contacts:
        out.append(contacts)
    if f["tax"]:
        out.append(f["tax"])
    return out


def header(title: str = "") -> list:
    """Шапка: ФОП, реквізити, акцентна лінія."""
    f = fop()
    left = [Paragraph(escape(f["name"]), st(fontName="DV-B", fontSize=11, leading=14))]
    left += [Paragraph(escape(x), st(fontSize=8, leading=10.5, textColor=MUTED)) for x in fop_lines(f)]
    right = [Paragraph(escape(f["site"]), st(fontName="DV-B", fontSize=9, leading=12, textColor=ACCENT, alignment=2))]
    if title:
        right.append(Paragraph(escape(title), st(fontSize=8, leading=10.5, textColor=MUTED, alignment=2)))
    t = Table([[left, right]], colWidths=[124 * mm, 50 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    return [t, Spacer(1, 2 * mm), HRFlowable(width="100%", thickness=1.2, color=ACCENT), Spacer(1, 5 * mm)]


def _doc(buf, title):
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=12 * mm,
                             bottomMargin=12 * mm, title=title, author=fop()["name"])


# ---------- сума прописом ----------

_U = {
    "m": ["", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять"],
    "f": ["", "одна", "дві", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять"],
}
_TEENS = ["десять", "одинадцять", "дванадцять", "тринадцять", "чотирнадцять", "п'ятнадцять",
          "шістнадцять", "сімнадцять", "вісімнадцять", "дев'ятнадцять"]
_TENS = ["", "", "двадцять", "тридцять", "сорок", "п'ятдесят", "шістдесят", "сімдесят", "вісімдесят", "дев'яносто"]
_HUND = ["", "сто", "двісті", "триста", "чотириста", "п'ятсот", "шістсот", "сімсот", "вісімсот", "дев'ятсот"]


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = n % 100
    if 11 <= n <= 19:
        return many
    return {1: one, 2: few, 3: few, 4: few}.get(n % 10, many)


def _triple(n: int, g: str) -> list[str]:
    w = [_HUND[n // 100]]
    t = n % 100
    if 10 <= t <= 19:
        w.append(_TEENS[t - 10])
    else:
        w += [_TENS[t // 10], _U[g][t % 10]]
    return [x for x in w if x]


def words_uah(amount: int) -> str:
    """137500 -> 'Сто тридцять сім тисяч п'ятсот гривень 00 копійок'."""
    n = int(amount)
    if n == 0:
        return "Нуль гривень 00 копійок"
    out = []
    for div, g, forms in ((10**9, "m", ("мільярд", "мільярди", "мільярдів")),
                          (10**6, "m", ("мільйон", "мільйони", "мільйонів")),
                          (10**3, "f", ("тисяча", "тисячі", "тисяч"))):
        k = (n // div) % 1000
        if k:
            out += _triple(k, g) + [_plural(k, *forms)]
    out += _triple(n % 1000, "f")
    out.append(_plural(n, "гривня", "гривні", "гривень"))
    s = " ".join(out) + " 00 копійок"
    return s[0].upper() + s[1:]


# ---------- спільне ----------

def item_name(cfg: dict) -> str:
    return f"Побутівка (мобільна модульна будівля) {cfg['L']},0 × 2,4 м"


def buyer_lines(client: dict) -> list[str]:
    c = client or {}
    return [
        c.get("name") or BLANK,
        "Тел.: " + (c.get("phone") or BLANK),
        "Адреса: " + (c.get("city") or BLANK),
        "РНОКПП / ЄДРПОУ: " + BLANK,
    ]


def _grid(data, widths, header_row=True, bold_last=False):
    t = Table(data, colWidths=widths, hAlign="LEFT", repeatRows=1 if header_row else 0)
    style = [
        ("GRID", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header_row:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1EFEA")))
    t.setStyle(TableStyle(style))
    return t


def spec_table(cfg: dict):
    cell, cellb = st(fontSize=9, leading=12), st(fontName="DV-B", fontSize=9, leading=12)
    data = [[Paragraph(escape(n), cellb), Paragraph(escape(d), cell)] for n, d in specs(cfg)]
    t = Table(data, colWidths=[42 * mm, 132 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return t


# ---------- рахунок ----------

def build_invoice(cfg: dict, total: int, client: dict | None, no: str, when: date | None = None,
                  kp_no: str = "") -> bytes:
    when = when or date.today()
    f = fop()
    buf = io.BytesIO()
    doc = _doc(buf, f"Рахунок на оплату № {no}")
    cell, cellb = st(fontSize=9.5, leading=13), st(fontName="DV-B", fontSize=9.5, leading=13)
    r = lambda txt, b=False: Paragraph(txt, st(fontName="DV-B" if b else "DV", fontSize=9.5, leading=13, alignment=2))

    flow = header()
    flow += [Paragraph(f"Рахунок на оплату № {escape(no)} від {when:%d.%m.%Y}",
                       st(fontName="DV-B", fontSize=16, leading=20)), Spacer(1, 5 * mm)]

    sup = "<b>" + escape(f["name"]) + "</b><br/>" + "<br/>".join(escape(x) for x in fop_lines(f))
    buy = "<br/>".join(("<b>%s</b>" if i == 0 else "%s") % escape(x) for i, x in enumerate(buyer_lines(client)))
    parties = Table([[Paragraph("Постачальник:", cellb), Paragraph(sup, cell)],
                     [Paragraph("Покупець:", cellb), Paragraph(buy, cell)]],
                    colWidths=[32 * mm, 142 * mm], hAlign="LEFT")
    parties.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    flow += [parties, Spacer(1, 2 * mm)]
    if kp_no:
        flow += [Paragraph(f"Підстава: комерційна пропозиція {escape(kp_no)}", st(fontSize=9, leading=12, textColor=MUTED)),
                 Spacer(1, 3 * mm)]

    hdr = [Paragraph(x, cellb) for x in ("№", "Найменування", "Од.", "К-сть")] + [r("Ціна, грн", True), r("Сума, грн", True)]
    row = [Paragraph("1", cell), Paragraph(escape(item_name(cfg)) + ", комплектація згідно специфікації", cell),
           Paragraph("шт.", cell), Paragraph("1", cell), r(fmt(total) + ",00"), r(fmt(total) + ",00")]
    flow.append(_grid([hdr, row], [9 * mm, 80 * mm, 12 * mm, 20 * mm, 26.5 * mm, 26.5 * mm]))

    tot = Table([["", Paragraph("Разом:", cellb), r(fmt(total) + ",00", True)],
                 ["", Paragraph("Без ПДВ", cell), ""],
                 ["", Paragraph("Всього до сплати:", cellb), r(fmt(total) + ",00", True)]],
                colWidths=[94 * mm, 53.5 * mm, 26.5 * mm], hAlign="LEFT")
    tot.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    flow += [tot, Spacer(1, 4 * mm),
             Paragraph(f"Всього найменувань 1, на суму {fmt(total)},00 грн", cell),
             Paragraph(f"<b>{escape(words_uah(total))}</b>", cell),
             Paragraph("Без ПДВ", cell), Spacer(1, 5 * mm),
             Paragraph("Призначення платежу: " + escape(f"оплата за побутівку згідно рахунку № {no} від {when:%d.%m.%Y}, без ПДВ"),
                       st(fontSize=9, leading=12, textColor=MUTED)),
             Paragraph("Рахунок дійсний протягом 5 банківських днів.", st(fontSize=9, leading=12, textColor=MUTED)),
             Spacer(1, 12 * mm),
             Paragraph(f"Виписав(ла): __________________ {escape(f['name'])}", cell)]
    doc.build(flow)
    return buf.getvalue()


# ---------- договір ----------

def build_contract(cfg: dict, total: int, client: dict | None, no: str, when: date | None = None,
                   prepay: int = 50, term_days: int = 14, warranty_m: int = 12) -> bytes:
    when = when or date.today()
    f = fop()
    client = client or {}
    buyer = client.get("name") or BLANK
    pre = round(total * prepay / 100)
    buf = io.BytesIO()
    doc = _doc(buf, f"Договір № {no}")
    p = st(fontSize=9.5, leading=13.5, alignment=4, spaceAfter=3)
    h = st(fontName="DV-B", fontSize=10.5, leading=14, spaceBefore=7, spaceAfter=3)
    cell = st(fontSize=9, leading=12.5)

    flow = header()
    flow += [Paragraph(f"ДОГОВІР КУПІВЛІ-ПРОДАЖУ № {escape(no)}", st(fontName="DV-B", fontSize=14, leading=18, alignment=1)),
             Spacer(1, 3 * mm)]
    place = Table([[Paragraph(escape(f"м. {f['city']}" if f["city"] else "м. " + BLANK), cell),
                    Paragraph(f"{when:%d.%m.%Y} р.", st(fontSize=9, leading=12.5, alignment=2))]],
                  colWidths=[87 * mm, 87 * mm], hAlign="LEFT")
    place.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    flow += [place, Spacer(1, 3 * mm)]

    code = f", РНОКПП {f['code']}" if f["code"] else ""
    sections = [
        (None, [f"<b>{escape(f['name'])}</b>{escape(code)}, що діє на підставі запису в Єдиному державному реєстрі "
                f"(надалі — «Продавець»), з однієї сторони, та <b>{escape(buyer)}</b> (надалі — «Покупець»), з другої сторони, "
                "разом — «Сторони», уклали цей Договір про таке:"]),
        ("1. Предмет договору", [
            f"1.1. Продавець зобов'язується виготовити та передати у власність Покупця побутівку (мобільну модульну будівлю) "
            f"{cfg['L']},0 × 2,4 м "
            "(надалі — «Товар») у комплектації, визначеній у Специфікації (Додаток № 1), а Покупець зобов'язується прийняти "
            "та оплатити Товар.",
            "1.2. Специфікація є невід'ємною частиною цього Договору.",
        ]),
        ("2. Ціна та порядок розрахунків", [
            f"2.1. Загальна вартість Товару становить <b>{fmt(total)},00 грн</b> ({escape(words_uah(total).lower())}), без ПДВ.",
            f"2.2. Покупець сплачує передоплату {prepay}% — {fmt(pre)},00 грн протягом 3 банківських днів з дати підписання "
            f"Договору. Залишок — {fmt(total - pre)},00 грн — сплачується до відвантаження Товару.",
            "2.3. Оплата здійснюється в безготівковій формі на поточний рахунок Продавця, зазначений у розділі 8.",
            "2.4. Вартість доставки не входить у ціну Товару і погоджується Сторонами окремо.",
        ]),
        ("3. Строки та умови передачі", [
            f"3.1. Строк виготовлення — до {term_days} робочих днів з дати надходження передоплати.",
            "3.2. Передача Товару здійснюється за адресою виробництва Продавця (самовивіз) або доставкою за адресою Покупця"
            + (f": {escape(client['city'])}" if client.get("city") else "") + ", за окремою домовленістю.",
            "3.3. Право власності та ризик випадкового знищення Товару переходять до Покупця з моменту підписання "
            "видаткової накладної або акта приймання-передачі.",
        ]),
        ("4. Якість і гарантія", [
            f"4.1. Гарантійний строк на каркас і покрівлю — {warranty_m} місяців з дати передачі Товару.",
            "4.2. Гарантія не поширюється на пошкодження внаслідок неналежного транспортування, монтажу чи експлуатації "
            "Покупцем, а також дії третіх осіб чи непереборної сили.",
            "4.3. Претензії щодо комплектності та видимих дефектів приймаються під час передачі Товару.",
        ]),
        ("5. Відповідальність сторін", [
            "5.1. За невиконання або неналежне виконання зобов'язань Сторони несуть відповідальність згідно з чинним "
            "законодавством України.",
            "5.2. За порушення строку виготовлення Продавець сплачує пеню 0,1% від суми передоплати за кожен день прострочення, "
            "але не більше 10% від вартості Товару.",
            "5.3. У разі відмови Покупця від Товару після початку виготовлення передоплата повертається за вирахуванням "
            "фактично понесених Продавцем витрат.",
        ]),
        ("6. Форс-мажор", [
            "6.1. Сторони звільняються від відповідальності за невиконання зобов'язань, якщо воно стало наслідком обставин "
            "непереборної сили, підтверджених Торгово-промисловою палатою України.",
        ]),
        ("7. Інші умови", [
            "7.1. Договір набирає чинності з моменту підписання і діє до повного виконання зобов'язань Сторонами.",
            "7.2. Зміни та доповнення дійсні, якщо оформлені письмово й підписані Сторонами. Скан-копії та документи, "
            "підписані КЕП, мають юридичну силу.",
            "7.3. Договір складено у двох примірниках, по одному для кожної Сторони.",
        ]),
    ]
    for title, paras in sections:
        if title:
            flow.append(Paragraph(title, h))
        flow += [Paragraph(x, p) for x in paras]

    flow.append(Paragraph("8. Реквізити та підписи сторін", h))
    seller = "<b>Продавець</b><br/>" + escape(f["name"]) + "<br/>" + "<br/>".join(escape(x) for x in fop_lines(f))
    buyer_b = "<b>Покупець</b><br/>" + "<br/>".join(escape(x) for x in buyer_lines(client)) + "<br/>Паспорт / документ: " + BLANK
    sign = lambda name: Paragraph(f"<br/>__________________ / {escape(name)}", cell)
    sig = Table([[Paragraph(seller, cell), Paragraph(buyer_b, cell)],
                 [sign(short_name(f)), sign(client.get("name") or "____________")]],
                colWidths=[87 * mm, 87 * mm], hAlign="LEFT")
    sig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 6)]))
    flow += [KeepTogether([sig])]

    # Додаток 1
    flow += [PageBreak()] + header()
    flow += [Paragraph(f"Додаток № 1 до Договору № {escape(no)} від {when:%d.%m.%Y}",
                       st(fontSize=9, leading=12, textColor=MUTED, alignment=2)),
             Paragraph("СПЕЦИФІКАЦІЯ", st(fontName="DV-B", fontSize=14, leading=18, alignment=1, spaceBefore=4, spaceAfter=6)),
             Paragraph(f"<b>{escape(item_name(cfg))}</b> — 1 шт.", st(fontSize=10, leading=14, spaceAfter=4)),
             spec_table(cfg), Spacer(1, 5 * mm),
             Paragraph(f"<b>Вартість: {fmt(total)},00 грн</b> ({escape(words_uah(total).lower())}), без ПДВ.",
                       st(fontSize=10, leading=14)),
             Spacer(1, 10 * mm)]
    sig2 = Table([[Paragraph("<b>Продавець</b>", cell), Paragraph("<b>Покупець</b>", cell)],
                  [sign(short_name(f)), sign(client.get("name") or "____________")]],
                 colWidths=[87 * mm, 87 * mm], hAlign="LEFT")
    sig2.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    flow.append(sig2)
    doc.build(flow)
    return buf.getvalue()
