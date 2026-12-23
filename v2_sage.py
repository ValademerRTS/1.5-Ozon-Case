"""Rerank only V2 automatic spelling corrections. Preserve all earlier exits."""

FINAL_WEIGHT = 0.5
FINAL_KEEP_BONUS = -1.0


def active(query, result, normalized=False):
    if result["decision"] == "AUTO_FIX" or (normalized and result["decision"] == "KEEP"):
        return result["corrected"]
    return query


def variants(result, threshold):
    """Use V2's original scores and context. Keep at most eight full queries + input."""
    beam = [("", 0.)]
    untouched = []
    for step in result["trace"]:
        candidates = step.get("candidates", [])
        # V2 marks the winner of its scored AUTO_FIX branch as selected.
        # Layout-only, exact matches, joins, transliteration and Viterbi are fixed.
        if (step["decision"] == "AUTO_FIX" and candidates and candidates[0]["selected"]
                and candidates[0]["source"] not in {"layout", "viterbi", "translit"}):
            best = candidates[0]["score"]
            margin = step["delta"] - threshold
            options = [(c["term"], margin + c["score"] - best) for c in candidates]
            options.append((step["input"], 0.))
            untouched.append(step["input"])
        else:
            options = [(step["output"], 0.)]
            untouched.append(step["output"])
        beam = [((text + " " + term).strip(), score + prior)
                for text, score in beam for term, prior in options]
        beam.sort(key=lambda x: -x[1])
        beam = beam[:8]
    source = " ".join(untouched)
    return source, {**dict(beam), source: 0.}


class V2Reranker:
    def __init__(self, v2, model, weight=.75, keep_bonus=1., normalized=False):
        self.v2 = v2
        self.model = model
        self.weight = weight
        self.keep_bonus = keep_bonus
        self.normalized = normalized
        self.ranked = 0

    def trace(self, query):
        return self.rank(query, self.v2.run_pipeline(query))

    def rank(self, query, result):
        baseline = active(query, result, self.normalized)
        if result["decision"] != "AUTO_FIX" or len(query) > 128:
            return [dict(term=baseline, prior=0., sage=0., keep=True)]
        source, prior = variants(result, self.v2.T_AUTO)
        if len(prior) == 1:
            return [dict(term=baseline, prior=0., sage=0., keep=True)]
        terms = list(prior)
        scores = [0.] * len(terms)
        if self.model is not None:
            self.ranked += 1
            scores = self.model.score(source, terms)
        return [dict(term=t, prior=prior[t], sage=s, keep=t == source)
                for t, s in zip(terms, scores)]

    def correct(self, query):
        return choose(self.trace(query), self.weight, self.keep_bonus)

    def run_pipeline(self, query):
        result = self.v2.run_pipeline(query)
        trace = self.rank(query, result)
        if len(trace) == 1:
            return result
        winner = choose(trace, self.weight, self.keep_bonus)
        keep = winner.lower().strip() == query.lower().strip()
        return dict(result, decision="KEEP" if keep else "AUTO_FIX",
                    corrected=query if keep else winner,
                    v2_corrected=result["corrected"], sage_trace=trace)


def choose(trace, weight, bonus):
    return max(trace, key=lambda x: x["prior"] + weight*x["sage"] + bonus*x["keep"])["term"]
