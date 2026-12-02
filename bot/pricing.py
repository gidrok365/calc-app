"""Ціни продажу та опис комплектації. Тримати синхронно з блоком PRICING у index.html."""

P = {
    "base": {4: 137500, 5: 154000, 6: 170500},
    # компактні 3 м: у базі 1 вікно, профнастил, односхилий дах, OSB
    "mini": {1.5: 95000, 2.0: 101000},
    "win": 5500,
    "fin": {"walls": {4: 17000, 5: 18500, 6: 20500}, "full": {4: 19500, 5: 21500, 6: 23000}},
    "part": {"osb": 15500, "ldsp": 17500},
    "bath": 58500,
    "lino": 1200,
    "roof": {
        "gable": {"prof": {4: 15900, 5: 18800, 6: 21400}, "tile": {4: 16600, 5: 19700, 6: 22500}},
        "hip": {4: 19900, 5: 23100, 6: 26700},
    },
    "ext": {"siding": {4: 17000, 5: 19400, 6: 22000}, "panel": {4: 18700, 5: 21500, 6: 24300}},
}
RF = {"flat": "Односхилий", "gable": "Двосхилий", "hip": "Чотирисхилий"}
EXT = {"prof": "Профнастил С10", "siding": "Металосайдинг під брус", "panel": "Стінові фасадні панелі"}
FIN = {
    "osb": "OSB на стінах і стелі",
    "walls": "Стіни ЛДСП дуб Сонома, стеля OSB + ПВХ-панелі",
    "full": "Стіни ЛДСП дуб Сонома, стеля біла",
}
COL = [
    ("#45322e", "Коричневий RAL 8017"),
    ("#474a51", "Графіт RAL 7024"),
    ("#2f4538", "Зелений RAL 6005"),
    ("#1e2d6b", "Синій RAL 5005"),
    ("#7a1f22", "Вишня RAL 3005"),
]


def col_name(c: dict) -> str:
    """Назва кольору; сайдинг під брус — тільки колір дерева."""
    return "під дерево (золотий дуб)" if c.get("e") == "siding" else COL[c["c"]][1]


def col_hex(c: dict) -> str:
    return "#b07a45" if c.get("e") == "siding" else COL[c["c"]][0]


def fmt(n: int) -> str:
    return f"{int(n):,}".replace(",", " ")


def fa(x: float) -> str:
    return str(x).replace(".", ",")


def width(c: dict) -> float:
    return float(c.get("W", 2.4))


def dims(c: dict) -> str:
    return f"{c['L']},0 × {fa(width(c))} м"


def area(c: dict) -> float:
    return round(c["L"] * width(c), 1)


def max_p(c: dict) -> int:
    if c["L"] == 3:
        return 0
    if c["bath"]:
        return 1 if c["L"] == 6 else 0
    return 1 if c["L"] == 4 else 2


def clean(raw) -> dict:
    """Приводить конфіг від клієнта до допустимого вигляду."""
    raw = raw if isinstance(raw, dict) else {}
    if isinstance(raw.get("cfg"), dict):
        raw = raw["cfg"]

    def pick(key, allowed, default):
        v = raw.get(key, default)
        return v if v in allowed else default

    def num(key, lo, hi, default):
        try:
            v = int(raw.get(key, default))
        except (TypeError, ValueError):
            v = default
        return max(lo, min(hi, v))

    c = {
        "L": pick("L", (3, 4, 5, 6), 6),
        "w": num("w", 1, 4, 2),
        "p": num("p", 0, 2, 0),
        "fin": pick("fin", tuple(FIN), "osb"),
        "lino": bool(raw.get("lino", False)),
        "bath": bool(raw.get("bath", False)),
        "c": num("c", 0, len(COL) - 1, 1),
        "r": pick("r", tuple(RF), "gable"),
        "rm": pick("rm", ("prof", "tile"), "tile"),
        "e": pick("e", tuple(EXT), "prof"),
        "wc": pick("wc", ("white", "wood"), "white"),
    }
    try:
        W = float(raw.get("W", 2.4))
    except (TypeError, ValueError):
        W = 2.4
    if c["L"] == 3:
        # компактні: тільки базова комплектація
        c.update(W=W if W in (1.5, 2.0) else 2.0, w=min(c["w"], 2), r="flat", rm="prof", e="prof",
                 fin="osb", bath=False, p=0, wc="white")
    else:
        c["W"] = 2.4
    if c["r"] == "hip":
        c["rm"] = "tile"
    if c["e"] != "siding":
        c["wc"] = "white"
    c["p"] = min(c["p"], max_p(c))
    return c


def calc(c: dict) -> int:
    L = c["L"]
    if L == 3:
        t = P["mini"][width(c)] + (c["w"] - 1) * P["win"]
        if c["lino"]:
            t += round(area(c) * P["lino"])
        return t
    t = P["base"][L] + (c["w"] - 2) * P["win"]
    if c["r"] == "gable":
        t += P["roof"]["gable"][c["rm"]][L]
    if c["r"] == "hip":
        t += P["roof"]["hip"][L]
    if c["e"] != "prof":
        t += P["ext"][c["e"]][L]
    if c["e"] == "siding" and c.get("wc") == "wood":
        t += 1500
    if c["fin"] != "osb":
        t += P["fin"][c["fin"]][L]
    if c["bath"]:
        t += P["bath"]
    if c["p"] > 0:
        t += c["p"] * (P["part"]["osb"] if c["fin"] == "osb" else P["part"]["ldsp"])
    if c["lino"]:
        t += round(area(c) * P["lino"])
    return t


def specs(c: dict) -> list[tuple[str, str]]:
    r = []
    r.append(("Розмір", f"{dims(c)}, площа {fa(area(c))} м²"))
    r.append(("Каркас", "Сталева профільна труба (60×30, 40×40, 40×20, 20×20 мм), стійки з кроком 750 мм, підлога на дерев'яних лагах"))
    r.append(("Зовнішня обшивка", EXT[c["e"]] + ", колір: " + col_name(c)
              + ("" if c["e"] == "prof" else ". Підсилений каркас (стійки 40×20 удвічі частіше), обрамлення кутів і прорізів")))
    if c["r"] == "flat":
        roof = ("Односхила, " + ("темна металочерепиця" if c["rm"] == "tile" else "профнастил ПК-20")
                + "; фасад 2,5 м, задня стіна 2,4 м, скат назад")
    elif c["r"] == "gable":
        roof = ("Двосхила, " + ("металочерепиця" if c["rm"] == "tile" else "профнастил ПК-20")
                + ": ферми з труби 40×20 з горизонтальною затяжкою (стеля всередині рівна), обрешітка, покриття, коньковi та торцеві планки")
    else:
        roof = "Чотирисхила, металочерепиця: ферми з труби 40×20 з горизонтальною затяжкою (стеля всередині рівна), обрешітка, покриття, коньковi планки та крапельники"
    r.append(("Покрівля", roof))
    r.append(("Внутрішнє оздоблення", FIN[c["fin"]]))
    r.append(("Утеплення", "Мінеральна вата, пароізоляційна плівка"))
    r.append(("Двері та вікна", f"Вхідні двері, вікна 90×100: {c['w']} шт.; рами "
              + ("під дерево (+1 500 грн)" if c["e"] == "siding" and c.get("wc") == "wood" else "білі")))
    r.append(("Електрика", "Електропроводка"))
    if c["bath"]:
        r.append(("Санвузол 1,5 м", "Окрема секція: перегородка з дверима МДФ, ПВХ-панелі на стінах і стелі, душовий піддон зі шторкою та карнизом, унітаз-компакт, раковина на п'єдесталі, змішувачі для душу й раковини, сифони, розводка труб і каналізація, вікно 50×50, світильник"))
    if c["p"] > 0:
        r.append(("Перегородки", f"{c['p']} шт.: перегородка з дверима та світильником"))
    if c["lino"]:
        r.append(("Лінолеум", f"З плінтусом і укладанням, {fa(area(c))} м²"))
    return r


def slots(c: dict) -> list[tuple[str, float]]:
    if c["L"] == 3:  # спереду тільки двері, вікна на задній стіні
        return [("b", .5)] if c["w"] == 1 else [("b", .25), ("b", .75)]
    if c["bath"]:
        sl = [("f", .75), ("b", .3), ("b", .75), ("b", .5)]
    else:
        sl = [("f", .25), ("f", .75), ("b", .5), ("b", .25)]
    sl = sl[: c["w"]]
    if not c["bath"] and c["w"] == 4:
        sl = [("f", .25), ("f", .75), ("b", .25), ("b", .75)]
    return sl
