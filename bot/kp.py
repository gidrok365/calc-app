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

from xml.sax.saxutils import escape

from docs import fop, header
from pricing import COL, col_hex, dims, fmt, specs, slots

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
        import math
        c, cv = self.cfg, self.canv
        L, W, Y0, WH = float(c["L"]), float(c.get("W", 2.4)), 0.15, (2.35 if c["r"] == "flat" else 2.4)
        TOP = Y0 + WH
        kx, ky = 0.45, 0.30
        th = math.tan(math.radians(20))
        roof_h = 0 if c["r"] == "flat" else 1.5 * th + 0.1
        total_w = L + 0.6 + W * kx
        total_h = TOP + roof_h + W * ky + 0.2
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

        base = col_hex(c)
        # ціла схема в координатах: x вздовж довжини, y висота, z глибина (0 = фасад)
        # права торцева стіна
        poly([P(L, 0, 0), P(L, 0, W), P(L, TOP - (0.1 if c["r"] == "flat" else 0), W), P(L, TOP, 0)], _shade(base, 0.7))
        # фасад
        poly([P(0, 0), P(L, 0), P(L, TOP), P(0, TOP)], colors.HexColor(base))
        # фактура зовнішньої обшивки
        cv.setStrokeColor(_shade(base, 0.82))
        cv.setLineWidth(0.5)
        if c["e"] == "prof":
            x = 0.115
            while x < L:
                cv.line(*P(x, Y0), *P(x, TOP))
                x += 0.115 * 2
        else:
            step = 0.3 if c["e"] == "siding" else 0.21
            y = Y0 + step
            while y < TOP:
                cv.line(*P(0, y), *P(L, y))
                y += step
        # нижня рама
        poly([P(0, 0), P(L, 0), P(L, Y0), P(0, Y0)], colors.HexColor("#262A2E"))
        # дах
        dark = colors.HexColor("#3A3F45")
        edge = colors.HexColor("#2B2F34")
        lt = colors.HexColor("#8A9096")
        if c["r"] == "flat":
            poly([P(-0.12, TOP, -0.12), P(L + 0.12, TOP, -0.12), P(L + 0.12, TOP - 0.1, W + 0.12), P(-0.12, TOP - 0.1, W + 0.12)], dark if c["rm"] != "tile" else lt, edge)
        else:
            hw = 1.5
            h = hw * th
            eY = TOP - (hw - 1.2) * th
            rY = eY + h
            zm = W / 2  # коник по центру глибини
            xe = L + 0.2 if c["r"] == "gable" else L + 0.3
            xs = -0.2 if c["r"] == "gable" else -0.3
            zf, zb = W / 2 + hw, W / 2 - hw  # фасадний і задній звіси
            # правий фронтон / схил
            if c["r"] == "gable":
                poly([P(L, TOP, 0), P(L, TOP, W), P(L, TOP + 1.2 * th, zm)], _shade(base, 0.7))
                poly([P(xs, eY, zb), P(xs, rY, zm), P(xe, rY, zm), P(xe, eY, zb)], _shade("#6b7078", 0.9), edge)
                poly([P(xs, eY, zf), P(xe, eY, zf), P(xe, rY, zm), P(xs, rY, zm)], lt, edge)
            else:
                rl = max(.2, (L - 2.4) / 2)
                cx0, cx1 = L / 2 - rl, L / 2 + rl
                poly([P(xs, eY, zb), P(cx0, rY, zm), P(cx1, rY, zm), P(xe, eY, zb)], _shade("#6b7078", 0.9), edge)
                poly([P(xe, eY, zf), P(xe, eY, zb), P(cx1, rY, zm)], _shade("#7a7f86", 0.9), edge)
                poly([P(xs, eY, zf), P(xe, eY, zf), P(cx1, rY, zm), P(cx0, rY, zm)], lt, edge)
                poly([P(xs, eY, zf), P(cx0, rY, zm), P(xs, eY, zb)], lt, edge)
        # двері по центру фасаду
        dx = L / 2
        poly([P(dx - .45, Y0), P(dx + .45, Y0), P(dx + .45, 2.05), P(dx - .45, 2.05)], colors.HexColor("#2A2D31"), colors.HexColor("#1C1E20"))
        cv.setFillColor(colors.HexColor("#C9CDD1"))
        cv.rect(*P(dx + .33, 1.0), 0.04 * s, 0.2 * s, fill=1, stroke=0)
        # вікна на фасаді
        room0 = 1.5 if c["bath"] else 0.0
        roomW = L - room0
        for side, k in slots(c):
            if side != "f":
                continue
            cx = room0 + roomW * k
            poly([P(cx - .45, Y0 + .8), P(cx + .45, Y0 + .8), P(cx + .45, Y0 + 1.8), P(cx - .45, Y0 + 1.8)],
                 colors.HexColor("#8DB6CB"), colors.HexColor("#87532D" if c["e"] == "siding" and c.get("wc") == "wood" else "#ECEFF1"))


def build_kp(cfg: dict, total: int, contact: str = "", client: dict | None = None, no: str = "",
             delivery: str = "самовивіз") -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=12 * mm, bottomMargin=10 * mm,
                            title="Комерційна пропозиція", author=fop()["name"])
    st = lambda **k: ParagraphStyle("x", fontName=k.pop("fontName", "DV"), **k)
    h1 = st(fontName="DV-B", fontSize=22, leading=26, textColor=INK)
    meta = st(fontSize=9.5, leading=13, textColor=MUTED)
    h2 = st(fontName="DV-B", fontSize=12, leading=16, textColor=INK, spaceBefore=6, spaceAfter=4)
    cell = st(fontSize=10, leading=14, textColor=INK)
    cellb = st(fontName="DV-B", fontSize=10, leading=14, textColor=INK)
    note = st(fontSize=8.5, leading=12, textColor=MUTED)

    L = cfg["L"]
    client = client or {}
    who_line = " · ".join(x for x in (client.get("name"), client.get("phone"), client.get("city") and "доставка: " + client["city"]) if x)
    flow = header() + [
        Paragraph("Комерційна пропозиція", h1),
        Paragraph(f"{no + ' · ' if no else ''}Побутівка {dims(cfg)} · {date.today():%d.%m.%Y}", meta),
    ]
    if who_line:
        flow.append(Paragraph(who_line, meta))
    flow += [
        Spacer(1, 5 * mm),
        Drawing(cfg, 174 * mm, 44 * mm),
        Spacer(1, 4 * mm),
        Paragraph("Комплектація", h2),
    ]
    data = [[Paragraph(n, cellb), Paragraph(d, cell)] for n, d in specs(cfg)]
    t = Table(data, colWidths=[42 * mm, 132 * mm], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    flow += [t, Spacer(1, 6 * mm)]

    price = Table([[Paragraph("Вартість", st(fontName="DV-B", fontSize=12, leading=16, textColor=colors.white)),
                    Paragraph(f"{fmt(total)} грн", st(fontName="DV-B", fontSize=20, leading=24, textColor=colors.white, alignment=2))]],
                  colWidths=[60 * mm, 114 * mm], hAlign="LEFT")
    price.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), INK), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    flow += [price, Spacer(1, 4 * mm),
             Paragraph(f"Доставка: {escape(delivery)}. " + ("Ціна без доставки, остаточну" if delivery == "самовивіз"
                       else "Остаточну") + " вартість підтверджує менеджер.", note)]
    if contact:
        flow += [Spacer(1, 3 * mm), Paragraph(contact, note)]
    doc.build(flow)
    return buf.getvalue()
