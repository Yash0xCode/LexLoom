# LexLoom external review summary

## Project

LexLoom is a local-first legal information and case-workspace application. Its backend is FastAPI with SQLAlchemy; the frontend is Next.js. Legal search uses a hybrid retriever backed by a local BM25 index, Qdrant vectors, BGE embeddings, and optional cross-encoder reranking. Local generation is configured through Ollama. Uploaded case documents are stored under case-specific paths, extracted page by page with PyMuPDF, and sent to Tesseract OCR when PDF text is sparse or the source is an image.

The intended users are Indian citizens who need help organizing a legal matter and finding relevant legal information. The system is informational and does not replace a qualified lawyer. Current work is a focused audit of the existing implementation; UI pages and route names are not treated as proof that an end-to-end workflow is complete.

## Branch and review scope

Reviewed source branch: `custom-changes`, which was five commits ahead of `main` at review start and contains local Ollama generation, streaming, and legal-corpus updates. Existing frontend source edits in the original checkout were left untouched and excluded from publication. Verified source commits and focused backend fixes were published to `main` only; `custom-changes` was not a push target.

## Technology and request flow

- **Frontend:** Next.js 16.3.1, React, TypeScript, ESLint, and the existing frontend API client.
- **Backend:** FastAPI, Pydantic, SQLAlchemy, PyMuPDF, Pillow, pytesseract, Qdrant local storage, BM25, sentence-transformers/BGE embeddings, and an optional cross-encoder.
- **Generation:** Ollama through the existing local LLM clients. The checked-in configuration selects `qwen2.5:3b`; the configured `qwen2.5:7b-instruct` fallback was not installed on the reviewed machine.
- **Research flow:** frontend legal-search request → authenticated FastAPI route → query rewrite (when enabled) → BM25 and Qdrant retrieval → reciprocal-rank fusion → optional reranker → existing source/citation checks → Ollama grounded answer generation → response with sources, citations, confidence, grounding status, and latency.
- **Document flow:** authenticated case evidence upload → case-ownership check → extension/size validation and checksum → original file saved under the case directory → native extraction or local OCR → page-tagged chunks → evidence record/status → case/user scoped Qdrant indexing.

## Feature status based on this review

| Feature | Status | Evidence and limits |
|---|---|---|
| Authentication and API authorization | Implemented and verified by backend tests | Protected integration routes are exercised; this is not a deployment security audit. |
| Case creation and case intake | Implemented but not fully verified | Prior browser walkthrough exercised the four steps and submission; a legacy evidence schema error blocked upload. A post-fix full browser retest remains open. |
| Evidence upload, native PDF extraction, English OCR, page provenance | Implemented and verified in prior local tests | Test material extraction and English Tesseract were exercised; post-fix browser upload and indexing should still be repeated. |
| Hindi OCR | Partially implemented | The processor selects Hindi when `hin` is installed; `hin.traineddata` was absent, so Hindi was not tested. |
| Legal retrieval and citations | Implemented and partially verified | Actual BM25/dense/hybrid passage rankings were inspected and the API suite passed; reranker comparison and broad citation entailment remain unverified. |
| Streaming and local Ollama generation | Implemented and locally verified in earlier checks | Direct and configured client calls were measured; cold calls are slow and the configured fallback model is missing locally. |
| My Queries, Dashboard, Legal Research, My Cases, Action Plans, Documents, Resources, Help, Profile, notifications | Implemented at UI/API level but not fully verified | Route/source inspection is not evidence of end-to-end behavior; secondary routes were not all exercised in this review. |
| Notes, case timelines, chat, per-case evidence search | Implemented but not fully verified | Ownership and index-isolation code/tests exist; a complete browser workflow across these features was not run. |
| Fully calibrated retrieval-based out-of-domain abstention | Planned future work | `is_out_of_domain_by_retrieval()` remains a stub; no score threshold was chosen from the small evaluation sample. |
| Legal claim entailment evaluation and broader legal corpus coverage | Planned future work | Existing citation validation checks provenance/structure but does not prove all claims are entailed or establish comprehensive coverage. |

## Confirmed findings and fixes

- Frontend topic labels do not match the corpus taxonomy. In particular, the `traffic` label filtered out relevant RBI material. Known broad UI topics now avoid exact corpus filtering and return an explicit warning; the consumer label maps to `consumer_protection`.
- Retrieval-only legal search now calls retrieval directly and does not pay for hidden LLM generation.
- A clear recipe prompt (`How do I bake sourdough bread at high altitude?`) previously passed the permissive legal gate and retrieved unrelated statutes. The gate now catches that recipe phrasing while remaining permissive for ambiguous legal questions.
- Existing databases created before evidence document-processing fields were added were missing columns used by upload and processing. Startup's additive schema compatibility step now adds the required evidence columns.
- Configured SQLite URLs were silently ignored in favor of `./lexloom.db`. The DB engine now honors configured SQLite URLs, enabling safe isolated runs and honoring the configured database.
- The health test's point-count expectation was stale: the checked-in local legal collection contains 167 points, not 157.

## Retrieval observations

The comparison used the same local query and index for sparse BM25, dense Qdrant, and hybrid RRF. Scores are local retriever scores (BM25 relevance, dense similarity, or fused rank score) and are not directly comparable across methods.

| Query | Method and ranked results | Passage relevance observed |
|---|---|---|
| Unauthorized UPI transfer / customer liability | BM25: RBI Zero Liability Circular 2017, Para 6 (1st, 27.9212), Para 7 (2nd, 19.7947), Para 9 (3rd, 19.2104). Dense: Para 6 (1st, 0.7264), Para 7 (2nd, 0.6980), Para 12 (3rd, 0.6950). Hybrid: Paras 6, 7, and 12 (scores not captured in the run log). | Retrieved passages concern customer liability, transaction reporting and reversal, and burden of proof; these directly address unauthorized electronic transaction protections. |
| RBI guidance / banking fraud reporting | BM25: RBI Circular Paras 6 (1st, 23.2776), 7 (2nd, 22.729), 12 (3rd, 18.889). Dense: Para 7 (1st, 0.79575), Para 6 (2nd, 0.77266), RBI CMS Ombudsman Clause 10 (3rd, 0.73697). Hybrid placed Paras 6 and 7 at the top; hybrid scores were not captured. | First two results are directly on customer liability and reporting; CMS Ombudsman is relevant to escalation but is a different step in the complaint path. |
| Ambiguous fairness challenge | BM25: Consumer Protection Act 2(47) unfair trade practice (1st, 9.494), then BSA and BNS definitions. Dense: CPA 2(47) (1st, 0.5853), Constitution Article 32 (2nd, 0.5527), CPA 36 (3rd, 0.545). Hybrid: CPA 2(47), RBI CMS Clause 10, CPA 36; fused scores not captured. | Results are plausible starting points but do not establish which remedy applies. A safe answer needs facts and should not imply that a general fairness complaint automatically meets these provisions. |
| Clear off-topic recipe question | Before the OOD fix, BM25 returned BNSS anticipatory bail 482 (1st, 4.7548), BNSS 480 (2nd, 4.1786), and BNS criminal intimidation 351 (3rd, 4.045); dense and hybrid results were also unrelated. | The returned bail, fire-mischief, and other criminal-law passages did not support a cooking answer. The new explicit recipe pattern rejects the tested sourdough phrasing before retrieval. |

The UI's `traffic` filter previously returned no sources for the UPI prompt even though the unfiltered index returned the RBI passages above. Known broad UI labels now search without a misleading exact-domain filter and surface a warning. The five-query sample was not enough to calibrate a safe retrieval-based out-of-domain threshold, so none was introduced. Hybrid-plus-reranker was not evaluated because the cross-encoder model was not cached locally and no download was initiated. These observed passages support retrieval relevance for the tested RBI query; they do not prove every generated legal claim is entailed by its citation.

## Verification snapshot

- Focused backend regression checks passed: 13 tests, plus a separate legacy evidence-schema test (1 test).
- The first complete backend run used an incorrect BM25 path and produced 40 passed and 2 failed due to empty retrieval. The actual index is `backend/data/bm25/legal_index.pkl`; the two affected retrieval API checks then passed (2 tests). With the correct index, the complete suite passed: **42 passed, 1 existing Pydantic deprecation warning, in 721.26 seconds**. Pytest also reported a Qdrant client destructor warning during interpreter shutdown after completion.
- Prior frontend lint completed with zero errors and 11 existing unused-import warnings. Prior Next.js production build completed successfully. Frontend source was not changed during this review.
- Ollama was already running; no duplicate service was launched. `qwen2.5:3b` was present. A warm direct Ollama chat completed in about 1.46 s; first-call local inference was much slower. `qwen2.5:7b-instruct` was configured as fallback but absent locally; tests used installed `qwen3:1.7b` as the local fallback override.
- Local OCR successfully handled English image and scanned-PDF test material in the prior test pass. Tesseract 5.4.0 and `eng` were available; `hin` was not. Hindi OCR is therefore not verified and requires the Tesseract Hindi traineddata pack (`hin.traineddata`).
- The earlier browser intake run exposed a legacy DB schema error (`no such column: evidence.file_size`); the additive startup migration addresses this, but a complete post-fix browser retest remains outstanding.

## Known limitations and review gaps

- `is_out_of_domain_by_retrieval()` remains a stub; clear non-legal phrasing is rejected, but retrieval-score abstention is not calibrated.
- Citation provenance/structure is checked by the existing pipeline, but automated entailment validation cannot guarantee every legal claim is supported. Ambiguous queries should prompt for facts or receive cautious, source-bounded answers.
- Hindi OCR has not been tested because its local traineddata pack is missing.
- The browser workflow, post-fix evidence upload, all secondary product routes, and end-to-end case evidence access isolation were not fully re-run in this review. Do not treat route presence as verification.
- The 7B Ollama fallback is not installed on this machine. If it is desired as the actual fallback, install it with `ollama pull qwen2.5:7b-instruct`; otherwise configure an available local model.
- RAG cold-start latency is dominated by local BGE model initialization and/or model cold loading. The copied-collection dense search's first call was roughly 110 seconds in the measured run; warm repeats were below one second. Local CPU/model startup is the important distinction when reporting search latency.
- Local results do not constitute a legal accuracy benchmark, security assessment, or exhaustive feature acceptance test. Representative ambiguous and off-topic queries need broader evaluation, especially before changing abstention thresholds.
- The test-material archive's unsupported CSV returned a clear validation error in the previous API test; corrupt-file behavior and large-file limits should receive additional end-to-end coverage.

## Run locally (PowerShell)

Backend:

```powershell
Set-Location 'G:\Lexloom\LexLoom\backend'
.\.venv\Scripts\Activate.ps1
$env:LLM_PROVIDER = 'ollama'
$env:OLLAMA_BASE_URL = 'http://localhost:11434'
$env:OLLAMA_PRIMARY_MODEL = 'qwen2.5:3b'
$env:OLLAMA_FALLBACK_MODEL = 'qwen3:1.7b'
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Frontend (second terminal):

```powershell
Set-Location 'G:\Lexloom\LexLoom\frontend'
$env:NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8000/api/v1'
npm run dev
```

Before starting, run `ollama list` and ensure the intended primary/fallback models are installed. To install the optional fallback above: `ollama pull qwen3:1.7b`.

On a second PC, update code and install dependencies in PowerShell:

```powershell
Set-Location 'G:\Lexloom\LexLoom'
git fetch origin
git switch main
git pull --ff-only origin main
python -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
Set-Location frontend
npm ci
```

Install Ollama separately for Windows, then run `ollama pull qwen2.5:3b` and `ollama pull qwen3:1.7b` (or the configured 7B fallback). Then use the backend and frontend startup commands above. Preserve that PC's `.env`, database, uploads, and local model files; back up user data before replacing any local checkout.

## Publishing status

The target is GitHub `origin/main`. The final report records the verified main commit and remote result. Local databases, Qdrant runtime data, model files, secrets, and unrelated frontend source edits are excluded. No force-push, reset, or push to `custom-changes` is authorized.
