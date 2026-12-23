"""V2's edit and bigram scores on the RapidFuzz shortlist, without SymSpell."""
from collections import Counter
import math
import re
from itertools import pairwise

from hybrid import CatalogCorrector

# Same fallback, keyboard, costs and coefficients as V2 8cd74f3.
FALLBACK = {("сыр", "российский"): 5000, ("сок", "добрый"): 6000,
            ("молоко", "домик"): 4500, ("молоко", "простоквашино"): 7000,
            ("хлеб", "бородинский"): 4000, ("йогурт", "греческий"): 3500}
ROWS = ("йцукенгшщзхъ", "фывапролджэ", "ячсмитьбю")
POS = {c: (i, j) for i, row in enumerate(ROWS) for j, c in enumerate(row)}
SUB = {(a, b): .55 for a, (i, j) in POS.items() for b, (r, s) in POS.items()
       if a != b and max(abs(i-r), abs(j-s)) <= 1}
for a, b in ("оа", "еи", "ия", "зс", "дт", "бп", "гк", "вф", "жш"):
    SUB[a, b] = SUB[b, a] = .35


def weighted_distance(word, term):
    """V2 dynamic program with only three rows in memory."""
    prev = list(range(len(term)+1))
    older = None
    for i, a in enumerate(word, 1):
        row = [i]
        for j, b in enumerate(term, 1):
            cost = 0 if a == b else SUB.get((a, b), 1)
            best = min(prev[j]+1, row[-1]+1, prev[j-1]+cost)
            if i > 1 and j > 1 and a == term[j-2] and word[i-2] == b:
                best = min(best, older[j-2]+.75)
            row.append(best)
        older, prev = prev, row
    return round(prev[-1], 3)


def catalog_pairs(products, vocab):
    """Count product titles containing each adjacent pair once per product."""
    counts = Counter()
    for product in products:
        tokens = re.findall(r"[а-яa-z0-9]+", product["name"].lower().replace("ё", "е"))
        counts.update({(a, b) for a, b in pairwise(tokens) if a in vocab and b in vocab})
    return counts


class WeightedRapid(CatalogCorrector):
    def __init__(self, frequencies, model=None, whitelist=(), *, bigrams=None,
                 weight=.75, keep_bonus=1.):
        super().__init__(frequencies, model, whitelist, weight, keep_bonus)
        self.bigrams = FALLBACK if bigrams is None else bigrams
        self.denom = (sum(frequencies.values()) or 1) + .5 * (len(frequencies) or 1)
        self.context_queries = 0

    def unigram(self, term):
        return math.log((self.freq.get(term, 0) + .5) / self.denom)

    def bonus(self, prev, term):
        return 1.2 * math.log1p(self.bigrams.get((prev, term), 0)) if prev else 0.

    def base_scores(self, word):
        # Compute expensive distances only once, before expanding context paths.
        for term, dist in self.terms(word):
            if dist is None:
                # A word boundary is a separate RapidFuzz rule, not a V2 substitution.
                a, b = term.split()
                yield term, .5*(math.log1p(self.freq[a])+math.log1p(self.freq[b])) - 3
            else:
                yield term, self.unigram(term) - 4.5*weighted_distance(word, term)

    def relative(self, word, term, base, prev):
        # Compare on the V2 scale relative to keeping the unknown token.
        if " " in term:
            return base
        return round(round(base + self.bonus(prev, term), 3)
                     - round(self.unigram(word) + self.bonus(prev, word), 3), 3)

    def candidates(self, query):
        tokens = self.normalized_tokens(query)
        source = " ".join(tokens)
        beam = [("", 0.)]
        used_context = False
        for word in tokens:
            bases = list(self.base_scores(word))
            expanded = []
            for prefix, total in beam:
                prev = prefix.rsplit(" ", 1)[-1] if prefix else None
                scores = [(term, self.relative(word, term, base, prev)) for term, base in bases]
                if prev and bases and not used_context:
                    used_context = any(self.bigrams.get((prev, t)) for t, _ in bases)
                scores.sort(key=lambda x: (-x[1], x[0]))
                for term, prior in [(word, 0.)] + scores[:5]:
                    expanded.append(((prefix + " " + term).strip(), total + prior))
            expanded.sort(key=lambda x: (-x[1], x[0]))
            beam = expanded[:8]
        self.context_queries += int(used_context)
        return source, {**dict(beam), source: 0.}
