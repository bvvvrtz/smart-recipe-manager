import os
import json
import random
from datetime import datetime
from openai import OpenAI

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=OPENAI_API_KEY)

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
            model="gpt-4o-mini",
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
        return items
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
    ("fit", "Wysokie białko / Fit",
     "Danie dla osoby trenującej: minimum 35 g białka na porcję, umiarkowanie tłuszczu. Chude mięso, ryby, jajka, "
     "twaróg, jogurt naturalny, strączki + warzywa + porcja węglowodanów (ryż, kasza, ziemniaki, pełnoziarniste). "
     "Bez tłustych sosów śmietanowych, bez smażenia w głębokim tłuszczu."),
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
    return result[:4]


def _pick_style(style: str):
    low = (style or "").lower()
    for key, name, guide in STYLE_GUIDES:
        if key in low:
            return name, guide
    return DEFAULT_STYLE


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
8. "calories" i "macros" – POLICZ z gramatury składników i podziel przez liczbę porcji. Podawaj wartości NA 1 PORCJĘ.
9. "recipe_text": najpierw „Porcje: N”, potem „Składniki:” z gramaturą, potem „Przygotowanie:” krok po kroku.

Zwróć WYŁĄCZNIE poprawny JSON w strukturze:
{
  "title": "<nazwa dania>",
  "servings": <liczba porcji>,
  "prep_time": "<liczba> min",
  "calories": "ok. <liczba> kcal / porcja",
  "macros": "B: <g>g | T: <g>g | W: <g>g",
  "recipe_text": "Porcje: <N>\\n\\nSkładniki:\\n- ...\\n\\nPrzygotowanie:\\n1. ...",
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
        data = json.loads(response.choices[0].message.content)
        if not isinstance(data, dict) or not data.get("title") or not data.get("recipe_text"):
            print(f"[recipe] Niepełna odpowiedź AI: {data}")
            return None
        data.setdefault("prep_time", "")
        data.setdefault("calories", "")
        data.setdefault("macros", "")
        data["missing_ingredients"] = _clean_missing(data.get("missing_ingredients"), ingredients)
        return data
    except Exception as e:
        # Zamiast udawanego przepisu zwracamy None – aplikacja pokaże komunikat o błędzie
        print(f"[recipe] Błąd generowania przepisu: {e!r}")
        return None

def estimate_meal_macros(meal_description: str) -> dict:
    prompt = f"""
    Jesteś profesjonalnym dietetykiem i systemem analizy makroskładników.
    Przeanalizuj poniższy opis posiłku zjedzonego przez użytkownika i oszacuj jego kalorie oraz makroskładniki.
    
    Opis posiłku: "{meal_description}"
    
    Zwróć odpowiedź WYŁĄCZNIE w formacie JSON (bez żadnego dodatkowego tekstu markdown), dokładnie w takiej strukturze:
    {{
        "name": "Poprawiona, ładna nazwa potrawy",
        "calories": 500,
        "protein": 35,
        "fat": 15,
        "carbs": 60
    }}
    """
    
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3
        )
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()
        return json.loads(content)
    except Exception as e:
        return {
            "name": meal_description,
            "calories": 400,
            "protein": 25,
            "fat": 12,
            "carbs": 45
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

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2
        )
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()
        return json.loads(content)
    except Exception as e:
        return {
            "calories_goal": 2400,
            "protein_goal": 160,
            "fat_goal": 75,
            "carbs_goal": 270
        }