"""Record runs locally in MLflow, then promote the selected configuration if eligible."""
import argparse
import os
import csv
import hashlib
import json
from pathlib import Path
import tempfile

import mlflow

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
STATE = ROOT / "state"


def track(promote):
    summary = json.loads((OUT / "summary.json").read_text())
    with (OUT / "rankings.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    sha = hashlib.sha256((ROOT / "data/publications.csv").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if sha != summary["catalog"] or len(rows) != 1728:
        raise ValueError("Unexpected data")
    code = hashlib.sha256()
    for path in sorted((ROOT / "app").glob("*.py")):
        code.update(path.read_bytes().replace(b"\r\n", b"\n"))
    code_id = code.hexdigest()
    if code_id != summary["code_sha256"]:
        raise ValueError("Backend changed after evaluation")
    import sys
    sys.path.insert(0, str(ROOT))
    from app.evaluate import summarize
    typed = [{**r, "n": int(r["n"]),
              **{k:float(r[k]) for k in ("p5","p10","ndcg10","mrr10","recall10")}} for r in rows]
    if summarize(typed, sha) != summary:
        raise ValueError("Results do not match the summary")
    store = Path(os.getenv("INDEX_MLFLOW_DIR", STATE / "tracking")).resolve()
    store.mkdir(exist_ok=True, parents=True)
    os.chdir(store)
    mlflow.set_tracking_uri("sqlite:///" + str(store / "tracking.db"))
    mlflow.set_experiment("Paper Index v2 – " + code_id[:8])
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        for record in summary["totals"]:
            mode, n, split = record["mode"], record["n"], record["split"]
            part = [r for r in rows if (r["mode"], int(r["n"]), r["split"]) == (mode,n,split)]
            if len(part) != 72:
                raise ValueError("Incomplete split")
            path = Path(tmp) / "top10.csv"
            with path.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=part[0].keys())
                writer.writeheader()
                writer.writerows(part)
            with mlflow.start_run(run_name=f"{split} · {mode} · {n}") as run:
                mlflow.log_params(dict(mode=mode, history=n, split=split, profiles=len(part),
                                       data_sha256=sha, code_sha256=code_id,
                                       encoder="multilingual-e5-small", dimensions=384))
                mlflow.log_metrics({k:record[k] for k in ("p5","p10","recall10","ndcg10","mrr10")})
                mlflow.log_artifact(str(path))
                mlflow.log_artifact(str(ROOT / "data/models.json"))
                mlflow.log_artifact(str(OUT / "summary.json"))
    print("Recorded 24 runs. Candidate:", summary["mode"])
    if promote:
        if not summary["passed"]:
            raise SystemExit("Validation gate failed. Active release unchanged.")
        release = dict(catalog=sha, mode=summary["mode"], code_sha256=code_id,
                       validation=summary["validation"][summary["mode"]])
        target = ROOT / "data/release.json"
        partial = target.with_suffix(".tmp")
        partial.write_text(json.dumps(release, indent=2)+"\n")
        partial.replace(target)
        print("Release written. Restart the API to activate it.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--promote", action="store_true")
    track(parser.parse_args().promote)
