"""
Liczenie kalorii i makro przepisu.

AI podaje tylko listę składników z gramaturą (i swoje wartości na 100 g jako zapas).
Samo liczenie robi kod – AI dobrze zna produkty, ale słabo liczy.
Dla popularnych produktów używamy własnej tabeli wartości (na 100 g produktu surowego / suchego).
"""

_PL = str.maketrans("ąćęłńóśźż", "acelnoszz")

# (aliasy, kcal, białko, tłuszcz, węglowodany) – na 100 g produktu surowego / suchego
_TABLE = [
    (["piers z kurczaka", "filet z kurczaka", "filet z piersi kurczaka", "piers kurczaka", "kurczak"], 98, 21.5, 1.3, 0),
    (["mieso mielone wieprzowe", "mielone wieprzowe", "mieso mielone", "mielone"], 263, 16.0, 22.0, 0),
    (["mieso mielone wolowe", "mielone wolowe", "wolowina mielona"], 215, 18.6, 15.0, 0),
    (["schab", "schab wieprzowy"], 174, 21.0, 10.0, 0),
    (["losos", "filet z lososia"], 201, 19.9, 13.6, 0),
    (["losos wedzony"], 162, 21.5, 8.4, 0),
    (["tunczyk", "tunczyk w sosie wlasnym"], 116, 26.0, 1.0, 0),
    (["dorsz", "filet z dorsza"], 78, 17.7, 0.7, 0),
    (["jajko", "jajka", "jaja", "jajo"], 139, 12.5, 9.7, 0.6),
    (["parowki", "parowka"], 260, 12.0, 22.0, 3.0),
    (["kielbasa slaska"], 270, 14.0, 23.0, 2.0),
    (["mleko", "mleko 2", "mleko 2.0"], 51, 3.4, 2.0, 4.9),
    (["mleko 3.2"], 61, 3.2, 3.2, 4.7),
    (["jogurt naturalny"], 60, 4.3, 2.0, 6.2),
    (["kefir"], 51, 3.4, 2.0, 4.7),
    (["maslanka"], 37, 3.4, 0.5, 4.7),
    (["twarog", "twarog poltlusty", "twarozek poltlusty"], 133, 18.7, 4.7, 3.7),
    (["twarog chudy"], 99, 19.8, 0.5, 3.5),
    (["ser zolty", "ser gouda", "gouda"], 356, 25.0, 28.0, 0.1),
    (["ser edam", "edam", "ser zolty edam"], 330, 26.0, 25.0, 0.1),
    (["mozzarella", "ser mozzarella"], 250, 18.0, 19.0, 1.5),
    (["parmezan", "ser parmezan"], 392, 35.8, 25.8, 3.2),
    (["smietana 18", "smietana"], 184, 2.5, 18.0, 3.6),
    (["smietana 12"], 133, 2.7, 12.0, 3.9),
    (["maslo", "maslo extra", "maslo ekstra"], 748, 0.7, 82.5, 0.7),
    (["olej", "olej rzepakowy", "olej roslinny", "olej slonecznikowy", "oliwa", "oliwa z oliwek"], 884, 0, 100.0, 0),
    (["makaron"], 350, 12.5, 1.5, 71.0),
    (["ryz", "ryz bialy"], 350, 7.5, 0.6, 78.0),
    (["kasza gryczana"], 343, 12.6, 3.1, 69.0),
    (["platki owsiane"], 366, 11.9, 7.2, 69.3),
    (["maka pszenna", "maka"], 343, 10.3, 1.1, 73.0),
    (["ziemniaki", "ziemniak"], 77, 1.9, 0.1, 18.3),
    (["cebula"], 30, 1.4, 0.4, 6.9),
    (["czosnek", "zabek czosnku", "zabki czosnku"], 146, 6.4, 0.5, 32.6),
    (["marchew", "marchewka"], 33, 1.0, 0.2, 8.7),
    (["pomidor", "pomidory"], 19, 0.9, 0.2, 3.6),
    (["papryka", "papryka czerwona", "papryka zolta", "papryka zielona"], 31, 1.0, 0.3, 6.0),
    (["cukinia"], 17, 1.2, 0.3, 3.2),
    (["pieczarki", "pieczarka"], 22, 3.1, 0.3, 3.3),
    (["szpinak"], 23, 2.9, 0.4, 3.6),
    (["brokul", "brokuly"], 34, 2.8, 0.4, 6.6),
    (["ogorek", "ogorki"], 15, 0.7, 0.1, 3.6),
    (["kapusta biala", "kapusta"], 25, 1.3, 0.1, 5.8),
    (["fasola czerwona"], 100, 7.0, 0.5, 16.0),
    (["kukurydza"], 86, 2.9, 1.2, 16.0),
    (["passata pomidorowa", "passata"], 30, 1.4, 0.2, 5.5),
    (["tortilla", "tortille", "tortilla pszenna", "tortille pszenne"], 310, 8.5, 7.5, 51.0),
    (["chleb", "chleb pszenny"], 250, 8.0, 1.5, 50.0),
    (["chleb tostowy"], 265, 8.0, 3.5, 49.0),
    (["banan", "banany"], 95, 1.0, 0.3, 23.5),
    (["jablko", "jablka"], 52, 0.3, 0.2, 13.8),
    (["ketchup"], 100, 1.5, 0.2, 24.0),
    (["sos sojowy"], 53, 8.1, 0.6, 4.9),
    (["miod"], 324, 0.3, 0, 80.3),
    (["cukier"], 400, 0, 0, 100.0),
]

# Dodatkowe słowa w nazwie, które nie zmieniają wartości odżywczych
_SAFE_EXTRA = set("""
surowy surowa surowe swiezy swieza swieze mrozony mrozona mrozone czerwony czerwona czerwone zielony zielona
zielone zolty zolta zolte bialy biala biale duzy duza duze maly mala male mlody mloda mlode luz luzem puszka
puszki puszce z konserwowa konserwowy konserwowe basmati jasminowy dlugoziarnisty spaghetti penne fusilli
swiderki kokardki nitki tagliatelle farfalle rurki pszenny pszenna pszenne extra ekstra naturalny naturalna
gouda plastry plasterki starty tarty bez skory kosci filet l m xl odsaczona odsaczony bio eko szt do smazenia
""".split())

# Produkty, o których AI czasem pisze w krokach, a zapomina dopisać do składników
_EXTRA_PRODUCTS = ["kopytka", "pierogi", "gnocchi", "bulka", "bulki", "bulke", "limonka", "limonki", "cytryna",
                   "boczek", "szynka", "kielbasa", "ser", "mozzarella", "parmezan", "jogurt", "maka", "bulka tarta",
                   "kasza", "kuskus", "fasola", "ciecierzyca", "tofu", "awokado", "imbir", "salata", "pomidory"]
_CHEESES = ["ser", "mozzarella", "parmezan", "gouda", "edam", "feta", "cheddar", "twarog"]
_ADJECTIVE_ENDINGS = ("owy", "owym", "owa", "owej", "owe", "owego", "owych", "owymi", "owa")
# "mięso", "mielone", "filet" to ogólne słowa (np. "smaż, aż mięso się zrumieni" przy piersi z kurczaka)
_IGNORED_IN_STEPS = {"olej", "oliwa", "sol", "pieprz", "woda", "cukier", "sos", "papryka", "mieso", "mielone", "filet"}
# Te produkty można zrobić samemu z mąki (np. kopytka z ziemniaków i mąki) – wtedy nie są "zapomniane"
_HOMEMADE_FROM_FLOUR = {"kopytka", "pierogi", "gnocchi"}
# Słowa z kroków, które tylko wyglądają jak produkty ("piecz" ≠ pieczarki, "serwuj" ≠ ser)
_NOT_PRODUCTS = ("serw", "piecze", "pieczo", "salatk")


def _stem(word: str) -> str:
    return word[:max(3, min(5, len(word) - 1))]


def _same_root(a: str, b: str) -> bool:
    """Czy dwa słowa to odmiany tego samego (brokuł/brokuły, ryż/ryżu), ale nie pieczarki/pieczenia."""
    def usable(w):
        return len(w) - 1 if len(w) > 3 else len(w)
    if len(a) < 3 or len(b) < 3 or a.startswith("makar") != b.startswith("makar"):
        return False  # "mąka" i "makaron" to różne produkty
    floor = 3 if min(len(a), len(b)) == 3 else 4  # "masa" to nie "masło"
    n = max(floor, min(6, usable(a), usable(b)))
    return a[:n] == b[:n]


def unlisted_products(ingredient_names: list, steps_text: str) -> list:
    """Produkty, które pojawiają się w krokach przepisu, a nie ma ich na liście składników."""
    listed = [w for n in ingredient_names for w in _key_words(n)]
    if any(_same_root(w, c) for w in listed for c in _CHEESES):
        listed.append("ser")  # "posyp serem", gdy na liście jest np. mozzarella
    flour_listed = any(_same_root(w, "maka") and not w.startswith("makar") for w in listed)
    # Dłuższe nazwy najpierw, żeby "makaron" nie został uznany za "mąkę"
    known = sorted(({a[0] for a, _ in _ALIASES} | {p.split()[0] for p in _EXTRA_PRODUCTS}) - _IGNORED_IN_STEPS,
                   key=len, reverse=True)
    found = []
    for w in _key_words(steps_text):
        if w.endswith(_ADJECTIVE_ENDINGS) or w.startswith(_NOT_PRODUCTS) or w in ("piec", "piecz"):
            continue  # "sos pomidorowy" – przymiotnik; "serwuj", "piecz", "sałatka" – nie produkty
        product = next((k for k in known if _same_root(w, k)), None)
        if not product or any(_same_root(product, f) for f in found) or any(_same_root(w, l) for l in listed):
            continue
        if flour_listed and product in _HOMEMADE_FROM_FLOUR:
            continue
        found.append(product)
    return found

_ALIASES = sorted(((a.split(), vals) for aliases, *vals in _TABLE for a in aliases), key=lambda x: -len(x[0]))


def _key_words(name: str) -> list:
    text = (name or "").lower().translate(_PL).replace(",", ".").replace("%", " ")
    text = "".join(c if (c.isalnum() or c in ". ") else " " for c in text)
    return [w.strip(".") for w in text.split() if w.strip(".")]


def lookup(name: str):
    """Zwraca (kcal, białko, tłuszcz, węgle) na 100 g z tabeli albo None, jeśli produktu nie znamy."""
    words = _key_words(name)
    for alias, vals in _ALIASES:
        if words[:len(alias)] == alias and all(w in _SAFE_EXTRA for w in words[len(alias):]):
            return tuple(vals)
    return None


def _num(x):
    try:
        v = float(str(x).replace(",", "."))
        return v if v == v and v >= 0 else None  # odrzuca NaN i ujemne
    except (TypeError, ValueError):
        return None


def _ai_values(per_100g):
    """Wartości od AI – sprawdzamy, czy mają sens (białko+tłuszcz+węgle ≤ 100 g, kcal zgodne z makro)."""
    if not isinstance(per_100g, dict):
        return None
    p, f, c = (_num(per_100g.get(k)) for k in ("protein", "fat", "carbs"))
    kcal = _num(per_100g.get("kcal"))
    if None in (p, f, c) or p + f + c > 101:
        return None
    atwater = 4 * p + 4 * c + 9 * f
    if kcal is None or kcal > 900 or abs(kcal - atwater) > max(15, 0.25 * atwater):
        kcal = atwater
    return kcal, p, f, c


# W tabeli makaron, ryż i kasza są SUCHE. Zjedzony posiłek to zwykle porcja ugotowana (~2,5× lżejsza kalorycznie),
# więc przy wpisach z zakładki Makro bierzemy dla nich wartości od AI, które zna postać produktu.
_DRY_STAPLES = ("makaron", "ryz", "kasza", "platki")


def totals(ingredients: list, eaten_meal: bool = False):
    """Suma (kcal, białko, tłuszcz, węgle) wszystkich składników – bez dzielenia na porcje."""
    total = [0.0, 0.0, 0.0, 0.0]
    for ing in ingredients:
        grams = _num(ing.get("grams")) or 0
        words = _key_words(ing.get("name", ""))
        use_table = not (eaten_meal and words and words[0] in _DRY_STAPLES and not any(w.startswith("such") for w in words))
        vals = (lookup(ing.get("name", "")) if use_table else None) or _ai_values(ing.get("per_100g"))
        if vals is None or grams <= 0:
            continue
        for k in range(4):
            total[k] += vals[k] * grams / 100
    return tuple(total)


def compute(ingredients: list, servings: int) -> dict:
    """Sumuje kalorie i makro wszystkich składników i dzieli przez liczbę porcji."""
    total = [0.0, 0.0, 0.0, 0.0]
    breakdown = []
    for ing in ingredients:
        grams = _num(ing.get("grams")) or 0
        vals = lookup(ing.get("name", ""))
        source = "tabela"
        if vals is None:
            vals = _ai_values(ing.get("per_100g"))
            source = "AI"
        if vals is None or grams <= 0:
            breakdown.append({"name": ing.get("name"), "grams": grams, "kcal": 0, "source": "brak"})
            continue
        for k in range(4):
            total[k] += vals[k] * grams / 100
        breakdown.append({"name": ing.get("name"), "grams": grams, "kcal": round(vals[0] * grams / 100), "source": source})
    servings = max(1, servings)
    kcal, p, f, c = (t / servings for t in total)
    per_portion = int(round(kcal / 10) * 10)
    whole = int(round(total[0] / 10) * 10)
    if servings > 1:
        calories = f"ok. {per_portion} kcal / porcja · całość {whole} kcal"
    else:
        calories = f"ok. {per_portion} kcal (całe danie = 1 porcja)"
    return {
        "calories": calories,
        "macros": f"B: {round(p)}g | T: {round(f)}g | W: {round(c)}g",
        "kcal_per_serving": round(kcal),
        "breakdown": breakdown,
    }
