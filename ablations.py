"""One-rule-at-a-time experiments for Appendix/05-rules.csv. Single process only."""
import csv
from contextlib import contextmanager, ExitStack
from functools import lru_cache
import io
from unittest.mock import patch
import zipfile

from rapidfuzz.distance import OSA
import hybrid
import weighted_rapid
from evaluation import norm, outcome, metrics
from v2_sage import V2Reranker, active, choose
from weighted_rapid import WeightedRapid

COMMON = ("context", "whitelist", "layout", "translit", "mixed", "join", "split", "weights")
EXTRA = ("phonetic_index", "phonetic_cost", "keyboard_cost", "transpose_cost")


SPECIAL = ("dict_fix", "missing", "fuzzy", "both_splits", "mixed_split", "cap25", "linear")
PROBES = ("lower", "exact_off", "exact_no_pairs")
NAMES = dict(full="Все правила", context="Контекст соседних слов", whitelist="Белый список",
             layout="Раскладка", translit="Транслитерация", mixed="Замена похожих букв",
             join="Склейка частей слова", split="Обычное разделение слитных слов",
             weights="Специальные веса ошибок", phonetic_index="Фонетический индекс",
             phonetic_cost="Скидка за сходное звучание", keyboard_cost="Скидка за соседние клавиши",
             transpose_cost="Скидка за перестановку", dict_fix="Правка словарных опечаток",
             missing="Восстановление пропущенных букв", fuzzy="Разделение с опечаткой",
             both_splits="Оба способа разделения", mixed_split="Разделение кириллицы и латиницы",
             cap25="Ограничение частоты словарных правок до 25", linear="Линейный штраф при λ = 5",
             exact_off="Пересмотр словарных совпадений", exact_safe="Пересмотр без разбиения известных слов",
             exact_no_pairs="Пересмотр без контекста (RF защищает известные слова от деления)",
             lower="Порог V2 до 0,8 или бонус RapidFuzz до 0")


class LocalScores:
    def __init__(self, model):
        self.model = model

    @lru_cache(maxsize=None)
    def score_tuple(self, source, options):
        return self.model.score(source, list(options))

    def score(self, source, options):
        return self.score_tuple(source, tuple(options))


@contextmanager
def disabled(v2, rf, engine, stage):
    """Only for this single-threaded experiment. Restore global V2 state on exit."""
    with ExitStack() as stack:
        v2.find_dict_typo.cache_clear()
        stack.callback(v2.find_dict_typo.cache_clear)

        def change(obj, key, value):
            stack.enter_context(patch.object(obj, key, value))
        if stage == "full":
            pass
        elif stage == "dict_fix":
            change(v2, "find_dict_typo", lambda word: None)
        elif stage == "cap25":
            original = v2.find_dict_typo
            change(v2, "find_dict_typo", lambda word: original(word) if v2.DICTIONARY[word] <= 25 else None)
        elif stage == "missing":
            change(v2, "find_missing_letters_candidate", lambda word: None)
        elif stage in ("fuzzy", "both_splits"):
            change(v2, "fuzzy_viterbi_segment", lambda word, dictionary: None)
            if stage == "both_splits":
                change(v2, "viterbi_segment", lambda word, dictionary: None)
        elif stage == "mixed_split":
            change(v2, "SPLIT_ALPHABETS", False)
        elif stage == "linear":
            change(v2, "DISTANCE_POWER", 1.)
        elif stage == "lower":
            if engine == "v2":
                change(v2, "T_AUTO", .8)
            else:
                change(rf, "keep_bonus", 0.)

        elif stage in ("exact_off", "exact_safe", "exact_no_pairs"):
            if engine == "v2":
                change(v2, "CHECK_KNOWN_WORDS", False)
                if stage == "exact_no_pairs":
                    change(v2, "BIGRAMS", {})
            else:
                change(rf, "protect_known", False)
                if stage != "exact_off":
                    expanded = rf.terms

                    def safe_terms(word):
                        for term, dist in expanded(word):
                            if dist is not None or word not in rf.freq:
                                yield term, dist

                    change(rf, "terms", safe_terms)
                if stage == "exact_no_pairs":
                    change(rf, "bigrams", {})
        elif engine == "v2":
            if stage == "context":
                change(v2, "BIGRAMS", {})
            elif stage == "whitelist":
                change(v2, "WHITELIST", set())
            elif stage == "layout":
                change(v2, "fix_layout", lambda word: None)
                change(v2, "QWERTY_TO_RU", dict.fromkeys(v2.QWERTY_TO_RU, 0))
            elif stage == "translit":
                change(v2, "translit_to_ru", lambda word: None)
            elif stage == "mixed":
                change(v2, "MIXED_LATIN_TO_CYR", {})
            elif stage == "join":
                change(v2, "merge_split_tokens", lambda tokens, dictionary: (tokens, []))
            elif stage == "split":
                change(v2, "viterbi_segment", lambda word, dictionary: None)
            elif stage == "phonetic_index":
                change(v2, "PHONETIC_INDEX", {})
            elif stage == "weights":
                for key in ("W_NEIGHBOR","W_PHONETIC","W_TRANSPOSITION"):
                    change(v2, key, 1.)
            elif stage in EXTRA:
                change(v2, dict(phonetic_cost="W_PHONETIC", keyboard_cost="W_NEIGHBOR",
                                transpose_cost="W_TRANSPOSITION")[stage], 1.)
            else:
                raise KeyError(stage)
        elif stage == "context":
            change(rf, "bigrams", {})
        elif stage == "whitelist":
            change(rf, "brands", frozenset())
        elif stage == "layout":
            change(hybrid, "SWITCH", dict.fromkeys(hybrid.SWITCH, 0))
        elif stage == "translit":
            change(hybrid, "transliterate", lambda word: "\0")
        elif stage == "mixed":
            change(hybrid, "LOOKALIKE", {})
        elif stage == "join":
            change(rf, "join_tokens", lambda words: words)
        elif stage == "split":
            original = rf.terms
            change(rf, "terms", lambda word: ((t,d) for t,d in original(word) if d is not None))
        elif stage == "weights":
            change(weighted_rapid, "weighted_distance", OSA.distance)
        else:
            raise KeyError(stage)
        yield


def study(pipeline, model, rows, new_ids, report, write_csv):
    cache = LocalScores(model)
    reranker = V2Reranker(pipeline, cache, weight=.75, keep_bonus=1.)
    rapid = WeightedRapid(pipeline.DICTIONARY, cache, getattr(pipeline.db, "WHITELIST", ()),
                           bigrams=pipeline.BIGRAMS)
    results = []
    for engine in ("v2", "rf"):
        specific = EXTRA + SPECIAL if engine == "v2" else ("exact_safe",)
        for stage in ("full",) + COMMON + specific + PROBES:
            predictions = {}
            with disabled(pipeline, rapid, engine, stage):
                for row in rows:
                    query = row.query
                    if engine == "v2":
                        result = pipeline.run_pipeline(query)
                        trace = reranker.rank(query, result)
                        base = active(query, result)
                        predictions[row.id] = (base, choose(trace, .75, 1.))
                    else:
                        result = rapid.run_pipeline(query)
                        trace = result["trace"]
                        base = choose(trace, 0., rapid.keep_bonus) if trace else query
                        predictions[row.id] = (base, active(query, result))
            if stage == "full":
                reference = predictions
            systems = ("V2", "V2 + SAGE исходный") if engine == "v2" else ("RapidFuzz", "RapidFuzz + SAGE")
            for idx, system in enumerate(systems):
                for label in ("Все 1000", "Новые 113"):
                    subset = rows if label == "Все 1000" else [r for r in rows if r.id in new_ids]
                    stats = metrics(outcome(r, predictions[r.id][idx]) for r in subset)
                    changed = sum(norm(predictions[r.id][idx]) != norm(reference[r.id][idx]) for r in subset)
                    results.append(dict(dataset=label, system=system, stage=NAMES[stage],
                                        changed=changed, **stats))
            print(engine, stage, flush=True)
    write_csv("rules.csv", results)
    with zipfile.ZipFile(report) as archive:
        text = archive.read("Appendix/05-rules.csv").decode("utf-8-sig")
    expected = {(r["Набор"], r["Система"], r["Этап"]): r
                for r in csv.DictReader(io.StringIO(text), delimiter=";")}
    if len(expected) != 144 or len(results) != 144:
        raise ValueError("Incomplete rules table")
    for row in results:
        ref = expected.pop((row["dataset"], row["system"], row["stage"]))
        for key, column in (("tp", "Исправлено"), ("broken", "Испорчено чистых"),
                            ("wrong", "Неверных замен"), ("missed", "Пропусков"),
                            ("changed", "Изменено ответов")):
            if row[key] != int(ref[column]):
                raise ValueError(f"{row['system']} {row['stage']}: {key} differs from appendix")
    print("OK: 144 строки совпали с приложением.")
