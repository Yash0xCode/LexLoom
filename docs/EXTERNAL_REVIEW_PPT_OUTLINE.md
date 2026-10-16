# LexLoom external review presentation outline

**Audience:** external technical/product reviewers

**Length:** 12 slides, approximately 10–12 minutes

**Status:** facts below reflect the completed review and verification snapshot in `EXTERNAL_REVIEW_PROJECT_SUMMARY.md`.

## 1. LexLoom: legal information and case workspace
- **Bullets:** AI-powered legal rights assistant for Indian citizens; local-first legal search and case organization.
- **Visual:** title slide with the four workflow areas: research, cases, documents, next steps.
- **Facts:** FastAPI backend; Next.js frontend; Ollama generation.
- **Speaker note:** LexLoom organizes legal information; it does not replace a qualified lawyer.

## 2. Problem statement and motivation
- **Bullets:** Users need to explain a matter, preserve context and evidence, find relevant legal material, and organize next steps.
- **Visual:** user journey from scattered facts and documents to a structured case workspace.
- **Facts:** Designed for Indian citizens seeking accessible legal information.
- **Speaker note:** Keep the framing grounded in the product's intended workflow; do not claim measured user impact.

## 3. Objectives and proposed solution
- **Bullets:** Collect a case through guided intake; search legal sources; preserve uploaded evidence and page provenance; return source-bounded information and organize next steps.
- **Visual:** Problem → Context → Evidence → Review → case workspace.
- **Facts:** Four-step case intake exists; complete post-fix browser acceptance remains outstanding.
- **Speaker note:** Separate implemented workflow intent from any parts not yet fully verified.

## 4. Implemented features and user workflows
- **Bullets:** Account access; dashboard and queries; legal research; cases and evidence; action plans; documents, resources, and help pages.
- **Visual:** feature map grouped by research, case workspace, and support.
- **Facts:** Backend tests cover protected routes, case/evidence behavior, retrieval, and processing; secondary product routes were not all end-to-end tested.
- **Speaker note:** Describe route families as implemented; call out the limits of this review's functional coverage.

## 5. Technology stack
- **Bullets:** Next.js 16.3.1, React, TypeScript; FastAPI, Pydantic, SQLAlchemy; Qdrant, BM25, BGE embeddings; Ollama; PyMuPDF and Tesseract OCR.
- **Visual:** stack grouped into interface, API/data, retrieval/generation, and documents.
- **Facts:** Local `qwen2.5:3b` primary; configured fallback `qwen2.5:7b-instruct` absent from reviewed machine.
- **Speaker note:** Name optional cross-encoder reranking separately from the tested retrieval arms.

## 6. System architecture
- **Bullets:** Browser UI calls FastAPI; API uses SQLAlchemy and local file storage; legal retrieval reads Qdrant and BM25; Ollama generates answers from retrieved context.
- **Visual:** editable native-shape architecture diagram: Browser → API → database/document processor/retriever → Ollama; retriever connects to Qdrant and BM25.
- **Facts:** Local BGE embeddings; optional cross-encoder reranker.
- **Speaker note:** The Ollama path does not require a paid AI API.

## 7. RAG pipeline and legal research
- **Bullets:** Query rewrite; sparse and dense retrieval; reciprocal-rank fusion; optional reranking; source and citation checks; grounded generation and no-source response. UPI example: BM25 ranks RBI Paras 6/7/9; dense ranks 6/7/12.
- **Visual:** request-to-answer retrieval pipeline.
- **Facts:** UPI BM25 scores: RBI Circular Paras 6/7/9 = 27.9212/19.7947/19.2104; dense similarity for Paras 6/7/12 = 0.7264/0.6980/0.6950. Hybrid included Paras 6/7/12 (fused scores not captured). Topic-filter mismatch was fixed; retrieval-only API skips generation.
- **Speaker note:** This is a representative local inspection, not a legal-accuracy benchmark or proof that all claims are entailed.

## 8. OCR and document processing
- **Bullets:** PyMuPDF extracts text page by page; Tesseract runs on images or sparse PDF pages; page-tagged chunks are indexed with evidence metadata.
- **Visual:** PDF/image → native extraction or OCR → page chunks → case-scoped index.
- **Facts:** English scanned image and PDF passed prior local tests; Tesseract 5.4.0 and `eng` available; `hin` missing.
- **Speaker note:** Hindi OCR remains unverified until `hin.traineddata` is installed and tested.

## 9. Case management and security
- **Bullets:** Four-step intake; case ownership checks on evidence routes; evidence retrieval carries case and user IDs; deleting evidence removes associated indexed chunks.
- **Visual:** User A → Case A → evidence chunks, with User B denied.
- **Facts:** Backend tests exercise cross-case chunk isolation; browser retest and deployment security review remain outstanding.
- **Speaker note:** Distinguish code-level authorization checks from a full security assessment.

## 10. Testing methodology and actual results
- **Bullets:** Backend tests against temporary SQLite and copied Qdrant; representative BM25/dense/hybrid passage inspection; frontend lint and production build.
- **Visual:** verified / partial / not run status table.
- **Facts:** Backend 42 passed; lint 0 errors and 11 warnings; build compiled and generated all 21 static pages; `git diff --check` clean.
- **Speaker note:** Tesseract/OCR and Ollama checks are local environment observations, not CI-wide guarantees.

## 11. Current limitations and future scope
- **Bullets:** Retrieval-based OOD gate is not calibrated; citation checks do not prove complete entailment; Hindi pack unavailable; configured 7B fallback missing; browser acceptance and secondary routes need more coverage.
- **Visual:** current limitations beside proposed evaluation and usability work.
- **Facts:** Cross-encoder comparison was not run because its model was not cached and no download was initiated.
- **Speaker note:** Future scope includes broader source/query evaluations, Hindi OCR verification, and end-to-end workflow coverage.

## 12. Conclusion and external review questions
- **Bullets:** LexLoom connects local legal retrieval, case organization, and document processing; review should focus on legal grounding, privacy, and reliability boundaries.
- **Visual:** concise recap and three questions: Are sources adequate? Are privacy controls sufficient? Which workflow should be validated next?
- **Facts:** No accuracy or user-impact percentage is claimed; the verified `origin/main` update is recorded in the final review report.
- **Speaker note:** Invite review of the assumptions and identify evidence needed before wider deployment.
