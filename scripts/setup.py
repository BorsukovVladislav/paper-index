"""Download pinned public artifacts, verify their bytes and initialize local credentials."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models"
SPECS = json.loads((ROOT / "data/models.json").read_text())
E5 = SPECS["embedding"]["source"] + "/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/"
QWEN = SPECS["generator"]["source"] + "/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/"
BINARY = "https://github.com/ggml-org/llama.cpp/releases/download/b6241/llama-b6241-bin-ubuntu-x64.zip"


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url, path, checksum):
    if path.exists() and sha(path) == checksum:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".part")
    print("Downloading", path.name, flush=True)
    with urlopen(url, timeout=180) as src, temp.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    if sha(temp) != checksum:
        raise ValueError(f"SHA256 mismatch for {path.name}")
    temp.replace(path)


if __name__ == "__main__":
    fetch(E5 + "onnx/model_quantized.onnx", MODEL / "e5/model.onnx", SPECS["embedding"]["sha256"])
    fetch(E5 + "tokenizer.json", MODEL / "e5/tokenizer.json",
          "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39")
    fetch(QWEN + "qwen2.5-1.5b-instruct-q4_k_m.gguf", MODEL / "qwen.gguf", SPECS["generator"]["sha256"])
    runtime = MODEL / "llama"
    runtime.mkdir(exist_ok=True)
    archive = MODEL / "llama.zip"
    fetch(BINARY, archive, "a554e9899460fc3960f0c464a97dc765d8c817dfcc3d43e2840127bcabe74156")
    with zipfile.ZipFile(archive) as source:
        for item in source.namelist():
            name = Path(item).name
            if name == "llama-server" or ".so" in name or name.startswith("LICENSE"):
                target = runtime / name
                content = source.read(item)
                if not target.exists() or target.read_bytes() != content:
                    partial = runtime / (name + ".part")
                    partial.write_bytes(content)
                    partial.replace(target)
    launcher = runtime / "llama-server"
    if not os.access(launcher, os.X_OK):
        launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    env = ROOT / ".env"
    if not env.exists():
        with env.open("x", encoding="ascii") as out:
            os.chmod(env, 0o600)
            for key in ("GRAPH_PASSWORD", "INDEX_PASSWORD"):
                print(key + "=" + secrets.token_hex(14), file=out)
    (ROOT / "state").mkdir(exist_ok=True)
    print("Ready. Local user: reader. See INDEX_PASSWORD in .env.")
