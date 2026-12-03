import os
import json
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

def generate_recipe_from_ingredients(ingredients: list, style: str = "Dowolny") -> dict:
    ing_list_str = ", ".join([
        f"{i['name']} ({i.get('quantity', '1 szt.')}, ważne jeszcze {i.get('days_left', 5)} dni)"
        for i in ingredients
    ])

    system_prompt = """
    Jesteś profesjonalnym szefem kuchni i dietetykiem. Tworzysz smaczne, realistyczne i spójne kulinarnie przepisy.

    KLUCZOWE ZASADY DOBORU SKŁADNIKÓW:
    1. Lista produktów z lodówki to PULA DO WYBORU, a NIE lista obowiązkowa. NIE próbuj wykorzystać wszystkich produktów naraz.
    2. Smak i sens kulinarny są zawsze na pierwszym miejscu. Wybierz tylko taki podzbiór składników, który naturalnie do siebie pasuje, a resztę całkowicie zignoruj.
    3. ZAKAZ dziwnych połączeń na siłę (np. nie wrzucaj parówek do lekkiej sałatki z jogurtem, nie mieszaj produktów słodkich z wytrawnymi, ani nie łącz losowych mięs w jednym garnku tylko dlatego, że leżą obok siebie w lodówce).
    4. Zasada Zero Waste z głową: wybierz 1–2 składniki z najkrótszą datą ważności jako bazę dania, a następnie dobierz do nich TYLKO te pozostałe produkty, które tworzą z nimi sensowną potrawę.
    5. Jeśli do stworzenia pełnowartościowego, smacznego dania brakuje 1–3 drobnych produktów (poza podstawowymi: woda, sól, pieprz, olej/oliwa), wypisz je w "missing_ingredients".
    6. W "recipe_text" zacznij od krótkiej listy użytych składników z gramaturą, a potem opisz przygotowanie krok po kroku.

    Zwróć odpowiedź WYŁĄCZNIE jako poprawny JSON (bez znaczników markdown) w strukturze:
    {
        "title": "Nazwa dania",
        "prep_time": "20 min",
        "calories": "ok. 550 kcal",
        "macros": "B: 38g | T: 18g | W: 60g",
        "recipe_text": "Składniki:\n- ...\n\nPrzygotowanie:\n1. ...",
        "missing_ingredients": ["Składnik 1", "Składnik 2"]
    }
    """

    user_prompt = f"""
    Zawartość lodówki użytkownika (wybierz tylko pasujące do siebie składniki):
    {ing_list_str}

    Preferencje użytkownika:
    {style}
    """

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.5,
            response_format={"type": "json_object"},
        )
        data = json.loads(response.choices[0].message.content)
        if not isinstance(data, dict) or not data.get("title") or not data.get("recipe_text"):
            print(f"[recipe] Niepełna odpowiedź AI: {data}")
            return None
        data.setdefault("prep_time", "")
        data.setdefault("calories", "")
        data.setdefault("macros", "")
        if not isinstance(data.get("missing_ingredients"), list):
            data["missing_ingredients"] = []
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