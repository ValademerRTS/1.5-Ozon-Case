import math
import re
import time
from collections import defaultdict
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import db
from template import *

app = FastAPI(title="Ozon Fresh Spellcheck")

# ==========================================
# 0. ДАННЫЕ И ГИПЕРПАРАМЕТРЫ (КАЛИБРУЮТСЯ НА GOLDEN SET)
# ==========================================

DICTIONARY: dict[str, int] = db.DICTIONARY
PRODUCTS: list[dict] = db.PRODUCTS

# Безопасный фолбэк, если в db.py ещё нет этих структур
WHITELIST: set[str] = getattr(db, "WHITELIST", {
    "epica", "nemoloko", "splat", "вкусвилл", "danone", "activia",
    "parmalat", "valio", "hochland", "barilla", "makfa", "bonduelle",
})

BIGRAMS: dict[tuple[str, str], int] = getattr(db, "BIGRAMS", {
    ("сыр", "российский"): 5000,
    ("сок", "добрый"): 6000,
    ("молоко", "домик"): 4500,
    ("молоко", "простоквашино"): 7000,
    ("хлеб", "бородинский"): 4000,
    ("йогурт", "греческий"): 3500,
})

TRANSLIT_MAP: dict[str, str] = getattr(db, "TRANSLIT_MAP", {
    "pepsi": "пепси",
    "lays": "лейс",
    "cola": "кола",
    "fanta": "фанта",
    "sprite": "спрайт",
    "snickers": "сникерс",
})

TOTAL_FREQ = sum(DICTIONARY.values()) or 1
VOCAB_SIZE = len(DICTIONARY) or 1

MAX_EDIT_DIST = 2

# Веса для взвешенного Дамерау-Левенштейна
W_PHONETIC = 0.35       # о <-> а, е <-> и
W_NEIGHBOR = 0.55       # соседняя клавиша на ЙЦУКЕН
W_TRANSPOSITION = 0.75  # перестановка соседних букв
W_BASE = 1.0            # вставка, удаление, далёкая клавиша

# Коэффициенты Noisy Channel: Score(c) = log P(c) - LAMBDA * dist + BETA * bigram
LAMBDA = 3.2
BETA = 0.6

# Пороги 3 зон уверенности (Delta = Score(c*) - Score(q))
T_AUTO = 2.5
T_SUGGEST = 0.8


# ==========================================
# ЭТАП 1. ПРЕПРОЦЕССИНГ, РАСКЛАДКА И ZERO-HARM
# ==========================================

MIXED_LATIN_TO_CYR = str.maketrans({
    "a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х",
    "y": "у", "k": "к", "m": "м", "h": "н", "b": "в", "t": "т",
})

QWERTY_TO_RU = str.maketrans(
    "qwertyuiop[]asdfghjkl;'zxcvbnm,.",
    "йцукенгшщзхъфывапролджэячсмитьбю",
)


def normalize_query(text: str) -> list[str]:
    """Нижний регистр, ё -> е, чистка пунктуации и смешанных алфавитов."""
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^\w\s\[\];',.-]", " ", text)
    tokens = text.split()

    cleaned = []
    for tok in tokens:
        has_cyr = bool(re.search(r"[а-я]", tok))
        has_lat = bool(re.search(r"[a-z]", tok))
        if has_cyr and has_lat:
            tok = tok.translate(MIXED_LATIN_TO_CYR)
        cleaned.append(tok)
    return cleaned


def fix_layout(word: str) -> str | None:
    """QWERTY -> ЙЦУКЕН, если слово целиком на латинице и не в Whitelist."""
    if re.fullmatch(r"[a-z\[\];',.]+", word):
        converted = word.translate(QWERTY_TO_RU)
        if converted != word:
            return converted
    return None


# ==========================================
# ЭТАП 2. ИНДЕКСЫ И КАСКАД ГЕНЕРАТОРОВ
# ==========================================

def generate_deletes(word: str, max_dist: int) -> set[str]:
    deletes = set()
    queue = {word}
    for _ in range(max_dist):
        next_queue = set()
        for item in queue:
            if len(item) > 1:
                for i in range(len(item)):
                    deleted = item[:i] + item[i + 1:]
                    if deleted not in deletes:
                        deletes.add(deleted)
                        next_queue.add(deleted)
        queue = next_queue
        if not queue:
            break
    return deletes


def build_symspell_index(dictionary: dict, max_dist: int) -> dict[str, set[str]]:
    index = defaultdict(set)
    for word in dictionary:
        for deleted in generate_deletes(word, max_dist):
            index[deleted].add(word)
    return index


def phonetic_key(word: str) -> str:
    """Фонетическая нормализация для русского языка."""
    w = word.lower().replace("ё", "е")
    trans = str.maketrans({
        "о": "а", "е": "и", "я": "и",
        "з": "с", "д": "т", "б": "п",
        "г": "к", "в": "ф", "ж": "ш",
    })
    w = w.translate(trans)
    # Схлопывание удвоенных букв (каппучино -> капучино)
    return re.sub(r"(.)\1+", r"\1", w)


def build_phonetic_index(dictionary: dict) -> dict[str, set[str]]:
    index = defaultdict(set)
    for word in dictionary:
        index[phonetic_key(word)].add(word)
    return index


def viterbi_segment(word: str, dictionary: dict) -> list[str] | None:
    """Разбиение слипшихся слов (сырроссийский -> ['сыр', 'российский'])."""
    n = len(word)
    if n < 5 or word in dictionary:
        return None

    # dp[i] = (лучший log_prob, индекс предыдущего разреза)
    dp = [(-1e18, -1)] * (n + 1)
    dp[0] = (0.0, 0)

    for i in range(1, n + 1):
        for j in range(max(0, i - 20), i):
            part = word[j:i]
            if len(part) >= 2 and part in dictionary:
                prob = math.log((dictionary[part] + 1) / (TOTAL_FREQ + VOCAB_SIZE))
                if dp[j][0] + prob > dp[i][0]:
                    dp[i] = (dp[j][0] + prob, j)

    if dp[n][1] == -1:
        return None

    parts = []
    idx = n
    while idx > 0:
        prev = dp[idx][1]
        parts.append(word[prev:idx])
        idx = prev
    parts.reverse()
    return parts if len(parts) > 1 else None


def merge_split_tokens(tokens: list[str], dictionary: dict) -> tuple[list[str], list[dict]]:
    """Склейка ошибочно разорванных слов (мол око -> молоко)."""
    if len(tokens) < 2:
        return tokens, []

    merged = []
    merge_notes = []
    i = 0
    while i < len(tokens):
        if i + 1 < len(tokens):
            combined = tokens[i] + tokens[i + 1]
            # Склеиваем, если оба куска не частые слова, а склейка есть в словаре
            if combined in dictionary and (tokens[i] not in dictionary or tokens[i + 1] not in dictionary):
                merged.append(combined)
                merge_notes.append({"from": f"{tokens[i]} {tokens[i+1]}", "to": combined})
                i += 2
                continue
        merged.append(tokens[i])
        i += 1
    return merged, merge_notes


DELETES_INDEX = build_symspell_index(DICTIONARY, MAX_EDIT_DIST)
PHONETIC_INDEX = build_phonetic_index(DICTIONARY)


# ==========================================
# ЭТАП 3. ВЗВЕШЕННЫЙ СКОРИНГ (NOISY CHANNEL)
# ==========================================

RU_ROWS = [
    "йцукенгшщзхъ",
    "фывапролджэ",
    "ячсмитьбю",
]

KEYBOARD_NEIGHBORS: dict[str, set[str]] = defaultdict(set)
for r_idx, row in enumerate(RU_ROWS):
    for c_idx, ch in enumerate(row):
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                nr, nc = r_idx + dr, c_idx + dc
                if 0 <= nr < len(RU_ROWS) and 0 <= nc < len(RU_ROWS[nr]):
                    KEYBOARD_NEIGHBORS[ch].add(RU_ROWS[nr][nc])

PHONETIC_PAIRS = {
    frozenset(("о", "а")), frozenset(("е", "и")), frozenset(("и", "я")),
    frozenset(("з", "с")), frozenset(("д", "т")), frozenset(("б", "п")),
    frozenset(("г", "к")), frozenset(("в", "ф")), frozenset(("ж", "ш")),
}


def sub_cost(c1: str, c2: str) -> float:
    if c1 == c2:
        return 0.0
    if frozenset((c1, c2)) in PHONETIC_PAIRS:
        return W_PHONETIC
    if c2 in KEYBOARD_NEIGHBORS.get(c1, set()):
        return W_NEIGHBOR
    return W_BASE


def weighted_damerau_levenshtein(s1: str, s2: str) -> float:
    n, m = len(s1), len(s2)
    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = float(i) * W_BASE
    for j in range(m + 1):
        dp[0][j] = float(j) * W_BASE

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = sub_cost(s1[i - 1], s2[j - 1])
            dp[i][j] = min(
                dp[i - 1][j] + W_BASE,
                dp[i][j - 1] + W_BASE,
                dp[i - 1][j - 1] + cost,
            )
            if i > 1 and j > 1 and s1[i - 1] == s2[j - 2] and s1[i - 2] == s2[j - 1]:
                dp[i][j] = min(dp[i][j], dp[i - 2][j - 2] + W_TRANSPOSITION)
    return round(dp[n][m], 3)


def log_unigram_prob(word: str) -> float:
    freq = DICTIONARY.get(word, 0)
    return math.log((freq + 0.5) / (TOTAL_FREQ + 0.5 * VOCAB_SIZE))


def bigram_bonus(prev_word: str | None, cand: str) -> float:
    if not prev_word:
        return 0.0
    bg_freq = BIGRAMS.get((prev_word, cand), 0)
    return math.log(bg_freq + 1) if bg_freq > 0 else 0.0


def score_candidate(query_word: str, cand: str, prev_word: str | None, source: str) -> dict:
    # Для раскладки и транслита считаем минимальный штраф шума
    if source in ("layout", "translit"):
        w_dist = 0.25
    else:
        w_dist = weighted_damerau_levenshtein(query_word, cand)

    lp = log_unigram_prob(cand)
    bg = bigram_bonus(prev_word, cand)
    total_score = lp - LAMBDA * w_dist + BETA * bg

    return {
        "term": cand,
        "source": source,
        "w_dist": w_dist,
        "freq": DICTIONARY.get(cand, 0),
        "log_p": round(lp, 3),
        "bigram": round(bg, 3),
        "score": round(total_score, 3),
        "selected": False,
    }


# ==========================================
# ЭТАП 4. ОРКЕСТРАТОР ПАЙПЛАЙНА + 3 ЗОНЫ
# ==========================================

def process_token(word: str, prev_word: str | None) -> dict:
    # 1. Whitelist брендов -> ранний выход O(1)
    if word in WHITELIST:
        return {
            "input": word, "output": word, "decision": "KEEP",
            "reason": "Whitelist бренда (ранний выход O(1))",
            "delta": 0.0, "candidates": [],
        }

    # 2. Точное частотное совпадение в словаре -> ранний выход O(1)
    if word in DICTIONARY:
        return {
            "input": word, "output": word, "decision": "KEEP",
            "reason": "Точное совпадение в словаре",
            "delta": 0.0,
            "candidates": [score_candidate(word, word, prev_word, "exact")],
        }

    # 3. Сегментация слипшихся слов (Витерби)
    seg = viterbi_segment(word, DICTIONARY)
    if seg:
        joined = " ".join(seg)
        return {
            "input": word, "output": joined, "decision": "AUTO_FIX",
            "reason": "Сегментация Витерби (слипшиеся слова)",
            "delta": 9.9,
            "candidates": [{"term": joined, "source": "viterbi", "w_dist": 0.5, "freq": sum(DICTIONARY[p] for p in seg), "log_p": 0, "bigram": 0, "score": 0, "selected": True}],
        }

    # 4. Сбор кандидатов в общую корзину (source_map хранит, кто нашёл кандидата)
    basket: dict[str, str] = {}

    # 4a. Раскладка QWERTY -> ЙЦУКЕН
    fixed_layout = fix_layout(word)
    if fixed_layout:
        if fixed_layout in DICTIONARY:
            basket[fixed_layout] = "layout"
        else:
            # Если в раскладке ещё и опечатка — прогоним через SymSpell
            for d in [fixed_layout] + list(generate_deletes(fixed_layout, 1)):
                for cand in DELETES_INDEX.get(d, set()):
                    basket.setdefault(cand, "layout+symspell")

    # 4b. Транслит
    if word in TRANSLIT_MAP and TRANSLIT_MAP[word] in DICTIONARY:
        basket[TRANSLIT_MAP[word]] = "translit"

    # 4c. SymSpell (d <= 2)
    variants = [word] + list(generate_deletes(word, MAX_EDIT_DIST))
    for v in variants:
        if v in DICTIONARY:
            basket.setdefault(v, "symspell")
        for cand in DELETES_INDEX.get(v, set()):
            basket.setdefault(cand, "symspell")

    # 4d. Фонетический индекс
    pkey = phonetic_key(word)
    for cand in PHONETIC_INDEX.get(pkey, set()):
        basket.setdefault(cand, "phonetic")

    if not basket:
        return {
            "input": word, "output": word, "decision": "KEEP",
            "reason": "Кандидаты не найдены",
            "delta": 0.0, "candidates": [],
        }

    # 5. Единый скоринг Noisy Channel
    orig_score = score_candidate(word, word, prev_word, "original")["score"]
    evaluated = [
        score_candidate(word, cand, prev_word, src)
        for cand, src in basket.items()
    ]
    # Отсеиваем слишком далёких кандидатов (кроме раскладки/транслита)
    evaluated = [c for c in evaluated if c["w_dist"] <= MAX_EDIT_DIST + 0.25]
    evaluated.sort(key=lambda x: x["score"], reverse=True)

    if not evaluated:
        return {
            "input": word, "output": word, "decision": "KEEP",
            "reason": "Все кандидаты отсеяны по дистанции",
            "delta": 0.0, "candidates": [],
        }

    best = evaluated[0]
    delta = round(best["score"] - orig_score, 3)

    # 6. Три зоны принятия решения
    if delta > T_AUTO:
        decision = "AUTO_FIX"
        best["selected"] = True
        output = best["term"]
        reason = f"Δ = {delta} > T_auto ({T_AUTO})"
    elif delta > T_SUGGEST:
        decision = "SUGGEST"
        best["selected"] = True
        output = best["term"]
        reason = f"T_suggest ({T_SUGGEST}) < Δ = {delta} ≤ T_auto ({T_AUTO})"
    else:
        decision = "KEEP"
        output = word
        reason = f"Δ = {delta} ≤ T_suggest ({T_SUGGEST})"

    return {
        "input": word,
        "output": output,
        "decision": decision,
        "reason": reason,
        "delta": delta,
        "candidates": evaluated[:5],
    }


def run_pipeline(raw_query: str) -> dict:
    tokens = normalize_query(raw_query)
    if not tokens:
        return {"decision": "KEEP", "corrected": "", "trace": []}

    # Проверка склейки разорванных слов (мол око -> молоко)
    tokens, merge_notes = merge_split_tokens(tokens, DICTIONARY)

    trace = []
    prev_word = None
    decisions = []

    for tok in tokens:
        step = process_token(tok, prev_word)
        if any(m["to"] == tok for m in merge_notes):
            step["decision"] = "AUTO_FIX"
            step["reason"] = "Склейка разорванных слов"
        trace.append(step)
        decisions.append(step["decision"])
        prev_word = step["output"].split()[-1]

    corrected_query = " ".join(s["output"] for s in trace)

    # Итоговое решение по всему запросу
    if "AUTO_FIX" in decisions and corrected_query != raw_query.lower().strip():
        overall = "AUTO_FIX"
    elif "SUGGEST" in decisions and corrected_query != raw_query.lower().strip():
        overall = "SUGGEST"
    else:
        overall = "KEEP"

    return {
        "decision": overall,
        "corrected": corrected_query,
        "trace": trace,
    }


# ==========================================
# API ПОИСКА
# ==========================================

@app.post("/api/search")
def search(payload: dict):
    start = time.perf_counter()
    raw_query = str(payload.get("query", "")).strip()
    force_original = bool(payload.get("force_original", False))

    if not raw_query:
        return {
            "original": "",
            "corrected": "",
            "decision": "KEEP",
            "latency_ms": 0,
            "index_size": len(DELETES_INDEX),
            "trace": [],
            "products": PRODUCTS,
        }

    result = run_pipeline(raw_query)
    decision = "KEEP" if force_original else result["decision"]

    # В режиме AUTO_FIX ищем по исправленному; в SUGGEST и KEEP — по исходному
    active_query = result["corrected"] if decision == "AUTO_FIX" else raw_query.lower()
    terms = active_query.split()
    matched = [p for p in PRODUCTS if all(t in p["name"].lower() for t in terms)]

    return {
        "original": raw_query,
        "corrected": result["corrected"],
        "decision": decision,
        "latency_ms": round((time.perf_counter() - start) * 1000, 3),
        "index_size": len(DELETES_INDEX),
        "trace": result["trace"],
        "products": matched,
    }

@app.get("/", response_class=HTMLResponse)
def ozon_page():
    return templ