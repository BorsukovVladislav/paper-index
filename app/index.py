"""Build the Chroma index from pinned E5 weights and retrieve evidence for Qwen."""
from functools import lru_cache
import hashlib
import json

import chromadb
from chromadb.config import Settings
import numpy as np

from .engine import DATA, ROOT, STATE, Ranker, chunks, load
from .embedding import Encoder


class Library:
    def __init__(self):
        papers, self.sha = load()
        model = ROOT / "models/e5"
        model_sha = json.loads((DATA / "models.json").read_text())["embedding"]["sha256"]
        if hashlib.sha256((model / "model.onnx").read_bytes()).hexdigest() != model_sha:
            raise ValueError("Unexpected ONNX model")
        self.encoder = Encoder(model)
        STATE.mkdir(exist_ok=True)
        client = chromadb.PersistentClient(path=str(STATE / "chroma"),
                                          settings=Settings(anonymized_telemetry=False))
        self.db = client.get_or_create_collection(
            f"papers_v2_{self.sha[:12]}_{model_sha[:12]}", embedding_function=None,
            configuration={"hnsw": {"space": "cosine", "ef_search": 180}})
        pieces = [(f"{p['id']}-{n}", p, text)
                  for p in papers for n, text in enumerate(chunks(p))]
        known = set(self.db.get(include=[])["ids"])
        new = [row for row in pieces if row[0] not in known]
        for offset in range(0, len(new), 12):
            batch = new[offset:offset+12]
            vectors = self.encoder.encode([p["title"] + ". " + v for _, p, v in batch], "passage")
            self.db.upsert(ids=[key for key, _, _ in batch], embeddings=vectors.tolist(),
                           documents=[v for _, _, v in batch],
                           metadatas=[dict(paper=p["id"], topic=p["topic"]) for _, p, _ in batch])
        found = self.db.get(include=["embeddings"])
        by_id = dict(zip(found["ids"], found["embeddings"]))
        groups = {p["id"]: [] for p in papers}
        for key, p, _ in pieces:
            groups[p["id"]].append(by_id[key])
        array = np.stack([np.mean(group, axis=0) for group in groups.values()])
        self.rank = Ranker(papers, array)
        np.savez(STATE / "vectors.npz", vectors=array, sha=self.sha)

    @lru_cache(maxsize=128)
    def search(self, question):
        query = self.encoder.encode([question], "query")
        hits = self.db.query(query_embeddings=query.tolist(), n_results=self.db.count(),
                             include=["documents", "metadatas", "distances"])
        word = (self.rank.word @ self.rank.vectorizer.transform([question]).T).toarray().ravel()
        result = {}
        for meta, text, distance in zip(hits["metadatas"][0], hits["documents"][0], hits["distances"][0]):
            key = meta["paper"]
            i = self.rank.ids[key]
            semantic = min(1.0, max(0.0, (0.37 - distance)*2.7))
            score = 0.65 * semantic + 0.35 * word[i]
            if key not in result and score >= 0.26:
                result[key] = dict(id=key, title=self.rank.papers[i]["title"], passage=text,
                                   score=float(score))
        return sorted(result.values(), key=lambda h: -h["score"])[:3]
