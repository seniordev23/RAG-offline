# A Domain-Agnostic Framework for Offline Retrieval-Augmented Generation over Private Document Corpora

**Research & Engineering Group** · Applied Knowledge Systems Laboratory  
Technical report 01 · Revised 18 December 2026 · Original edition 24 June 2026  
Software artefact `RAG_offline` · [Companion case study](PhD_Technical_Report_Offline_RAG_Biosafety.md) · [Audit code](audit_reports.py)

## Abstract

A private document collection can be searchable on a single workstation while remaining difficult to audit. This study examines three conditions for transferring an offline retrieval system between collections. The system must extract usable text at a practical cost, preserve the geometry of an existing embedding index when the inference service changes, and retain sufficient provenance for a reader to inspect the retrieved evidence. We evaluated a Windows implementation using a 37-page scanned PDF, a six-file operational collection and an independent 144-file document inventory. On the scanned PDF, parsing took 219.94 seconds with the original Tesseract pipeline and 52.60–53.94 seconds with GPU-assisted RapidOCR. The extraction engine and rendering resolution changed together. Across 1,060 stored passages, the minimum cosine similarity between the stored and regenerated BGE-M3 vectors was 0.99999948. A separate metadata audit found a page label on only 382 passages (36.0%). These findings support a change of embedding runtime for this collection and identify a specific weakness in page attribution. The study leaves cross-domain answer accuracy, OCR fidelity and long-term reliability open to empirical evaluation.

**Keywords** · offline retrieval-augmented generation, multilingual information retrieval, optical character recognition, vector compatibility, evidence provenance

## 1. Research problem and scope

Retrieval-augmented generation (RAG) conditions a language model on evidence retrieved for a particular question [1]. Dense passage retrieval places queries and passages in a shared vector space [2]. In a private archive, the engineering problem also includes the stability of that space across software changes, the cost of extracting text from scans and the ability to identify the original source of an answer.

This report uses *domain-agnostic* to describe the reuse of the ingestion, retrieval and presentation components. The deployed prompt still identifies a biosafety and company assistant. Domain owners must define acceptable evidence, document currency and the conditions under which the system should decline a question. A shared implementation provides no estimate of performance in a new discipline.

Three research questions define the empirical work.

| Question | Unit of observation | Primary measurement |
|---|---|---|
| RQ1. How much does the revised OCR pipeline change parsing time? | Repeated processing of one scanned PDF | Wall-clock seconds from parsing start to text return |
| RQ2. Can a standalone embedding worker query the existing collection? | One paired vector per stored passage | Minimum and mean paired cosine similarity, output count |
| RQ3. Can readers locate the retrieved passage on a page? | One Qdrant payload per stored passage | Presence and internal consistency of page metadata |

RQ3 measures a prerequisite for verification. A separate human assessment would be necessary to establish that a page actually supports an answer.

## 2. Research design and evidence

### 2.1 Study populations

The active deployment used `docs/company`, `rag_documents_multilingual` and `ingestion/tracker_multilingual.db`. Its six PDFs comprised 413 physical pages. We treated the scanned 37-page file as a nested case within this collection. The [companion study](PhD_Technical_Report_Offline_RAG_Biosafety.md) examines a separate bibliographic collection without adding its records to the active index.

The revision draws on three kinds of evidence. A review of the working tree establishes how the software is configured. Local timing observations and service logs establish what occurred during particular runs. A read-only audit independently reconciles the tracker, filesystem and vector database. The counts in this report describe the workstation on 18 December 2026. The Git base was `af16a04` with additional local changes. Checking out that commit alone would omit the revised implementation.

### 2.2 Execution environment

| Component | Observed configuration |
|---|---|
| Host | Windows x64, Intel Core i9-12950HX, NVIDIA GeForce RTX 3070 Ti Laptop GPU, 8 GiB VRAM |
| Python and PDF rendering | CPython 3.12.10, PyMuPDF 1.25.5 |
| GPU OCR | RapidOCR 3.10.1, ONNX Runtime DirectML 1.24.4, bundled detection, orientation and recognition models |
| Script detection and fallback | Tesseract with OSD and installed language packs |
| Dense representation | BGE-M3 GGUF, 1,024 components, local llama.cpp worker, batches of eight passages |
| Storage | Qdrant 1.18.2, cosine distance setting, scalar INT8 quantisation, quantile 0.99 |
| Retrieval and generation | Up to six hits by default, score threshold 0.30, temperature 0.1, output cap 1,024 tokens |
| Chat model | `qwen2.5:0.5b` in the file-based configuration at inspection. Earlier experiments used `qwen3.5:4b`. |

The chat model was outside the paired embedding experiment. No comparison of generator quality follows from these settings. The chat model loaded by an already running process may differ from a subsequently edited environment file.

## 3. Reference architecture

```mermaid
flowchart TD
    A[Authorised files] --> B[Text extraction]
    B --> C{Sparse PDF page?}
    C -->|Yes| D[Script detection and OCR]
    C -->|No| E[Language policy and page markers]
    D --> E
    E --> F[Recursive chunking]
    F --> G[Local BGE-M3 worker]
    G -->|Passage vectors and payloads| H[(Qdrant)]
    I[Validated question] --> G
    G -->|Query vector| J[Cosine search]
    H --> J
    J --> K{Eligible passages?}
    K -->|No| L[Fixed abstention]
    K -->|Yes| M[Ollama chat with excerpts]
    M --> N[Output screening and source viewer]
```

**Figure 1.** The worker supplies both query and passage vectors. SQLite separately records file status and chat sessions. The figure suppresses retry and error paths for clarity.

### 3.1 Extraction and acceleration

The parser accepts PDF, DOCX, XLSX, HTML, Markdown and plain text. It reports legacy DOC and XLS inputs for conversion. Text decoding first attempts UTF-8 with optional byte-order mark and then uses an encoding estimate. The PDF path tries pdfplumber, PyPDF2 and PyMuPDF in order, selecting the first engine that returns text. It then examines individual pages. A stripped text layer shorter than 30 characters triggers an OCR attempt. A longer OCR result can replace the existing text. Character count is an inexpensive heuristic that can favour a longer but less accurate transcription.

In automatic mode the application renders a grayscale page at 150 dpi and uses Tesseract OSD when available. It tries RapidOCR for Han, Japanese, Latin and unidentified scripts. The Windows adapter selection favours the high-performance DirectML device. Separate sessions handle detection, orientation and recognition. The worker checks that each session selected the requested execution provider. This test does not establish that every individual operator ran on the GPU [4].

An empty result or mean recognition score below 0.80 triggers the Tesseract path at 300 dpi when available. Other identified scripts normally use the corresponding Tesseract packs. Explicit Tesseract language settings take precedence when Tesseract is installed. On machines without a usable GPU provider, the CPU path remains available. File enumeration, rendering, script detection, chunking, SQLite operations and database writes continue to use host resources.

### 3.2 Language policy

The interface and API accept multilingual questions and reject detected Hangul. The parser drops entire lines containing Hangul, including mixed-language lines. Automatic OCR can skip pages classified as Korean. Search also excludes matching legacy passages, and generation screens complete responses or individual streamed fragments. The prompt asks for the question's language unless a different permitted language is requested. The fixed empty-result message remains in English.

This is a script-based exclusion policy. Romanised Korean and text written entirely with shared characters may escape detection. A multilingual line can lose otherwise eligible content. An absence of language restrictions for other scripts does not imply equal model or OCR quality across languages. Evaluation should measure these errors separately from retrieval failures.

### 3.3 Segmentation, representation and retrieval

A recursive splitter prefers paragraph, line, sentence and word boundaries. It targets 512 units with up to 64 units of overlap. The counter uses `cl100k_base` when available and otherwise counts characters. Its lengths approximate the input consumed by BGE-M3. The application stores a relative source path, filename, chunk ordinal, total chunk count, text and optional page label with each vector.

BGE-M3 supports several representation strategies [3]. This implementation uses a single dense vector. For question $q$ and passage $p_i$, the scoring rule is

$$
s_i = \frac{f(q)^\top f(p_i)}{\|f(q)\|_2\,\|f(p_i)\|_2}.
$$

The application requests up to $k=6$ points with $s_i \geq 0.30$. Language filtering follows retrieval and can reduce the returned count. The score is a ranking signal. It has no calibrated interpretation as the probability of a correct answer. The current implementation does not rerank or automatically verify individual claims.

### 3.4 Separation of embedding and generation

The earlier backend sent embedding requests to Ollama. With `EMBED_BACKEND=local`, `ingestion/local_embeddings.py` starts a standalone llama.cpp process using the existing BGE-M3 GGUF. The executable on the evaluated host is distributed with Ollama. It binds to a dynamically selected loopback port, accepts an ephemeral API key and runs in offline mode. A process-local lock serialises requests. The client restores input order, checks the response indices and vector dimensions, and restarts the worker once after a transport failure. Indexing releases the worker on completion. The next request can incur a cold start.

Ollama remains the generation service. An empty eligible result set bypasses generation. With evidence present, the model receives numbered excerpts and instructions to cite filenames and pages or chunk ordinals. If the excerpts are insufficient, abstention depends on model behaviour. A missing collection can also yield an empty result set, so operators should inspect service status before interpreting an abstention as an absence of evidence.

## 4. Measurements and findings

### 4.1 RQ1 — Scanned document processing

**Table 1.** Parsing observations for `P020220310146236094747.pdf`. All 37 pages required OCR. Timings exclude embedding and database writes.

| Pipeline | Rendering | Observed seconds | Seconds per page |
|---|---|---:|---:|
| Tesseract baseline | 300 dpi | 219.94 | 5.94 |
| GPU-assisted run 1 | 150 dpi | 53.94 | 1.46 |
| GPU-assisted run 2 | 150 dpi | 52.60 | 1.42 |

The baseline-to-revised ratios were 4.08 and 4.18. Both revised runs returned 37 page markers and 41,779 characters. The original run reached 118 chunks before its embedding failure. The revised pipeline produced 113 chunks. This difference is material to retrieval and rules out treating the two text outputs as interchangeable without a transcription audit.

The comparison combines a different recognition model, a different resolution and different execution hardware. Halving the rendering resolution on each axis reduces the nominal pixel count by three quarters. The measurements therefore estimate the effect of this pipeline change on one file. They cannot isolate an independent GPU effect or predict a collection-wide speedup.

### 4.2 RQ2 — Reliability and vector compatibility

The incremental run recorded in `logs/indexing.log` from 16:28:28 to 16:33:20 local time on 18 December used the Ollama embedding endpoint with a batch size of one. Its internal timer reported 290.0 seconds for five files and 947 new chunks. All five files eventually succeeded. The log recorded 29 connection resets with four-second retry delays. The scheduled waits alone totalled 116 seconds, or 40.0% of the internal elapsed time. The waits are already included in the observed embedding durations.

At 16:29:38 an indexer read failure coincided with an Ollama process exit and subsequent restart. These observations identify the immediate loss of the server connection. They do not establish memory exhaustion or the cause of the native process failure.

For the migration test, we retrieved all 1,060 stored texts and vectors without writing to the collection. We regenerated the vectors in batches of eight through the standalone worker. Its startup log reported 25 of 25 model layers offloaded to the NVIDIA GPU. For each pair we computed the dot product of the unit-normalised vectors.

| Diagnostic | Observed value |
|---|---:|
| Paired passages | 1,060 |
| Minimum paired similarity | 0.99999948 |
| Mean paired similarity, rounded | 1.00000000 |
| Transport resets during this replay | 0 |
| Replay elapsed time, including read and startup overhead | 62.78 s |

Small excursions above unity before rounding arise from finite-precision arithmetic. This result supports reuse of the specific index with these weights. The replay used existing text and omitted PDF parsing and database writes. Dividing 290.0 by 62.78 would conflate different workloads. A separate two-file integration check wrote to an in-memory collection with the Ollama health and unload calls blocked. Both files completed.

### 4.3 RQ3 — Index integrity and provenance

The [aggregate audit](audit_reports.py) read the tracker in SQLite read-only mode and scrolled Qdrant payloads in batches of 128. It compared each successful file's recorded digest against the current file, then constructed the expected set of relative-path and zero-based chunk-ordinal pairs.

| Check | Result |
|---|---:|
| Current files matching tracker digests | 6 of 6 |
| Expected pairs / observed distinct pairs | 1,060 / 1,060 |
| Missing / unexpected pairs | 0 / 0 |
| Chunks with a single page label | 369 |
| Chunks with a page range | 13 |
| Chunks without a page label | 678 |
| Distinct source and page markers / physical pages | 405 / 413 |

The metadata agreed with the marker-extraction function for every stored passage. Nevertheless, only 36.0% had a page label. These results are compatible because a marker occurs near the start of a page and subsequent chunks can lack it. The 405 distinct markers measure representation of page starts. They do not establish correct locations for every passage. The companion study tests a different attribution method using page boundaries retained during extraction.

## 5. Domain adaptation protocol

A transfer should establish an independent unit of evaluation before the first indexing run.

1. **Define the corpus.** Record the authority, edition, access terms and intended use of each document. Keep evaluation questions and reports outside the ingestion tree.
2. **Isolate state.** Assign the corpus a unique `DOCS_DIR`, `TRACKER_DB` and `QDRANT_COLLECTION`. Configure chat storage separately where the population or access policy changes. Restart the backend so that it reads the intended settings.
3. **Record the representation.** Save the GGUF digest, tokenizer availability, extraction settings and model version. A model change requires a compatibility study or a fresh index. Equal dimensionality alone is insufficient.
4. **Adapt the interface.** Review the assistant identity, evidence rules, terminology, language policy and source display. The current persona is defined in `backend/llm.py`.
5. **Validate transfer.** Annotate questions with eligible sources, allowable answers and explicit reasons to abstain. Tune on a development partition and freeze the configuration before scoring the held-out documents.

**Table 2.** Proposed applications and transfer tests. Only the document audits described in this report and its companion were performed.

| Collection | Unit of authority | Test that could reveal a transfer failure |
|---|---|---|
| Legal research | Dated instrument and clause | Distinguish two editions sharing the same clause number |
| Clinical literature | Publication and study population | Identify which paper contains a cited table |
| Engineering | Drawing and revision | Reject a superseded drawing with a similar title |
| Corporate policy | Policy identifier and effective date | Rank the current policy above an archived copy |
| Environmental reporting | Reporting year and scope | Preserve units and year across translated queries |
| University library | Edition, author and page | Resolve identical titles by different authors |
| Biosafety bibliography | Article and journal pagination | Distinguish printed pagination from PDF page indices |

## 6. Evaluation protocol for a subsequent study

A defensible comparison would stratify by source language, scan quality, document family and answerability. Keep related editions together when splitting the collection. Include cross-language questions and questions whose answers are absent. Compare lexical retrieval, dense retrieval and a prespecified hybrid baseline on identical document versions. Report Recall@6 and reciprocal rank for answerable questions, and false-answer rates for unanswerable questions.

For OCR, independently transcribe sampled pages. Report character error rate and word error rate where word segmentation is meaningful. Cross recognition engine and rendering resolution in a controlled experiment, including 150 and 300 dpi. Separate cold starts from steady-state measurements and report median and 95th-percentile latency. For citations, ask two independent reviewers to judge whether each cited location supports the associated claim. Report agreement before adjudication.

Observations from the same PDF are correlated. Estimate uncertainty by resampling documents rather than counting overlapping chunks as independent trials. With six operational files and one fully scanned timing case, the present work supports descriptive reporting only. No terabyte-scale throughput projection follows from these results.

## 7. Operational boundaries and conclusion

Local inference reduces the need to transmit documents to an external provider. The supplied Flask and Qdrant configurations can listen on all network interfaces. Local inference by itself does not enforce isolation, authorisation or retention limits. SQLite history, logs, point payloads and source previews all require access controls appropriate to the corpus.

The file tracker uses relative paths, sizes and MD5 digests for change detection. It does not encode every change in OCR configuration or model version. The indexer allocates fresh point identifiers during insertion. A forced pass into an existing collection can therefore leave duplicate or obsolete records. For controlled comparisons, create a fresh collection and tracker, inspect the pair counts, then switch the application to the verified state.

The strongest result is the measured compatibility of two embedding paths with a specific existing collection. For the scanned case, the revised extraction pipeline also reduced latency substantially. The main obstacle to a defensible evidence trail is the loss of page context during segmentation. The next evaluation should measure whether explicit page metadata improves citation verification while preserving retrieval across page boundaries.

## References

1. Lewis, P., et al. (2020). [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401). *Advances in Neural Information Processing Systems*, 33, 9459–9474.
2. Karpukhin, V., et al. (2020). [Dense Passage Retrieval for Open-Domain Question Answering](https://aclanthology.org/2020.emnlp-main.550/). *Proceedings of EMNLP*, 6769–6781.
3. Chen, J., et al. (2024). [M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation](https://arxiv.org/abs/2402.03216). arXiv:2402.03216.
4. Microsoft. [DirectML execution provider](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html). ONNX Runtime documentation.

## Appendix A. Reproduction and deployment

Run from the root of the revised working tree with its Python environment activated. The first command runs the unit tests. The second requires the operational PDFs, their tracker and a running Qdrant instance. It prints counts and does not request vectors or modify the index.

```powershell
python -m unittest discover -s tests
python docs/paper/audit_reports.py active
```

The recorded `corpus_sha256` is `f234be9ebba5aaf3eac496da07e4dc5ce0fc6bd2cc24faa3b3e9aa4ccc8dd461`. The audit sorts the lowercase SHA-256 file digests, joins them with a single line feed between entries and hashes the ASCII result. This fingerprint preserves duplicate counts and ignores filenames.

The revision check passed 13 tests covering language policy, OCR routing, fallback behaviour and embedding client behaviour. Mocked tests complement the hardware observations. They provide no benchmark of natural-language accuracy.

For an offline Windows x64 installation, prepare a matching Python 3.12 wheel directory on a connected host with `python -m pip download -r requirements.txt -d offline_packages`. On the target, run `python -m pip install --no-index --find-links offline_packages -r requirements.txt`. The pinned Windows packages supply RapidOCR weights and DirectML runtime libraries. Stage the graphics driver, Visual C++ runtime, Tesseract and language packs, tokenizer cache, Qdrant executable, standalone llama.cpp executable and libraries, BGE-M3 weights, chat runtime and model separately. Test with external connectivity disabled before describing an installation as air-gapped.

The BGE-M3 model blob used for comparison had SHA-256 `daec91ffb5dd0c27411bd71f29932917c49cf529a641d0168496c3a501e3062c`. The current Git tree excludes `model_data/`. The local loader searches the project model cache and the configured or default Ollama model directory. Explicit paths can be supplied with `EMBED_GGUF_PATH` and `LLAMA_SERVER_PATH`.

## Appendix B. Implementation map

| Research function | Source artefacts |
|---|---|
| Parsing and OCR routing | [Parser](../../ingestion/parser.py), [OCR](../../ingestion/ocr.py), [GPU sessions](../../ingestion/gpu_ocr.py) |
| State and segmentation | [File tracker](../../ingestion/file_tracker.py), [chunker](../../ingestion/chunker.py), [indexer](../../ingestion/indexer.py) |
| Representation and inference | [Embedding dispatch](../../ingestion/embedder.py), [local worker](../../ingestion/local_embeddings.py), [search](../../backend/search.py), [generation](../../backend/llm.py) |
| User access and policy | [API](../../backend/main.py), [language rules](../../language.py), [source viewer](../../frontend/src/components/DocumentViewer.jsx) |
| Native database and dashboard | [Startup check](../../start-qdrant.ps1), [dashboard installer](../../install-qdrant-dashboard.ps1), [deployment guide](../../README.md) |

The Windows launcher checks the configured ports and reuses a ready Qdrant service. The dashboard depends on separate static assets. For repeatability, verify collection identity and count through the API even if the dashboard loads successfully.
