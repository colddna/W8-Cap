"""Search by meaning and by matching words, combined into one ranking.

Used by ask.py, view_store.py and retrieval_report.py, so all three see the same passages.
backend/app/services/hybrid_search.py is an identical copy for the website: change both together.

- Meaning: Chroma's embedding search. Good at everyday wording, poor at numbers
  ("range 22" and "range 23" look almost the same to it).
- Words: BM25, which favors passages holding the question's rarer words. A word followed
  by a number also counts as a pair, so "range 22" does not match "Article 22".
- The two rankings are merged by reciprocal rank fusion: a passage scores
  weight / (RRF_K + rank) in each list, and the scores are added.
"""
import math
import re
from collections import Counter

RRF_K = 60            # the usual constant; larger = flatter difference between ranks
WORD_WEIGHT = 1.0     # relative to 1.0 for meaning
POOL = 50             # how deep each ranking is read
K1, B = 1.5, 0.75     # standard BM25 settings

STOPWORDS = set("""a an and any are as at be been but by can could did do does for from get gets got had has have how i if in
is it its many me much my of on or our she he should so that the their them there they this to was we were what when where which
who will with would you your""".split())


def words(text: str) -> list[str]:
    """Lowercase words without plural endings, plus "range_22" pairs for a word followed by a number."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower().replace("'s", ""))
    raw = re.findall(r"[a-z]+|\d+(?:\.\d+)?", text)
    pairs = [f"{a}_{b}" for a, b in zip(raw, raw[1:]) if a.isalpha() and b[0].isdigit()]
    stem = lambda w: w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
    return [stem(w) for w in raw if w not in STOPWORDS] + pairs


class WordIndex:
    """BM25 over every passage in the collection, built in memory."""

    def __init__(self, ids: list[str], texts: list[str]):
        self.ids = ids
        self.counts = [Counter(words(t)) for t in texts]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = sum(self.lengths) / max(1, len(ids))
        self.holding = Counter(w for c in self.counts for w in c)

    def rank(self, question: str) -> list[str]:
        scores = [0.0] * len(self.ids)
        for w in set(words(question)):
            n = self.holding[w]
            if not n:
                continue
            idf = math.log(1 + (len(self.ids) - n + 0.5) / (n + 0.5))
            for i, c in enumerate(self.counts):
                if tf := c[w]:
                    scores[i] += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * self.lengths[i] / self.average))
        order = sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: -scores[i])
        return [self.ids[i] for i in order]


_indexes: dict = {}                                            # collection id -> WordIndex, built on first use


def _index(collection) -> WordIndex:
    if collection.id not in _indexes:
        everything = collection.get(include=["documents"])
        _indexes[collection.id] = WordIndex(everything["ids"], everything["documents"])
    return _indexes[collection.id]


def search(collection, question: str, n: int) -> list[dict]:
    """The n best passages: [{"id", "text", "meta", "distance"}]. Distance is the meaning score (lower = closer)."""
    r = collection.query(query_texts=[question], n_results=collection.count(),
                         include=["documents", "metadatas", "distances"])
    found = {i: {"id": i, "text": t, "meta": m, "distance": d}
             for i, t, m, d in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])}
    scores: dict[str, float] = {}
    for ranking, weight in ((r["ids"][0], 1.0), (_index(collection).rank(question), WORD_WEIGHT)):
        for rank, i in enumerate(ranking[:POOL], 1):
            scores[i] = scores.get(i, 0) + weight / (RRF_K + rank)
    best = sorted((i for i in scores if i in found), key=lambda i: (-scores[i], found[i]["distance"]))
    return [found[i] for i in best[:n]]
