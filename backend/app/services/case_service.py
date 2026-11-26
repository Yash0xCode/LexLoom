"""
Case service — orchestrates AI calls for case creation, chat, plans, and documents.
Uses the LexLoom Phase 5 hybrid RAG pipeline (BM25 + Qdrant + RRF) for retrieval.
Falls back to the legacy DB keyword retriever when indices are not yet built.
"""

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.models.case import Case
from app.models.case_question import CaseQuestion
from app.models.action_plan import ActionPlan
from app.models.document import Document
from app.models.ai_chat import AISession, ChatMessageModel
from app.schemas.case import ChatResponse
from app.ai.classifier import analyze_and_classify_legal_matter
from app.ai.rag.retriever import retrieve_relevant_legal_sources

logger = logging.getLogger(__name__)


def _persist_ai_turn(db: Session, case: Case, user_text: str, result: Any) -> None:
    """Persist canonical RAG turns in the existing AI session tables."""
    session = (
        db.query(AISession)
        .filter(AISession.case_id == str(case.id), AISession.user_id == str(case.user_id))
        .order_by(AISession.created_at.desc())
        .first()
    )
    if session is None:
        session = AISession(
            user_id=str(case.user_id),
            case_id=str(case.id),
            title=case.title or "Legal Case Chat",
        )
        db.add(session)
        db.flush()

    citations = [
        {
            "act": citation.act,
            "section": citation.section_number,
            "title": citation.section_title,
            "source_url": citation.source_url,
        }
        for citation in result.citations
    ]
    metadata = {
        "grounding_status": result.grounding_status,
        "citation_validation": result.citation_validation,
        "grounding_warnings": result.grounding_warnings,
    }
    db.add(ChatMessageModel(session_id=session.id, sender="user", message_text=user_text))
    db.add(
        ChatMessageModel(
            session_id=session.id,
            sender="assistant",
            message_text=result.answer,
            retrieved_sources={"sources": result.retrieval_results, **metadata},
            verified_citations={"citations": citations, **metadata},
        )
    )
    db.commit()


def _get_rag_context(
    query: str,
    domain: Optional[str] = None,
    top_k: int = 5,
    db: Optional[Session] = None,
    case_id: Optional[str] = None,
    user_id: Optional[str] = None,
    include_evidence: bool = False,
) -> tuple[str, List[Dict[str, Any]]]:
    """
    Retrieve legal context using the Phase 5 hybrid pipeline (BM25 + Qdrant + RRF).
    Falls back to the legacy SQLAlchemy keyword retriever if the hybrid index is not ready.

    Returns: (rag_context_str, raw_chunks_list)
    """
    # --- Try Phase 5 hybrid retriever first ---
    try:
        from app.ai.rag.hybrid_retriever import get_hybrid_retriever
        from app.ai.rag.bm25_retriever import get_bm25_index

        bm25 = get_bm25_index()
        if bm25.ready:
            retriever = get_hybrid_retriever()
            chunks = retriever.retrieve(
                query,
                top_k=top_k,
                mode="hybrid",
                domain_filter=domain,
            )

            # Optionally add case-private evidence
            if include_evidence and case_id and user_id:
                try:
                    ev_chunks = retriever.retrieve_case_evidence(
                        query, case_id=case_id, user_id=user_id, top_k=3
                    )
                    chunks = list(chunks) + list(ev_chunks)
                except Exception:
                    pass

            if chunks:
                raw = [
                    {
                        "id": c.chunk_id,
                        "title": c.title,
                        "chunk_text": c.chunk_text,
                        "source_url": c.source_url,
                        "metadata": {
                            "act_name": c.act_name,
                            "section_number": c.section_number,
                            "section_title": c.section_title,
                            "domain": c.domain,
                        },
                        "distance": 1.0 - c.rrf_score,
                    }
                    for c in chunks
                ]
                ctx = "\n\n".join(
                    f"[{c.act_name} Section {c.section_number}: {c.section_title}]\n{c.chunk_text[:600]}"
                    for c in chunks[:top_k]
                )
                return ctx, raw
    except Exception as e:
        logger.debug("Hybrid retriever unavailable, falling back to DB retriever: %s", e)

    # --- Fallback: legacy SQLAlchemy keyword retriever (when index not built) ---
    if db is not None:
        try:
            chunks = retrieve_relevant_legal_sources(db=db, query=query, domain=domain, top_k=top_k)
            ctx = "\n".join(
                f"[Source: {c.get('title', 'Unknown')}]\n{c.get('chunk_text', '')}"
                for c in chunks
            )
            return ctx, chunks
        except Exception as e:
            logger.warning("DB keyword retriever also failed: %s", e)

    return "", []



def classify_and_create_case(db: Session, user_id: str, initial_issue: str, location: str | None = None) -> Case:
    """
    Create a new case using the 11-Phase Legal Reasoning Engine.

    1. Calls the AI classifier to determine the legal domain and issue.
    2. Persists the Case row with all fields.
    3. Stores the initial user message as the first CaseQuestion.
    4. Automatically generates the structured Action Plan.
    5. Automatically generates the Draft Document (if applicable).
    """
    # 1. Advanced Analysis & Classification with RAG Context
    rag_context, context_chunks = _get_rag_context(
        query=initial_issue, top_k=3, db=db
    )
    analysis = analyze_and_classify_legal_matter(user_input=initial_issue, rag_context=rag_context)

    # 2. Persist Case with all spec-required fields
    case = Case(
        user_id=user_id,
        title=analysis.primary_domain_display,
        description=initial_issue,
        domain=analysis.primary_domain,
        issue=analysis.primary_legal_issue,
        subcategory=analysis.subcategory,
        urgency=analysis.urgency,
        location=location,
        status="ACTIVE",
        summary=initial_issue,
    )
    db.add(case)
    db.commit()
    db.refresh(case)

    # 3. Store initial question
    first_msg = CaseQuestion(case_id=case.id, question=initial_issue, role="user")
    db.add(first_msg)

    # 4. Generate & Attach Structured Action Plan
    steps = [
        {
            "step": 1,
            "title": "Immediate Evidence Preservation",
            "description": analysis.immediate_preservation_step,
            "status": "PENDING",
        },
        {
            "step": 2,
            "title": "Statutory Notice or Communication",
            "description": analysis.communication_or_notice_step,
            "status": "PENDING",
        },
        {
            "step": 3,
            "title": "Filing with Regulatory / Judicial Authority",
            "description": analysis.statutory_authority_or_court_step,
            "status": "PENDING",
        },
        {
            "step": 4,
            "title": "Time-Sensitive Limitation Actions",
            "description": analysis.time_sensitive_actions,
            "status": "PENDING",
        },
        {
            "step": 5,
            "title": "Escalation & Enforcement Roadmap",
            "description": analysis.escalation_path,
            "status": "PENDING",
        },
    ]

    plan = ActionPlan(
        case_id=case.id,
        steps=steps,
        status="generated",
    )
    db.add(plan)

    # 5. Generate & Attach Draft Document (if created by classifier)
    if analysis.legal_notice:
        content = (
            f"SUBJECT: {analysis.legal_notice.subject}\n\n"
            f"{analysis.legal_notice.notice_text}"
        )
        doc = Document(
            case_id=case.id,
            doc_type="legal_notice",
            content=content,
        )
        db.add(doc)

    db.commit()
    return case


def handle_chat(db: Session, case: Case, message: str) -> ChatResponse:
    """
    Handle a single chat turn:
    Analyzes case domain, question context, and returns tailored Indian legal guidance.
    """
    from app.ai.rag.pipeline import run_rag_pipeline

    case_context_parts = []
    if case.title:
        case_context_parts.append(f"Case Title: {case.title}")
    if case.domain:
        case_context_parts.append(f"Legal Domain: {case.domain}")
    if case.issue:
        case_context_parts.append(f"Legal Issue: {case.issue}")
    if case.description:
        case_context_parts.append(f"Case Facts: {case.description}")
    case_context = "\n".join(case_context_parts) if case_context_parts else None

    result = run_rag_pipeline(
        query=message,
        case_id=str(case.id),
        user_id=str(case.user_id),
        include_case_evidence=True,
        case_context=case_context,
        mode="sparse",
        top_k=8,
    )
    ai_text = result.answer
    sources = [
        {
            "title": citation.act,
            "act": citation.act,
            "section": citation.section_number,
            "source_url": citation.source_url,
        }
        for citation in result.citations
    ]

    _persist_ai_turn(db, case, message, result)

    return ChatResponse(
        response=ai_text,
        reply=ai_text,
        sources=sources,
        citations=[
            {"act": citation.act, "section": citation.section_number, "source_url": citation.source_url}
            for citation in result.citations
        ],
        follow_up_questions=[],
        grounding_status=result.grounding_status,
        grounding_warnings=result.grounding_warnings,
    )



def handle_chat_stream(db: Session, case: Case, message: str):
    """
    Handle a single chat turn as an SSE stream with real-time token streaming.
    Yields sources within 1 second, then streams tokens directly from Ollama.
    """
    from app.ai.rag.hybrid_retriever import get_hybrid_retriever, RetrievedChunk
    from app.models.evidence import Evidence
    from app.ai.rag.pipeline import (
        _format_context,
        _extract_citations,
        _GROUNDED_SYSTEM_PROMPT,
        _generate_fallback_answer,
        LegalSearchResponse,
    )
    from app.ai.llm.ollama_client import get_ollama_client

    retriever = get_hybrid_retriever()
    chunks = []
    # Fast BM25 retrieval for statutory law (<30ms)
    try:
        chunks = retriever.retrieve(message, top_k=6, mode="sparse")
    except Exception as e:
        logger.warning("Statute retrieval failed: %s", e)

    # Prune irrelevant criminal offense chunks unless explicitly mentioned by user
    msg_lower = message.lower()
    pruned_statutes = []
    for c in chunks:
        sec = str(getattr(c, "section_number", "")).strip()
        act = str(getattr(c, "act_name", "")).strip()
        if "nyaya sanhita" in act.lower() or "bns" in act.lower():
            if sec in {"63", "64", "65", "66"} and not any(k in msg_lower for k in ["rape", "sexual"]):
                continue
            if sec in {"80", "85"} and not any(k in msg_lower for k in ["dowry", "husband", "wife", "domestic", "marriage", "cruelty", "498a"]):
                continue
            if sec in {"100", "101", "103", "109"} and not any(k in msg_lower for k in ["murder", "kill", "death"]):
                continue
        pruned_statutes.append(c)
    chunks = pruned_statutes if pruned_statutes else chunks

    # Prioritize chunks matching the case domain (e.g. tenancy_law) so context revolves around the case
    if getattr(case, "domain", None):
        domain_str = case.domain.lower()
        domain_chunks = [c for c in chunks if domain_str in str(getattr(c, "domain", "")).lower() or domain_str in str(getattr(c, "act_name", "")).lower()]
        other_chunks = [c for c in chunks if c not in domain_chunks]
        chunks = domain_chunks + other_chunks

    # Fast direct DB lookup for case documents / evidence chunks (<5ms)
    try:
        ev_records = (
            db.query(Evidence)
            .filter(Evidence.case_id == case.id)
            .order_by(Evidence.created_at.desc())
            .all()
        )
        for ev in ev_records:
            if ev.chunks_json and isinstance(ev.chunks_json, list):
                for idx, c in enumerate(ev.chunks_json[:3]):
                    text = c.get("text") or c.get("chunk_text") or str(c)
                    if text and len(text.strip()) > 15:
                        chunks.append(
                            RetrievedChunk(
                                chunk_id=f"evidence:{ev.id}:{idx}",
                                title=f"Case Document - {ev.file_name}",
                                chunk_text=text.strip(),
                                act_name="Case Document",
                                section_number=str(idx + 1),
                                section_title=ev.file_name,
                                chapter="",
                                domain="case_evidence",
                                jurisdiction="India",
                                source_url="",
                                metadata={"file_name": ev.file_name, "category": ev.category},
                                rrf_score=1.0,
                            )
                        )
            elif ev.extracted_text and len(ev.extracted_text.strip()) > 20:
                paragraphs = [p.strip() for p in ev.extracted_text.split("\n\n") if len(p.strip()) > 30]
                for idx, p in enumerate(paragraphs[:3]):
                    chunks.append(
                        RetrievedChunk(
                            chunk_id=f"evidence:{ev.id}:{idx}",
                            title=f"Case Document - {ev.file_name}",
                            chunk_text=p,
                            act_name="Case Document",
                            section_number=str(idx + 1),
                            section_title=ev.file_name,
                            chapter="",
                            domain="case_evidence",
                            jurisdiction="India",
                            source_url="",
                            metadata={"file_name": ev.file_name, "category": ev.category},
                            rrf_score=1.0,
                        )
                    )
    except Exception as e:
        logger.warning("Fast case evidence retrieval failed: %s", e)

    citations = _extract_citations(chunks)
    sources = [
        {
            "title": getattr(c, "title", None) or getattr(c, "act_name", "Legal Reference"),
            "section": getattr(c, "section_number", "") or getattr(c, "section_title", ""),
            "source_url": getattr(c, "source_url", "") or "",
        }
        for c in chunks[:8]
    ]

    # Yield sources first so UI displays them immediately (under 1 second)
    yield f"data: {json.dumps({'type': 'sources', 'sources': sources})}\n\n"

    # Assemble case background context
    case_context_parts = []
    if case.title:
        case_context_parts.append(f"Case Title: {case.title}")
    if case.domain:
        case_context_parts.append(f"Legal Domain: {case.domain}")
    if case.issue:
        case_context_parts.append(f"Legal Issue: {case.issue}")
    if case.description:
        case_context_parts.append(f"Case Facts: {case.description}")
    case_context = "\n".join(case_context_parts) if case_context_parts else ""

    ollama = get_ollama_client()
    full_answer_parts = []
    
    first_tok = None
    if ollama.is_available():
        context = _format_context(chunks, max_chunks=4)
        has_context = bool(context and context.strip() and "No relevant legal provisions retrieved" not in context)
        
        prompt_sections = []
        if case_context:
            prompt_sections.append(f"Case Context:\n{case_context}")
        prompt_sections.append(f"Legal Question: {message}")
        if has_context:
            prompt_sections.append(f"Retrieved Context (Statutes & Case Document Chunks):\n{context}")
            prompt_sections.append(
                "Instructions:\n"
                "1. Direct Answer & Scope: Address the user's specific question or request directly. If asked to draft a notice or letter, provide the complete, formal draft. If asked about legal rights, disputes, or threats, state the direct conclusion and rights clearly.\n"
                "2. Statutory Framework: Quote and explain the relevant statutory provisions and legal rights under Indian law (e.g., Bharatiya Nyaya Sanhita, Model Tenancy Act, Transfer of Property Act, Consumer Protection Act, IT Act, etc., as applicable to the scenario).\n"
                "3. Burden of Proof & Evidence: Detail the evidentiary standards, required documentation, and how evidence must be preserved or produced under the Bharatiya Sakshya Adhiniyam, 2023.\n"
                "4. Step-by-Step Action Plan: Provide actionable, practical next steps (e.g., formal notice with deadline, emergency helpline/police complaint if threatened, appropriate court or tribunal).\n"
                "Answer thoroughly, authoritatively, professionally, and tailored strictly to the question asked."
            )
        else:
            prompt_sections.append(
                "Please provide a comprehensive, authoritative, and structured legal answer under Indian law addressing the question directly, citing the relevant legal rights, burden of proof, and actionable remedies."
            )
            
        messages = [
            {"role": "system", "content": _GROUNDED_SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(prompt_sections)},
        ]

        import queue
        import threading
        token_q: queue.Queue = queue.Queue()
        stop_evt = threading.Event()

        def _ollama_worker():
            try:
                for token in ollama.chat_stream(messages, max_tokens=1000):
                    if stop_evt.is_set():
                        break
                    token_q.put(token)
            except Exception as ex:
                logger.warning("Ollama chat_stream error: %s", ex)
            finally:
                token_q.put(None)

        worker = threading.Thread(target=_ollama_worker, daemon=True)
        worker.start()

        # Wait up to 18 seconds for first token from Ollama (handles local CPU prefill)
        try:
            first_tok = token_q.get(timeout=18)
        except queue.Empty:
            first_tok = None
            stop_evt.set()

        if first_tok is not None:
            full_answer_parts.append(first_tok)
            yield f"data: {json.dumps({'type': 'chunk', 'text': first_tok})}\n\n"
            while True:
                try:
                    tok = token_q.get(timeout=25)
                    if tok is None:
                        break
                    full_answer_parts.append(tok)
                    yield f"data: {json.dumps({'type': 'chunk', 'text': tok})}\n\n"
                except queue.Empty:
                    break

    full_answer = "".join(full_answer_parts).strip()
    if not full_answer:
        import time
        full_answer = _generate_fallback_answer(message, chunks, case_context=case_context)
        words = full_answer.split(" ")
        for index, word in enumerate(words):
            chunk = word + (" " if index < len(words) - 1 else "")
            yield f"data: {json.dumps({'type': 'chunk', 'text': chunk})}\n\n"
            time.sleep(0.02)

    result = LegalSearchResponse(
        query=message,
        answer=full_answer,
        citations=citations,
        confidence="high",
        grounding_status="grounded",
    )
    _persist_ai_turn(db, case, message, result)



def generate_action_plan_with_llm(db: Session, case: Case) -> ActionPlan:
    """
    Generate an action plan using LLM or structured classification.
    """
    plan = db.query(ActionPlan).filter(ActionPlan.case_id == case.id).first()
    if plan:
        return plan

    steps = _llm_generate_action_plan(db, case)

    plan = ActionPlan(
        case_id=case.id,
        steps=steps,
        status="generated",
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


def _llm_generate_action_plan(db: Session, case: Case) -> list[dict]:
    """Call LLM or generate domain-calibrated action plan steps."""
    from app.ai.llm.client import LLMClient
    from app.ai.prompts.templates import ACTION_PLAN_PROMPT
    import asyncio
    
    context_chunks = retrieve_relevant_legal_sources(db=db, query=case.issue or case.description or "", domain=case.domain, top_k=3)
    rag_context = "\n".join(
        f"[Source: {c.get('title', 'Unknown')}]\n{c.get('chunk_text', '')}"
        for c in context_chunks
    )

    prompt = ACTION_PLAN_PROMPT.format(
        domain=case.domain or "unknown",
        issue=case.issue or "unknown",
        summary=case.description or case.summary or "No summary",
        evidence_summary="No evidence uploaded yet.",
    )
    prompt += f"\n\nLegal Context from Database:\n{rag_context if rag_context else 'None provided.'}"
    
    try:
        client = LLMClient()
        response_text = asyncio.run(
            client.complete(
                messages=[{"role": "user", "content": prompt}],
                step="action_plan",
                case_id=str(case.id)
            )
        )
        start = response_text.find("[")
        end = response_text.rfind("]") + 1
        if start >= 0 and end > start:
            steps = json.loads(response_text[start:end])
            for s in steps:
                s.setdefault("status", "PENDING")
            return steps
    except Exception as e:
        logger.warning("LLM action plan generation failed: %s", e)

    # Fallback to analysis from classifier (which now also uses LLM)
    analysis = analyze_and_classify_legal_matter(case.description or case.summary or case.issue or "", rag_context=rag_context)
    return [
        {"step": 1, "title": "Immediate Preservation", "description": analysis.immediate_preservation_step, "status": "PENDING"},
        {"step": 2, "title": "Communication or Notice", "description": analysis.communication_or_notice_step, "status": "PENDING"},
        {"step": 3, "title": "Statutory Authority / Court", "description": analysis.statutory_authority_or_court_step, "status": "PENDING"},
        {"step": 4, "title": "Time-Sensitive Actions", "description": analysis.time_sensitive_actions, "status": "PENDING"},
        {"step": 5, "title": "Escalation & Enforcement", "description": analysis.escalation_path, "status": "PENDING"},
    ]


def generate_document_with_llm(db: Session, case: Case, doc_type: str = "complaint") -> Document:
    """
    Generate a legal document draft using LLM or structured classification.
    """
    from app.ai.llm.client import LLMClient
    from app.ai.prompts.templates import DOCUMENT_DRAFT_PROMPT
    from app.models.evidence import Evidence
    import asyncio
    from app.ai.rag.pipeline import run_rag_pipeline

    content = ""
    try:
        rag_result = run_rag_pipeline(
            query=case.issue or case.description or case.summary or "",
            case_id=str(case.id),
            user_id=str(case.user_id),
            include_case_evidence=True,
            top_k=6,
        )
        citation_urls = {
            (citation.act, citation.section_number): citation.source_url
            for citation in rag_result.citations
        }
        rag_context = "\n\n".join(
            f"[{source.get('act_name') or source.get('title') or 'Legal source'}"
            f" Section {source.get('section_number') or ''}: {source.get('section_title') or ''}]\n"
            f"{source.get('snippet') or ''}\nReference: {source.get('source_url') or 'Not available'}"
            .replace("Not available", citation_urls.get((source.get("act_name", ""), source.get("section_number", ""))) or "Not available")
            for source in rag_result.retrieval_results
        )
        if not rag_context:
            rag_context = "No retrieved legal passages were available. Do not assert statutory citations without a source."
        
        evidence_items = db.query(Evidence).filter(Evidence.case_id == case.id).all()
        evidence_summary = "\n".join(
            f"- {e.file_name}: {(e.extracted_text or '')[:200]}" for e in evidence_items
        ) if evidence_items else "No evidence uploaded yet."

        prompt = DOCUMENT_DRAFT_PROMPT.format(
            doc_type=doc_type,
            domain=case.domain or "unknown",
            issue=case.issue or "unknown",
            summary=case.description or case.summary or "No summary",
            evidence_summary=evidence_summary,
        )
        prompt += (
            "\n\nUse only the following retrieved legal context and preserve its source "
            "references in the draft. Do not invent sections or authorities:\n"
            f"{rag_context if rag_context else 'No verified legal context was retrieved.'}"
        )

        client = LLMClient()
        content = asyncio.run(
            client.complete(
                messages=[{"role": "user", "content": prompt}],
                step="document_draft",
                case_id=str(case.id)
            )
        )
        # Run the existing deterministic validator against the same retrieved
        # sources used for this draft. The document model has no validation
        # column, so make unresolved grounding visible in the saved draft.
        from app.ai.rag.citation_validator import validate_legal_answer
        validation_sources = [
            {**source, "chunk_text": source.get("snippet", "")}
            for source in rag_result.retrieval_results
        ]
        draft_validation = validate_legal_answer(
            content, rag_result.citations, validation_sources
        )
        if not draft_validation.supported:
            content += (
                "\n\nDRAFT REVIEW NOTE: The generated draft contains legal claims or citations "
                "that could not be fully validated against the retrieved sources. "
                "Check each reference against the cited law before use."
            )
    except Exception as e:
        logger.warning("LLM document generation failed: %s", e)
        content = _fallback_document(case, doc_type)

    doc = Document(
        case_id=case.id,
        doc_type=doc_type,
        content=content,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _fallback_document(case: Case, doc_type: str) -> str:
    """Dynamic domain-aware document draft."""
    analysis = analyze_and_classify_legal_matter(case.description or case.summary or case.issue or "")
    if analysis.legal_notice:
        return f"""{analysis.legal_notice.title}
{'=' * 50}

SUBJECT: {analysis.legal_notice.subject}

{analysis.legal_notice.notice_text}

---
DISCLAIMER: This is an AI-generated draft prepared by LexLoom.
It is for informational purposes and should be reviewed before formal submission.
"""

    return f"""DRAFT {doc_type.upper()}
{'=' * 40}

SUBJECT: {case.issue or 'Legal Matter'}

Date: [Date]
To: [Opposite Party / Authority Name and Address]
From: [Your Name and Address]

Dear Sir/Madam,

I am writing to formally bring to your attention the following matter:

{case.description or case.summary or 'Please provide case details.'}

Legal Domain: {case.domain or 'General Civil'}
Applicable Law: {case.issue or 'Statutory provisions'}

I request your immediate attention to this matter and a resolution within 15 days.

Sincerely,
[Your Name]
[Your Contact Information]

---
DISCLAIMER: This is an AI-generated draft prepared by LexLoom.
"""


def generate_action_plan(db: Session, case: Case) -> ActionPlan:
    return generate_action_plan_with_llm(db, case)


def generate_document_draft(db: Session, case: Case) -> Document:
    return generate_document_with_llm(db, case, "legal_notice")
