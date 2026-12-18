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
12. [Supported languages](#supported-languages)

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
│  [Parser] → [Chunker 512 tokens] → [bge-m3 1024-dim        ]        │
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
3. Extract qdrant.exe into the project root.
4. From the project root, install the official dashboard once while online.

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install-qdrant-dashboard.ps1
~~~

The installer verifies the dashboard archive and places its files in the
local static folder. For offline deployment, copy the complete static folder
alongside qdrant.exe. Start Qdrant from the project root so it finds those files.

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-qdrant.ps1
~~~

Open [Qdrant Dashboard](http://localhost:6333/dashboard). If it returns 404
while [the collections API](http://localhost:6333/collections) works, check
that `static/index.html` exists in the launch directory. Stop Qdrant with
Ctrl+C in its terminal and start it again after installing the dashboard.
The native configuration stores collections in `C:/qdrant_storage`.

### Step 5 — Install and start Ollama

Download from https://ollama.com/download and install.

Then pull the required models (run in a new terminal):

```cmd
:: Embedding model (~274 MB)
ollama pull bge-m3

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

Use one terminal for each service you need to start.

### Terminal 1 — Qdrant (if not already started)
```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-qdrant.ps1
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

The file tracker database is at `ingestion/tracker_multilingual.db` (SQLite).

---

## ⚙️ Configuration Reference <a name="configuration"></a>

Edit `.env` to change any setting:

| Variable | Default | Description |
|---|---|---|
| `DOCS_DIR` | `docs` | Your documents root folder |
| `EMBED_BACKEND` | `local` in .env.example | Standalone llama.cpp or `ollama` (when unset) |
| `EMBED_MODEL` | `bge-m3` | Embedding model |
| `EMBED_DIM` | `1024` | Vector dimensions for BGE-M3 |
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
│   ├── embedder.py             ← Local or Ollama embeddings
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
└── ingestion/tracker_multilingual.db        ← SQLite file tracker (auto-created)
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

### Qdrant socket error 10048

Windows reports this error when a second process tries to use an occupied
port. Use the launcher below. If Qdrant is already ready, it prints the
dashboard URL and exits. Continue with the backend and frontend. If it starts
Qdrant, leave that terminal open. To identify a conflicting process, run
`netstat -ano | findstr ":6333 :6334"` and check the listening PID in Task Manager.

### "Qdrant collection not found"
```cmd
# Make sure Qdrant binary is running:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-qdrant.ps1
# Check Qdrant:
curl http://localhost:6333/collections
```

### GPU acceleration for scanned PDFs

On Windows x64, install the updated dependencies in the project's virtual
environment with `python -m pip install -r requirements.txt`. Restart the backend
after updating. RapidOCR includes local models for text detection, orientation
and recognition. No model download is needed during indexing.

| Setting | Default | Effect |
|---|---|---|
| `OCR_GPU` | `true` | Try GPU OCR. Set to `false` to use Tesseract only. |
| `OCR_GPU_DPI` | `150` | Render resolution for GPU OCR. Raise it for small print. |
| `OCR_DPI` | `300` | Render resolution for Tesseract. |

With `OCR_LANGUAGES=auto`, ONNX Runtime selects the high-performance DirectML
adapter on Windows. The loader also accepts a CUDA provider if installed
with RapidOCR on another platform. Check `logs/indexing.log` for `GPU OCR ready`
and the per-file GPU and Tesseract page counts. Without a usable GPU, the
existing Tesseract pipeline runs automatically.

Tesseract detects scripts when its OSD pack is available. The GPU path tries
Han, Japanese, Latin and unidentified pages. Other scripts, low-confidence
results and GPU errors fall back to Tesseract. Explicit language packs such as
`OCR_LANGUAGES=eng+fra` select Tesseract when installed. Keep Tesseract and
your language packs installed for multilingual fallback.

Use `nvidia-smi` to monitor the local embedding worker and `ollama ps`
to check chat inference. File reading, PDF rendering, script detection,
chunking, tracking and database writes use the CPU and storage.

### "Empty content after parsing: some_file.pdf"
- Install **Tesseract** for offline script detection and CPU fallback
  (Windows: https://github.com/UB-Mannheim/tesseract/wiki — tick the extra
  language packs you need, plus "osd"). It is auto-detected on PATH or in
  `C:\Program Files\Tesseract-OCR\`; otherwise set `TESSERACT_CMD` in `.env`.
- Only pages without a usable text layer are OCR'd, so mixed PDFs work too.
- `OCR_LANGUAGES=auto` detects each page's script (Latin, Cyrillic, Arabic,
  Han, Devanagari, …) and picks matching language packs; or set a fixed list
  like `eng+deu+fra`. Latin pages use `OCR_LATIN_LANGUAGES`.

### Out of VRAM during embedding
- Default `EMBED_BATCH_SIZE=8` is tuned for RTX 3070 8GB
- If you still hit OOM, reduce to `4` in `.env`
- Or close other GPU-using apps
- Avoid chatting while a large initial index is running (both models compete for VRAM)

### Embedding connection resets on Windows

If indexing reports `WinError 10054`, compare the timestamp in
`logs/indexing.log` with `%LOCALAPPDATA%\Ollama\app.log`. An Ollama exit
at the same time indicates a server crash. The reset alone does not establish
a memory problem.

Set `EMBED_BACKEND=local` for BGE-M3. Indexing and search then share a
standalone llama.cpp worker on a private loopback port with a per-process
API key. This bypasses Ollama's HTTP service for embeddings. Ollama still
generates chat answers. The first request includes model startup time.
The worker exits after indexing or when the Python process exits normally.

1. Run `ollama pull bge-m3` once if the weights are missing. The worker looks
   for the BGE-M3 manifest and weights in the project’s `model_data` directory,
   then in `OLLAMA_MODELS` or the user's `.ollama/models`. To supply the GGUF
   directly, set `EMBED_GGUF_PATH` to its absolute path.
2. On Windows the worker uses
   `%LOCALAPPDATA%\Programs\Ollama\lib\ollama\llama-server.exe` when available.
   Otherwise install a compatible llama.cpp server on PATH or set
   `LLAMA_SERVER_PATH` to the executable. Keep its GPU libraries alongside it.
3. Restart Flask. Check `embed_backend` in `/api/status` and inspect
   `logs/local-embeddings.log` for worker errors. The model runs offline.
   GPU offloading is automatic when the runtime supports the GPU.
4. Keep the same BGE-M3 weights and 1024 dimensions for indexing and search.
   Use a new collection and tracker if changing models. For other models or
   an installation without llama.cpp, set `EMBED_BACKEND=ollama`.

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

## Supported languages

Questions, answers and document indexing accept **all languages except Korean**.
The assistant answers in the question’s language by default. You can request a
different supported language, even when the source documents use another one.

Examples of supported languages include the following. There is no allowlist.

- English, Spanish, French, German, Italian, Portuguese, Dutch, Swedish, Danish, Norwegian, Finnish and Icelandic
- Polish, Czech, Slovak, Hungarian, Romanian, Croatian, Serbian, Bulgarian, Ukrainian, Russian and Greek
- Chinese (Simplified and Traditional), Japanese, Vietnamese, Thai, Khmer, Lao, Burmese, Indonesian, Malay and Filipino
- Hindi, Bengali, Marathi, Urdu, Gujarati, Punjabi, Tamil, Telugu, Kannada, Malayalam, Sinhala and Nepali
- Arabic, Hebrew, Persian, Turkish, Armenian, Georgian, Kazakh and Uzbek
- Amharic, Swahili, Hausa, Yoruba, Zulu and Afrikaans

The app rejects questions containing Korean and blocks Korean in generated
answers. Indexing skips lines containing Korean, including mixed-language lines.
Other lines in the same file remain eligible. Automatic OCR skips pages detected
as Korean. Romanized Korean and text using only shared Chinese characters cannot
be reliably distinguished by this script check.

Retrieval and answer quality depend on the embedding and chat models. Scans
require matching Tesseract language packs. See [OCR setup](#troubleshooting).
System errors and the fixed message for zero search results remain in English.

### Upgrading an existing index

BGE-M3 uses 1024-dimensional vectors. Keep the old index intact by setting
these values in `.env` and using a fresh collection and tracker together.

```dotenv
EMBED_BACKEND=local
EMBED_MODEL=bge-m3
EMBED_DIM=1024
QDRANT_COLLECTION=rag_documents_multilingual
TRACKER_DB=ingestion/tracker_multilingual.db
```

With Ollama and Qdrant running, run these commands from the project root
in the activated Python environment, then restart the backend.

```cmd
ollama pull bge-m3
python -m ingestion.indexer --force-all
```
---

## 🔒 Security Notes

- This system is designed for **local/offline use only**
- Do not expose port 8000 or 5173 to the internet without authentication
- The `.env` file contains no secrets, but keep it private
- Qdrant has no authentication in this setup — suitable for local use only

---

*Built with: Qdrant · Ollama · Flask · React · bge-m3 · Qwen3.5*
