import time
from collections import defaultdict
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from db import *
from template import *

app = FastAPI(title="Ozon Fresh")

MAX_EDIT_DIST = 2

# ==========================================
# 1. НАГЛЯДНЫЙ SYMSPELL (БЕЗ КЛАССОВ И БИБЛИОТЕК)
# ==========================================

def generate_deletes(word: str, max_dist: int) -> set:
    """Генерирует все варианты слова с 1..max_dist удалениями букв"""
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


def build_symspell_index(dictionary: dict, max_dist: int) -> dict:
    """Предвычисляет хеш-таблицу удалений для всего словаря"""
    index = defaultdict(set)
    for word in dictionary:
        for deleted in generate_deletes(word, max_dist):
            index[deleted].add(word)
    return index


def damerau_levenshtein(s1: str, s2: str) -> int:
    """DP-проверка: расстояние Дамерау-Левенштейна"""
    n, m = len(s1), len(s2)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if s1[i - 1] == s2[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,       # удаление
                dp[i][j - 1] + 1,       # вставка
                dp[i - 1][j - 1] + cost # замена
            )
            if i > 1 and j > 1 and s1[i - 1] == s2[j - 2] and s1[i - 2] == s2[j - 1]:
                dp[i][j] = min(dp[i][j], dp[i - 2][j - 2] + 1)
    return dp[n][m]


def symspell_explain(word: str, dictionary: dict, index: dict, max_dist: int = 2) -> dict:
    """Исправляет слово и возвращает пошаговый разбор для визуализации."""
    word = word.lower().strip()
    if not word:
        return {"input": word, "output": word, "status": "empty", "deletes": [], "matched_keys": [], "candidates": []}

    if word in dictionary:
        return {
            "input": word,
            "output": word,
            "status": "exact",
            "deletes": [],
            "matched_keys": [word],
            "candidates": [{"term": word, "dist": 0, "freq": dictionary[word], "accepted": True, "selected": True}],
        }

    # Шаг 1: генерируем удаления для введённого слова
    query_deletes = sorted(generate_deletes(word, max_dist), key=lambda x: (-len(x), x))
    variants = [word] + query_deletes

    # Шаг 2: O(1) поиск совпадений в хеш-таблице
    candidates_set = set()
    matched_keys = []
    for v in variants:
        hit = False
        if v in dictionary:
            candidates_set.add(v)
            hit = True
        if v in index:
            candidates_set.update(index[v])
            hit = True
        if hit:
            matched_keys.append(v)

    # Шаг 3: DP-проверка всех найденных кандидатов
    evaluated = []
    for cand in candidates_set:
        dist = damerau_levenshtein(word, cand)
        evaluated.append({
            "term": cand,
            "dist": dist,
            "freq": dictionary[cand],
            "accepted": dist <= max_dist,
            "selected": False,
        })

    evaluated.sort(key=lambda x: (x["dist"], -x["freq"]))

    valid = [c for c in evaluated if c["accepted"]]
    if valid:
        valid[0]["selected"] = True
        best_word = valid[0]["term"]
        status = "corrected"
    else:
        best_word = word
        status = "not_found"

    return {
        "input": word,
        "output": best_word,
        "status": status,
        "deletes": query_deletes[:12],
        "total_deletes": len(query_deletes),
        "matched_keys": matched_keys[:8],
        "candidates": evaluated[:6],
    }


DELETES_INDEX = build_symspell_index(DICTIONARY, MAX_EDIT_DIST)


# ==========================================
# 2. API ПОИСКА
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
            "was_corrected": False,
            "latency_ms": 0,
            "index_size": len(DELETES_INDEX),
            "trace": [],
            "products": PRODUCTS,
        }

    words = raw_query.lower().split()
    trace = [symspell_explain(w, DICTIONARY, DELETES_INDEX, MAX_EDIT_DIST) for w in words]

    if force_original:
        corrected_query = raw_query.lower()
        was_corrected = False
    else:
        corrected_query = " ".join(step["output"] for step in trace)
        was_corrected = corrected_query != raw_query.lower()

    terms = corrected_query.split()
    matched = [p for p in PRODUCTS if all(t in p["name"].lower() for t in terms)]

    return {
        "original": raw_query,
        "corrected": corrected_query,
        "was_corrected": was_corrected,
        "latency_ms": round((time.perf_counter() - start) * 1000, 3),
        "index_size": len(DELETES_INDEX),
        "trace": trace,
        "products": matched,
    }


@app.get("/", response_class=HTMLResponse)
def ozon_page():
    return templ