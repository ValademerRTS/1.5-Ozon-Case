"""Run the final V2 + SAGE demo or reproduce the Golden Set V3 report."""
import argparse
import csv
from hashlib import sha256
from itertools import product
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
import zipfile

from evaluation import load_rows, metrics, norm, outcome
from v2_sage import FINAL_KEEP_BONUS, FINAL_WEIGHT, active, choose

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUTPUT = ROOT / "runs"
REPORT = ROOT / "reports" / "Ozon-Fresh-Golden-Set-V3-Final.zip"
CHECKSUMS = {
    "db.py": "6e407193d5690f89125b9d6f2cf10174fa4381acd9a7550b2010a878b9974e39",
    "data/golden_set_v3.csv": "888c2c5fe998d97ae71f03eb1eae69a526db24890c40cc673f967274585b901d",
    "data/golden_set_1000.csv": "04bbf446444113bcea0eceb76a2e41ccab38cd89c2d7ff6105bb5b6b250dfc08",
    "data/events.tsv.gz": "da39ccf0e3af8ebd2b3fffebcdee0061e1ed9b1e86783aaa0f1e4624cd713549",
}
FINAL = "V2 + SAGE итоговый"
STANDARD = "V2 + SAGE исходный"
NO_BONUS = "V2 + SAGE без бонуса"


def check_data():
    for name, fingerprint in CHECKSUMS.items():
        if sha256((ROOT / name).read_bytes()).hexdigest() != fingerprint:
            raise ValueError(f"Файл отличается от версии отчёта: {name}")


def load_test():
    rows = load_rows(DATA / "golden_set_v3.csv")
    new_ids = set((DATA / "new_113.txt").read_text(encoding="utf-8").splitlines())
    if len(rows) != 1000 or len(new_ids) != 113 or not new_ids <= {r.id for r in rows}:
        raise ValueError("Unexpected V3 data or new IDs")
    return rows, new_ids


def write_csv(name, records):
    OUTPUT.mkdir(exist_ok=True)
    with (OUTPUT / name).open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=records[0], delimiter=";")
        writer.writeheader()
        writer.writerows(records)


def calibrate(checker, rows):
    seen = {norm(row.query) for row in rows}
    initial = load_rows(DATA / "golden_set_1000.csv", "tune")
    train = [r for r in initial if norm(r.query) not in seen]
    if len(train) != 677:
        raise ValueError("Unexpected tuning split")
    traces = [checker.trace(r.query) for r in train]
    grid = []
    for weight, bonus in product((0., .25, .5, .75, 1., 1.5, 2.), (-1, 0, 1, 2, 3, 4)):
        stats = metrics(outcome(r, choose(trace, weight, bonus))
                        for r, trace in zip(train, traces, strict=True))
        grid.append(dict(weight=weight, keep_bonus=bonus, **stats))
    grid.sort(key=lambda result: -result["f05"])
    write_csv("calibration.csv", grid)
    best = grid[0]
    print("Лучший вариант на 677 строках tune:", best, flush=True)
    if (best["weight"], best["keep_bonus"]) != (FINAL_WEIGHT, FINAL_KEEP_BONUS):
        raise RuntimeError("Результат подбора отличается от отчёта. См. runs/calibration.csv")


def baselines(pipeline, model):
    import previous_v2
    from symspellpy import SymSpell, Verbosity
    from weighted_rapid import WeightedRapid

    previous_v2.BIGRAMS = pipeline.BIGRAMS
    simple = SymSpell(max_dictionary_edit_distance=2, prefix_length=7)
    for word, count in pipeline.DICTIONARY.items():
        simple.create_dictionary_entry(word, int(count))
    rapid = WeightedRapid(pipeline.DICTIONARY, model, getattr(pipeline.db, "WHITELIST", ()),
                          bigrams=pipeline.BIGRAMS)

    def predict(query):
        simple_answer = " ".join(
            simple.lookup(token, Verbosity.TOP, max_edit_distance=2, include_unknown=True)[0].term
            for token in query.lower().split()
        )
        result = rapid.run_pipeline(query)
        trace = result["trace"]
        return {
            "SymSpellPy": simple_answer,
            "Прежний V2": active(query, previous_v2.run_pipeline(query)),
            "RapidFuzz": choose(trace, 0., rapid.keep_bonus) if trace else query,
            "RapidFuzz + SAGE": active(query, result),
            "SAGE отдельно": model.correct(query),
        }
    return predict


def predict_all(pipeline, checker, rows, include_all):
    other = baselines(pipeline, checker.model) if include_all else None
    predictions = []
    for i, row in enumerate(rows, 1):
        query = row.query
        result = pipeline.run_pipeline(query)
        trace = checker.rank(query, result)
        answers = {
            "V2": active(query, result),
            STANDARD: choose(trace, .75, 1.),
            FINAL: choose(trace, checker.weight, checker.keep_bonus),
            NO_BONUS: choose(trace, .75, 0.),
        }
        if other:
            answers.update(other(query))
        predictions.append(answers)
        if i % 100 == 0 or i == len(rows):
            print(f"{i}/{len(rows)}", flush=True)
    return predictions


def verify(pipeline, checker, rows, new_ids, args):
    if args.new_only:
        rows = [r for r in rows if r.id in new_ids]
    predictions = predict_all(pipeline, checker, rows, args.all)
    # The reference file is read only after the last prediction.
    with zipfile.ZipFile(REPORT) as archive:
        content = archive.read("Appendix/02-answers.csv").decode("utf-8-sig")
    reference = {r["ID"]: r for r in csv.DictReader(io.StringIO(content), delimiter=";")}
    if len(reference) != 1000 or new_ids != {k for k, v in reference.items() if v["Новый из 113"] == "1"}:
        raise ValueError("The reference and split do not match")
    mismatches = []
    records = []
    for row, answers in zip(rows, predictions, strict=True):
        expected = reference[row.id]
        if (row.query, row.expected, int(row.change)) != (
                expected["Запрос"], expected["Эталон"], int(expected["Требует правки"])):
            raise ValueError(f"Разметка отличается для ID {row.id}")
        records.append(dict(id=row.id, query=row.query, expected=row.expected,
                            new113=int(row.id in new_ids), **answers))
        for name, value in answers.items():
            if value != expected[name] or outcome(row, value) != expected["Исход / " + name]:
                mismatches.append((row.id, name))
    tag = "113" if args.new_only else "1000"
    write_csv(f"answers-{tag}.csv", records)
    groups = ["new113"] if args.new_only else ["all", "new113", "common887"]
    summary = {}
    for group in groups:
        summary[group] = {}
        for name in predictions[0]:
            stats = metrics(outcome(row, answers[name])
                            for row, answers in zip(rows, predictions, strict=True)
                            if group == "all" or (row.id in new_ids) == (group == "new113"))
            summary[group][name] = stats
            print(f"{group:7} {name:24} F0.5={stats['f05']:.2f}%  "
                  f"TP={stats['tp']}  BROKEN={stats['broken']}")
    (OUTPUT / f"metrics-{tag}.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    if mismatches:
        raise RuntimeError(f"Расхождения с отчётом: {len(mismatches)}. Первые ID и методы: {mismatches[:10]}")
    print(f"OK: все ответы совпали с отчётом ({len(rows)} × {len(predictions[0])}).")


def latency(pipeline, checker, rows):
    from v2_sage import V2Reranker
    original = V2Reranker(pipeline, checker.model, weight=.75, keep_bonus=1.)
    results = [dict(id=row.id) for row in rows]
    for name, predict in (("V2", lambda q: active(q, pipeline.run_pipeline(q))),
                          (STANDARD, original.correct), (FINAL, checker.correct)):
        for probe in ("сыр", "молоко", "молко", "сырроссийский", "gthtw", "яблоки красные"):
            predict(probe)
        for row, item in zip(rows, results, strict=True):
            start = perf_counter()
            predict(row.query)
            item[name] = round((perf_counter() - start) * 1000, 6)
        print(name, "среднее, мс:", round(sum(r[name] for r in results) / len(rows), 3), flush=True)
    write_csv("latency-ms.csv", results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("verify", help="Сверить каждый ответ с приложением к отчёту")
    check.add_argument("--all", action="store_true", help="Все девять методов, включая генерацию SAGE")
    check.add_argument("--new-only", action="store_true", help="Прогон только 113 добавленных запросов")
    sub.add_parser("calibrate", help="Повторить выбор параметров на старой разметке tune")
    sub.add_parser("rules", help="Проверить 144 строки таблицы отключений правил")
    sub.add_parser("latency", help="Измерить время обработки запросов после прогрева на CPU")
    sub.add_parser("demo", help="Запустить веб-демо на 127.0.0.1:8000")
    sub.add_parser("query").add_argument("text", nargs="+", help="Один или несколько запросов в кавычках")
    args = parser.parse_args()
    check_data()
    print("Загрузка каталога и SAGE на CPU...", flush=True)
    import main as pipeline
    checker = pipeline.get_checker()
    if args.command == "demo":
        import uvicorn
        uvicorn.run(pipeline.app, host="127.0.0.1", port=8000)
    elif args.command == "query":
        for query in args.text:
            print(query, "->", checker.correct(query))
    else:
        rows, new_ids = load_test()
        if args.command == "calibrate":
            calibrate(checker, rows)
        elif args.command == "latency":
            latency(pipeline, checker, rows)
        elif args.command == "rules":
            from ablations import study
            study(pipeline, checker.model, rows, new_ids, REPORT, write_csv)
        else:
            verify(pipeline, checker, rows, new_ids, args)


if __name__ == "__main__":
    # V2 iterates sets when ranking ties. Seed must be fixed before Python starts.
    if os.environ.get("PYTHONHASHSEED") != "0":
        env = dict(os.environ, PYTHONHASHSEED="0", PYTHONUTF8="1")
        sys.exit(subprocess.call([sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]], env=env))
    main()
