"""КП: пост охорони 3×2 і 3×1,5 м (разовий документ, фото з hires/)."""
import os
import sys
from datetime import date

SP = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(SP, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "bot"))

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import (Flowable, Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,  # noqa: E402
                                Spacer, Table, TableStyle)

from docs import ACCENT, INK, LINE, MUTED, e, fop, header, st  # noqa: E402

R = os.path.join(SP, "hires")
NO = "КП-" + date.today().strftime("%y%m%d") + "-П"
PRICES = {  # грн, без ПДВ, без доставки
    "3×2": {"prof": 125500, "siding": 139100, "panel": 140200},
    "3×1,5": {"prof": 113300, "siding": 125800, "panel": 126700},
}
EXT = [("prof", "Профнастил С10", "графіт RAL 7024 або інший колір RAL"),
       ("siding", "Металосайдинг під брус", "колір «золотий дуб», підсилений каркас"),
       ("panel", "Фасадні стінові панелі", "гладкий сучасний фасад, підсилений каркас")]
GRAPHITE = colors.HexColor("#2B2F34")
SOFT = colors.HexColor("#F4F1EC")


def money(n):
    return f"{n:,}".replace(",", " ")


def img(name, w):
    path = os.path.join(R, name)
    from PIL import Image as P
    iw, ih = P.open(path).size
    return Image(path, width=w, height=w * ih / iw)


class Plan(Flowable):
    """План поста: стіни, 2 вікна на фасаді, 1 у лівому торці, двері в правому торці, розміри."""

    def __init__(self, L, W, width, height):
        super().__init__()
        self.L, self.W, self.width, self.height = L, W, width, height

    def draw(self):
        c, L, W = self.canv, self.L, self.W
        s = min((self.width - 18 * mm) / L, (self.height - 14 * mm) / 2.0)  # спільний масштаб для обох розмірів
        ox = (self.width - L * s) / 2 + 3 * mm
        oy = 9 * mm
        t = 0.08 * s
        c.setFillColor(colors.HexColor("#E9E4DB"))
        c.rect(ox, oy, L * s, W * s, fill=1, stroke=0)
        c.setFillColor(GRAPHITE)
        for x, y, w, h in ((ox, oy, L * s, t), (ox, oy + W * s - t, L * s, t),
                           (ox, oy, t, W * s), (ox + L * s - t, oy, t, W * s)):
            c.rect(x, y, w, h, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#8DB6CB"))
        # вікна на фасаді (нижня сторона плану)
        for cx in (L / 4 + .05, 3 * L / 4 - .05):
            c.rect(ox + (cx - .45) * s, oy - 1, .9 * s, t + 2, fill=1, stroke=0)
        # вікно в лівому торці
        c.rect(ox - 1, oy + (W / 2 - .45) * s, t + 2, .9 * s, fill=1, stroke=0)
        # двері в правому торці
        dy0 = oy + (W / 2 - .4) * s
        c.setFillColor(colors.white)
        c.rect(ox + L * s - t - 1, dy0, t + 2, .8 * s, fill=1, stroke=0)
        c.setStrokeColor(ACCENT)
        c.setLineWidth(0.8)
        c.line(ox + L * s - t, dy0, ox + L * s - t - .8 * s, dy0)
        c.arc(ox + L * s - t - .8 * s, dy0 - .8 * s, ox + L * s - t + .8 * s, dy0 + .8 * s, 90, 90)
        # розміри
        c.setStrokeColor(MUTED)
        c.setFillColor(MUTED)
        c.setLineWidth(0.5)
        c.setFont("DV", 7.5)
        y = oy - 5 * mm
        c.line(ox, y, ox + L * s, y)
        c.line(ox, y - 1.5, ox, y + 1.5)
        c.line(ox + L * s, y - 1.5, ox + L * s, y + 1.5)
        c.drawCentredString(ox + L * s / 2, y - 3.2 * mm, f"{L:g}".replace(".", ",") + " м")
        x = ox + L * s + 4 * mm
        c.line(x, oy, x, oy + W * s)
        c.line(x - 1.5, oy, x + 1.5, oy)
        c.line(x - 1.5, oy + W * s, x + 1.5, oy + W * s)
        c.saveState()
        c.translate(x + 3.2 * mm, oy + W * s / 2)
        c.rotate(90)
        c.drawCentredString(0, 0, f"{W:g}".replace(".", ",") + " м")
        c.restoreState()
        c.setFont("DV", 6.5)
        c.drawCentredString(ox + L * s / 2, oy + W * s / 2 - 2, "фасад ↓")


def build(out):
    f = fop()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=12 * mm,
                            bottomMargin=12 * mm, title="КП — пост охорони 3×2 і 3×1,5 м", author=f["name"])
    FW = A4[0] - 32 * mm - 12  # мінус внутрішні відступи фрейму (2×6 pt)
    h1 = st(fontName="DV-B", fontSize=24, leading=28)
    h2 = st(fontName="DV-B", fontSize=13, leading=17, spaceBefore=4, spaceAfter=5)
    meta = st(fontSize=9.5, leading=13, textColor=MUTED)
    cell = st(fontSize=9, leading=12.5)
    cellb = st(fontName="DV-B", fontSize=9, leading=12.5)
    note = st(fontSize=8.3, leading=11.5, textColor=MUTED)

    # ---------- сторінка 1: обкладинка і ціни ----------
    flow = header(NO)
    flow += [Paragraph("Пост охорони", h1),
             Paragraph(f"Комерційна пропозиція {NO} від {date.today():%d.%m.%Y} · два розміри: 3,0 × 2,0 м і 3,0 × 1,5 м",
                       meta), Spacer(1, 4 * mm),
             img("post-3x2_ext-siding.jpg", FW), Spacer(1, 3 * mm)]
    facts = [("3,0 × 2,0", "або 3,0 × 1,5 м"), ("2,5 м", "висота фасаду"), ("3 вікна", "огляд на 3 сторони"),
             ("Утеплений", "мінвата + пароізоляція")]
    ft = Table([[[Paragraph(a, st(fontName="DV-B", fontSize=13, leading=16, textColor=colors.white)),
                  Paragraph(b, st(fontSize=8, leading=10, textColor=colors.HexColor("#C9CDD1")))] for a, b in facts]],
               colWidths=[FW / 4] * 4)
    ft.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GRAPHITE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                            ("LINEAFTER", (0, 0), (-2, -1), 0.5, colors.HexColor("#4A4F56"))]))
    flow += [ft, Spacer(1, 6 * mm), Paragraph("Вартість, грн", h2)]

    hd = st(fontName="DV-B", fontSize=9, leading=12, textColor=colors.white)
    rows = [[Paragraph("Обшивка", hd), Paragraph("Пост 3,0 × 2,0 м<br/><font size=7.5>6,0 м²</font>", hd),
             Paragraph("Пост 3,0 × 1,5 м<br/><font size=7.5>4,5 м²</font>", hd)]]
    pr = st(fontName="DV-B", fontSize=12, leading=15, alignment=2)
    for k, name, sub in EXT:
        rows.append([[Paragraph(name, cellb), Paragraph(sub, note)],
                     Paragraph(money(PRICES["3×2"][k]), pr), Paragraph(money(PRICES["3×1,5"][k]), pr)])
    pt = Table(rows, colWidths=[FW - 2 * 44 * mm, 44 * mm, 44 * mm])
    pt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), INK), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("ALIGN", (1, 0), (-1, 0), "RIGHT"),
                            ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
                            ("BACKGROUND", (0, 2), (-1, 2), SOFT),
                            ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8)]))
    flow += [pt, Spacer(1, 2 * mm),
             Paragraph("Ціни без ПДВ, без доставки. Рами вікон під дерево (для сайдингу) — +1 500 грн. "
                       "Остаточну вартість підтверджує менеджер.", note)]

    # ---------- сторінка 2: два розміри ----------
    flow += [PageBreak()] + header(NO) + [Paragraph("Два розміри — одна комплектація", h2)]
    colw = (FW - 6 * mm) / 2

    def card(title, sub, im, L, W):
        return [Paragraph(title, st(fontName="DV-B", fontSize=14, leading=18)),
                Paragraph(sub, meta), Spacer(1, 2 * mm), img(im, colw), Spacer(1, 1 * mm),
                Plan(L, W, colw, 40 * mm)]

    cards = Table([[card("3,0 × 2,0 м", "6,0 м² · пост на 1–2 охоронців, є місце для столу і шафи",
                         "post-3x2_ext-c10.jpg", 3, 2),
                    card("3,0 × 1,5 м", "4,5 м² · компактний пост на 1 охоронця, ставиться у вузькому проїзді",
                         "post-3x1.5_ext-siding.jpg", 3, 1.5)]],
                  colWidths=[colw + 3 * mm, colw + 3 * mm])
    cards.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 6)]))
    flow += [cards, Spacer(1, 2 * mm),
             Paragraph("Схема: 2 вікна на фасаді, 1 вікно в торці, вхідні двері в протилежному торці. "
                       "Розташування вікон і дверей можна змінити під ваш об'єкт (напр. вікно на в'їзд).", note),
             Spacer(1, 5 * mm), Paragraph("Комплектація", h2)]
    spec = [
        ("Каркас", "Сталева профільна труба (60×30, 40×40, 40×20, 20×20 мм), стійки з кроком 750 мм, "
                   "підлога на дерев'яних лагах"),
        ("Зовнішня обшивка", "На вибір: профнастил С10, металосайдинг під брус або фасадні панелі (див. ціни)"),
        ("Покрівля", "Односхила, ухил назад; фасад 2,5 м, задня стіна 2,4 м; звіси, торцеві планки"),
        ("Утеплення", "Мінеральна вата в стінах, підлозі й стелі, пароізоляційна плівка"),
        ("Внутрішнє оздоблення", "OSB на стінах і стелі"),
        ("Підлога", "Лінолеум з плінтусом, укладений"),
        ("Вікна", "3 шт., металопластик 90×100 см, білі (під дерево — опція)"),
        ("Двері", "Вхідні металеві утеплені 800×2050 мм, козирок над входом"),
        ("Електрика", "Електропроводка, LED-світильник, вимикач, розетка, автомат"),
    ]
    st_ = Table([[Paragraph(a, cellb), Paragraph(b, cell)] for a, b in spec], colWidths=[40 * mm, FW - 40 * mm])
    st_.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
                             ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    flow.append(st_)

    # ---------- сторінка 3: варіанти обшивки, інтер'єр, умови ----------
    flow += [PageBreak()] + header(NO) + [Paragraph("Варіанти виконання", h2)]
    g = Table([[img("post-3x1.5_ext-siding.jpg", colw), img("post-3x1.5_ext-c10.jpg", colw)],
               [Paragraph("Металосайдинг під брус · 3,0 × 1,5 м", note),
                Paragraph("Профнастил С10, графіт · 3,0 × 1,5 м", note)]],
              colWidths=[colw + 3 * mm, colw + 3 * mm])
    g.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    flow += [g, Spacer(1, 4 * mm)]
    inside = Table([[img(os.path.join(REPO, "img", "int-osb.jpg"), 78 * mm),
                     [Paragraph("Всередині", st(fontName="DV-B", fontSize=12, leading=16)),
                      Paragraph("OSB на стінах і стелі, утеплення мінватою, лінолеум, світло й розетка. "
                                "Пост приїжджає готовим: встановити на майданчик, підключити живлення — "
                                "і можна заступати на зміну.", cell),
                      Spacer(1, 2 * mm),
                      Paragraph("Фото — приклад внутрішнього оздоблення OSB у нашій побутівці.", note)]]],
                   colWidths=[82 * mm, FW - 82 * mm])
    inside.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    flow += [inside, Spacer(1, 6 * mm), Paragraph("Умови", h2)]
    terms = [("Виготовлення", "Строк погоджується при замовленні"),
             ("Оплата", "Безготівковий розрахунок на рахунок ФОП, без ПДВ; рахунок-фактура і договір"),
             ("Доставка", "Самовивіз з м. Запоріжжя або доставка — вартість за запитом"),
             ("Встановлення", "На рівний майданчик, бетонні блоки або плиту; фундамент не потрібен"),
             ("Гарантія", "12 місяців на каркас і покрівлю")]
    tt = Table([[Paragraph(a, cellb), Paragraph(b, cell)] for a, b in terms], colWidths=[40 * mm, FW - 40 * mm])
    tt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
                            ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                            ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    phones = ", ".join(x for x in (f["phone"], f["phone2"]) if x)
    cta = Table([[Paragraph(f"<b>{e(f['name'])}</b><br/>Тел.: {e(phones)}" + (f" · {e(f['site'])}" if f["site"] else ""),
                            st(fontSize=10, leading=14, textColor=colors.white)),
                  Paragraph("Зателефонуйте — підберемо розмір, колір і розташування вікон під ваш об'єкт",
                            st(fontSize=9, leading=12.5, textColor=colors.HexColor("#FFE3D3"), alignment=2))]],
                colWidths=[FW * .55, FW * .45])
    cta.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), ACCENT), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                             ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
    flow += [tt, Spacer(1, 7 * mm), KeepTogether([cta])]
    doc.build(flow)


if __name__ == "__main__":
    out = os.path.join(SP, "KP_post_ohorony_3x2_3x1.5.pdf")
    build(out)
    print(out, os.path.getsize(out) // 1024, "KB")
