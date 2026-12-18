"""Use the existing BGE-M3 GGUF weights without an Ollama server."""

import atexit
import json
import os
import re
import threading
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path

import httpx

from ingestion.config import settings
from ingestion.logging_setup import get_logger

log = get_logger("indexing")
_lock = threading.Lock()


def model_path() -> Path:
    if settings.embed_model not in {"bge-m3", "bge-m3:latest"} or settings.embed_dim != 1024:
        raise ValueError("Local embedding requires EMBED_MODEL=bge-m3 and EMBED_DIM=1024")
    if settings.embed_gguf_path:
        path = settings.embed_gguf_path
        if not path.is_file():
            raise FileNotFoundError(f"EMBED_GGUF_PATH does not exist: {path}")
        return path

    roots = [
        Path(__file__).resolve().parents[1] / "model_data",
        Path(os.getenv("OLLAMA_MODELS") or Path.home() / ".ollama" / "models"),
    ]
    for root in roots:
        manifest = root / "manifests/registry.ollama.ai/library/bge-m3/latest"
        if not manifest.is_file():
            continue
        for layer in json.loads(manifest.read_text(encoding="utf-8"))["layers"]:
            if layer["mediaType"] != "application/vnd.ollama.image.model":
                continue
            digest = layer["digest"]
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                raise ValueError(f"Invalid digest in {manifest}")
            path = root / "blobs" / digest.replace(":", "-")
            if path.is_file() and path.stat().st_size == layer["size"]:
                return path
    raise FileNotFoundError("Run 'ollama pull bge-m3' once or set EMBED_GGUF_PATH to a local BGE-M3 GGUF.")


def server_path() -> Path:
    if settings.llama_server_path:
        binary = settings.llama_server_path
    else:
        binary = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/lib/ollama/llama-server.exe"
        if not binary.is_file() and (installed := shutil.which("llama-server")):
            binary = Path(installed)
    if not binary.is_file():
        raise FileNotFoundError("Set LLAMA_SERVER_PATH to llama-server or use EMBED_BACKEND=ollama")
    return binary.resolve()


class _Worker:
    """One loopback-only llama.cpp child shared by the API and indexer."""

    def __init__(self):
        binary = server_path()
        env = os.environ.copy()
        # Ollama's Windows distribution keeps CUDA plugins in subdirectories.
        cuda = binary.parent / "cuda_v13" / "ggml-cuda.dll"
        if cuda.exists() and "GGML_BACKEND_PATH" not in env:
            env["GGML_BACKEND_PATH"] = str(cuda)
            env["PATH"] = str(cuda.parent) + os.pathsep + env.get("PATH", "")

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        key = secrets.token_hex(32)
        env["LLAMA_API_KEY"] = key
        settings.log_dir.mkdir(parents=True, exist_ok=True)
        logfile = settings.log_dir / "local-embeddings.log"
        with logfile.open("wb") as output:
            self.process = subprocess.Popen(
                [str(binary), "--model", str(model_path()), "--embedding", "--offline",
                 "--host", "127.0.0.1", "--port", str(port), "--no-webui",
                 "-c", "4096", "-np", "1", "-b", "2048", "-ub", "2048",
                 "-ngl", "auto", "--log-verbosity", "2"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env=env, stdout=output, stderr=subprocess.STDOUT,
            )
        self.client = httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=120,
            headers={"Authorization": f"Bearer {key}"},
        )
        try:
            deadline = time.monotonic() + 120
            while self.process.poll() is None and time.monotonic() < deadline:
                try:
                    if self.client.get("/health", timeout=1).is_success:
                        log.info("Local BGE-M3 ready (PID {})", self.process.pid)
                        return
                except httpx.TransportError:
                    pass
                time.sleep(0.2)
            raise RuntimeError(f"Local BGE-M3 failed to start. Check {logfile}")
        except BaseException:
            self.close()
            raise

    def close(self):
        self.client.close()
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def embed(self, texts):
        response = self.client.post("/v1/embeddings", json={"input": texts, "model": "bge-m3"})
        response.raise_for_status()
        data = sorted(response.json()["data"], key=lambda item: item["index"])
        if [item["index"] for item in data] != list(range(len(texts))):
            raise ValueError("Incomplete BGE-M3 embedding response")
        vectors = [item["embedding"] for item in data]
        if any(len(v) != settings.embed_dim for v in vectors):
            raise ValueError("Unexpected local BGE-M3 vector dimension")
        return vectors


_worker: _Worker | None = None


@atexit.register
def shutdown():
    global _worker
    with _lock:
        if _worker is not None:
            _worker.close()
            _worker = None


def embed(texts: list[str]) -> list[list[float]]:
    global _worker
    with _lock:
        for attempt in range(2):
            if _worker is None:
                _worker = _Worker()
            try:
                return _worker.embed(texts)
            except httpx.TransportError:
                _worker.close()
                _worker = None
                if attempt:
                    raise
                log.warning("Local embedding worker disconnected, restarting once")
