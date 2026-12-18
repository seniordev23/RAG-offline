# Page Provenance in an Offline Retrieval System for Biosafety Literature

**Research & Engineering Group** · Biosafety & Company Knowledge Systems Laboratory  
Technical report 02 · Revised 18 December 2026 · Original edition 24 June 2026  
Case study of `RAG_offline` · [Companion methods report](PhD_Technical_Report_Domain_Agnostic_Offline_RAG.md) · [Reproduction script](audit_reports.py)

## Abstract

A source link is useful to a reviewer only to the extent that it identifies the evidence behind a claim. This case study evaluates the relationship between PDF text extraction, passage segmentation and the availability of page references in a local retrieval-augmented generation system. A read-only census of 144 distinct biosafety PDFs found 737 physical pages. Of these, 735 contained at least 30 characters of machine-extracted text. Applying the project's recursive splitter to document-level text with page markers yielded 2,695 chunks. Only 734 (27.2%) contained a marker from which the current implementation could derive a page label. In a paired simulation, splitting the same text within individual page boundaries produced 2,690 chunks, each with a known source page at construction. The aggregate difference was five chunks. The principal weakness in this corpus was the loss of location information during segmentation. The findings motivate an evaluation of explicit page attribution and cross-page retrieval. They do not establish that the alternative segmentation improves factual accuracy, citation correctness or the quality of generated answers.

**Keywords** · bibliographic retrieval, biosafety literature, document provenance, PDF segmentation, multilingual retrieval, reproducible evaluation

## 1. Introduction

A researcher reviewing a literature synthesis must be able to open the cited document, identify the relevant edition and locate the passage that supports a statement. These tasks can fail independently. A correct filename may lead to a journal article whose printed pagination starts at 389, while the PDF viewer starts at page 1. A retrieval system can also return text from the correct article without retaining its position in that article.

This report studies the last problem in a collection of biosafety publications. It limits the application to bibliographic discovery, document navigation and evidence review. It does not evaluate the scientific validity of the underlying literature, the adequacy of institutional procedures or the suitability of generated text for operational decisions.

The research questions follow the sequence in which evidence passes through the system.

1. **Extraction.** How many pages qualify for OCR under the configured minimum text length, and how sensitive is this count to the threshold?
2. **Attribution.** How often can the implemented marker parser assign a location after document-level splitting?
3. **Alternative design.** How does the number of passages change when each page is split separately and the originating page remains available to the caller?

The experiment ends at segmentation. It requires no embedding, generation or modification of the live collection. This boundary permits inspection of a failure that can occur before any language model processes the question.

## 2. Context and prior work

The retrieval component of RAG selects passages for a generator [1]. Dense passage retrieval can rank semantically similar text even when the question and source use different wording [2]. Neither operation reconstructs location metadata lost during preprocessing. For scholarly use, an evidence record should preserve both the identity of the source and the location of the quoted material.

The revised implementation uses BGE-M3 [3] to encode passages and questions in the same 1,024-dimensional space. This makes multilingual discovery feasible as an engineering design. The present experiment does not estimate cross-language recall. In particular, a translated answer introduces two separate verification tasks. The reviewer must locate the original statement and judge whether its meaning survives translation.

Two local articles provide concrete bibliographic examples. Sewell's 1995 review [4] and the 2008 review by Kimman, Smit and Klein [5] both carry printed journal pagination. We checked their first-page bylines and journal headers against the local PDFs. Section 5 uses those observations as source-location examples, without treating either article as current institutional guidance.

## 3. Materials and methods

### 3.1 Corpus definition and chronology

**Table 1.** Distinct evidence populations used in the two reports. A file on disk, a successfully tracked record and a stored passage are different units of observation.

| Population | Date | Files | Observational status |
|---|---|---:|---|
| Earlier biosafety report | 24 June 2026 | 58 | Earlier edition reported 2,169 chunks. The original index was not reconstructed. |
| Biosafety filesystem census | 18 December 2026 | 144 | 737 PDF pages inspected directly. This is the study population. |
| Operational company index | 18 December 2026 | 6 | 1,060 vector records in a separate collection. Used only for the companion engineering audit. |

The census recursively enumerated PDF files under `docs/biosafety`. All 144 files opened and yielded page counts. There were 144 distinct SHA-256 digests. Byte-level uniqueness does not exclude republished material, different editions or near-duplicate articles. The median document length was four pages. No claim is made about the representativeness of the folder relative to the wider literature.

At inspection, the deployment read `DOCS_DIR=docs/company`. Neither the 144-file inventory nor the simulated chunk counts describe what a user would retrieve from that active collection. The June figures likewise cannot serve as a controlled baseline for measuring indexing growth. The source set and extraction path changed between observations.

### 3.2 Extraction audit

We used PyMuPDF 1.25.5 with Python 3.12.10 on Windows x64. For file $i$ and one-based physical page $j$, let $t_{ij}$ denote the text returned by `page.get_text("text")`. Let $L_{ij}$ be the number of Unicode characters remaining after trimming leading and trailing whitespace. For a threshold $h$, the candidate count is

$$
N_{\mathrm{sparse}}(h)=\sum_i\sum_j \mathbf{1}\{L_{ij}<h\}.
$$

The audit evaluates $h\in\{1,30,60\}$. The first threshold counts empty pages, the second reproduces the configured character cutoff and the third tests sensitivity to doubling it. A sparse page may be blank, image-based or poorly decoded. Counting characters cannot distinguish those cases, and a long text layer can still contain errors.

The production parser tries pdfplumber, PyPDF2 and PyMuPDF in sequence and can apply OCR to sparse pages. We deliberately used one extractor and disabled recognition in the descriptive audit to keep the input constant between segmentation conditions. The output is therefore a controlled reconstruction of the chunking stage. Production OCR demand and production passage counts can differ. MuPDF emitted a colour-profile error during replication. The run completed with all files represented. Rendering fidelity was not assessed.

### 3.3 Paired segmentation conditions

The audit applies the project's Hangul-line filter to each page and trims whitespace. It uses the project splitter with the cached `cl100k_base` encoding, a target length of 512 units and overlap of 64 units. The reproduction script stops if that encoding is unavailable. This prevents a silent switch to character counting during replication.

**Condition A — document-level markers.** Each nonempty page receives a one-based `[Page N]` prefix. The script joins these strings with blank lines, normalises repeated newlines and splits the resulting document. The implemented location parser extracts integers from markers inside each chunk. One integer gives a single page. Multiple distinct integers give a range from the minimum to the maximum. A continuation with no visible marker has no derived label.

**Condition B — independent page splitting.** The script calls the same splitter separately on each nonempty page, without adding a marker to the text. The enclosing page loop supplies the origin for every resulting segment. This simulation counts the outputs. It does not persist page metadata, change the production indexer or issue search requests. Marker removal and the new splitting boundary both affect the chunk count.

### 3.4 Outcome measures

Let $C_i$ be the set of chunks produced for document $i$ under condition A. Let $m(c)=1$ if the implemented parser returns a page label for chunk $c$, and zero otherwise. The passage-weighted label coverage and the fraction of documents affected by at least one missing label are

$$
P_{\mathrm{label}}=\frac{\sum_i\sum_{c\in C_i}m(c)}{\sum_i|C_i|},
\qquad
P_{\mathrm{affected}}=\frac{\sum_i\mathbf{1}\{\exists c\in C_i:m(c)=0\}}{144}.
$$

The first measure gives more weight to longer articles. The second weights each document equally. Neither measures whether a label identifies the complete supporting passage. Condition B gives each chunk a structurally known origin, so its label availability follows by construction. The empirical comparison concerns the number of resulting chunks and the potential loss of cross-page context.

## 4. Results

### 4.1 Text availability

**Table 2.** Sensitivity of the sparse-page count to the cutoff. The denominator is 737 physical pages in 144 files.

| Criterion after trimming | Candidate pages | Affected files | Candidate share |
|---|---:|---:|---:|
| Fewer than 1 character | 2 | 1 | 0.27% |
| Fewer than 30 characters | 2 | 1 | 0.27% |
| Fewer than 60 characters | 2 | 1 | 0.27% |

Both candidate pages were empty under this extractor. The remaining 735 had at least 60 characters. Raising the threshold from 30 to 60 would have selected no additional pages in this census. This distribution provides little information about performance on faint or heavily degraded scans.

### 4.2 Page-label retention

**Table 3.** Outcomes for the same 144 documents under two segmentation conditions.

| Measure | Document-level markers | Independent page splitting |
|---|---:|---:|
| Nonempty pages after filtering | 735 | 735 |
| Output chunks | 2,695 | 2,690 |
| Chunks with an inferable origin | 734 with a marker-derived label | 2,690 with enclosing page available |
| Chunks lacking an inferable origin | 1,961 | 0 by construction |
| Files with at least one unlabelled chunk | 139 | 0 by construction |
| Potential to include adjacent pages in one chunk | Yes | No |

Document-level label coverage was $734/2695=27.2\%$. At least one chunk lacked a page label in $139/144=96.5\%$ of files. Independent page splitting produced five fewer chunks, a relative difference of −0.19%. This small aggregate change does not establish that corresponding passages have the same content or boundaries.

The 734 labelled chunks and the 735 nonempty pages have different denominators. They cannot be subtracted to infer that exactly one physical page disappeared. A chunk can include several page markers and still contribute only one labelled record.

### 4.3 Interpretation across collections

In the operational company collection, the companion audit found 382 labelled chunks among 1,060 stored passages (36.0%). It also found that the marker parser reproduced every stored label, including missing values. Both observations are consistent with correctly implemented marker parsing that lacks access to page boundaries after splitting.

The 27.2% biosafety result and the 36.0% company result were obtained under different extraction conditions. One is a text-layer simulation and the other a persisted index audit. Differences in length, formatting, language and OCR could all influence the rates. Their difference cannot be attributed to subject matter.

## 5. Bibliographic traceability

### 5.1 Two worked examples

**Table 4.** First-page evidence inspected in the local files, with chunk counts from the text-layer simulation.

| Source | Physical PDF pages | Printed journal pages | Chunks in A | Labelled in A | Chunks in B |
|---|---:|---|---:|---:|---:|
| `080389.pdf`, Sewell [4] | 17 | 389–405 | 79 | 17 | 79 |
| `0014-08.pdf`, Kimman, Smit and Klein [5] | 23 | 403–425 | 94 | 23 | 93 |

For `080389.pdf`, a reader looking for the opening journal page 389 should navigate to physical PDF page 1. For `0014-08.pdf`, the corresponding opening journal page is 403. The article byline on the latter file identifies Tjeerd G. Kimman, Eric Smit and Michèl R. Klein. This corrects the authorship attributed to the review in the earlier report.

A useful reference for an opening-page bibliographic fact would read *Kimman, Smit and Klein (2008), journal p. 403, `0014-08.pdf`, PDF p. 1*. This is a manually checked example. It is not a recorded model response. Cover sheets and supplementary pages can change the relationship between printed and physical pagination, so the two examples do not justify a universal offset.

### 5.2 How a reviewer should inspect a result

The React interface displays source cards and can open a document through the Flask document route. When a physical page is available, a reviewer can navigate to the candidate page and inspect the passage in its original layout. Where the application exposes only a chunk ordinal, the reviewer should locate the excerpt in the source before assigning a printed or physical page number.

A proposed evidence record would contain the relative path, document digest, edition, physical page, optional printed page, character span and passage identifier. The present payload stores only a subset. Generated citation strings should be compared with the returned source records. Even a matching filename and valid page number leave the support for the claim to be judged.

## 6. Implications of the revised architecture

### 6.1 Scans and multilingual access

The revised OCR path uses RapidOCR with DirectML when the requested provider is available. The tested host selected an NVIDIA GeForce RTX 3070 Ti Laptop GPU. Tesseract remains available for script identification, unsupported scripts, low-confidence results and CPU-only systems. The [companion report](PhD_Technical_Report_Domain_Agnostic_Offline_RAG.md) describes the 37-page scanned company document whose parsing time fell from 219.94 seconds to approximately 53 seconds. Only two biosafety pages met the audit's sparse-page criterion. Extrapolating the scanned-document ratio to this folder would misrepresent the workload.

Questions may be asked in multiple languages, and the prompt requests an answer in the question's language unless another permitted language is specified. The software excludes Korean through a combination of script detection and prompt instructions. This can remove a whole multilingual line containing Hangul. Romanised Korean can remain. A scholarly review should record excluded material before making claims about coverage, particularly when author names or titles use more than one script.

### 6.2 Index continuity and grounding

The standalone BGE-M3 worker allows document and question embedding without calling Ollama's embedding service. The earlier service had experienced repeated connection resets. The active collection's paired vector comparison supports reuse of those particular vectors. The biosafety study did not compare the earlier 768-dimensional index against the current 1,024-dimensional representation. Those two representations require separate collections.

For the current defaults, the retriever requests up to six candidates above or at a cosine score of 0.30. The answer generator receives the surviving excerpts and citation instructions. With no eligible passages the system returns a fixed message. Where some evidence survives, a generated answer can still omit qualifications, mistranslate a phrase or cite a nearby passage. A score threshold cannot establish evidentiary sufficiency.

## 7. Proposed validation study

The next experiment should compare the deployed marker method, independent page splitting and a third method that retains a span-to-page map while permitting cross-page chunks. The third condition would allow long paragraphs to remain intact while recording all contributing pages. Implementations should be evaluated on frozen copies of the same documents.

| Endpoint | Measurement | Principal failure to inspect |
|---|---|---|
| Source retrieval | Proportion of questions with a reference document among the first six results | Confusion between similar titles or editions |
| Location accuracy | Proportion of reference spans for which the displayed page contains the evidence | Missing labels or ranges that omit the start of a passage |
| Citation support | Supported cited claims divided by all cited claims | Correct document attached to an unrelated statement |
| Completeness | Supported claims with a verifiable citation divided by all claims requiring evidence | Fluent text without an inspectable source |
| Abstention | False-answer rate on questions with no admissible evidence | Answer inferred from adjacent but insufficient passages |
| Review effort | Median time to locate the reference span, with failed attempts reported separately | Search burden transferred to the reader |

Construct the test set from bibliographic questions, edition comparisons, translated titles and passages that cross page boundaries. Include absent references and distractors with similar author names. Group near-duplicate publications within a single partition. Freeze the retrieval settings before scoring the held-out articles.

Two reviewers should independently annotate supporting spans and record physical and printed pagination separately. Report agreement before resolving disagreements. Estimate paired differences using document-level resampling, since chunks from one paper share vocabulary and may overlap. The present census supplies descriptive denominators. It provides no human judgements or confidence intervals for these proposed endpoints.

## 8. Limitations and conclusion

The census covers one private folder and one extraction implementation. The experiment does not measure OCR error, retrieval ranking, translation fidelity or generated answer accuracy. A PDF may contain extractable characters in the wrong reading order. References and running headers can also generate apparently strong matches. The known page origin in condition B does not guarantee that the page contains sufficient evidence by itself.

For this collection, most pages supplied text and most chunks lacked explicit location information. Those findings point to different engineering priorities for different document populations. GPU OCR merits consideration for scan-heavy archives. In the biosafety folder, preserving page identity across segmentation is the more directly supported research priority. A subsequent retrieval experiment should test whether the gain in traceability survives questions whose evidence spans several pages.

## References

1. Lewis, P., et al. (2020). [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401). *Advances in Neural Information Processing Systems*, 33, 9459–9474.
2. Karpukhin, V., et al. (2020). [Dense Passage Retrieval for Open-Domain Question Answering](https://aclanthology.org/2020.emnlp-main.550/). *Proceedings of EMNLP*, 6769–6781.
3. Chen, J., et al. (2024). [M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation](https://arxiv.org/abs/2402.03216). arXiv:2402.03216.
4. Sewell, D. L. (1995). [Laboratory-associated infections and biosafety](https://pubmed.ncbi.nlm.nih.gov/7553572/). *Clinical Microbiology Reviews*, 8(3), 389–405.
5. Kimman, T. G., Smit, E., & Klein, M. R. (2008). [Evidence-based biosafety: A review of the principles and effectiveness of microbiological containment measures](https://pubmed.ncbi.nlm.nih.gov/18625678/). *Clinical Microbiology Reviews*, 21(3), 403–425. DOI 10.1128/CMR.00014-08.

## Appendix A. Reproduction

The audit is tied to the working tree observed on 18 December 2026, based on Git commit `af16a04` with additional local changes. Preserve the matching [chunker](../../ingestion/chunker.py), [parser](../../ingestion/parser.py), [language rules](../../language.py), model-independent Python dependencies and cached tokenizer. The PDFs and reports reside under the locally ignored `docs/` directory. The repository alone cannot reconstruct the study population.

From the project root, activate the project environment and run the following command.

```powershell
python docs/paper/audit_reports.py biosafety
```

The recorded `corpus_sha256` is `4cb4bad0811c47c08a115327057e1c2bcceccef7407455c3fe80d2d069b13842`. The audit sorts the lowercase SHA-256 file digests, joins them with a single line feed between entries and hashes the ASCII result. This fingerprint preserves duplicate counts and ignores filenames. Each `examples` array gives PDF pages, chunks in A, labelled chunks in A and chunks in B, in that order.

The script reads local PDFs and prints aggregate counts. No Qdrant connection, Ollama request or live reindex is needed in this mode. Replication should first compare the file count, unique digest count and total page count. Matching aggregate counts cannot establish corpus identity. An authorised replication package should also retain a versioned per-file hash manifest under the same access conditions as the source collection.

## Appendix B. Separate deployment for future evaluation

For an approved future retrieval experiment, use a dedicated document root and fresh storage identifiers. The following settings are illustrative. They were not applied to the live service during this study.

```dotenv
DOCS_DIR=docs/biosafety
QDRANT_COLLECTION=biosafety_bgem3_eval_v1
TRACKER_DB=ingestion/tracker_biosafety_eval_v1.db
EMBED_BACKEND=local
EMBED_MODEL=bge-m3:latest
EMBED_DIM=1024
EMBED_BATCH_SIZE=8
OCR_ENABLED=true
OCR_LANGUAGES=auto
OCR_GPU=true
OCR_GPU_DPI=150
OCR_DPI=300
OCR_MIN_PAGE_CHARS=30
CHUNK_SIZE=512
CHUNK_OVERLAP=64
TOP_K=6
SCORE_THRESHOLD=0.30
```

Keep the reports, evaluation questions and annotations outside the ingestion root to prevent self-retrieval. A separate collection name provides experimental separation. Access control, data retention and review of individual source permissions remain deployment responsibilities.
