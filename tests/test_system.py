from types import SimpleNamespace
import json
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import engine, generator, graph, main, evaluate


@pytest.fixture(scope="module")
def data():
    papers, sha = engine.load()
    return engine.Ranker(papers, np.eye(len(papers)))


def test_integrity(data):
    assert len(data.ids) == 144
    assert {sum(p["topic"] == t for p in data.papers) for t in engine.TOPICS} == {24}
    assert sum(len(list(engine.chunks(p))) for p in data.papers) == 168


def test_overlap():
    a,b = list(engine.chunks(dict(abstract=" ".join(map(str,range(140))))))
    assert a.split()[-24:] == b.split()[:24]


def test_stemming():
    assert engine.tokens("графы для графа") == ["граф","граф"]


@pytest.mark.parametrize("mode", engine.MODES)
def test_ranking(data, mode):
    a,b = list(data.ids)[:2]
    ranked = data.rank({a:1,b:-1},{"nlp":4},mode)
    assert len(ranked)==142
    assert all(r["p"]["id"] not in (a,b) for r in ranked)
    assert all(r["score"] == pytest.approx(r["positive"]-r["penalty"]+r["bonus"]) for r in ranked)
    assert all(x["score"]>=y["score"] for x,y in zip(ranked,ranked[1:]))


def test_cold_start(data):
    assert data.rank({}, {}, "mix") == data.rank({}, {}, "year")


def test_no_candidates(data):
    assert not data.rank(dict.fromkeys(data.ids,1), {}, "word")


def test_topic_weight(data):
    assert data.rank({}, {"nlp":3}, "mix")[0]["bonus"] == pytest.approx(.15)


def test_ontology():
    assert "graphs" in graph.related_topics()["nlp"]


def test_splits(data):
    all_sets = list(evaluate.scenarios(data.papers))
    assert len(all_sets) == 432
    v,t = [{i for split,_,ids in all_sets if split==s for i in ids}
           for s in ("validation","test")]
    assert len(v)==len(t)==72 and not v&t


def test_metrics():
    assert evaluate.metrics([1]*10, 20)["ndcg10"] == 1
    assert evaluate.metrics([0]*10, 20)["mrr10"] == 0
    assert evaluate.metrics([0,1]+[0]*8, 20)["mrr10"] == .5


def test_all_modes(data):
    rows = evaluate.evaluate(data)
    assert len(rows)==1728
    summary = evaluate.summarize(rows,"test")
    assert len(summary["totals"])==24
    for r in rows:
        if r["split"]=="test":
            r["ndcg10"]=0
    assert evaluate.summarize(rows,"test")["validation"]==summary["validation"]


def test_invalid_release(tmp_path,monkeypatch):
    monkeypatch.setattr(engine,"DATA",tmp_path)
    assert engine.release("unknown")=="mix"
    (tmp_path/"release.json").write_text('{"catalog":"bad","mode":"mix"}')
    with pytest.raises(ValueError):
        engine.release("unknown")


def test_no_evidence():
    assert generator.QwenGenerator().generate_structured("пусто",[]).answer == generator.NO_EVIDENCE


@pytest.mark.parametrize("refs", [[1],[0],[2],[]])
def test_citations(monkeypatch,refs):
    choice = dict(message=dict(content=json.dumps(dict(answer="Научный текст",citations=refs))),
                  finish_reason="stop")
    fake = MagicMock()
    fake.__enter__.return_value.read.return_value=json.dumps(dict(
        choices=[choice],usage=dict(prompt_tokens=30,completion_tokens=5)))
    monkeypatch.setattr(generator,"urlopen",lambda *a,**kw:fake)
    res=generator.QwenGenerator().generate_structured("Тема",[dict(title="статья",passage="фрагмент")])
    assert (res.answer != generator.NO_EVIDENCE) == (refs == [1])


@pytest.fixture
def client(data,monkeypatch):
    monkeypatch.setattr(main, "release", lambda sha: "mix")
    lib=SimpleNamespace(rank=data,db=MagicMock(),sha=engine.load()[1])
    lib.db.count.return_value=168
    lib.search=lambda question: []
    mock=MagicMock()
    mock.get.return_value=dict(weights={},mode="mix",ratings={},saved=[])
    monkeypatch.setattr(main,"Library",lambda:lib)
    monkeypatch.setattr(main,"Profiles",lambda *a:mock)
    monkeypatch.setattr(main.QwenGenerator,"health",lambda self:True)
    with TestClient(main.app) as test:
        yield test


def test_endpoints(client):
    for path in ("/","/health","/docs","/openapi.json","/profiles/math","/catalog","/recommendations/personal"):
        assert client.get(path).status_code==200
    assert "securitySchemes" not in client.get("/openapi.json").json()["components"]
    assert client.get("/profiles/other").status_code==422
    assert client.post("/ask",json={"text":"вопрос"}).json()["answer"]==generator.NO_EVIDENCE
    assert client.post("/ask",json={"text":"     "}).status_code==422


@pytest.mark.parametrize("field,value", [("weights",{"nlp":6}),("ratings",{"unknown":1}),
                                        ("weights",{"bad":1}),("saved",["bad"])])
def test_bad_profiles(client,field,value):
    assert client.put("/profiles/math",json={"mode":"mix",field:value}).status_code==422


def test_profile_update(client):
    assert client.put("/profiles/personal",json={"mode":"word","weights":{"ml":2}}).status_code==200


def test_reading(client, monkeypatch):
    from app import reading
    from io import BytesIO
    from urllib.parse import urlsplit
    papers = {p["id"] for p in engine.load()[0]}
    for key, entry in reading.SOURCES.items():
        assert key in papers and entry["article"].startswith("https://")
        if "pdf" in entry:
            assert urlsplit(entry["pdf"]).netloc in reading.HOSTS
    assert client.get("/papers/missing/pdf").status_code == 404
    key = next(k for k, v in reading.SOURCES.items() if "pdf" in v)
    fake = MagicMock()
    monkeypatch.setattr(reading, "build_opener", lambda handler: fake)
    fake.open.return_value = BytesIO(b"<html>Error</html>")
    assert client.get(f"/papers/{key}/pdf").status_code == 502
    fake.open.return_value = BytesIO(b"%PDF-1.6 test\n%%EOF")
    response = client.get(f"/papers/{key}/pdf")
    assert response.status_code == 200 and response.content.startswith(b"%PDF-")
    assert response.headers["content-disposition"] == "inline"
    with pytest.raises(ValueError):
        reading.read_pdf("https://example.org/file.pdf")
