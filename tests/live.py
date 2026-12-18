"""Read-only live service smoke test, with timings for the 12 annotated queries."""
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def call(path, text=None):
    headers = {"Content-Type": "application/json"}
    body = json.dumps({"text": text}).encode() if text else None
    request = Request("http://127.0.0.1:8338" + path, data=body, headers=headers)
    with urlopen(request, timeout=100) as response:
        return json.load(response)


if __name__ == "__main__":
    health = call("/health")
    assert health["status"] == "ok" and health["publications"] == 144
    assert len(call("/catalog")["papers"]) == 144
    assert "securitySchemes" not in call("/openapi.json")["components"]
    try:
        call("/search", "аб")
    except HTTPError as exc:
        assert exc.code == 422
    else:
        raise AssertionError("Invalid search accepted")
    questions = json.loads((ROOT / "data/evaluation.json").read_text(encoding="utf-8"))
    results = []
    for q in questions:
        hits = call("/search", q["question"])
        rank = next((i for i,h in enumerate(hits,1) if h["id"] in q["relevant"]),None)
        results.append({"id":q["id"], "rank":rank, "ids":[x["id"] for x in hits]})
    times = []
    before = call("/metrics")["cache"]["hits"]
    for q in questions * 3:
        t = perf_counter()
        call("/search", q["question"])
        times.append((perf_counter()-t)*1000)
    info = {"hits_at_1":sum(r["rank"]==1 for r in results),
            "hits_at_3":sum(r["rank"] is not None for r in results),
            "warm_requests":len(times), "cache_hits":call("/metrics")["cache"]["hits"]-before,
            "median_ms":round(median(times),2),"p95_ms":round(sorted(times)[34],2)}
    print(info)
    (ROOT / "results/search.json").write_text(json.dumps(dict(**info, queries=results), indent=2)+"\n")
    assert info['hits_at_1'] == len(questions), 'Unexpected change in retrieval results'
