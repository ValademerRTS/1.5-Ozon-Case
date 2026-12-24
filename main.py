import math
import csv
import gzip
import re
import sys
import time
from pathlib import Path
from threading import Lock
from collections import defaultdict
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import db
from template import templ
from functools import lru_cache
from sage_model import SageLLMSpellchecker
from v2_sage import V2Reranker, FINAL_WEIGHT, FINAL_KEEP_BONUS

app = FastAPI(title="Ozon Fresh Spellcheck")

# ==========================================
# 0. ДАННЫЕ И ГИПЕРПАРАМЕТРЫ (КАЛИБРУЮТСЯ НА GOLDEN SET)
# ==========================================

DICTIONARY: dict[str, int] = db.DICTIONARY
PRODUCTS: list[dict] = db.PRODUCTS

WHITELIST: set[str] = getattr(db, "WHITELIST", {
    "epica", "nemoloko", "splat", "вкусвилл", "danone", "activia",
    "parmalat", "valio", "hochland", "barilla", "makfa", "bonduelle",
})

def load_events():
    path = Path(__file__).parent / "data" / "events.tsv.gz"
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        pairs = {(sys.intern(a), sys.intern(b)): int(count)
                 for a, b, count in csv.reader(stream, delimiter="\t")}
    if len(pairs) != 466995 or len(DICTIONARY) != 61585 or len(PRODUCTS) != 50000:
        raise ValueError("Expected the complete Golden Set V3 benchmark data")
    return pairs


BIGRAMS = load_events()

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
SPLIT_ALPHABETS = True
CHECK_KNOWN_WORDS = True
DISTANCE_POWER = 1.4

# Веса для взвешенного Дамерау-Левенштейна
W_PHONETIC = 0.35       # о <-> а, е <-> и
W_NEIGHBOR = 0.55       # соседняя клавиша на ЙЦУКЕН
W_TRANSPOSITION = 0.75  # перестановка соседних букв
W_BASE = 1.0            # вставка, удаление, далёкая клавиша

# Коэффициенты Noisy Channel: Score(c) = log P(c) - LAMBDA * dist + BETA * bigram
LAMBDA = 5.0
BETA = 1.2

# Пороги 3 зон уверенности (Delta = Score(c*) - Score(q))
T_AUTO = 2.5
T_SUGGEST = 1.0

# Пороги для классических опечаток, попавших в словарь (свр -> сыр, доя -> для)
RARE_WORD_MAX_FREQ = 25
RARE_FIX_RATIO_SUB = 45
RARE_FIX_RATIO_DOUBLE = 10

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

RU_TO_QWERTY = str.maketrans(
    "йцукенгшщзхъфывапролджэячсмитьбю",
    "qwertyuiop[]asdfghjkl;'zxcvbnm,.",
)

TRANSLIT_DIGRAPHS = [
    ("shch", "щ"), ("sch", "щ"), ("yo", "е"), ("jo", "йо"),
    ("zh", "ж"), ("kh", "х"), ("ts", "ц"), ("ch", "ч"),
    ("sh", "ш"), ("yu", "ю"), ("ju", "ю"), ("ya", "я"), ("ja", "я"),
]

TRANSLIT_CHARS = str.maketrans({
    "a": "а", "b": "б", "v": "в", "g": "г", "d": "д", "e": "е",
    "z": "з", "i": "и", "j": "й", "k": "к", "l": "л", "m": "м",
    "n": "н", "o": "о", "p": "п", "r": "р", "s": "с", "t": "т",
    "u": "у", "f": "ф", "h": "х", "c": "ц", "y": "ы", "w": "в",
})


def normalize_query(text: str) -> tuple[list[str], bool]:
    """Нижний регистр, ё -> е, сохранение % и /, расклейка кириллицы+латиницы."""
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^\w\s\[\];',.%/-]", " ", text)

    norm_fixed = False
    new_text = re.sub(r"([а-я])([a-z]{2,})", r"\1 \2", text)
    new_text = re.sub(r"([a-z]{2,})([а-я])", r"\1 \2", new_text)
    if SPLIT_ALPHABETS and new_text != text:
        norm_fixed = True
        text = new_text

    tokens = text.split()
    cleaned = []
    for tok in tokens:
        has_cyr = bool(re.search(r"[а-я]", tok))
        has_lat = bool(re.search(r"[a-z]", tok))
        if has_cyr and has_lat:
            fixed_tok = tok.translate(MIXED_LATIN_TO_CYR)
            if fixed_tok != tok:
                norm_fixed = True
                tok = fixed_tok
        if has_cyr or tok.endswith((",", ".")):
            tok = tok.strip(".,;[]'")
        if tok:
            cleaned.append(tok)
    return cleaned, norm_fixed


def fix_layout(word: str) -> str | None:
    """QWERTY -> ЙЦУКЕН и обратная ЙЦУКЕН -> QWERTY (для брендов)."""
    if "-" in word and re.fullmatch(r"[a-z\[\];',.-]+", word):
        parts = [p.translate(QWERTY_TO_RU) for p in word.split("-") if p]
        if len(parts) >= 2 and all(p in DICTIONARY for p in parts):
            return " ".join(parts)
    if re.fullmatch(r"[a-z\[\];',.]+", word):
        converted = word.translate(QWERTY_TO_RU)
        if converted != word:
            return converted
    elif re.fullmatch(r"[а-я]+", word):
        converted = word.translate(RU_TO_QWERTY)
        if converted != word and (converted in WHITELIST or converted in DICTIONARY):
            return converted
    return None


def translit_to_ru(word: str) -> str | None:
    """Общая транслитерация латиницы в кириллицу (moloko -> молоко, jogurt -> йогурт)."""
    if not re.fullmatch(r"[a-z]+", word):
        return None
    if word in TRANSLIT_MAP:
        return TRANSLIT_MAP[word]
    res = word
    for lat, cyr in TRANSLIT_DIGRAPHS:
        res = res.replace(lat, cyr)
    return res.translate(TRANSLIT_CHARS)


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
    return re.sub(r"(.)\1+", r"\1", w)


def build_phonetic_index(dictionary: dict) -> dict[str, set[str]]:
    index = defaultdict(set)
    for word in dictionary:
        index[phonetic_key(word)].add(word)
    return index


PREPOSITIONS_2 = {"от", "до", "на", "по", "из", "за", "со", "во", "для", "без", "под", "над", "при"}


def viterbi_segment(word: str, dictionary: dict) -> list[str] | None:
    """DP-разбиение слипшихся русских слов на 2–3 части."""
    n = len(word)
    if n < 5 or word in dictionary or not re.fullmatch(r"[а-я]+", word):
        return None

    dp = [(-1e18, -1, 0)] * (n + 1)
    dp[0] = (0.0, 0, 0)

    for i in range(1, n + 1):
        for j in range(max(0, i - 20), i):
            if dp[j][1] == -1 or dp[j][2] >= 3:
                continue
            part = word[j:i]
            if (len(part) >= 3 or part in PREPOSITIONS_2) and part in dictionary:
                prob = math.log((dictionary[part] + 1) / (TOTAL_FREQ + VOCAB_SIZE))
                cand_score = dp[j][0] + prob
                if cand_score > dp[i][0]:
                    dp[i] = (cand_score, j, dp[j][2] + 1)

    if dp[n][1] == -1 or dp[n][2] < 2:
        return None

    parts = []
    idx = n
    while idx > 0:
        prev = dp[idx][1]
        parts.append(word[prev:idx])
        idx = prev
    parts.reverse()
    return parts


def merge_split_tokens(tokens: list[str], dictionary: dict) -> tuple[list[str], list[dict]]:
    """Склейка разорванных и составных слов (море продукты -> морепродукты)."""
    if len(tokens) < 2:
        return tokens, []

    merged = []
    merge_notes = []
    i = 0
    while i < len(tokens):
        if i + 1 < len(tokens):
            t1, t2 = tokens[i], tokens[i + 1]
            if not any(ch.isdigit() for ch in t1) and not any(ch.isdigit() for ch in t2):
                combined = t1 + t2
                if combined in dictionary and (
                    t1 not in dictionary
                    or t2 not in dictionary
                    or len(t1) == 1
                    or len(t2) == 1
                    or (
                        re.fullmatch(r"[а-я]+", combined)
                        and dictionary[combined] > min(dictionary[t1], dictionary[t2])
                    )
                ):
                    merged.append(combined)
                    merge_notes.append({"from": f"{t1} {t2}", "to": combined})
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

@lru_cache(maxsize=100_000)
def find_dict_typo(word: str) -> str | None:
    """Ищет классическую опечатку среди словарных слов по раздельным порогам кратности."""
    if len(word) < 3 or not re.fullmatch(r"[а-я]+", word):
        return None

    word_freq = DICTIONARY.get(word, 0)
    cands = set(DELETES_INDEX.get(word, set()))
    for d in generate_deletes(word, 1):
        if d in DICTIONARY:
            cands.add(d)
        cands.update(DELETES_INDEX.get(d, set()))

    best_cand = None
    best_freq = 0
    for cand in cands:
        if cand == word:
            continue
        cand_freq = DICTIONARY.get(cand, 0)
        ratio = cand_freq / max(word_freq, 1)
        if ratio < RARE_FIX_RATIO_DOUBLE:
            continue

        w_dist = weighted_damerau_levenshtein(word, cand)

        # 1. Удвоенные буквы или ь/ъ (чери -> черри, электроные -> электронные, плате -> платье)
        is_double_or_sign = False
        if abs(len(cand) - len(word)) == 1 and w_dist <= 1.0 and cand[-1] == word[-1]:
            if re.sub(r"(.)\1+", r"\1", cand) == re.sub(r"(.)\1+", r"\1", word):
                is_double_or_sign = True
            elif cand.replace("ь", "").replace("ъ", "") == word.replace("ь", "").replace("ъ", ""):
                is_double_or_sign = True

        # 2. Соседняя клавиша / фонетика / перестановка (свр -> сыр, доя -> для)
        is_sub_or_swap = (w_dist <= 0.75) and (ratio >= RARE_FIX_RATIO_SUB)

        if (is_double_or_sign or is_sub_or_swap) and cand_freq > best_freq:
            best_freq = cand_freq
            best_cand = cand

    return best_cand

def score_candidate(query_word: str, cand: str, prev_word: str | None, source: str) -> dict:
    if source in ("layout", "translit"):
        w_dist = 0.25
    else:
        w_dist = weighted_damerau_levenshtein(query_word, cand)

    lp = log_unigram_prob(cand)
    bg = bigram_bonus(prev_word, cand)
    total_score = lp - LAMBDA * (w_dist ** DISTANCE_POWER) + BETA * bg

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


def fuzzy_viterbi_segment(word: str, dictionary: dict) -> list[str] | None:
    """Разбиение слипшихся слов, где в одной из половин 1 опечатка (водадетскпя -> вода детская)."""
    n = len(word)
    if n < 10 or word in dictionary or not re.fullmatch(r"[а-я]+", word):
        return None

    best_score = -1e18
    best_pair = None

    for i in range(3, n - 3):
        left, right = word[:i], word[i:]
        # Вариант А: левая часть в словаре, правая — с 1 опечаткой
        if (len(left) >= 4 or left in {"без", "для"}) and left in dictionary and len(right) >= 4:
            cands = set(DELETES_INDEX.get(right, set()))
            for d in generate_deletes(right, 1):
                if d in dictionary:
                    cands.add(d)
                cands.update(DELETES_INDEX.get(d, set()))
            for c in cands:
                if weighted_damerau_levenshtein(right, c) <= 1.0:
                    sc = math.log(dictionary[left] + 1) + math.log(dictionary[c] + 1)
                    if sc > best_score:
                        best_score = sc
                        best_pair = [left, c]

        # Вариант Б: правая часть в словаре, левая — с 1 опечаткой
        if len(right) >= 4 and right in dictionary and len(left) >= 4:
            cands = set(DELETES_INDEX.get(left, set()))
            for d in generate_deletes(left, 1):
                if d in dictionary:
                    cands.add(d)
                cands.update(DELETES_INDEX.get(d, set()))
            for c in cands:
                if weighted_damerau_levenshtein(left, c) <= 1.0:
                    sc = math.log(dictionary[c] + 1) + math.log(dictionary[right] + 1)
                    if sc > best_score:
                        best_score = sc
                        best_pair = [c, right]

    return best_pair


def build_prefix2_index(dictionary: dict) -> dict[str, list[str]]:
    idx = defaultdict(list)
    for w in dictionary:
        if len(w) >= 6 and re.fullmatch(r"[а-я]+", w):
            idx[w[:2]].append(w)
    for k in idx:
        idx[k].sort(key=lambda w: dictionary[w], reverse=True)
    return idx


def is_subsequence(short: str, long: str) -> bool:
    it = iter(long)
    return all(ch in it for ch in short)


def find_missing_letters_candidate(word: str) -> str | None:
    if len(word) < 5 or not re.fullmatch(r"[а-я]+", word):
        return None
    for cand in PREFIX2_INDEX.get(word[:2], []):
        diff = len(cand) - len(word)
        if 1 <= diff <= (2 if len(word) <= 6 else 3) and cand[-1] == word[-1] and is_subsequence(word, cand):
            return cand
    return None


PREFIX2_INDEX = build_prefix2_index(DICTIONARY)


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

    # 1.5. Числа, объёмы, артикулы и модели (10%, 200мл, pova2, ep1220) -> KEEP
    #      Одиночная цифра-опечатка внутри слова (m8lka) или на конце кириллицы (дошира3) -> идёт дальше в SymSpell
    if any(ch.isdigit() for ch in word):
        digit_count = sum(ch.isdigit() for ch in word)
        is_typo_digit = (
                digit_count == 1
                and len(word) >= 4
                and word[0].isalpha()
                and not re.fullmatch(r"[a-z-]+\d+", word)  # не трогаем модели типа pova2
        )
        if not is_typo_digit:
            return {
                "input": word, "output": word, "decision": "KEEP",
                "reason": "Число/модель с цифрами",
                "delta": 0.0, "candidates": [],
            }

    # 1.8. Транслит только для неизвестной латиницы (не ломаем nachos, fito forma)
    if word not in DICTIONARY and word not in WHITELIST:
        tr = translit_to_ru(word)
        if tr and tr in DICTIONARY and DICTIONARY[tr] > 50:
            return {
                "input": word, "output": tr, "decision": "AUTO_FIX",
                "reason": "Транслитерация",
                "delta": 9.9,
                "candidates": [score_candidate(word, tr, prev_word, "translit")],
            }

    # 2. Точное совпадение в словаре -> ранний выход O(1) для частых слов,
    #    но редкие слова (freq <= 25) проверяем на классическую 1-буквенную опечатку (свр -> сыр, доя -> для)
    # 2. Точное совпадение в словаре -> проверка на классическую опечатку (кэш O(1))
    if CHECK_KNOWN_WORDS and word in DICTIONARY:
        dict_fix = find_dict_typo(word)
        if dict_fix:
            return {
                "input": word, "output": dict_fix, "decision": "AUTO_FIX",
                "reason": f"Классическая опечатка в словаре",
                "delta": 5.0,
                "candidates": [score_candidate(word, dict_fix, prev_word, "rare_dict_fix")],
            }

        return {
            "input": word, "output": word, "decision": "KEEP",
            "reason": "Точное совпадение в словаре",
            "delta": 0.0,
            "candidates": [score_candidate(word, word, prev_word, "exact")],
        }

    # 3. Сбор кандидатов в общую корзину
    basket: dict[str, str] = {}

    # 3a. Раскладка (QWERTY <-> ЙЦУКЕН)
    fixed_layout = fix_layout(word)
    if fixed_layout:
        if " " in fixed_layout:
            return {
                "input": word, "output": fixed_layout, "decision": "AUTO_FIX",
                "reason": "Раскладка с дефисом", "delta": 9.9, "candidates": [],
            }
        if fixed_layout in DICTIONARY or fixed_layout in WHITELIST:
            basket[fixed_layout] = "layout"
        else:
            for d in [fixed_layout] + list(generate_deletes(fixed_layout, 1)):
                for cand in DELETES_INDEX.get(d, set()):
                    basket.setdefault(cand, "layout+symspell")

    # 3b. SymSpell (для латиницы от 5 букв, для кириллицы от 3 букв)
    min_sym_len = 5 if re.fullmatch(r"[a-z-]+", word) else 3
    if len(word) >= min_sym_len:
        variants = [word] + list(generate_deletes(word, MAX_EDIT_DIST))
        for v in variants:
            if v in DICTIONARY:
                basket.setdefault(v, "symspell")
            for cand in DELETES_INDEX.get(v, set()):
                basket.setdefault(cand, "symspell")

    # 3c. Фонетический индекс (для кириллицы от 3 букв)
    if len(word) >= 3 and re.fullmatch(r"[а-я-]+", word):
        pkey = phonetic_key(word)
        for cand in PHONETIC_INDEX.get(pkey, set()):
            basket.setdefault(cand, "phonetic")

    # 4. Единый скоринг Noisy Channel
    evaluated = []
    orig_score = 0.0
    if basket:
        orig_score = score_candidate(word, word, prev_word, "original")["score"]
        evaluated = [
            score_candidate(word, cand, prev_word, src)
            for cand, src in basket.items()
        ]
        evaluated = [c for c in evaluated if c["w_dist"] <= MAX_EDIT_DIST + 0.25]
        evaluated.sort(key=lambda x: x["score"], reverse=True)

    # 4.5. Если нашли уверенную опечатку в 1 правку — берём сразу
    if evaluated:
        best = evaluated[0]
        delta = round(best["score"] - orig_score, 3)
        if delta > T_AUTO and best["w_dist"] <= 1.0:
            best["selected"] = True
            return {
                "input": word, "output": best["term"], "decision": "AUTO_FIX",
                "reason": f"Δ = {delta} > T_auto ({T_AUTO}), w_dist <= 1.0",
                "delta": delta, "candidates": evaluated[:5],
            }

    # 5. Сегментация Витерби (если нет близкой опечатки в 1 правку)
    seg = viterbi_segment(word, DICTIONARY)
    if seg:
        joined = " ".join(seg)
        return {
            "input": word, "output": joined, "decision": "AUTO_FIX",
            "reason": "Сегментация Витерби (слипшиеся слова)",
            "delta": 9.9,
            "candidates": [
                {"term": joined, "source": "viterbi", "w_dist": 0.5, "freq": sum(DICTIONARY[p] for p in seg),
                 "log_p": 0, "bigram": 0, "score": 0, "selected": True}],
        }

    # 6. Принимаем d=2 кандидата в AUTO_FIX
    if evaluated:
        best = evaluated[0]
        delta = round(best["score"] - orig_score, 3)
        if delta > T_AUTO:
            best["selected"] = True
            return {
                "input": word, "output": best["term"], "decision": "AUTO_FIX",
                "reason": f"Δ = {delta} > T_auto ({T_AUTO})",
                "delta": delta, "candidates": evaluated[:5],
            }

    # 6.2. Фолбэк для пропущенных 2–3 букв (грейпфт -> грейпфрут, скорода -> сковорода)
    sub_cand = find_missing_letters_candidate(word)
    if sub_cand:
        return {
            "input": word, "output": sub_cand, "decision": "AUTO_FIX",
            "reason": "Восстановление пропущенных букв (subsequence)",
            "delta": 5.0,
            "candidates": [score_candidate(word, sub_cand, prev_word, "missing_letters")],
        }

    # 6.5. Иначе SUGGEST, если прошёл нижний порог
    if evaluated:
        best = evaluated[0]
        delta = round(best["score"] - orig_score, 3)
        if delta > T_SUGGEST:
            best["selected"] = True
            return {
                "input": word, "output": best["term"], "decision": "SUGGEST",
                "reason": f"T_suggest ({T_SUGGEST}) < Δ = {delta} ≤ T_auto ({T_AUTO})",
                "delta": delta, "candidates": evaluated[:5],
            }

    # 6.8. Склейка + 1 опечатка (водадетскпя -> вода детская)
    fseg = fuzzy_viterbi_segment(word, DICTIONARY)
    if fseg:
        joined = " ".join(fseg)
        return {
            "input": word, "output": joined, "decision": "AUTO_FIX",
            "reason": "Fuzzy-сегментация (склейка + опечатка)",
            "delta": 5.0, "candidates": [],
        }

    return {
        "input": word, "output": word, "decision": "KEEP",
        "reason": "Кандидаты не прошли порог",
        "delta": 0.0, "candidates": evaluated[:5],
    }


def run_pipeline(raw_query: str) -> dict:
    tokens, norm_fixed = normalize_query(raw_query)

    if any(re.search(r"[а-я]", t) for t in tokens):
        tokens = ["с" if t == "c" else t for t in tokens]

    if len(tokens) >= 2 and all(re.fullmatch(r"[a-z\[\];',.]+", t) for t in tokens):
        ru_tokens = [t.translate(QWERTY_TO_RU) for t in tokens]
        if all(rt in DICTIONARY for rt in ru_tokens):
            return {
                "decision": "AUTO_FIX",
                "corrected": " ".join(ru_tokens),
                "trace": [{"input": t, "output": rt, "decision": "AUTO_FIX", "reason": "Раскладка всего запроса",
                           "delta": 9.9, "candidates": []} for t, rt in zip(tokens, ru_tokens)],
            }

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
    if ("AUTO_FIX" in decisions or norm_fixed) and corrected_query != raw_query.lower().strip():
        overall = "AUTO_FIX"
    elif "SUGGEST" in decisions and corrected_query != raw_query.lower().strip():
        overall = "SUGGEST"
    else:
        overall = "KEEP"

    return {
        "decision": overall,
        "corrected": raw_query if overall == "KEEP" else corrected_query,
        "trace": trace,
    }


# ==========================================
# API ПОИСКА
# ==========================================

_model_lock = Lock()


@lru_cache(maxsize=1)
def _load_checker():
    return V2Reranker(sys.modules[__name__], SageLLMSpellchecker(),
                      weight=FINAL_WEIGHT, keep_bonus=FINAL_KEEP_BONUS)


def get_checker():
    with _model_lock:
        return _load_checker()


@app.post("/api/search")
def search(payload: dict):
    start = time.perf_counter()
    raw_query = str(payload.get("query", "")).strip()
    force_original = bool(payload.get("force_original", False))
    limit = payload.get("limit")
    if not isinstance(limit, int) or limit < 1:
        limit = None

    if not raw_query:
        return {
            "original": "",
            "corrected": "",
            "decision": "KEEP",
            "latency_ms": 0,
            "index_size": len(DELETES_INDEX),
            "trace": [],
            "products": PRODUCTS[:limit],
        }

    result = get_checker().run_pipeline(raw_query)
    decision = "KEEP" if force_original else result["decision"]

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
        "v2_corrected": result.get("v2_corrected", result["corrected"]),
        "sage_trace": result.get("sage_trace", []),
        "products": matched[:limit],
    }


@app.get("/", response_class=HTMLResponse)
def ozon_page():
    return templ
