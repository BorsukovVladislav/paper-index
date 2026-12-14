"""Convert the included UTF-8 corpus for use with file:// without fetch."""
import ast
import csv
import json
from pathlib import Path

root = Path(__file__).parent / "data"
with (root / "publications.csv").open(encoding="utf-8-sig", newline="") as src:
    papers = list(csv.DictReader(src))
assert len(set(p["sample_id"] for p in papers)) == len(papers) == 144
for p in papers:
    p["id"] = p.pop("sample_id")
    p["year"] = int(p.pop("published"))
    if p["keywords"].startswith("["):
        p["keywords"] = ", ".join(ast.literal_eval(p["keywords"]))
out = "globalThis.PAPERS = " + json.dumps(papers, ensure_ascii=False, indent=1) + ";\n"
(root / "papers.js").write_bytes(out.encode())

