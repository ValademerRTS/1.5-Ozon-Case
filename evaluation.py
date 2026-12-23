"""Scoring only. Predictors receive the raw query, never a Row."""
from collections import Counter
import csv
from dataclasses import dataclass


def norm(text):
    return text.lower().strip()


@dataclass(frozen=True)
class Row:
    id: str
    query: str
    expected: str
    change: bool
    group: str
    error_type: str
    split: str


def load_rows(path, split="test"):
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for record in csv.DictReader(f, delimiter=";"):
            record.pop("freq_3d", None)
            flag = record.pop("should_change")
            if flag not in ("0", "1") or record["split"] not in ("tune", "test"):
                raise ValueError(f"Bad flag or split for id={record['id']}")
            row = Row(**record, change=flag == "1")
            if not norm(row.query) or not all(map(norm, row.expected.split("|"))):
                raise ValueError(f"Empty query or answer for id={row.id}")
            rows.append(row)
    if len({r.id for r in rows}) != len(rows):
        raise ValueError("Duplicate ids")
    selected = [r for r in rows if split in ("all", r.split)]
    if not selected:
        raise ValueError(f"Empty split {split}")
    return selected


def outcome(row, prediction, legacy=False):
    q, p = norm(row.query), norm(prediction)
    allowed = list(map(norm, row.expected.split("|")))
    change = row.change
    if legacy:  # V-3-ML at 4141076
        allowed = allowed[:1]
        change = q != allowed[0]
    if not change:
        return "TN" if p == q or p in allowed else "BROKEN"
    if p == q:
        return "MISS"
    return "TP" if p in allowed else "WRONG"


def percent(n, d):
    return round(100 * n / d, 2) if d else 0.0


def metrics(events):
    c = Counter(events)
    tp, tn = c["TP"], c["TN"]
    fp, fn = c["BROKEN"] + c["WRONG"], c["MISS"] + c["WRONG"]
    return dict(n=c.total(), tp=tp, tn=tn, fp=fp, fn=fn, broken=c["BROKEN"],
                wrong=c["WRONG"], missed=c["MISS"], precision=percent(tp, tp + fp),
                recall=percent(tp, tp + fn), f05=percent(5 * tp, 5 * tp + 4 * fp + fn),
                fpr=percent(fp, fp + tn), clean_harm=percent(c["BROKEN"], tn + c["BROKEN"]),
                accuracy=percent(tp + tn, c.total()))
