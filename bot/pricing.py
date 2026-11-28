"""Розрахунок вартості побутівки (UAH). Тримати синхронно з блоком PRICING у webapp/index.html."""

MARGIN = 0.25

COLORS = [
    "Синій, RAL 5005",
    "Зелений, RAL 6005",
    "Коричневий, RAL 8017",
    "Сірий, RAL 7024",
    "Червоний, RAL 3005",
]


def _round100(x: float) -> int:
    # як Math.round(x / 100) * 100 в JS (половинки вгору)
    import math
    return int(math.floor(x / 100 + 0.5) * 100)


def clean(cfg: dict) -> dict:
    """Приводить конфіг із Mini App до допустимих значень."""
    length = min(9, max(3, int(cfg.get("len", 6))))
    return {
        "len": length,
        "win": min(4, max(0, int(cfg.get("win", 2)))),
        "color": min(len(COLORS) - 1, max(0, int(cfg.get("color", 0)))),
        "ins": bool(cfg.get("ins", True)),
        "elec": bool(cfg.get("elec", True)),
        "bath": bool(cfg.get("bath", False)) and length >= 4,
    }


def quote(cfg: dict):
    c = clean(cfg)
    L, win = c["len"], c["win"]
    k = L / 6
    cats = []
    frame = 2454.7 * L + 1400 + 1143.5 * L + 1000 * k
    clad = 3403.3 * L + 1000 + 416.7 * L + 1200 * k + 1500 * k
    osb = 3028.3 * L
    insul = 1314.8 * L + 203.7 * L
    doors_win = 7200 + 3900 * win
    el = 2000 * k
    work = 3000 * L + 13000 + (2500 if c["bath"] else 0)
    cats.append(("Каркас (металевий профіль і брус)", frame))
    cats.append(("Зовнішня обшивка та покрівля", clad))
    cats.append(("Внутрішня обшивка (OSB)", osb))
    if c["ins"]:
        cats.append(("Утеплення та пароізоляція", insul))
    cats.append((f"Двері і вікна ({win})" if win else "Двері", doors_win))
    if c["elec"]:
        cats.append(("Електрика", el))
    if c["bath"]:
        cats.append(("Санвузол", 4300))
    cats.append(("Виготовлення та монтаж", work))
    rows = [(name, _round100(v * (1 + MARGIN))) for name, v in cats]
    total = sum(p for _, p in rows)
    return c, rows, total


def fmt(n: float) -> str:
    return f"{round(n):,}".replace(",", " ")


COLOR_HEX = ["#2F5D8A", "#2E5E45", "#6B4636", "#5C6166", "#8A2F3A"]


def specs(c: dict):
    """Опис комплектації для клієнта (без сум). Тримати синхронно з SPECS у webapp/index.html."""
    rows = [
        ("Каркас", "Сталева профільна труба (60×30, 40×40, 40×20, 20×20 мм), стійки з кроком 750 мм, підлога на дерев'яних лагах"),
        ("Зовнішня обшивка", "Профнастил, колір: " + COLORS[c["color"]]),
        ("Покрівля", "Профнастил"),
        ("Внутрішня обшивка", "Плити OSB"),
    ]
    if c["ins"]:
        rows.append(("Утеплення", "Мінеральна вата, пароізоляційна плівка"))
    rows.append(("Двері та вікна", "Вхідні двері" + (f", вікон: {c['win']}" if c["win"] else "")))
    if c["elec"]:
        rows.append(("Електрика", "Електропроводка"))
    if c["bath"]:
        rows.append(("Санвузол", "Окрема секція 1,5 м: перегородка, двері МДФ, стіни ПВХ-панелі по OSB"))
    return rows
