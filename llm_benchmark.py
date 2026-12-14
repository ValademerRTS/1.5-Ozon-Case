import csv
import statistics
import time
from collections import defaultdict
import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
import main  # ваш файл с 4-этапным пайплайном


# ==========================================
# 1. ОБЁРТКА НАД НЕЙРОСЕТЬЮ (SAGE FRED-T5)
# ==========================================

class SageLLMSpellchecker:
    def __init__(self, model_name: str = "ai-forever/sage-fredt5-distilled-95m"):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"[LLM] Загрузка {model_name} на {self.device}...")
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModelForSeq2SeqLM.from_pretrained(model_name).to(self.device)
        self.model.eval()

        # Прогрев модели (убирает выброс задержки на первом запросе)
        self.correct("малако")
        print("[LLM] Модель готова к работе.\n")

    def correct(self, query: str) -> str:
        text = query.strip()
        if not text:
            return ""
        inputs = self.tokenizer(text, return_tensors="pt").to(self.device)
        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=64,
                num_beams=1,  # жадный декодинг для минимальной задержки
            )
        return self.tokenizer.decode(outputs[0], skip_special_tokens=True).strip().rstrip(".,!?;:")

    def correct_with_whitelist(self, query: str) -> str:
        """Гибрид для исследования: защищаем бренды из Whitelist перед LLM."""
        q_norm = query.lower().strip()
        if q_norm in main.WHITELIST or q_norm in main.DICTIONARY:
            return q_norm
        return self.correct(query)


# ==========================================
# 2. ЗАГРУЗКА GOLDEN SET
# ==========================================

def load_golden_set(csv_path: str | None = None, split: str = "test") -> list[tuple[str, str, str]]:
    if csv_path:
        dataset = []
        with open(csv_path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                if split != "all" and row.get("split", "").strip() != split:
                    continue
                # Если в expected несколько вариантов через '|', берём первый
                expected = row["expected"].split("|")[0].strip()
                dataset.append((row["query"], expected, row["error_type"]))
        return dataset

# ==========================================
# 3. ОЦЕНКА МЕТРИК + ERROR ANALYSIS ПО СРЕЗАМ
# ==========================================

def evaluate_model(name: str, predict_fn, dataset: list[tuple[str, str, str]], save_errors_to: str | None = None):
    tp = fp = fn = tn = 0
    latencies = []
    slice_stats = defaultdict(lambda: {"total": 0, "ok": 0})
    errors_log = []

    for query, expected, category in dataset:
        q_norm = query.lower().strip()
        exp_norm = expected.lower().strip()
        has_error = (q_norm != exp_norm)

        t0 = time.perf_counter()
        pred = predict_fn(query).lower().strip()
        dt_ms = (time.perf_counter() - t0) * 1000
        latencies.append(dt_ms)

        changed = (pred != q_norm)
        is_exact_match = (pred == exp_norm)

        slice_stats[category]["total"] += 1
        if is_exact_match:
            slice_stats[category]["ok"] += 1
        else:
            errors_log.append({
                "category": category,
                "query": query,
                "expected": expected,
                "predicted": pred,
                "error_type": "FALSE_POSITIVE (сломал)" if not has_error else "MISS/WRONG_FIX",
            })

        if has_error:
            if is_exact_match:
                tp += 1
            else:
                fn += 1
                if changed:
                    fp += 1
        else:
            if changed:
                fp += 1
            else:
                tn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f05 = (1.25 * precision * recall) / (0.25 * precision + recall) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0

    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[min(int(len(latencies) * 0.95), len(latencies) - 1)]

    if save_errors_to and errors_log:
        with open(save_errors_to, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=errors_log[0].keys(), delimiter=";")
            writer.writeheader()
            writer.writerows(errors_log)

    return {
        "name": name,
        "precision": round(precision * 100, 2),
        "recall": round(recall * 100, 2),
        "f05": round(f05 * 100, 2),
        "fpr": round(fpr * 100, 2),
        "p50": round(p50, 2),
        "p95": round(p95, 2),
        "slices": {
            cat: round(st["ok"] / st["total"] * 100, 1)
            for cat, st in slice_stats.items()
        },
    }


def our_pipeline_predict(q: str) -> str:
    res = main.run_pipeline(q)
    return res["corrected"] if res["decision"] == "AUTO_FIX" else q.lower().strip()


# ==========================================
# 4. ЗАПУСК ЭКСПЕРИМЕНТА
# ==========================================

if __name__ == "__main__":
    # Укажите путь к вашему файлу, например: load_golden_set("golden_set.csv")
    dataset = load_golden_set(csv_path="golden_set_1000.csv")

    llm = SageLLMSpellchecker()

    results = [
        evaluate_model("Наш каскад (Noisy Channel)", our_pipeline_predict, dataset, "our_errors.csv"),
        evaluate_model("LLM чистый (SAGE FRED-T5)", llm.correct, dataset, "llm_errors.csv"),
        evaluate_model("LLM + Whitelist защита", llm.correct_with_whitelist, dataset),
    ]

    print("=== СВОДНАЯ ТАБЛИЦА МЕТРИК ===")
    print(f"{'Модель':<28} | {'Prec %':>7} | {'Rec %':>7} | {'F0.5 %':>7} | {'FPR %':>6} | {'p50 мс':>7} | {'p95 мс':>7}")
    print("-" * 86)
    for r in results:
        print(f"{r['name']:<28} | {r['precision']:>7} | {r['recall']:>7} | {r['f05']:>7} | {r['fpr']:>6} | {r['p50']:>7} | {r['p95']:>7}")

    print("\n=== ERROR ANALYSIS (Accuracy по типам шума, %) ===")
    categories = sorted(results[0]["slices"].keys())
    header = f"{'Модель':<28} | " + " | ".join(f"{c:>8}" for c in categories)
    print(header)
    print("-" * len(header))
    for r in results:
        row = " | ".join(f"{r['slices'].get(c, 0):>8}" for c in categories)
        print(f"{r['name']:<28} | {row}")