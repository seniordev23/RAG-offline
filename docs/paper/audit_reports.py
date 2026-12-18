"""Reproduce the two descriptive audits without modifying either corpus or index.

Run from the repository root with Python 3.12 and the project environment.
The biosafety audit uses the cached cl100k_base encoding. No embedding or
generation service is called. Output contains aggregate statistics only.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import statistics
import sys

import fitz
from loguru import logger

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ingestion import chunker
from ingestion.config import settings
from ingestion.parser import _normalize_text
from language import without_korean_lines


def digest(path, algorithm):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def fingerprint(digests):
    """Hash the sorted multiset of hexadecimal file digests, without paths."""
    return hashlib.sha256("\n".join(sorted(digests)).encode("ascii")).hexdigest()


def biosafety():
    if getattr(chunker._get_tokenizer(), "name", None) != "cl100k_base":
        raise RuntimeError("The study requires the cl100k_base encoding.")
    files = sorted((ROOT / "docs/biosafety").rglob("*.pdf"))
    if not files:
        raise FileNotFoundError("No biosafety PDFs found")
    hashes = [digest(f, "sha256") for f in files]
    totals = Counter(files=len(files), unique_files=len(set(hashes)))
    lengths = []
    examples = {}
    for path in files:
        with fitz.open(path) as doc:
            raw = [p.get_text("text") for p in doc]
        lengths.append(len(raw))
        for threshold in (1, 30, 60):
            sparse = sum(len(t.strip()) < threshold for t in raw)
            totals[f"pages_lt_{threshold}"] += sparse
            totals[f"files_lt_{threshold}"] += int(sparse > 0)
        pages = [without_korean_lines(t).strip() for t in raw]
        joined = _normalize_text("\n\n".join(
            f"[Page {i}]\n{text}" for i, text in enumerate(pages, 1) if text
        ))
        chunks = chunker.chunk_text(joined, path, 512, 64)
        labelled = sum(bool(c.page_number) for c in chunks)
        # With one splitter call per page, the caller knows the origin of
        # each segment independently of any marker in its text.
        pagewise = sum(len(chunker.chunk_text(t, path, 512, 64)) for t in pages if t)
        if path.name in {"080389.pdf", "0014-08.pdf"}:
            examples[path.name] = [len(pages), len(chunks), labelled, pagewise]
        totals.update(pages=len(raw), with_text=sum(map(bool, pages)), chunks=len(chunks),
                      labelled=labelled, pagewise=pagewise,
                      missing_in_file=int(labelled < len(chunks)))
    return dict(totals, median_pages=statistics.median(lengths), examples=examples,
                corpus_sha256=fingerprint(hashes))


def active():
    from qdrant_client import QdrantClient

    uri = settings.tracker_db.resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        rows = db.execute(
            "SELECT filepath, chunk_count, md5_hash FROM indexed_files WHERE status='ok'"
        ).fetchall()
    finally:
        db.close()
    expected = {(src, i) for src, n, _ in rows for i in range(n)}
    observed, markers = set(), set()
    hashes = []
    counts = Counter(files=len(rows), expected=len(expected))
    for src, _, md5 in rows:
        path = settings.docs_dir / src
        if path.suffix.lower() != ".pdf":
            raise ValueError("This audit assumes a PDF-only collection")
        counts["matched_files"] += int(digest(path, "md5") == md5)
        hashes.append(digest(path, "sha256"))
        with fitz.open(path) as pdf:
            counts["pages"] += len(pdf)
    client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port,
                          check_compatibility=False)
    try:
        offset = None
        while True:
            batch, offset = client.scroll(
                settings.qdrant_collection, offset=offset, limit=128, with_vectors=False,
                with_payload=["source", "chunk_index", "page_number", "text"],
            )
            for point in batch:
                p = point.payload
                label = p.get("page_number")
                observed.add((p["source"], p["chunk_index"]))
                counts.update(points=1, labelled=int(bool(label)),
                              ranges=int("-" in str(label)),
                              mismatches=int(label != chunker._extract_page_numbers(p["text"])))
                markers.update((p["source"], n) for n in re.findall(r"\[Page (\d+)\]", p["text"]))
            if offset is None:
                break
    finally:
        client.close()
    return dict(counts, corpus_sha256=fingerprint(hashes),
                distinct_pairs=len(observed), missing=len(expected - observed),
                unexpected=len(observed - expected), distinct_markers=len(markers))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", choices=["active", "biosafety"])
    args = parser.parse_args()
    logger.remove()
    print(json.dumps(active() if args.audit == "active" else biosafety(), indent=2))
