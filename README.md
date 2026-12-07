# 🧠 Biosafety & Company Offline RAG Assistant

> **Offline AI assistant that answers ONLY from your own indexed documents.**
> Powered by Qdrant + Ollama + Flask + React. No cloud. No hallucination.

---

## 📋 Table of Contents

1. [Architecture Overview](#architecture)
2. [Prerequisites](#prerequisites)
3. [Step-by-Step Setup](#setup)
4. [Running the System](#running)
5. [Indexing Your Documents](#indexing)
6. [Using the Assistant](#using)
7. [Updating Documents (Incremental Re-index)](#updating)
8. [Configuration Reference](#configuration)
9. [Project Structure](#structure)
10. [Troubleshooting](#troubleshooting)
11. [Performance Tips](#performance)

---

## 🏗️ Architecture Overview <a name="architecture"></a>

```
┌─────────────────────────────────────────────────────────────────────┐
│                     OFFLINE RAG PIPELINE                             │
│                                                                      │
│  docs/ (2TB)                                                         │
│    ├── PDF / DOCX / TXT / MD / XLSX / HTML                           │
│    │                                                                 │
│    ▼                                                                 │
│  [Parser] → [Chunker 512 tokens] → [nomic-embed-text 768-dim]        │
│                                            │                         │
│                                            ▼                         │
│                                     [Qdrant DB]  ←── disk + int8    │
│                                            │                         │
│  User query → [Embed query] → [Semantic search top-6]                │
│                                            │                         │
│                                    [Qwen3.5 4B]                     │
│                                            │                         │
│                               Answer + Source citations              │
│                                            │                         │
│                              [React Web UI :5173]                    │
└─────────────────────────────────────────────────────────────────────┘
```

**Key principle**: The LLM never uses outside knowledge. If the answer isn't in your docs, it says so.

---

## ✅ Prerequisites <a name="prerequisites"></a>

| Tool | Version | Install |
|---|---|---|
| Python | 3.11+ | Already installed |
| Node.js | 18+ | Already installed |
| Qdrant Binary | latest | https://github.com/qdrant/qdrant/releases/latest |
| Ollama | latest | https://ollama.com/download |
| CUDA Toolkit | 12.x | Usually auto-installed with driver |

**Your hardware**: RTX 3070 8GB + 16GB RAM ✅ More than enough.

---

## 🔧 Step-by-Step Setup <a name="setup"></a>

### Step 1 — Clone/open the project

```
cd e:\MyProjects\20260521_AI_Research\RAG_offline
```

### Step 2 — Install Python dependencies

```cmd
pip install -r requirements.txt
```

### Step 3 — Configure environment

```cmd
copy .env.example .env
```

Edit `.env` and set `DOCS_DIR` to your actual documents folder:

```env
DOCS_DIR=D:/MyDocuments/docs
```

> **Important**: Use forward slashes `/` in the path, even on Windows.

### Step 4 — Start Qdrant vector database (Native Binary)

**One-time download setup:**

1. Go to https://github.com/qdrant/qdrant/releases/latest
2. Download `qdrant-x86_64-pc-windows-msvc.zip`
3. Unzip it anywhere, e.g. `e:\qdrant\`

**Run Qdrant using the project config:**

```cmd
e:\qdrant\qdrant.exe --config-path e:\MyProjects\20260521_AI_Research\RAG_offline\qdrant-config.yaml
```

> **Tip:** Add `qdrant.exe` to your system PATH, then you can simply run from the project root:
> ```cmd
> qdrant.exe --config-path qdrant-config.yaml
> ```

Verify Qdrant is running: http://localhost:6333/dashboard

> ℹ️ No changes to `.env` or any Python code needed — the binary uses the same
> `localhost:6333` port. Your existing `qdrant_storage/` data is preserved.

### Step 5 — Install and start Ollama

Download from https://ollama.com/download and install.

Then pull the required models (run in a new terminal):

```cmd
:: Embedding model (~274 MB)
ollama pull nomic-embed-text

:: Answer LLM (~2.5 GB, fits in 8GB VRAM with plenty of room to spare)
ollama pull qwen3.5:4b
```

Verify Ollama is running:
```cmd
curl http://localhost:11434/api/tags
```

### Step 6 — Install frontend dependencies

```cmd
cd frontend
npm install
cd ..
```

---

## 🚀 Running the System <a name="running"></a>

You need **3 terminal windows**:

### Terminal 1 — Qdrant (if not already started)
```cmd
e:\qdrant\qdrant.exe --config-path e:\MyProjects\20260521_AI_Research\RAG_offline\qdrant-config.yaml
```

### Terminal 2 — Flask Backend
```cmd
cd e:\MyProjects\20260521_AI_Research\RAG_offline
python -m backend.main
```

API available at: http://localhost:8000

### Terminal 3 — React Frontend
```cmd
cd e:\MyProjects\20260521_AI_Research\RAG_offline\frontend
npm run dev
```

Open browser: **http://localhost:5173**

---

## 📂 Indexing Your Documents <a name="indexing"></a>

### Option A — Via the Web UI (Recommended)

1. Open http://localhost:5173
2. Click the **⟳ Re-index docs** button in the top-right
3. Choose **"➕ New files only"** (first time, same as all files)
4. Watch the status bar — it will show indexing progress
5. When done, you'll see "✅ Indexing complete!"

### Option B — Via CLI (for large initial indexing)

Run in the background overnight for 2TB of data:

```cmd
cd e:\MyProjects\20260521_AI_Research\RAG_offline
python -m ingestion.indexer --docs-dir "D:/YourDocs"
```

Force re-index all files:
```cmd
python -m ingestion.indexer --docs-dir "D:/YourDocs" --force-all
```

### ⏱️ Expected indexing time for 2TB

| Phase | Time estimate |
|---|---|
| PDF text extraction | 4–8 hours (CPU-bound) |
| Embedding (GPU) | 2–4 hours (RTX 3070) |
| Qdrant upsert | 30–60 minutes |
| **Total** | **6–12 hours** (run overnight) |

The indexer saves progress to SQLite. If interrupted, restart and it will **skip already-indexed files**.

### 📋 Monitoring progress via logs

All pipeline activity is written to rotating log files under `logs/`:

| File | Contents |
|---|---|
| `logs/indexing.log` | Per-file indexing: parse → chunk → embed → upsert timings, errors |
| `logs/api.log` | Chat requests, re-index triggers, stop requests |
| `logs/rag.log` | Everything (full audit trail) |
| `logs/errors.log` | Errors only |

**Tail indexing progress while a run is active:**

```cmd
powershell -Command "Get-Content logs\indexing.log -Wait -Tail 30"
```

Example indexing log lines:

```
2026-06-22 14:30:45.123 | INFO     | indexing   | indexer:_ingest_file:120 | [3/338] START biosafety/paper.pdf (842.3 KB)
2026-06-22 14:31:03.456 | SUCCESS  | indexing   | indexer:_ingest_file:220 | [3/338] OK biosafety/paper.pdf | 42 chunks, 185420 chars | parse=0.12s chunk=0.05s embed=18.20s upsert=0.30s total=18.67s
2026-06-22 14:31:04.100 | ERROR    | indexing   | indexer:_ingest_file:135 | [4/338] FAILED biosafety/bad.pdf | stage=parse | 0.08s | parse_failed: no extractable text
```

Set `LOG_LEVEL=DEBUG` in `.env` for batch-level embedding details. Logs rotate at 10 MB and are kept for 30 days by default.

---

## 💬 Using the Assistant <a name="using"></a>

1. Open http://localhost:5173
2. Type your question in the text box
3. Press **Enter** (or Shift+Enter for new line)
4. The assistant will respond with:
   - **Answer** grounded in your documents
   - **Source references** (click "▸ N sources referenced" to expand)
   - Each source shows: filename, chunk position, match score, and a text snippet

**If no relevant documents are found**, the assistant says:
> *"I could not find this information in the indexed documents."*

This is by design — **no hallucination**.

---

## 🔄 Updating Documents (Incremental Re-index) <a name="updating"></a>

When you add new documents to your `docs/` folder:

1. Simply click **⟳ Re-index docs** → **"➕ New files only"**
2. The system detects new/changed files by **MD5 hash + file size**
3. Only new/changed files are re-indexed (takes seconds to minutes, not hours)
4. The assistant immediately uses the updated knowledge

**No LLM retraining needed. Ever.**

The file tracker database is at `ingestion/tracker.db` (SQLite).

---

## ⚙️ Configuration Reference <a name="configuration"></a>

Edit `.env` to change any setting:

| Variable | Default | Description |
|---|---|---|
| `DOCS_DIR` | `docs` | Your documents root folder |
| `EMBED_MODEL` | `nomic-embed-text` | Ollama embedding model |
| `EMBED_BATCH_SIZE` | `8` | Chunks per embed request (lower = safer on 8GB VRAM) |
| `LLM_MODEL` | `qwen3.5:4b` | Ollama answer model |
| `CHUNK_SIZE` | `512` | Tokens per chunk |
| `CHUNK_OVERLAP` | `64` | Overlapping tokens between chunks |
| `TOP_K` | `6` | Number of chunks to retrieve per query |
| `SCORE_THRESHOLD` | `0.30` | Min similarity score (0–1) |
| `LLM_TEMPERATURE` | `0.1` | LLM creativity (0=strict, 1=creative) |
| `LOG_DIR` | `logs` | Directory for log files |
| `LOG_LEVEL` | `INFO` | Log verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `LOG_ROTATION` | `10 MB` | Rotate log files at this size |
| `LOG_RETENTION` | `30 days` | How long to keep rotated logs |

### Alternative models

| Use case | Model | VRAM |
|---|---|---|
| Lightweight | `qwen3:1.7b` | ~1.5GB |
| Default (recommended) | `qwen3.5:4b` | ~3GB |
| More capable | `qwen2.5:7b` | ~5GB |
| High accuracy | `llama3.1:8b` | ~6GB |
| Best quality | `qwen2.5:14b` | ~10GB ⚠️ OOM risk |

---

## 🗂️ Project Structure <a name="structure"></a>

```
RAG_offline/
├── .env                        ← Your settings (copy from .env.example)
├── .env.example                ← Settings template
├── docker-compose.yml          ← Legacy Docker setup (kept for reference)
├── qdrant-config.yaml          ← Qdrant native binary config (no Docker needed)
├── requirements.txt            ← Python dependencies
│
├── docs/                       ← 📁 PUT YOUR DOCUMENTS HERE
│   ├── biosafety/
│   └── company/
│
├── ingestion/
│   ├── config.py               ← All settings (reads .env)
│   ├── parser.py               ← PDF/DOCX/XLSX/HTML/TXT → text
│   ├── chunker.py              ← Split text into 512-token chunks
│   ├── embedder.py             ← nomic-embed-text via Ollama
│   ├── file_tracker.py         ← SQLite: track indexed files by hash
│   └── indexer.py              ← Orchestrate pipeline + CLI entry point
│
├── backend/
│   ├── main.py                 ← Flask: /chat /reindex /status /sources
│   ├── search.py               ← Semantic search via Qdrant
│   └── llm.py                  ← Qwen3.5 4B answer generation
│
├── frontend/
│   ├── src/
│   │   ├── App.jsx             ← Main chat UI
│   │   ├── index.css           ← Dark theme styles
│   │   └── components/
│   │       ├── ChatMessage.jsx ← Chat bubbles + markdown rendering
│   │       ├── SourceCard.jsx  ← Document source reference card
│   │       ├── ReindexButton.jsx ← Manual re-index trigger
│   │       └── StatusBar.jsx   ← Live system status
│   └── package.json
│
├── qdrant_storage/             ← Qdrant persistent storage (auto-created)
└── ingestion/tracker.db        ← SQLite file tracker (auto-created)
```

---

## 🔍 Troubleshooting <a name="troubleshooting"></a>

### "Cannot connect to Ollama"
```cmd
# Start Ollama service
ollama serve
# In another terminal, verify:
curl http://localhost:11434/api/tags
```

### "Qdrant collection not found"
```cmd
# Make sure Qdrant binary is running:
e:\qdrant\qdrant.exe --config-path qdrant-config.yaml
# Check Qdrant:
curl http://localhost:6333/collections
```

### "Empty content after parsing: some_file.pdf"
- Scanned PDFs are OCR'd automatically with **Tesseract** (offline). Install it
  (Windows: https://github.com/UB-Mannheim/tesseract/wiki — tick the extra
  language packs you need, plus "osd"). It is auto-detected on PATH or in
  `C:\Program Files\Tesseract-OCR\`; otherwise set `TESSERACT_CMD` in `.env`.
- Only pages without a usable text layer are OCR'd, so mixed PDFs work too.
- `OCR_LANGUAGES=auto` detects each page's script (Latin, Cyrillic, Arabic,
  Han, Devanagari, …) and picks matching language packs; or set a fixed list
  like `eng+deu+fra`. Latin pages use `OCR_LATIN_LANGUAGES`.
- Questions and answers stay **English-only**; non-English excerpts are
  translated into English by the LLM. For good retrieval of non-English
  documents switch to a multilingual embedder (`ollama pull bge-m3`,
  `EMBED_MODEL=bge-m3`, `EMBED_DIM=1024`) and re-index from scratch.

### Out of VRAM during embedding
- Default `EMBED_BATCH_SIZE=8` is tuned for RTX 3070 8GB
- If you still hit OOM, reduce to `4` in `.env`
- Or close other GPU-using apps
- Avoid chatting while a large initial index is running (both models compete for VRAM)

### Many `llama-server.exe` processes in `nvidia-smi`
This is **not normal** — a healthy Ollama setup shows 1–2 workers, not dozens.

**Cause:** Ollama worker leak under GPU memory pressure. Failed or hung embed requests can spawn new `llama-server.exe` processes without cleaning up old ones. Your indexing code runs sequentially; the leak is on the Ollama side.

**Symptom in logs:** `[WinError 10054] An existing connection was forcibly closed by the remote host` in `logs/errors.log` — Ollama is resetting connections under VRAM stress.

**Fix:**
```cmd
# 1. Stop indexing (UI Stop button or):
curl -X POST http://localhost:8000/api/reindex/stop

# 2. Kill all Ollama workers
taskkill /F /IM llama-server.exe /IM ollama.exe

# 3. Restart once
ollama serve

# 4. Verify (should respond in <1s)
curl http://localhost:11434/api/tags
```

**Prevent recurrence:**
- Keep `EMBED_BATCH_SIZE=8` in `.env` — **restart the Flask backend** after changing `.env` (settings load at startup; verify `batch_size=8` in `logs/indexing.log`)
- Set Windows **System Environment Variables** before `ollama serve`:
  - `OLLAMA_NUM_PARALLEL=1`
  - `OLLAMA_MAX_LOADED_MODELS=1`
- The app unloads the chat LLM before indexing and serializes all Ollama requests
- **Circuit breaker:** indexing stops automatically after 3 consecutive embed failures (check `stopped_reason: ollama_unhealthy` in `/api/status`)
- Check `logs/indexing.log` for repeated `Embedding failed after N attempts`

### Slow indexing
- The embedding model runs on GPU automatically via Ollama
- Check GPU usage: `nvidia-smi`
- If GPU is idle, ensure Ollama uses CUDA: check Ollama logs

### Re-index not detecting new files
- Ensure new files are inside the `DOCS_DIR` folder
- Check file extensions are in the supported list (see `config.py`)

---

## ⚡ Performance Tips <a name="performance"></a>

### For 2TB initial indexing

```cmd
:: Run overnight. Use this to check progress:
curl http://localhost:8000/api/status
```

### Reduce VRAM usage
```env
# In .env — use the lightweight 1.7B model instead
LLM_MODEL=qwen3:1.7b
```

### Speed up answer generation
```env
# More aggressive: fewer retrieved chunks
TOP_K=4
```

### Improve answer quality
```env
# Retrieve more context
TOP_K=8
CHUNK_SIZE=768
CHUNK_OVERLAP=96
```

### Storage estimate

| Documents | Approx. vector storage (int8 quantized) |
|---|---|
| 100 GB | ~2–5 GB |
| 500 GB | ~10–25 GB |
| 2 TB | ~40–100 GB |

Qdrant stores vectors on disk (SSD recommended), not in RAM.

---

## 📡 API Endpoints

| Method | URL | Description |
|---|---|---|
| `POST` | `/api/chat` | Ask a question, get answer + sources |
| `POST` | `/api/reindex` | Trigger re-indexing |
| `GET` | `/api/status` | Health check + stats (includes `indexing.recent_errors`) |
| `GET` | `/api/sources` | List tracked files (`?status=error` for failures only) |

Each file in `/api/sources` includes an `error_message` field when indexing failed (null for successful files). The web UI status bar shows **⚠ N indexing errors** — click to expand the error list.

### Example API calls

```bash
# List only failed files with error reasons
curl http://localhost:8000/api/sources?status=error

# Health + recent indexing errors
curl http://localhost:8000/api/status
```

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "What is Biosafety?", "top_k": 6}'
```

---

## 🔒 Security Notes

- This system is designed for **local/offline use only**
- Do not expose port 8000 or 5173 to the internet without authentication
- The `.env` file contains no secrets, but keep it private
- Qdrant has no authentication in this setup — suitable for local use only

---

*Built with: Qdrant · Ollama · Flask · React · nomic-embed-text · Qwen3.5*
