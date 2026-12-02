"""Реквізити ФОП, дані покупця, рахунок-фактура і договір (за шаблонами власника) у PDF."""
import io
import os
import re
from datetime import date, timedelta
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.fonts import addMapping
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (HRFlowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from pricing import specs

_DIR = os.path.dirname(os.path.abspath(__file__))
_FONTS = os.path.join(_DIR, "fonts")
TEMPLATE = os.path.join(_DIR, "templates", "dogovir.txt")


def _family(name, regular, bold, italic=None, bolditalic=None):
    files = {name: regular, name + "-B": bold, name + "-I": italic or regular, name + "-BI": bolditalic or bold}
    for fn, path in files.items():
        if fn not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(fn, os.path.join(_FONTS, path)))
    for b, i, sfx in ((0, 0, ""), (1, 0, "-B"), (0, 1, "-I"), (1, 1, "-BI")):
        addMapping(name, b, i, name + sfx)  # щоб <b>/<i> у Paragraph брали потрібне накреслення


_family("DV", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf")  # КП
_family("TM", "LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf",
        "LiberationSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf")  # договір (як Times New Roman)
_family("AR", "LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf")  # рахунок (як Arial)

INK = colors.HexColor("#1A1C1E")
MUTED = colors.HexColor("#5A5F66")
LINE = colors.HexColor("#DAD7CF")
ACCENT = colors.HexColor("#C2410C")
BLANK = "____________________"
MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня",
          "листопада", "грудня"]


def st(**k) -> ParagraphStyle:
    return ParagraphStyle("x", fontName=k.pop("fontName", "DV"), textColor=k.pop("textColor", INK), **k)


def e(x) -> str:
    return escape(str(x or ""))


# ---------- реквізити ФОП (з .env, змінні FOP_*; за замовчуванням — з шаблонів власника) ----------

def fop() -> dict:
    g = lambda k, d="": os.environ.get("FOP_" + k, d).strip()
    return {
        "name": g("NAME", "ФОП Черніков Костянтин Олександрович"),
        "full": g("FULL", "Фізична особа-підприємець Черніков Костянтин Олександрович"),
        "sign": g("SIGN", "Костянтин ЧЕРНІКОВ"),
        "code": g("CODE", "3362509959"),
        "iban": g("IBAN", "UA753220010000026008300063023"),
        "bank": g("BANK", "АТ «УНІВЕРСАЛ БАНК»"),
        "mfo": g("MFO", "322001"),
        "bank_code": g("BANK_CODE", "21133352"),
        "address": g("ADDRESS", "69098, Запорізька обл., місто Запоріжжя, вулиця Магістральна, будинок 86, квартира 40"),
        "phone": g("PHONE", "0937723399"),
        "phone2": g("PHONE2", "+380964159663"),
        "email": g("EMAIL"),
        "basis": g("BASIS", "Свідоцтва"),
        "city": g("CITY", "м. Запоріжжя"),
        "pickup": g("PICKUP", "м. Запоріжжя"),  # звідки самовивіз
        "site": g("SITE", "gidrok.com.ua"),
    }


def fop_lines(f: dict) -> list[str]:
    phones = ", ".join(x for x in (f["phone"], f["phone2"]) if x)
    out = [f"ІПН (ЄДРПОУ) {f['code']}" + (f", тел. {phones}" if phones else "")]
    out.append(f"Р/р {f['iban']} в {f['bank']}" + (f" МФО {f['mfo']}" if f["mfo"] else ""))
    if f["address"]:
        out.append(f["address"])
    if f["email"]:
        out.append(f["email"])
    return out


def header(title: str = "") -> list:
    """Шапка для КП: ФОП, реквізити, акцентна лінія."""
    f = fop()
    left = [Paragraph(e(f["name"]), st(fontName="DV-B", fontSize=11, leading=14))]
    left += [Paragraph(e(x), st(fontSize=8, leading=10.5, textColor=MUTED)) for x in fop_lines(f)]
    right = [Paragraph(e(f["site"]), st(fontName="DV-B", fontSize=9, leading=12, textColor=ACCENT, alignment=2))]
    if title:
        right.append(Paragraph(e(title), st(fontSize=8, leading=10.5, textColor=MUTED, alignment=2)))
    t = Table([[left, right]], colWidths=[124 * mm, 50 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    return [t, Spacer(1, 2 * mm), HRFlowable(width="100%", thickness=1.2, color=ACCENT), Spacer(1, 5 * mm)]


# ---------- суми ----------

_U = {"m": ["", "один", "два", "три", "чотири", "п’ять", "шість", "сім", "вісім", "дев’ять"],
      "f": ["", "одна", "дві", "три", "чотири", "п’ять", "шість", "сім", "вісім", "дев’ять"]}
_TEENS = ["десять", "одинадцять", "дванадцять", "тринадцять", "чотирнадцять", "п’ятнадцять", "шістнадцять",
          "сімнадцять", "вісімнадцять", "дев’ятнадцять"]
_TENS = ["", "", "двадцять", "тридцять", "сорок", "п’ятдесят", "шістдесят", "сімдесят", "вісімдесят", "дев’яносто"]
_HUND = ["", "сто", "двісті", "триста", "чотириста", "п’ятсот", "шістсот", "сімсот", "вісімсот", "дев’ятсот"]


def _plural(n, one, few, many):
    n %= 100
    if 11 <= n <= 19:
        return many
    return {1: one, 2: few, 3: few, 4: few}.get(n % 10, many)


def _triple(n, g):
    w = [_HUND[n // 100]]
    t = n % 100
    w += [_TEENS[t - 10]] if 10 <= t <= 19 else [_TENS[t // 10], _U[g][t % 10]]
    return [x for x in w if x]


def words_uah(amount: int, kop: str = "копійок") -> str:
    """142500 -> 'Сто сорок дві тисячі п’ятсот гривень 00 копійок'."""
    n = int(amount)
    out = []
    for div, g, forms in ((10**9, "m", ("мільярд", "мільярди", "мільярдів")),
                          (10**6, "m", ("мільйон", "мільйони", "мільйонів")),
                          (10**3, "f", ("тисяча", "тисячі", "тисяч"))):
        k = (n // div) % 1000
        if k:
            out += _triple(k, g) + [_plural(k, *forms)]
    out += _triple(n % 1000, "f") or (["нуль"] if not out else [])
    out.append(_plural(n, "гривня", "гривні", "гривень"))
    s = " ".join(out) + f" 00 {kop}"
    return s[0].upper() + s[1:]


def money(n) -> str:  # 142500,00
    return f"{int(n)},00"


def money_sp(n) -> str:  # 142 500,00
    return f"{int(n):,}".replace(",", " ") + ",00"


def date_words(d: date) -> str:  # “24” листопада 2026
    return f"“{d.day:02d}” {MONTHS[d.month - 1]} {d.year}"


# ---------- покупець і замовлення ----------

BUYER_FIELDS = {
    # ключ: (назва в боті, підказка)
    "name": ("Покупець", "ПІБ або назва організації"),
    "code": ("ЄДРПОУ / РНОКПП", "8 цифр для організації, 10 — для фізособи"),
    "address": ("Адреса", "юридична адреса / адреса реєстрації"),
    "bank": ("Р/р і банк", "напр. UA00 0000 ... в АТ «ПриватБанк», МФО 305299"),
    "phone": ("Телефон", ""),
    "email": ("E-mail", ""),
    "rep": ("В особі", "для організацій: директора Іваненка Івана Івановича, який діє на підставі Статуту"),
    "sign_title": ("Посада підписанта", "напр. Директор"),
    "sign_name": ("Підпис (Ім’я ПРІЗВИЩЕ)", "напр. Іван ІВАНЕНКО"),
    "note": ("Примітка в реквізитах", "напр. Не є платником ПДВ"),
    "delivery_addr": ("Адреса доставки", ""),
    "delivery_price": ("Вартість доставки, грн", "0 — включена у ціну"),
    "price": ("Ціна товару, грн", "якщо відрізняється від калькулятора"),
    "date": ("Дата документів", "ДД.ММ.РРРР"),
}


def buyer(o: dict) -> dict:
    """Дані покупця із заявки (клієнт у Mini App) + те, що ввели в боті."""
    cl = o.get("client") or {}
    b = {"name": cl.get("name", ""), "phone": cl.get("phone", ""), "delivery_addr": cl.get("city", ""),
         "delivery": "pickup", "budget": False}
    b.update({k: v for k, v in (o.get("buyer") or {}).items() if v not in (None, "")})
    return b


def doc_date(o: dict) -> date:
    b = buyer(o)
    if b.get("date"):
        try:
            d, m, y = (int(x) for x in re.split(r"[./-]", b["date"]))
            return date(y if y > 100 else 2000 + y, m, d)
        except ValueError:
            pass
    return date.fromisoformat(o["date"])


def numbers(o: dict) -> tuple[str, str]:
    """(№ договору, № рахунку) у форматі власника: 24-11/26 і 20262411-1."""
    d, n = doc_date(o), int(o.get("n", 1))
    return f"{d:%d-%m/%y}" + ("" if n == 1 else f"-{n}"), f"{d:%Y%d%m}-{n}"


def item_name(cfg: dict) -> str:
    return f"Модульна споруда {cfg['L'] * 1000}*{round(float(cfg.get('W', 2.4)) * 1000)}"


def lines(o: dict) -> list[tuple[str, str, int]]:
    """Позиції документа: (назва, од., сума)."""
    b = buyer(o)
    goods = int(b.get("price") or o["total"])
    out = [(item_name(o["cfg"]), "шт", goods)]
    dp = int(b.get("delivery_price") or 0)
    if b["delivery"] == "delivery" and dp:
        out.append(("Доставка" + (f" ({b['delivery_addr']})" if b.get("delivery_addr") else ""), "посл.", dp))
    return out


def grand_total(o: dict) -> int:
    return sum(x[2] for x in lines(o))


def delivery_text(o: dict) -> str:
    b = buyer(o)
    if b["delivery"] != "delivery":
        return "самовивіз"
    dp = int(b.get("delivery_price") or 0)
    return (b.get("delivery_addr") or "доставка") + (f" — {money_sp(dp)} грн" if dp else ", включена у вартість")


def code_label(code: str) -> str:
    digits = re.sub(r"\D", "", code or "")
    return ("РНОКПП " if len(digits) == 10 else "ЄДРПОУ ") + code


def default_sign(b: dict) -> str:
    if b.get("sign_name"):
        return b["sign_name"]
    p = (b.get("name") or "").split()
    if not b.get("rep") and len(p) == 3 and all(x[:1].isupper() for x in p):
        return f"{p[1]} {p[0].upper()}"  # Мелешко Олександр Ігорович -> Олександр МЕЛЕШКО
    return "____________"


def _doc(buf, title, author, **k):
    return SimpleDocTemplate(buf, pagesize=A4, title=title, author=author, **k)


# ---------- рахунок-фактура ----------

def build_invoice(o: dict) -> bytes:
    f, b = fop(), buyer(o)
    d = doc_date(o)
    ctr_no, inv_no = numbers(o)
    items, total = lines(o), grand_total(o)
    buf = io.BytesIO()
    doc = _doc(buf, f"Рахунок-фактура № {inv_no}", f["name"], leftMargin=15 * mm, rightMargin=15 * mm,
               topMargin=15 * mm, bottomMargin=15 * mm)
    s = lambda **k: st(fontName=k.pop("fontName", "AR"), **{"fontSize": 9.5, "leading": 12.5, **k})
    lab = s(fontName="AR-B")
    p, pr, pb = s(), s(alignment=2), s(fontName="AR-B", alignment=2)
    W = 180 * mm

    def label(x):
        return Paragraph(f"<u>{x}</u>", lab) if x else ""

    rows = [[label("Постачальник"), Paragraph(e(f["name"]), p)]]
    rows += [["", Paragraph(e(x), p)] for x in fop_lines(f)[:2]]
    if f["bank_code"]:
        rows.append(["", Paragraph(f"ЄДРПОУ Банку {e(f['bank_code'])}", p)])
    rows.append(["", ""])
    rows.append([label("Одержувач"), Paragraph(e(b.get("name") or BLANK), p)])
    rows.append(["", Paragraph("тел. " + e(b.get("phone")), p)])
    if b.get("code"):
        rows.append(["", Paragraph(e(code_label(b["code"])), p)])
    if b.get("address"):
        rows.append(["", Paragraph(e(b["address"]), p)])
    rows.append([label("Платник"), Paragraph("той самий", p)])
    rows.append([label("Замовлення"), Paragraph(f"ДОГОВІР №{e(ctr_no)} від {d:%d.%m.%Y}<br/>{e(f['city'])}", p)])
    top = Table(rows, colWidths=[35 * mm, W - 35 * mm], hAlign="LEFT")
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                             ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))

    title = s(fontName="AR-B", fontSize=12, leading=16, alignment=1)
    flow = [top, Spacer(1, 6 * mm),
            Paragraph(f"Рахунок-фактура № {e(inv_no)}", title),
            Paragraph(f"від {d.day} {MONTHS[d.month - 1]} {d.year} р.", title), Spacer(1, 4 * mm)]

    hb = s(fontName="AR-B", alignment=1)
    data = [[Paragraph(x, hb) for x in ("№", "Назва", "Од.", "Кількість", "Ціна без ПДВ", "Сума без ПДВ")]]
    for i, (name, unit, amount) in enumerate(items, 1):
        data.append([Paragraph(str(i), pr), Paragraph(e(name), p), Paragraph(unit, s(alignment=1)),
                     Paragraph("1,000", pr), Paragraph(money(amount), pr), Paragraph(money(amount), pr)])
    cw = [10 * mm, 76 * mm, 14 * mm, 24 * mm, 28 * mm, 28 * mm]
    t = Table(data, colWidths=cw, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.9, colors.black), ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#C0C0C0")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 8),
    ]))
    tot = Table([["", Paragraph("Разом без ПДВ:", pb), Paragraph(money(total), pb)],
                 ["", Paragraph("ПДВ:", pb), Paragraph("0,00", pb)]],
                colWidths=[W - 72 * mm, 44 * mm, 28 * mm], hAlign="LEFT")
    tot.setStyle(TableStyle([("LINEBELOW", (2, 0), (2, 1), 0.9, colors.black), ("TOPPADDING", (0, 0), (-1, -1), 3)]))
    flow += [t, Spacer(1, 3 * mm), tot, Spacer(1, 5 * mm),
             Paragraph("Всього на суму:", p),
             Paragraph(e(words_uah(total, "коп")), s(fontName="AR-B")),
             Paragraph("ПДВ:&nbsp;&nbsp;&nbsp;&nbsp; 0.00 грн.", p), Spacer(1, 10 * mm)]
    sig = Table([["", Paragraph("Виписав(ла):", p), ""],
                 ["", "", ""],
                 ["", Paragraph(f"<b>Рахунок дійсний до сплати до {d + timedelta(days=6):%d.%m.%Y}</b>", pr), ""]],
                colWidths=[70 * mm, 60 * mm, 50 * mm], hAlign="LEFT")
    sig.setStyle(TableStyle([("LINEBELOW", (2, 0), (2, 0), 0.9, colors.black), ("SPAN", (1, 2), (2, 2)),
                             ("TOPPADDING", (0, 0), (-1, -1), 3)]))
    flow.append(sig)
    doc.build(flow)
    return buf.getvalue()


# ---------- договір ----------

def _template_values(o: dict) -> dict:
    f, b = fop(), buyer(o)
    d = doc_date(o)
    ctr_no, _ = numbers(o)
    total = grand_total(o)
    name = b.get("name") or BLANK
    intro = f"{name} (надалі ”ПОКУПЕЦЬ”)" + (f" в особі {b['rep']}" if b.get("rep") else "") + ", з однієї сторони"
    if b["delivery"] == "delivery":
        dp = int(b.get("delivery_price") or 0)
        dc = f"Доставка Товару здійснюється ПОСТАЧАЛЬНИКОМ за адресою: {b.get('delivery_addr') or BLANK}. " + (
            f"Вартість доставки становить {money_sp(dp)} грн без ПДВ і включена до загальної вартості Договору."
            if dp else "Вартість доставки включена у вартість Товару.")
    else:
        dc = (f"Поставка Товару здійснюється на умовах самовивозу: ПОКУПЕЦЬ отримує Товар на складі ПОСТАЧАЛЬНИКА "
              f"({f['pickup']}) та вивозить його власним транспортом і за власний рахунок.")
    return {
        "no": ctr_no, "city": f["city"], "date_words": date_words(d) + " року", "year": d.year,
        "buyer_intro": intro, "seller_full": f["full"], "seller_basis": f["basis"],
        "item": item_name(o["cfg"]), "total_num": money_sp(total), "total_words_lc": words_uah(total, "коп.").lower(),
        "transport": ", транспортних" if b["delivery"] == "delivery" else "", "delivery_clause": dc,
    }


def _req_table(o: dict, s) -> Table:
    f, b = fop(), buyer(o)
    p, pb = s(alignment=0), s(fontName="TM-B", alignment=1)
    buyer_rows = [b.get("name") or BLANK, b.get("address") or "Адреса: " + BLANK,
                  code_label(b["code"]) if b.get("code") else "ЄДРПОУ / РНОКПП: " + BLANK,
                  b.get("bank") or "", b.get("note") or "",
                  "Тел.: " + (b.get("phone") or BLANK), ("e-mail: " + b["email"]) if b.get("email") else ""]
    phones = [x for x in (f["phone2"], f["phone"]) if x]
    seller_rows = [f["full"], f["address"], f"ЄДРПОУ {f['code']}",
                   f"п/р {f['iban']} в {f['bank']}" + (f"\nМФО {f['mfo']}" if f["mfo"] else ""),
                   f"ІПН {f['code']}", "Тел.: " + ", ".join(phones), ("e-mail: " + f["email"]) if f["email"] else ""]
    data = [[Paragraph("ПОКУПЕЦЬ", pb), Paragraph("ПОСТАЧАЛЬНИК", pb)]]
    for l, r in zip(buyer_rows, seller_rows):
        if l or r:
            data.append([Paragraph(e(l).replace("\n", "<br/>"), p), Paragraph(e(r).replace("\n", "<br/>"), p)])
    data.append([Paragraph(e(b.get("sign_title")), p), Paragraph("Фізична особа-підприємець", p)])
    data.append([Paragraph(f"<br/>_____________________ {e(default_sign(b))}", p),
                 Paragraph(f"<br/>_________________{e(f['sign'])}", p)])
    data.append([Paragraph("мп", s(fontSize=8)), ""])
    t = Table(data, colWidths=[90 * mm, 90 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return t


def build_contract(o: dict) -> bytes:
    f, b, cfg = fop(), buyer(o), o["cfg"]
    d = doc_date(o)
    ctr_no, _ = numbers(o)
    items, total = lines(o), grand_total(o)
    buf = io.BytesIO()
    doc = _doc(buf, f"Договір № {ctr_no}", f["name"], leftMargin=20 * mm, rightMargin=12 * mm,
               topMargin=15 * mm, bottomMargin=15 * mm)
    s = lambda **k: st(fontName=k.pop("fontName", "TM"), **{"fontSize": 11, "leading": 13.5, **k})
    body = s(alignment=4, firstLineIndent=8 * mm, spaceAfter=1)
    sec = s(fontName="TM-B", alignment=1, spaceBefore=8, spaceAfter=4)

    vals = {k: e(v) for k, v in _template_values(o).items()}
    flow = []
    for raw in open(TEMPLATE, encoding="utf-8").read().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"\[(budget|private)\]\s*", line)
        if m:
            if (m.group(1) == "budget") != bool(b.get("budget")):
                continue
            line = line[m.end():]
        text = line.format_map(vals)
        if text.startswith("TITLE "):
            flow.append(Paragraph(text[6:], s(fontName="TM-B", fontSize=12, leading=15, alignment=1, spaceAfter=4)))
        elif text.startswith("PLACE "):
            left, right = text[6:].split("|", 1)
            pt = Table([[Paragraph(left, s()), Paragraph(right, s(alignment=2))]], colWidths=[89 * mm, 89 * mm])
            pt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
            flow += [pt, Spacer(1, 2 * mm)]
        elif text.startswith("== "):
            flow.append(Paragraph(text[3:], sec))
        else:
            flow.append(Paragraph(text, body))
    head = [flow.pop()] if flow and isinstance(flow[-1], Paragraph) and flow[-1].style is sec else []
    flow.append(KeepTogether(head + [_req_table(o, s)]))  # реквізити не розриваються між сторінками

    # Додаток 1 — Специфікація
    c = s(alignment=1)
    flow += [PageBreak(), Paragraph("<b><i>Додаток 1</i></b>", s(alignment=2)), Spacer(1, 3 * mm),
             Paragraph("<b>Специфікація</b>", s(fontSize=13, leading=16, alignment=1)), Spacer(1, 3 * mm),
             Paragraph(f"до Договору №{e(ctr_no)} від «{d.day:02d}» {MONTHS[d.month - 1]} {d.year} р.,", c),
             Paragraph(f"укладеного між {e(b.get('name') or BLANK)} і", c),
             Paragraph(f"<i>{e(f['full'])}</i>", c)]
    hb = s(fontName="TM-B", fontSize=10, leading=12, alignment=1)
    cell, cr = s(fontSize=10, leading=12), s(fontSize=10, leading=12, alignment=2)
    data = [[Paragraph(x, hb) for x in ("№", "Товар", "Кількість", "", "Ціна без ПДВ", "Сума без ПДВ")]]
    for i, (name, unit, amount) in enumerate(items, 1):
        data.append([Paragraph(str(i), s(fontSize=10, leading=12, alignment=1)), Paragraph(e(name), cell),
                     Paragraph("1", s(fontSize=10, leading=12, alignment=1)), Paragraph(unit, cell),
                     Paragraph(money(amount), cr), Paragraph(money(amount), cr)])
    t = Table(data, colWidths=[9 * mm, 88 * mm, 14 * mm, 13 * mm, 27 * mm, 27 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("SPAN", (2, 0), (3, 0)),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    r = s(alignment=2)
    flow += [t, Spacer(1, 3 * mm),
             Paragraph(f"Разом без ПДВ: {money(total)}", r), Paragraph("ПДВ: 0,00", r),
             Paragraph(f"Загальна сума з ПДВ: {money(total)}", r), Spacer(1, 4 * mm),
             Paragraph(f"Всього найменувань {len(items)}, на суму {money(total)} грн.", s()),
             Paragraph(e(words_uah(total)) + ".", s()), Paragraph("Без ПДВ.", s()), Spacer(1, 5 * mm),
             Paragraph("<b>Характеристики Товару</b>", s(spaceAfter=3))]
    spec = Table([[Paragraph(e(n), s(fontName="TM-B", fontSize=10, leading=12)), Paragraph(e(v), cell)]
                  for n, v in specs(cfg)], colWidths=[42 * mm, 136 * mm], hAlign="LEFT")
    spec.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#888888")),
                              ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    flow += [spec, Paragraph(f"Умови поставки: {e(delivery_text(o))}.", s(fontSize=10, spaceBefore=4)),
             Spacer(1, 8 * mm)]
    sig = Table([[Paragraph("<b>ПОКУПЕЦЬ</b>", c), Paragraph("<b>ПОСТАЧАЛЬНИК</b>", c)],
                 [Paragraph(e(b.get("sign_title")), s()), Paragraph("Фізична особа-підприємець", s())],
                 [Paragraph(f"<br/>___________________ {e(default_sign(b))}", s()),
                  Paragraph(f"<br/>_________________{e(f['sign'])}", s())],
                 [Paragraph("М.П.", s(fontSize=8)), Paragraph("М.П.", s(fontSize=8))]],
                colWidths=[90 * mm, 90 * mm], hAlign="LEFT")
    flow.append(KeepTogether([sig]))
    doc.build(flow)
    return buf.getvalue()
