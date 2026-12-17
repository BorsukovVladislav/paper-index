"""Deterministic comparison using the same scorer as the API."""
import csv
import json
from math import log2
from statistics import mean

import numpy as np

from .engine import ROOT, STATE, MODES, TOPICS, Ranker, load, backend_hash

RESULTS = ROOT / "results"
METRICS = ("p5", "p10", "recall10", "ndcg10", "mrr10")


def metrics(bits, relevant):
    weights = [1 / log2(i+2) for i in range(len(bits))]
    return dict(p5=sum(bits[:5])/5, p10=sum(bits)/10, recall10=sum(bits)/relevant,
                ndcg10=sum(v*w for v,w in zip(bits, weights))/sum(weights[:relevant]),
                mrr10=next((1/i for i,v in enumerate(bits, 1) if v), 0.0))


def scenarios(papers):
    for topic in TOPICS:
        ids = sorted(p["id"] for p in papers if p["topic"] == topic)
        if len(ids) != 24:
            raise ValueError(f"Expected 24 documents in {topic}")
        for split, pool in [("validation", ids[:12]), ("test", ids[12:])]:
            for i in range(len(pool)):
                for n in (1, 3, 5):
                    yield split, topic, (pool + pool)[i:i+n]


def aggregate(rows):
    return {k: round(mean(row[k] for row in rows), 6) for k in METRICS}


def evaluate(ranker):
    result = []
    for split, topic, ids in scenarios(ranker.papers):
        for mode in MODES:
            hits = ranker.rank(dict.fromkeys(ids, 1), {}, mode, limit=10, explain=False)
            top = [r["p"]["id"] for r in hits]
            if len(set(top)) != 10 or set(top).intersection(ids):
                raise ValueError("Invalid recommendation list")
            bits = [int(r["p"]["topic"] == topic) for r in hits]
            result.append(dict(split=split, topic=topic, n=len(ids), mode=mode,
                               seed=" ".join(ids), top=" ".join(top), **metrics(bits, 24-len(ids))))
    return result


def summarize(rows, sha):
    totals = []
    for split in ("validation", "test"):
        for n in (1, 3, 5):
            for mode in MODES:
                group = [r for r in rows if (r["split"], r["n"], r["mode"]) == (split, n, mode)]
                totals.append(dict(split=split, n=n, mode=mode, **aggregate(group)))
    validation = {m: aggregate([r for r in rows if r["mode"] == m and r["split"] == "validation"])
                  for m in MODES}
    winner = max(MODES[1:], key=lambda m: (validation[m]["ndcg10"], validation[m]["p5"]))
    passed = (validation[winner]["ndcg10"] > validation["year"]["ndcg10"]
              and validation[winner]["p5"] >= 0.70)
    return dict(catalog=sha, code_sha256=backend_hash(), totals=totals, validation=validation, mode=winner, passed=passed)


if __name__ == "__main__":
    papers, sha = load()
    vectors = np.load(STATE / "vectors.npz", allow_pickle=False)
    if str(vectors["sha"]) != sha:
        raise ValueError("Rebuild Chroma before evaluation")
    rows = evaluate(Ranker(papers, vectors["vectors"]))
    summary = summarize(rows, sha)
    RESULTS.mkdir(exist_ok=True)
    with (RESULTS / "rankings.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(summary["validation"], summary["mode"], summary["passed"])
