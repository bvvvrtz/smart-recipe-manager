import os
import json
import random
import re
from datetime import datetime
from openai import OpenAI
from app.services import nutrition

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=OPENAI_API_KEY)

# Model do skanowania zdjęć – mocniejszy niż do przepisów, bo lepiej widzi drobne produkty i napisy.
# Powrót do tańszego: wpisz tu "gpt-4o-mini".
SCAN_MODEL = "gpt-4o"

# Jednostki ilości: (jednostka bazowa, mnożnik)
_QTY_UNITS = {
    "g": ("g", 1), "kg": ("g", 1000),
    "ml": ("ml", 1), "l": ("ml", 1000),
    "szt": ("szt", 1), "szt.": ("szt", 1), "sztuka": ("szt", 1), "sztuki": ("szt", 1), "sztuk": ("szt", 1),
}
_QTY_PATTERN = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*([a-ząćęłńóśźż.]+)\s*$", re.IGNORECASE)


def _parse_qty(text: str):
    """Np. '1,5 L' -> (1500.0, 'ml'); None, jeśli ilości nie da się odczytać."""
    m = _QTY_PATTERN.match(text or "")
    if not m or m.group(2).lower() not in _QTY_UNITS:
        return None
    base, mult = _QTY_UNITS[m.group(2).lower()]
    return float(m.group(1).replace(",", ".")) * mult, base


def _format_qty(amount: float, base: str) -> str:
    def num(x):
        return f"{round(x, 2):g}".replace(".", ",")
    if base == "ml":
        return f"{num(amount / 1000)} L" if amount >= 1000 else f"{num(amount)} ml"
    if base == "g":
        return f"{num(amount / 1000)} kg" if amount >= 1000 else f"{num(amount)} g"
    return f"{num(amount)} szt."


def _merge_duplicates(items: list) -> list:
    """Łączy ten sam produkt wypisany kilka razy (np. 2× "Sok pomarańczowy 1 L" -> "2 L")."""
    merged = []
    for item in items:
        key = " ".join(item["name"].lower().split())
        qty = _parse_qty(item["quantity"])
        twin = next((m for m in merged if m["_key"] == key), None)
        if twin and qty and twin["_qty"] and qty[1] == twin["_qty"][1]:
            total = twin["_qty"][0] + qty[0]
            twin["_qty"] = (total, qty[1])
            twin["quantity"] = _format_qty(total, qty[1])
            twin["days_left"] = min(twin["days_left"], item["days_left"])
            continue
        merged.append(dict(item, _key=key, _qty=qty))
    return [{k: v for k, v in m.items() if not k.startswith("_")} for m in merged]


def analyze_image_for_ingredients(image_base64: str):
    """
    Rozpoznaje produkty spożywcze na zdjęciu lodówki lub paragonu.
    Zwraca listę produktów (pustą, jeśli na zdjęciu nie ma jedzenia)
    albo None, jeśli nie udało się odczytać zdjęcia (błąd AI / połączenia).
    """
    prompt = """
    Przeanalizuj to zdjęcie: lodówki, półki z jedzeniem albo paragonu ze sklepu.
    Wypisz produkty SPOŻYWCZE (jedzenie i napoje), które użytkownik ma lub kupił.

    ZASADY:
    1. Pomijaj wszystko, co nie jest jedzeniem ani napojem: chemię (płyny, proszki, środki czystości),
       kosmetyki, papier toaletowy, ręczniki papierowe, torby/reklamówki, kaucje za butelki, baterie,
       artykuły domowe, rabaty, sumy i inne linie techniczne paragonu.
    2. Rozwijaj skróty z paragonów do pełnych polskich nazw, np. "MLK" = mleko, "JOG NAT" = jogurt naturalny,
       "NGAZ" = niegazowana, "GAZ" = gazowana, "PLAST" = plastry, "LUZ" = na wagę, "KONS" = konserwowa,
       "POM" = pomidorowy (gdy produkt jest warzywny/przetwór) lub pomarańczowy (gdy to sok owocowy).
       Uważaj na przeczenia: "NGAZ"/"NIEGAZ" to NIEgazowana.
    3. W "name" podawaj samą nazwę produktu BEZ wagi, objętości i liczby sztuk
       (np. "Mleko 3,2%", "Pierś z kurczaka", "Ser gouda w plastrach"). Waga/objętość idzie do "quantity".
       "quantity" ZAWSZE jako konkretna liczba + jednostka: "g", "kg", "ml", "L" albo "szt.".
       - Produkty w opakowaniach: odczytaj wagę/objętość z etykiety lub paragonu; jeśli jej nie widać,
         oszacuj typowy rozmiar opakowania (np. mleko 1 L, jogurt 150 g, masło 200 g, ser w plastrach 150 g,
         sok 1 L, szpinak 150 g, pomidorki koktajlowe 250 g, jajka 10 szt.).
       - Owoce i warzywa luzem: policz sztuki ("3 szt."); drobne (winogrona, maliny) podaj w gramach.
       - NIGDY nie pisz "opakowanie", "butelka", "karton", "słoik", "miska", "kilka" ani jednostek
         amerykańskich – galony, uncje i funty przelicz (1 galon = 3,8 L, 1 lb = 450 g, 1 oz = 28 g).
    4. Jeśli ten sam produkt występuje kilka razy, połącz go w jedną pozycję i zsumuj ilość
       (np. dwa razy "Mleko 2% 1L" -> name "Mleko 2%", quantity "2 L").
    5. "days_left" to realistyczny czas przydatności PO OTWARCIU/ZAKUPIE w lodówce (liczba całkowita):
       świeże mięso i ryby 2-3, wędliny 5-7, mleko i nabiał 5-7, jajka 14-21, warzywa i owoce 5-10,
       produkty suche (makaron, ryż, kasze, mąka, konserwy) 60-180.
    6. Jeśli na zdjęciu nie ma żadnych produktów spożywczych, zwróć pustą listę.

    Zwróć WYŁĄCZNIE obiekt JSON w tej strukturze:
    {"items": [{"name": "Mleko 3,2%", "quantity": "1 L", "days_left": 6}]}
    """

    try:
        response = client.chat.completions.create(
            model=SCAN_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            # "high" = AI widzi zdjęcie w pełnej rozdzielczości (ważne przy drobnym druku paragonu)
                            "image_url": {"url": f"data:image/jpeg;base64,{image_base64}", "detail": "high"}
                        }
                    ]
                }
            ],
            # Wymusza poprawny JSON – odpowiedź nie "rozsypie się" przy długiej liście
            response_format={"type": "json_object"},
            # Zapas na duże zakupy (ok. 100+ produktów); wcześniej 1000 ucinało listę przy ~30 pozycjach
            max_tokens=4000,
            temperature=0.2
        )
        choice = response.choices[0]
        if choice.finish_reason == "length":
            print("[scan] Odpowiedź AI ucięta (limit długości)")
            return None

        data = json.loads(choice.message.content)
        raw_items = data.get("items", []) if isinstance(data, dict) else data

        items = []
        for raw in raw_items:
            if not isinstance(raw, dict) or not str(raw.get("name", "")).strip():
                continue
            try:
                days = int(raw.get("days_left", 5))
            except (TypeError, ValueError):
                days = 5
            items.append({
                "name": str(raw["name"]).strip(),
                "quantity": str(raw.get("quantity") or "1 szt.").strip(),
                "days_left": max(1, min(days, 365)),
            })
        return _merge_duplicates(items)
    except Exception as e:
        print(f"[scan] Błąd analizy zdjęcia: {e}")
        return None

# Opis każdego stylu posiłku – AI dostaje konkretne wskazówki, a nie samą nazwę
STYLE_GUIDES = [
    ("meksyka", "Kuchnia meksykańska",
     "Dania typu tacos, burrito, quesadilla, fajitas, chili con carne, nachos. Typowe smaki: papryka, fasola, "
     "kukurydza, pomidory, cebula, czosnek, limonka, kumin, chili, ostra papryka. Tortille, jeśli są. "
     "Nie rób europejskich sosów śmietanowych."),
    ("włosk", "Kuchnia włoska",
     "Dania typu makaron z sosem (pomodoro, aglio e olio, carbonara, bolognese), risotto, frittata, gnocchi, "
     "zapiekanka typu lasagne, pizza na szybko. Smaki: pomidory, czosnek, oliwa, bazylia, oregano, parmezan, mozzarella."),
    ("polski", "Tradycyjny polski obiad",
     "Domowy polski obiad: np. kotlety, gulasz, pulpety w sosie, placki ziemniaczane, kopytka, leniwe, pierogi, "
     "zupa (pomidorowa, ogórkowa, krem), ziemniaki/kasza + mięso + surówka. Smaki: koperek, majeranek, cebula, "
     "śmietana, ziemniaki, kapusta, buraki."),
    ("azjat", "Kuchnia azjatycka",
     "Dania typu stir-fry z woka, smażony ryż, makaron azjatycki, curry, teriyaki, kurczak słodko-kwaśny. "
     "Smaki: sos sojowy, czosnek, imbir, chili, sezam, miód, limonka. Baza: ryż lub makaron. "
     "NIE używaj sosów śmietanowych, sera żółtego ani twarogu – to nie pasuje do kuchni azjatyckiej."),
    ("comfort", "Comfort food / domowy fast food",
     "Sycące, „grzeszne” danie typu domowy fast food: burger, zapiekanka z serem, quesadilla, hot-dog, pizza na tortilli, "
     "makaron z serem (mac & cheese), frytki/talarki z piekarnika, tosty zapiekane, nuggetsy. Ma być pysznie, nie dietetycznie."),
]
DEFAULT_STYLE = ("Dowolny",
                 "Dowolna kuchnia. Wybierz najlepsze i najbardziej sensowne danie, jakie da się zrobić z tych produktów.")

BASIC_PANTRY = {"sol", "pieprz", "olej", "oliwa", "woda"}
_PL = str.maketrans("ąćęłńóśźż", "acelnoszz")


def _norm_words(text: str) -> list:
    text = (text or "").lower().translate(_PL)
    return [w for w in "".join(c if c.isalnum() else " " for c in text).split() if not w.isdigit()]


def _stem(word: str) -> str:
    return word[:max(3, min(5, len(word) - 1))]


def _same_product(a: str, b: str) -> bool:
    """Czy 'Ryż' i 'Ryż basmati' to ten sam produkt (ale 'Ser parmezan' i 'Ser gouda' już nie)."""
    wa, wb = _norm_words(a), _norm_words(b)
    if not wa or not wb or _stem(wa[0]) != _stem(wb[0]):
        return False
    if len(wa) > 1 and len(wb) > 1:
        return _stem(wa[1]) == _stem(wb[1])
    return True


def _clean_missing(missing, ingredients) -> list:
    """Usuwa z listy zakupów to, co już jest w lodówce, oraz podstawy (sól, pieprz, olej...)."""
    result = []
    for m in missing if isinstance(missing, list) else []:
        name = str(m).strip()
        words = _norm_words(name)
        if not words or words[0] in BASIC_PANTRY or "przypraw" in words[0]:
            continue
        if any(_same_product(name, i["name"]) for i in ingredients):
            continue
        if any(_same_product(name, r) for r in result):
            continue
        result.append(name)
    return result[:6]


def _pick_style(style: str):
    low = (style or "").lower()
    for key, name, guide in STYLE_GUIDES:
        if key in low:
            return name, guide
    return DEFAULT_STYLE


_STEP_NUMBER = re.compile(r"^\s*\d+[.)]\s*")
_TORTILLA_DISHES = ("burrito", "taco", "quesadill", "fajit", "wrap", "enchilad")
# Drobne dodatki (przyprawy, zioła, ząbek czosnku) nie trafiają na listę zakupów
_SHOPPING_MIN_GRAMS = 10


def _auto_missing(ings, fridge_items, ai_missing) -> list:
    """Lista zakupów: to, co wpisało AI, plus każdy większy składnik przepisu, którego nie ma w lodówce."""
    result = [str(m) for m in (ai_missing if isinstance(ai_missing, list) else [])]
    for i in ings:
        name = str(i.get("name", "")).strip()
        words = _norm_words(name)
        try:
            grams = float(str(i.get("grams") or 0).replace(",", "."))
        except ValueError:
            grams = 0
        if not words or words[0] in BASIC_PANTRY or grams <= _SHOPPING_MIN_GRAMS:
            continue
        if any(_same_product(name, f["name"]) for f in fridge_items):
            continue
        result.append(name)
    return result


def _forgotten_products(data) -> list:
    if not isinstance(data, dict):
        return []
    names = [str(i.get("name", "")) for i in data.get("ingredients") or [] if isinstance(i, dict)]
    steps = " ".join(str(s) for s in data.get("steps") or [])
    found = nutrition.unlisted_products(names, steps + " " + str(data.get("title", "")))
    # "Burrito" bez tortilli to tylko nazwa – danie w tortilli musi mieć tortillę w składnikach
    title = str(data.get("title", "")).lower()
    if any(w in title for w in _TORTILLA_DISHES) and not any("tortil" in n.lower() for n in names):
        if not any("tortil" in f for f in found):
            found.append("tortilla")
    return found


def _build_recipe(data, fridge_items):
    """Z odpowiedzi AI składa gotowy przepis; kalorie i makro liczy kod (moduł nutrition)."""
    if not isinstance(data, dict) or not data.get("title"):
        print(f"[recipe] Niepełna odpowiedź AI: {data}")
        return None
    ings = [i for i in data.get("ingredients") or [] if isinstance(i, dict) and i.get("name")]
    steps = [str(s).strip() for s in data.get("steps") or [] if str(s).strip()]
    if not ings or not steps:
        print(f"[recipe] Brak składników lub kroków: {data}")
        return None
    try:
        servings = max(1, min(6, int(float(data.get("servings") or 1))))
    except (TypeError, ValueError):
        servings = 1

    nut = nutrition.compute(ings, servings)

    ing_lines = []
    for i in ings:
        amount = str(i.get("amount") or "").strip()
        grams = i.get("grams")
        if not amount:
            amount = f"{grams} g" if grams else "do smaku"
        ing_lines.append(f"- {i['name']}: {amount}")
    step_lines = [f"{n}. " + _STEP_NUMBER.sub("", s) for n, s in enumerate(steps, 1)]
    recipe_text = (f"Porcje: {servings}\n\nSkładniki:\n" + "\n".join(ing_lines)
                   + "\n\nPrzygotowanie:\n" + "\n".join(step_lines))

    return {
        "title": str(data["title"]).strip(),
        "servings": servings,
        "prep_time": str(data.get("prep_time") or "").strip(),
        "calories": nut["calories"],
        "macros": nut["macros"],
        "recipe_text": recipe_text,
        "missing_ingredients": _clean_missing(_auto_missing(ings, fridge_items, data.get("missing_ingredients")),
                                              fridge_items),
        "nutrition_breakdown": nut["breakdown"],
    }


def generate_recipe_from_ingredients(ingredients: list, style: str = "Dowolny", avoid_titles: list = None) -> dict:
    style_name, style_guide = _pick_style(style)

    # Kolejność mieszamy, żeby AI nie "przyklejało się" do pierwszego produktu na liście
    shuffled = list(ingredients)
    random.shuffle(shuffled)
    lines = []
    for i in shuffled:
        days = i.get("days_left", 5)
        flag = "  ⚠ KOŃCZY SIĘ – warto zużyć" if days is not None and days <= 2 else ""
        lines.append(f"- {i['name']} ({i.get('quantity') or '1 szt.'}, ważne jeszcze {days} dni){flag}")
    ing_list_str = "\n".join(lines)

    avoid = [str(t) for t in (avoid_titles or []) if t][:8]
    avoid_str = ("\nUżytkownik niedawno dostał już te przepisy – zaproponuj coś WYRAŹNIE INNEGO "
                 "(inne danie, inny główny składnik lub inna technika):\n- " + "\n- ".join(avoid)) if avoid else ""

    system_prompt = """
Jesteś szefem kuchni i dietetykiem w aplikacji dla studentów. Tworzysz smaczne, realistyczne przepisy z produktów,
które użytkownik ma w lodówce.

ZASADY (w kolejności ważności):
1. STYL POSIŁKU JEST OBOWIĄZKOWY. Danie musi być typowe dla wybranego stylu – ktoś, kto zobaczy tytuł, ma od razu
   rozpoznać ten styl. Trzymaj się wskazówek dla stylu.
2. Lista produktów to PULA DO WYBORU, nie lista obowiązkowa. Wybierz tylko te, które pasują do siebie i do stylu.
   Zero dziwnych połączeń na siłę.
3. Nie marnuj jedzenia: jeśli produkt oznaczony „KOŃCZY SIĘ” pasuje do stylu, użyj go. Jeśli nie pasuje – pomiń go,
   styl jest ważniejszy.
4. Podstawy zakładamy, że są w domu: sól, pieprz, olej, oliwa, woda. Typowe suche przyprawy możesz użyć.
5. "missing_ingredients": maksymalnie 3 produkty, których NIE MA na liście z lodówki, a są potrzebne do dania.
   Nigdy nie wpisuj tam produktów, które są w lodówce, ani soli, pieprzu, oleju, oliwy, wody. Jeśli niczego nie brakuje – pusta lista.
6. Przepis na konkretną liczbę porcji (zwykle 1–2, student gotuje dla siebie). Gramatura składników ma pasować do porcji.
7. "prep_time" – PRAWDZIWY łączny czas przygotowania tego dania (np. makaron 15 min, pieczenie mięsa 45 min).
8. "ingredients" – WSZYSTKIE składniki dania, także tłuszcz do smażenia (1 łyżka oleju = 10 g, masła = 15 g)
   i produkty spoza lodówki. Dla każdego:
   - "name": prosta nazwa produktu (np. "Pierś z kurczaka", "Makaron spaghetti", "Olej rzepakowy"),
   - "amount": ilość po ludzku (np. "2 szt.", "1 łyżka", "200 g"),
   - "grams": waga w gramach w postaci, w jakiej się go odważa – makaron, ryż, kasza SUCHE, mięso SUROWE
     (np. 1 jajko = 55 g, 1 tortilla = 60 g, 1 cebula = 100 g, 1 ząbek czosnku = 5 g; sól i pieprz = 0),
   - "per_100g": wartości odżywcze na 100 g tego produktu w tej postaci: {"kcal", "protein", "fat", "carbs"}.
   KAŻDY produkt, którego używasz w krokach (np. tortilla, kopytka, bułka), MUSI być w "ingredients" –
   także jeśli trzeba go dokupić (wtedy wpisz go też do "missing_ingredients").
   Kalorii dania NIE licz sam – policzy je aplikacja z tych danych. Podawaj rzetelne wartości z tabel.
9. "steps": kolejne kroki przygotowania (bez numerów na początku).

Zwróć WYŁĄCZNIE poprawny JSON w strukturze:
{
  "title": "<nazwa dania>",
  "servings": <liczba porcji>,
  "prep_time": "<liczba> min",
  "ingredients": [
    {"name": "<produkt>", "amount": "<ilość>", "grams": <liczba>,
     "per_100g": {"kcal": <liczba>, "protein": <liczba>, "fat": <liczba>, "carbs": <liczba>}}
  ],
  "steps": ["<krok>", "<krok>"],
  "missing_ingredients": ["<produkt>"]
}
"""

    user_prompt = f"""WYBRANY STYL: {style_name}
Wskazówki dla stylu: {style_guide}

Produkty w lodówce użytkownika:
{ing_list_str}
{avoid_str}
"""

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.9,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        data = json.loads(content)

        # Kontrola: czy wszystko, czego używają kroki, jest na liście składników (inaczej kalorie byłyby zaniżone)
        forgotten = _forgotten_products(data)
        if forgotten:
            print(f"[recipe] Poprawka – brakowało w składnikach: {forgotten}")
            fix = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                    {"role": "assistant", "content": content},
                    {"role": "user", "content":
                        f"W krokach używasz produktów, których nie ma w \"ingredients\": {', '.join(forgotten)}. "
                        "Dopisz je do \"ingredients\" z gramaturą i wartościami na 100 g (a jeśli nie ma ich w lodówce, "
                        "dopisz je też do \"missing_ingredients\") albo zmień przepis tak, żeby ich nie używał. "
                        "Zwróć cały poprawiony JSON."},
                ],
                temperature=0.3,
                response_format={"type": "json_object"},
            )
            fixed = json.loads(fix.choices[0].message.content)
            if isinstance(fixed, dict) and fixed.get("ingredients") and fixed.get("steps"):
                data = fixed
        return _build_recipe(data, ingredients)
    except Exception as e:
        # Zamiast udawanego przepisu zwracamy None – aplikacja pokaże komunikat o błędzie
        print(f"[recipe] Błąd generowania przepisu: {e!r}")
        return None

MEAL_PROMPT = """
Jesteś dietetykiem w aplikacji do liczenia kalorii. Użytkownik wpisał, co zjadł lub wypił.
Rozpisz to na składniki z gramaturą – kalorie policzy aplikacja.

ZASADY:
1. Jeśli wpis NIE jest jedzeniem ani napojem (np. aktywność fizyczna "bieganie 5 km", przypadkowe znaki "asdfgh",
   pytanie, zdanie bez związku z jedzeniem) – zwróć {"is_food": false}.
2. Jeśli użytkownik podał ilość lub wagę – trzymaj się jej dokładnie. "Waga przed ugotowaniem" = produkt SUCHY.
3. Jeśli ilości nie podał – przyjmij NORMALNĄ, typową porcję dorosłego w Polsce (nie dietetyczną), np.:
   kotlet schabowy panierowany 150 g + ziemniaki 250 g + mizeria 150 g; duży kebab w bułce ok. 450 g;
   pizza 32 cm = 8 kawałków po ok. 90 g; piwo = 500 ml; jabłko 180 g; banan 120 g; kromka chleba 35 g;
   kawa z mlekiem = 250 ml kawy + 30 ml mleka; łyżka masła 10 g, łyżka miodu 12 g, łyżka oleju 10 g.
4. Uwzględnij tłuszcz do smażenia i panierkę, sosy, dodatki (np. skwarki, majonez w kebabie).
5. Dla każdego składnika: "name" – nazwa z postacią produktu, gdy ma znaczenie
   (np. "Ryż biały ugotowany", "Makaron ugotowany", "Ryż biały suchy", "Kotlet schabowy panierowany smażony",
   "Ziemniaki gotowane"); "grams" – waga w tej postaci; "per_100g" – rzetelne wartości z tabel dla tej postaci.
6. "name" całego posiłku – krótka, ładna polska nazwa.

Zwróć WYŁĄCZNIE JSON:
{"is_food": true, "name": "<nazwa posiłku>",
 "ingredients": [{"name": "<składnik>", "grams": <liczba>,
                  "per_100g": {"kcal": <liczba>, "protein": <liczba>, "fat": <liczba>, "carbs": <liczba>}}]}
"""


class NotFoodError(Exception):
    """Wpis użytkownika nie jest posiłkiem (np. "bieganie 5 km")."""


def estimate_meal_macros(meal_description: str):
    """
    Szacuje kalorie i makro wpisanego posiłku. AI rozpisuje go na składniki, a liczy kod (moduł nutrition).
    Zwraca słownik z liczbami całkowitymi, rzuca NotFoodError dla wpisów, które nie są jedzeniem,
    a None, gdy AI nie odpowiedziało (aplikacja pokaże wtedy błąd zamiast zmyślonych kalorii).
    """
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": MEAL_PROMPT},
                {"role": "user", "content": meal_description},
            ],
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        data = json.loads(response.choices[0].message.content)
    except Exception as e:
        print(f"[meal] Błąd szacowania posiłku: {e!r}")
        return None

    if not isinstance(data, dict) or data.get("is_food") is False:
        raise NotFoodError()
    ings = [i for i in data.get("ingredients") or [] if isinstance(i, dict) and i.get("name")]
    kcal, protein, fat, carbs = nutrition.totals(ings, eaten_meal=True)
    if not ings or kcal <= 0:
        raise NotFoodError()
    return {
        "name": str(data.get("name") or meal_description).strip()[:120],
        "calories": int(round(kcal)),
        "protein": int(round(protein)),
        "fat": int(round(fat)),
        "carbs": int(round(carbs)),
    }

def calculate_nutrition_onboarding(data: dict) -> dict:
    current_year = datetime.now().year
    prompt = f"""
    Jesteś zaawansowanym dietetykiem sportowym i klinicznym.
    Oblicz dzienne zapotrzebowanie kaloryczne oraz optymalny rozkład makroskładników (Białko, Tłuszcze, Węglowodany) dla użytkownika o następujących parametrach:
    - Płeć: {data.get('gender')}
    - Data urodzenia: {data.get('birth_date')} (aktualny rok to {current_year})
    - Wzrost: {data.get('height')} cm
    - Aktualna waga: {data.get('current_weight')} kg
    - Docelowa waga: {data.get('target_weight')} kg
    - Tempo zmiany wagi (wahanie tygodniowe): {data.get('weekly_pace')}
    - Ilość treningów w tygodniu: {data.get('workouts_per_week')}
    - Poziom ruchu w ciągu dnia (poza treningami): {data.get('daily_activity')}

    Weź pod uwagę wzór Mifflin-St Jeor, współczynnik aktywności PAL (NEAT + EAT), a następnie dodaj lub odejmij kalorie zgodnie z wybranym tempem zmiany wagi (1 kg tkanki tłuszczowej to ok. 7700 kcal, więc 0.5 kg/tydzień to ok. 550 kcal deficytu/nadwyżki dziennie). Zadbaj o wysoką podaż białka wspierającą sylwetkę.

    Zwróć odpowiedź WYŁĄCZNIE w formacie JSON (bez bloków markdown), dokładnie w takiej strukturze:
    {{
        "calories_goal": 2400,
        "protein_goal": 160,
        "fat_goal": 75,
        "carbs_goal": 270
    }}
    """

    # Zwraca None, gdy AI nie odpowie albo poda bzdurę – wtedy aplikacja pokaże błąd
    # zamiast po cichu wpisać "2400 kcal", jakby to było wyliczenie
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        data = json.loads(response.choices[0].message.content)
        goal = {k: int(round(float(data[k]))) for k in ("calories_goal", "protein_goal", "fat_goal", "carbs_goal")}
    except Exception as e:
        print(f"[onboarding] Błąd wyliczania celów: {e!r}")
        return None
    if not 1000 <= goal["calories_goal"] <= 6000 or min(goal["protein_goal"], goal["fat_goal"], goal["carbs_goal"]) <= 0:
        print(f"[onboarding] Nierealny wynik AI: {goal}")
        return None
    return _fit_macros_to_kcal(goal)


def _fit_macros_to_kcal(goal: dict) -> dict:
    """AI potrafi podać makro, które daje inną sumę kalorii niż jej własny wynik (np. 1500 kcal,
    a makro = 1650). Kalorie zostawiamy, białko też, a tłuszcz i węgle skalujemy tak,
    żeby 4·B + 9·T + 4·W = kalorie."""
    kcal, p, f, c = goal["calories_goal"], goal["protein_goal"], goal["fat_goal"], goal["carbs_goal"]
    rest = kcal - 4 * p
    if rest < 0.3 * kcal:  # białka absurdalnie dużo – skalujemy wszystko równo
        s = kcal / (4 * p + 9 * f + 4 * c)
        p = round(p * s)
        rest = kcal - 4 * p
    s = rest / (9 * f + 4 * c)
    f = round(f * s)
    c = round((rest - 9 * f) / 4)  # resztę z zaokrągleń dobieramy węglami
    # Po zaokrągleniu do pełnych gramów zostaje max ±2 kcal – kalorie liczymy z makro, jak w edytorze celu
    return {"calories_goal": 4 * p + 9 * f + 4 * c, "protein_goal": p, "fat_goal": f, "carbs_goal": c}