"""Content-based recommendations. No labels enter the history similarity matrices."""
import ast
import csv
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

import numpy as np
from nltk.stem.snowball import RussianStemmer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STATE = ROOT / "state"
TOPICS = dict(ml="Машинное обучение", nlp="Обработка текстов", graphs="Теория графов",
              optim="Оптимизация", numerical="Численные методы", algebra="Алгебра")
MODES = ("year", "word", "dense", "mix")
STEM = RussianStemmer()
STOP = set("для что это как при работе статье статьи между также или данной над под".split())


@lru_cache(maxsize=24000)
def stem(word):
    return STEM.stem(word)


def tokens(text):
    return [stem(t) for t in re.findall("[а-яa-z]{3,}", text.lower().replace("ё", "е")) if t not in STOP]


def load():
    src = DATA / "publications.csv"
    with src.open(encoding="utf-8-sig", newline="") as stream:
        papers = list(csv.DictReader(stream))
    for p in papers:
        p["id"] = p.pop("sample_id")
        p["year"] = int(p.pop("published"))
        if p["keywords"].startswith("["):
            p["keywords"] = ", ".join(ast.literal_eval(p["keywords"]))
        if p["topic"] not in TOPICS or not p["abstract"].strip():
            raise ValueError(p["id"])
    if len(set(p["id"] for p in papers)) != len(papers):
        raise ValueError("Duplicate publication")
    sha = hashlib.sha256(src.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return papers, sha


def chunks(paper):
    words = paper["abstract"].split()
    for start in range(0, len(words), 84):
        yield " ".join(words[start:start+108])
        if start + 108 >= len(words):
            break


class Ranker:
    def __init__(self, papers, embeddings):
        self.papers = papers
        self.ids = {p["id"]: i for i, p in enumerate(papers)}
        self.texts = [f"{p['title']} {p['title']} {p['abstract']}" for p in papers]
        self.vectorizer = TfidfVectorizer(tokenizer=tokens, token_pattern=None,
                                          sublinear_tf=True, ngram_range=(1, 2))
        self.word = self.vectorizer.fit_transform(self.texts)
        self.names = self.vectorizer.get_feature_names_out()
        word = (self.word @ self.word.T).toarray()
        self.vectors = normalize(embeddings)
        dense = np.clip(self.vectors @ self.vectors.T, 0, 1)
        self.scores = {"word": word, "dense": dense, "mix": (word+dense)/2,
                       "year": np.zeros_like(word)}

    def rank(self, ratings, weights, mode, limit=144, explain=True):
        positive = [self.ids[k] for k, v in ratings.items() if v == 1]
        negative = [self.ids[k] for k, v in ratings.items() if v == -1]
        matrix = self.scores[mode]
        def mean(indices):
            return matrix[indices].mean(axis=0) if indices else np.zeros(len(self.papers))
        attraction = mean(positive)
        penalty = 0.5 * mean(negative)
        bonus = np.array([0.05 * weights.get(p["topic"], 0) if mode != "year" else 0
                          for p in self.papers])
        score = attraction - penalty + bonus
        order = sorted((i for k, i in self.ids.items() if k not in ratings),
                       key=lambda i: (-score[i], -self.papers[i]["year"], self.papers[i]["id"]))
        answer = []
        for i in order[:limit]:
            p = self.papers[i]
            row = dict(p=p, score=float(score[i]), positive=float(attraction[i]),
                       penalty=float(penalty[i]), bonus=float(bonus[i]))
            if explain and positive and mode != "year":
                j = max(positive, key=lambda x: matrix[i, x])
                row["source"] = {"title": self.papers[j]["title"]}
                if mode != "dense":
                    products = self.word[i].multiply(self.word[j]).tocsr()
                    top = products.indices[np.argsort(-products.data)[:4]]
                    row["common"] = self.names[top].tolist()
            answer.append(row)
        return answer


def backend_hash():
    digest = hashlib.sha256()
    for path in sorted((ROOT / "app").glob("*.py")):
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def release(sha):
    path = DATA / "release.json"
    if not path.exists():
        return "mix"
    spec = json.loads(path.read_text(encoding="utf-8"))
    if spec["catalog"] != sha or spec["mode"] not in MODES[1:]:
        raise ValueError("Release does not match the catalog")
    if spec["code_sha256"] != backend_hash():
        raise ValueError("Release does not match the backend. Run evaluation and promotion.")
    return spec["mode"]
