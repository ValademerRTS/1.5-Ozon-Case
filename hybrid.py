"""Catalog-constrained SAGE. No dependence on team pipeline or golden labels."""
import math
import re


from rapidfuzz import process
from rapidfuzz.distance import OSA

# Same keyboard convention and fallback brands as the team's V2.
LAT = "qwertyuiop[]asdfghjkl;'zxcvbnm,."
RU = "йцукенгшщзхъфывапролджэячсмитьбю"
SWITCH = str.maketrans(LAT + RU, RU + LAT)
LOOKALIKE = str.maketrans("aceopxykmhbt", "асеорхукмнвт")
BRANDS = frozenset("epica nemoloko splat вкусвилл danone activia parmalat valio hochland barilla makfa bonduelle".split())
DIGRAPHS = (("shch","щ"), ("sch","щ"), ("yo","е"), ("jo","йо"), ("zh","ж"),
            ("kh","х"), ("ts","ц"), ("ch","ч"), ("sh","ш"), ("yu","ю"),
            ("ju","ю"), ("ya","я"), ("ja","я"))
CYR = str.maketrans("abvgdezijklmnoprstufhcyw", "абвгдезийклмнопрстуфхцыв")


def transliterate(word):
    for latin, russian in DIGRAPHS:
        word = word.replace(latin, russian)
    return word.translate(CYR)


class CatalogCorrector:
    protect_known = True

    def __init__(self, frequencies, model=None, whitelist=(), weight=.75, keep_bonus=1.):
        self.freq = frequencies
        self.brands = BRANDS.union(whitelist)
        self.model = model
        self.weight = weight
        self.keep_bonus = keep_bonus
        self.ranked = 0
        self.vocab = [w for w in frequencies if w.isalpha()]

    def normalize_token(self, word):
        if word in self.brands or any(c.isdigit() for c in word):
            return word
        if re.search("[а-яё]", word) and re.search("[a-z]", word):
            mapped = word.translate(LOOKALIKE)
            if mapped in self.freq:
                return mapped
        if word not in self.freq and len(word) >= 3:
            layout = word.translate(SWITCH)
            if layout in self.freq or layout in self.brands:
                return layout
        if re.fullmatch("[a-z]{3,}", word):
            tr = transliterate(word)
            for candidate in (tr, tr + "ь"):
                if self.freq.get(candidate, 0) > 10 * self.freq.get(word, 0):
                    return candidate
        return word

    def join_tokens(self, tokens):
        merged = []
        i = 0
        while i < len(tokens):
            a = tokens[i]
            if i + 1 < len(tokens):
                b = tokens[i+1]
                if (a.isalpha() and b.isalpha() and a not in self.brands and b not in self.brands
                        and (a not in self.freq or b not in self.freq
                             or (min(len(a), len(b)) == 1 and self.freq.get(a+b, 0)
                                 > 10 * max(self.freq[a], self.freq[b])))
                        and a + b in self.freq):
                    merged.append(a + b)
                    i += 2
                    continue
            merged.append(a)
            i += 1
        return merged

    def terms(self, word):
        """Yield (candidate, OSA distance). A split uses None for distance."""
        if ((self.protect_known and word in self.freq) or word in self.brands or not word.isalpha()
                or not 3 <= len(word) <= 40):
            return
        for term, dist, _ in process.extract_iter(word, self.vocab, scorer=OSA.distance,
                                                  score_cutoff=2 if len(word) >= 5 else 1):
            if len(term) >= 2:
                yield term, dist
        for i in range(2, len(word) - 2):
            a, b = word[:i], word[i:]
            if a in self.freq and b in self.freq and (len(a) >= 3 or a in {"на", "из", "по", "от"}):
                yield a + " " + b, None

    def choices(self, word):
        options = {}
        for term, dist in self.terms(word):
            if dist is None:
                a, b = term.split()
                options[term] = .5 * (math.log1p(self.freq[a]) + math.log1p(self.freq[b])) - 3
            else:
                options[term] = math.log1p(self.freq[term]) - 4.5 * dist
        return [(word, 0.)] + sorted(options.items(), key=lambda x: (-x[1], x[0]))[:5]

    def normalized_tokens(self, query):
        tokens = query.lower().split()
        switched = [w.translate(SWITCH) for w in tokens]
        if (len(tokens) > 1 and all(w in self.freq for w in switched)
                and all(w not in self.brands for w in tokens)
                and any(w not in self.freq for w in tokens)
                and all(re.fullmatch(r"[a-z\[\];',.]+", w) for w in tokens)):
            tokens = switched
        else:
            tokens = [self.normalize_token(w) for w in tokens]
        return self.join_tokens(tokens)

    def candidates(self, query):
        tokens = self.normalized_tokens(query)
        original = " ".join(tokens)
        beam = [("", 0.)]
        for word in tokens:
            choices = self.choices(word)
            beam = [((text + " " + term).strip(), score + prior)
                    for text, score in beam for term, prior in choices]
            beam.sort(key=lambda x: (-x[1], x[0]))
            beam = beam[:8]
        return original, {**dict(beam), original: 0.}

    def run_pipeline(self, query):
        q = query.lower().strip()
        if not q or len(q) > 128:
            return dict(decision="KEEP", corrected=query, trace=[])
        source, prior = self.candidates(q)
        terms = list(prior)
        scores = [0.] * len(terms)
        if len(terms) > 1 and self.model is not None:
            self.ranked += 1
            scores = self.model.score(source, terms)
        trace = [dict(term=t, prior=prior[t], sage=s, keep=t == source,
                      total=prior[t] + self.weight*s + self.keep_bonus*(t == source))
                 for t, s in zip(terms, scores)]
        trace.sort(key=lambda x: -x["total"])
        best = trace[0]["term"]
        return dict(decision="KEEP" if best == q else "AUTO_FIX", corrected=best, trace=trace)

    def correct(self, query):
        result = self.run_pipeline(query)
        return query if result["decision"] == "KEEP" else result["corrected"]
