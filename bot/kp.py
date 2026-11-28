"""Генерація PDF комерційної пропозиції."""
import io
import os
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from pricing import COLOR_HEX, fmt, specs

_FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
pdfmetrics.registerFont(TTFont("DV", os.path.join(_FONTS, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DV-B", os.path.join(_FONTS, "DejaVuSans-Bold.ttf")))

INK = colors.HexColor("#1A1C1E")
MUTED = colors.HexColor("#5A5F66")
LINE = colors.HexColor("#DAD7CF")
ACCENT = colors.HexColor("#C2410C")


def _shade(hexcolor: str, k: float):
    c = colors.HexColor(hexcolor)
    return colors.Color(min(1, c.red * k), min(1, c.green * k), min(1, c.blue * k))


class Drawing(Flowable):
    """Схематичне зображення побутівки (косокутна проєкція)."""

    def __init__(self, cfg, width, height):
        super().__init__()
        self.cfg, self.width, self.height = cfg, width, height

    def draw(self):
        c, cv = self.cfg, self.canv
        L, W, H = float(c["len"]), 2.4, 2.5
        kx, ky = 0.45, 0.30  # зсув глибини
        total_w = L + W * kx + 0.3
        total_h = H + W * ky + 0.2
        s = min(self.width / total_w, self.height / total_h)
        ox = (self.width - (L + W * kx) * s) / 2
        oy = 0.05 * s

        def P(x, y, z=0.0):
            return ox + (x + z * kx) * s, oy + (y + z * ky) * s

        def poly(pts, fill, stroke=None):
            p = cv.beginPath()
            p.moveTo(*pts[0])
            for q in pts[1:]:
                p.lineTo(*q)
            p.close()
            cv.setFillColor(fill)
            if stroke:
                cv.setStrokeColor(stroke)
                cv.setLineWidth(0.4)
                cv.drawPath(p, fill=1, stroke=1)
            else:
                cv.drawPath(p, fill=1, stroke=0)

        base = COLOR_HEX[c["color"]]
        # права торцева стіна
        poly([P(L, 0, 0), P(L, 0, W), P(L, H, W), P(L, H, 0)], _shade(base, 0.7))
        # фасад
        poly([P(0, 0), P(L, 0), P(L, H), P(0, H)], colors.HexColor(base))
        # ребра профнастилу
        cv.setStrokeColor(_shade(base, 0.82))
        cv.setLineWidth(0.5)
        x = 0.2
        while x < L:
            cv.line(*P(x, 0.14), *P(x, H))
            x += 0.2
        # нижня рама
        poly([P(0, 0), P(L, 0), P(L, 0.14), P(0, 0.14)], colors.HexColor("#262A2E"))
        # дах
        poly([P(-0.12, H, -0.12), P(L + 0.12, H, -0.12), P(L + 0.12, H, W + 0.12), P(-0.12, H, W + 0.12)], colors.HexColor("#3A3F45"), colors.HexColor("#2B2F34"))
        # двері
        poly([P(0.4, 0), P(1.3, 0), P(1.3, 2.0), P(0.4, 2.0)], colors.HexColor("#2A2D31"), colors.HexColor("#1C1E20"))
        cv.setFillColor(colors.HexColor("#C9CDD1"))
        cv.rect(*P(1.2, 0.95), 0.05 * s, 0.22 * s, fill=1, stroke=0)
        # вікна на фасаді (як у 3D-моделі)
        n_front = -(-c["win"] // 2)
        z0, z1 = 1.5, (L - 1.8 if c["bath"] else L - 0.4)
        if n_front > 0 and z1 - z0 >= 0.6:
            slot = (z1 - z0) / n_front
            ww = max(0.5, min(1.0, slot - 0.25))
            for i in range(n_front):
                cx = z0 + slot * (i + 0.5)
                poly([P(cx - ww / 2, 0.6), P(cx + ww / 2, 0.6), P(cx + ww / 2, 1.5), P(cx - ww / 2, 1.5)],
                     colors.HexColor("#8DB6CB"), colors.HexColor("#ECEFF1"))


def build_kp(cfg: dict, total: int, contact: str = "") -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title="Комерційна пропозиція", author="gidrok.com.ua")
    st = lambda **k: ParagraphStyle("x", fontName=k.pop("fontName", "DV"), **k)
    h1 = st(fontName="DV-B", fontSize=22, leading=26, textColor=INK)
    meta = st(fontSize=9.5, leading=13, textColor=MUTED)
    h2 = st(fontName="DV-B", fontSize=12, leading=16, textColor=INK, spaceBefore=6, spaceAfter=4)
    cell = st(fontSize=10, leading=14, textColor=INK)
    cellb = st(fontName="DV-B", fontSize=10, leading=14, textColor=INK)
    note = st(fontSize=8.5, leading=12, textColor=MUTED)

    L = cfg["len"]
    flow = [
        Paragraph("gidrok.com.ua", st(fontName="DV-B", fontSize=9, leading=12, textColor=ACCENT)),
        Paragraph("Комерційна пропозиція", h1),
        Paragraph(f"Побутівка {L},0 × 2,4 × 2,5 м · {date.today():%d.%m.%Y}", meta),
        Spacer(1, 8 * mm),
        Drawing(cfg, 174 * mm, 78 * mm),
        Spacer(1, 6 * mm),
        Paragraph("Комплектація", h2),
    ]
    data = [[Paragraph(n, cellb), Paragraph(d, cell)] for n, d in specs(cfg)]
    t = Table(data, colWidths=[42 * mm, 132 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    flow += [t, Spacer(1, 8 * mm)]

    price = Table([[Paragraph("Вартість", st(fontName="DV-B", fontSize=12, leading=16, textColor=colors.white)),
                    Paragraph(f"{fmt(total)} грн", st(fontName="DV-B", fontSize=20, leading=24, textColor=colors.white, alignment=2))]],
                  colWidths=[60 * mm, 114 * mm], hAlign="LEFT")
    price.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), INK), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    flow += [price, Spacer(1, 4 * mm),
             Paragraph("Вартість орієнтовна й залежить від замірів та комплектації. Точний розрахунок надаємо після уточнення деталей.", note)]
    if contact:
        flow += [Spacer(1, 3 * mm), Paragraph(contact, note)]
    doc.build(flow)
    return buf.getvalue()
