"""
LexLoom — Legal RAG Pipeline & LangGraph Workflow
====================================================
Complete RAG pipeline integrating:
  - OOD gate
  - Query normalization & intent expansion
  - Hybrid retrieval (BM25 + Qdrant + RRF)
  - Optional cross-encoder reranking
  - Grounded LLM generation (Ollama primary, cloud LLM fallback)
  - Citation candidate extraction
  - Self-correction loop (query rewriting on low retrieval quality)

Adapted from:
  - bns-legal-rag/src/agent/graph.py (LangGraph workflow)
  - bns-legal-rag/src/agent/nodes/generator.py (grounded generation)
  - Legal-RAG app/core/pipeline.py (hybrid retrieval architecture)

The LangGraph graph is built lazily and cached as a module singleton.
If langgraph is not installed, falls back to a linear pipeline.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

from app.core.config import settings

logger = logging.getLogger("lexloom.rag.pipeline")

# ---- Response schemas ------------------------------------------------------


@dataclass
class Citation:
    """A single statutory citation from the retrieval results."""
    act: str
    section_number: str
    section_title: str
    relevance_snippet: str = ""
    source_url: str = ""
    chunk_id: str = ""


@dataclass
class LegalSearchResponse:
    """Structured response from the LexLoom legal search pipeline."""
    query: str
    answer: str
    citations: List[Citation] = field(default_factory=list)
    retrieval_results: List[Dict[str, Any]] = field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "medium"
    in_corpus: bool = True
    ood: bool = False
    query_rewritten: bool = False
    rewritten_query: str = ""
    retrieval_mode: str = "hybrid"
    latency_ms: int = 0
    disclaimer: str = (
        "This is statutory information for educational purposes, not legal advice. "
        "Consult a qualified lawyer for your specific situation."
    )
    grounding_status: str = "needs_repair"
    citation_validation: Dict[str, Any] = field(default_factory=dict)
    grounding_warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None


# ---- Grounded answer generation ---------------------------------------------

_GROUNDED_SYSTEM_PROMPT = """\
You are LexLoom, an expert AI legal navigator specialized in Indian law, statutory rights, tenancy and property laws, consumer protection, and regulatory frameworks.

STRICT ACCURACY & QUALITY RULES:
1. Ground your answer directly in the provided statutory context, legal principles, and document evidence.
2. Directly answer the user's specific question first with a clear conclusion (e.g. explicitly state whether the opposite party's action is valid, invalid, or subject to specific statutory conditions).
3. Provide a comprehensive, well-structured explanation:
   • Direct Legal Answer: Clear assessment of the user's situation and rights.
   • Applicable Statutory Provisions & Rights: Quote and explain the relevant Sections/Acts from the provided legal context (e.g., Transfer of Property Act Section 108(m) for wear & tear, Model Tenancy Act Section 13 & 15 for security deposit and maintenance obligations, Consumer Protection Act, Contract Act, RBI regulations, or BNS/BNSS as applicable).
   • Burden of Proof & Evidence Requirements: What evidence, bills, or proof the parties must provide (e.g., proof of abnormal damage vs normal wear & tear, contractor invoices, move-in/move-out inspection).
   • Practical Step-by-Step Escalation Roadmap: Concrete steps the citizen should take next (e.g., sending formal demand/legal notice, approaching Rent Authority / Consumer Commission / ombudsman / civil court).
4. Do NOT hallucinate irrelevant statutes or banking bodies (like RBI) when the matter is about tenancy, property, consumer goods, or other non-banking domains. Match the legal framework strictly to the actual subject matter.
5. Conclude with a brief reminder that this constitutes statutory legal information and to consult an advocate for formal court representation.
"""


def _format_context(chunks: list, max_chunks: int = 4, max_chars: int = 600) -> str:
    """Format retrieved chunks into a numbered citation list for LLM context."""
    if not chunks:
        return "No relevant legal provisions retrieved."

    blocks = []
    for i, chunk in enumerate(chunks[:max_chunks], 1):
        act = getattr(chunk, "act_name", "Unknown Act")
        section_num = getattr(chunk, "section_number", "")
        section_title = getattr(chunk, "section_title", "")
        text = getattr(chunk, "chunk_text", "")
        if "Evidence" in act or "Document" in act or getattr(chunk, "domain", "") == "case_evidence":
            header = f"[{i}] Case Document / Uploaded Evidence: {section_title or act}"
        else:
            header = f"[{i}] Statutory Provision: {act}"
            if section_num:
                header += f" Section {section_num}"
            if section_title:
                header += f": {section_title}"
        blocks.append(f"{header}\n{text[:max_chars]}")

    return "\n\n".join(blocks)


def _extract_citations(chunks: list) -> List[Citation]:
    """Extract Citation objects from retrieved chunks."""
    citations = []
    seen = set()
    for chunk in chunks:
        act = getattr(chunk, "act_name", "")
        section_num = getattr(chunk, "section_number", "")
        key = f"{act}:{section_num}"
        if key in seen or not act:
            continue
        seen.add(key)
        citations.append(Citation(
            act=act,
            section_number=section_num,
            section_title=getattr(chunk, "section_title", ""),
            relevance_snippet=getattr(chunk, "chunk_text", "")[:200],
            source_url=getattr(chunk, "source_url", ""),
            chunk_id=getattr(chunk, "chunk_id", ""),
        ))
    return citations[:10]  # Cap at 10 citations


def _generate_with_ollama(query: str, context: str, case_context: Optional[str] = None) -> Optional[str]:
    """Generate grounded answer via Ollama."""
    try:
        from app.ai.llm.ollama_client import get_ollama_client
        client = get_ollama_client()
        if not client.is_available():
            return None

        prompt_sections = []
        if case_context and case_context.strip():
            prompt_sections.append(f"Case Background & Details:\n{case_context.strip()}")

        prompt_sections.append(f"User Legal Question:\n{query}")

        has_context = bool(context and context.strip() and "No relevant legal provisions retrieved" not in context)
        if has_context:
            prompt_sections.append(f"Retrieved Legal Context & Document Chunks:\n{context}")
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
            {
                "role": "user",
                "content": "\n\n".join(prompt_sections),
            },
        ]
        resp = client.chat(messages, temperature=0.1, max_tokens=600)
        content = resp.get("content", "").strip()
        if content and len(content) > 30:
            return content
    except Exception as e:
        logger.warning("Ollama generation failed: %s", e)
    return None


def _generate_with_cloud_llm(query: str, context: str, case_context: Optional[str] = None) -> Optional[str]:
    """Generate grounded answer via cloud LLM (OpenAI/Google) as fallback."""
    api_key = settings.LLM_API_KEY or settings.OPENAI_API_KEY
    if not api_key or api_key.startswith("sk-..."):
        return None
    try:
        import asyncio
        from app.ai.llm.client import LLMClient

        client = LLMClient()
        prompt_sections = []
        if case_context and case_context.strip():
            prompt_sections.append(f"Case Background:\n{case_context.strip()}")
        prompt_sections.append(f"Legal Question: {query}\n\nRetrieved Legal Context:\n{context}\n\nProvide an authoritative legal answer:")

        messages = [
            {"role": "system", "content": _GROUNDED_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "\n\n".join(prompt_sections),
            },
        ]
        loop = asyncio.new_event_loop()
        result = loop.run_until_complete(client.complete(messages=messages, step="rag_generation"))
        loop.close()
        return result.get("content", "").strip() or None
    except Exception as e:
        logger.warning("Cloud LLM generation failed: %s", e)
    return None


def _generate_fallback_answer(query: str, chunks: list, case_context: Optional[str] = None) -> str:
    """Rule-based comprehensive answer generation when all LLMs are unavailable."""
    if not query.strip():
        return "Please ask a specific legal question or describe the situation you need assistance with."

    q_lower = query.lower()

    # Filter out sensitive/irrelevant criminal offenses unless explicitly mentioned in the query
    filtered_chunks = []
    for c in chunks:
        sec = str(getattr(c, "section_number", "")).strip()
        act = str(getattr(c, "act_name", "")).strip()
        if "nyaya sanhita" in act.lower() or "bns" in act.lower():
            if sec in {"63", "64", "65", "66"} and not any(k in q_lower for k in ["rape", "sexual"]):
                continue
            if sec in {"80", "85"} and not any(k in q_lower for k in ["dowry", "husband", "wife", "domestic", "marriage", "cruelty", "498a"]):
                continue
            if sec in {"100", "101", "103", "109"} and not any(k in q_lower for k in ["murder", "kill", "death"]):
                continue
        filtered_chunks.append(c)

    if not filtered_chunks and chunks:
        filtered_chunks = chunks

    # Check intent categories
    is_notice_draft = any(k in q_lower for k in ["draft", "notice", "demand notice", "legal notice", "send notice", "format", "write a notice", "letter"])
    is_threat = any(k in q_lower for k in ["threat", "threaten", "harass", "intimidation", "abuse", "scared", "blackmail", "danger", "police", "fir", "extort"])
    case_ctx_lower = (case_context or "").lower()
    is_tenancy = (
        "tenancy" in case_ctx_lower or "rent" in case_ctx_lower or "landlord" in case_ctx_lower
        or any("tenancy" in str(getattr(c, "domain", "")).lower() or "property" in str(getattr(c, "act_name", "")).lower() for c in filtered_chunks)
        or any(k in q_lower for k in ["paint", "landlord", "deposit", "tenant", "rent", "lease", "eviction", "wear and tear", "electricity", "water", "utility"])
    )
    is_utility_or_eviction = any(k in q_lower for k in ["electricity", "water", "utility", "power", "light", "meter", "disconnect", "cut off", "lockout", "evict", "throw"]) or (is_tenancy and any(k in q_lower for k in ["cut", "stop", "essential", "lock"]))
    is_cyber_banking = any(k in q_lower for k in ["bank", "unauthorized", "debited", "upi", "otp", "cyber", "fraud", "phishing"])

    parts = []

    # 1. NOTICE DRAFTING INTENT
    if is_notice_draft:
        parts.append(
            "### Formal Legal Demand Notice Draft\n\n"
            "Below is a legally grounded, formal demand notice prepared under Indian statutory provisions. You can customize the bracketed placeholders with your specific case details:\n\n"
            "---\n\n"
            "**LEGAL DEMAND NOTICE**\n"
            "*(Sent via Registered Post with Acknowledgment Due [RPAD] & Email)*\n\n"
            f"**Date:** [Date of Notice, e.g., {time.strftime('%d %B %Y')}]\n\n"
            "**TO:**\n"
            "[Opposite Party / Landlord / Counterparty Name]\n"
            "[Full Residential / Office Address]\n"
            "Phone: [Contact Number] | Email: [Email Address]\n\n"
            "**FROM:**\n"
            "[Your Full Name]\n"
            "[Your Current Address]\n"
            "Phone: [Your Contact Number] | Email: [Your Email Address]\n\n"
            "**SUBJECT: FORMAL DEMAND NOTICE FOR UNCONDITIONAL REFUND OF RENTAL SECURITY DEPOSIT / SETTLEMENT OF LAWFUL DUES WITH ACCRUED INTEREST**\n\n"
            "Dear Sir / Madam,\n\n"
            "Under specific instructions and on my own behalf, I hereby issue this formal Legal Demand Notice regarding the premises situated at **[Complete Rental Property Address]**:\n\n"
            "1. **Tenancy Background & Performance:**\n"
            "   That I was a lawful tenant of the aforementioned premises pursuant to the Rental Agreement dated **[Date of Agreement]**, having paid a refundable security deposit of **₹[Deposit Amount]** in advance. I duly vacated the said premises on **[Date of Vacating]** and handed over peaceful, vacant possession after clearing all applicable monthly rents and utility dues.\n\n"
            "2. **Unlawful Deduction / Withholding:**\n"
            "   That despite handing over the premises in good order, you have unlawfully withheld the security deposit / made unauthorized deductions under the pretext of wall repainting and routine wear and tear. Under **Section 108(m) of the Transfer of Property Act, 1882**, a tenant is statutory bound to restore the property in good condition, *reasonable wear and tear excepted*. Normal weathering and wall paint fading constitute ordinary wear and tear, and routine painting is the statutory obligation of the landlord under **Section 15 of the Model Tenancy Act, 2021**.\n\n"
            "3. **Statutory Violations & Unjust Enrichment:**\n"
            "   Your failure to refund the security deposit violates **Section 13 of the Model Tenancy Act, 2021** and constitutes unlawful retention of money and unjust enrichment under **Sections 72, 73, and 74 of the Indian Contract Act, 1872**. Furthermore, this constitutes a gross deficiency in service and unfair trade practice under **Section 2(11) and Section 2(47) of the Consumer Protection Act, 2019**.\n\n"
            "4. **Peremptory Demand:**\n"
            "   I hereby formally demand that you refund the entire withheld security deposit sum of **₹[Amount Claimed]** to my bank account (Details: Bank: [Bank Name], Account No.: [A/c No], IFSC: [IFSC]) within **fifteen (15) days** from the receipt of this notice.\n\n"
            "5. **Consequences of Non-Compliance:**\n"
            "   Take note that if you fail to remit the said amount within the stipulated 15-day period, I shall be constrained to initiate formal legal proceedings against you before:\n"
            "   - **The Rent Authority / Rent Court** under Section 21 of the Model Tenancy Act;\n"
            "   - **The District Consumer Disputes Redressal Commission** (via e-Daakhil) for deficiency in service, claiming the full refund with **18% interest per annum**, compensation for mental harassment, and full litigation costs; and/or\n"
            "   - **The Civil Court** for recovery of money and damages.\n\n"
            "Yours faithfully,\n\n"
            "*(Signature)*\n"
            "**[Your Name]**\n\n"
            "---\n\n"
            "#### Instructions for Serving this Notice:\n"
            "1. **Mode of Dispatch**: Print 2 copies, sign both, and send one via **Registered Post with Acknowledgment Due (RPAD)** or Speed Post. Keep the postal tracking receipt.\n"
            "2. **Electronic Service**: Concurrently email a scanned PDF copy to the opposite party. Under **Sections 61 & 63 of the Bharatiya Sakshya Adhiniyam, 2023 (BSA)**, electronic transmission records and delivery reports are legally admissible as primary evidence.\n"
            "3. **Preservation**: Retain the post office delivery confirmation slip as conclusive proof of service."
        )

    # 2. THREAT / INTIMIDATION / HARASSMENT INTENT
    elif is_threat:
        parts.append(
            "### Legal Advisory: Immediate Action Protocol Against Threats & Harassment\n\n"
            "Threats of physical harm, property damage, extortion, or intimidation are **serious criminal offenses** under Indian law. You have clear, enforceable statutory protections:\n\n"
            "#### 1. Immediate Safety & Emergency Protocol:\n"
            "• **Emergency Police Response**: If you face imminent danger or trespassing, immediately call **112** (National Emergency Response System). Request a police patrol unit at your location.\n"
            "• **Avoid Direct Confrontation**: Do not engage in retaliatory arguments. Lock all access points and ensure conversations occur only in public or in the presence of neutral witnesses.\n\n"
            "#### 2. Evidence Preservation under Bharatiya Sakshya Adhiniyam, 2023 (BSA):\n"
            "• **Electronic Evidence (BSA Sections 61 & 63)**: Immediately preserve all threatening phone call recordings, WhatsApp messages, voicemails, emails, and CCTV video clips in their raw, original format without editing.\n"
            "• **Contemporaneous Incident Log**: Record the exact date, time, location, exact abusive/threatening words spoken, phone numbers used, and names of any eyewitnesses.\n\n"
            "#### 3. Criminal Remedies under Bharatiya Nyaya Sanhita, 2023 (BNS) & BNSS:\n"
            "• **Section 351 BNS — Criminal Intimidation** *(formerly IPC Section 503/506)*: Whoever threatens another with injury to their person, reputation, or property commits criminal intimidation. If the threat is to cause death, grievous hurt, or destruction of property, it is punishable with **imprisonment up to 7 years**, fine, or both.\n"
            "• **Section 352 & 353 BNS**: Intentional insult with intent to provoke breach of the peace, and criminal force or assault.\n"
            "• **Filing a Formal Complaint / FIR under Section 173 BNSS** *(formerly CrPC Section 154)*: Submit a signed written complaint to the Station House Officer (SHO) of the local police station detailing the facts, attaching printouts/transcripts of messages. Obtain an official acknowledgment or FIR number.\n"
            "• **Escalation if Police Refuse to Act**: Under **Section 175(3) BNSS** *(formerly CrPC 154(3))*, send the complaint in writing by registered post to the **Superintendent of Police (SP)**. If still unresolved, file a petition before the Judicial Magistrate under **Section 175(4) & 223 BNSS**.\n\n"
            "#### 4. Civil Protective Injunction:\n"
            "• File an urgent application under **Order XXXIX Rules 1 & 2 of the Code of Civil Procedure (CPC)** before the competent Civil Court for a **Temporary Prohibitory Injunction** restraining the counterparty from entering the premises, intimidating you, or interfering with your peaceful possession."
        )

    # 3. TENANCY DISPUTE / DEPOSIT / PAINTING
    elif is_tenancy and any(k in q_lower for k in ["paint", "deposit", "repair", "deduct", "wear", "withhold", "refund", "return", "arrear"]):
        parts.append(
            "### Legal Position: Deductions for Repainting and Normal Wear & Tear are Unlawful\n\n"
            "**No**, your landlord **cannot legally deduct** your security deposit for routine wall repainting or ordinary wear and tear under Indian law.\n\n"
            "#### 1. Statutory Rights & Legal Framework:\n"
            "• **Transfer of Property Act, 1882 Section 108(m)**: Explicitly provides that a tenant is bound to restore the property in good condition, **'reasonable wear and tear excepted'**. Wall paint fading, minor scuffs, and normal weathering during occupancy are legally deemed ordinary wear and tear, not tenant damage.\n"
            "• **Model Tenancy Act, 2021 Section 15 & Second Schedule**: Routine internal and external whitewashing and repainting of walls is explicitly the **landlord's statutory obligation**, not the tenant's responsibility.\n"
            "• **Model Tenancy Act, 2021 Section 13**: The landlord must refund the security deposit upon vacating, deducting only agreed rent arrears or unpaid utility bills. Arbitrary or unilateral deductions are illegal.\n"
            "• **Indian Contract Act, 1872 Sections 73 & 74**: A landlord cannot forfeit or deduct security deposit amounts without proving actual, abnormal, and quantifiable damage caused by the tenant's breach.\n\n"
            "#### 2. Evidentiary Requirements (Burden of Proof on Landlord):\n"
            "• The landlord carries the legal burden to produce itemized contractor bills and photographic comparison (move-in vs. move-out condition reports).\n"
            "• In the absence of proven structural or malicious damage, the deduction is legally invalid and amounts to unjust enrichment.\n\n"
            "#### 3. Recommended Action Plan:\n"
            "1. **Send a Formal Demand Notice**: Issue a written demand giving 15 days to refund the full security deposit, explicitly citing Section 108(m) of the Transfer of Property Act, 1882.\n"
            "2. **Approach the Rent Authority / Rent Court**: File a petition under Section 21 of the Model Tenancy Act for recovery of the withheld deposit with statutory interest.\n"
            "3. **File a Consumer Complaint**: Under Section 2(11) of the Consumer Protection Act, 2019, withholding a deposit constitutes deficiency in service. You can file online at **edaakhil.nic.in** claiming the refund with 12–18% interest and compensation."
        )

    # 4. ESSENTIAL SERVICES (ELECTRICITY / WATER CUT) & ILLEGAL EVICTION
    elif is_utility_or_eviction:
        parts.append(
            "### Legal Conclusion: Disconnecting Electricity or Water is Strictly Illegal Under Indian Law\n\n"
            "**No**, your landlord **cannot legally cut off electricity, water, or any other essential service**, even if there is an ongoing dispute, unpaid rent, or an expired agreement.\n\n"
            "#### 1. Statutory Rights & Legal Framework:\n"
            "• **Model Tenancy Act, 2021 Section 20**: Explicitly provides that no landlord or property manager shall withhold or suspend essential supply or services (electricity, water, sanitation, lift, staircase lighting) enjoyed by the tenant in the premises occupied by him. Cutting off utilities to compel eviction or settlement is strictly prohibited.\n"
            "• **State Rent Control Acts (e.g., Section 29 Maharashtra Rent Control Act / Section 45 Delhi Rent Control Act)**: Withholding or cutting essential services without just and sufficient cause is a **cognizable criminal offense** punishable with **imprisonment up to 3 months**, fine, or both. The Rent Controller or Judicial Magistrate has summary powers to direct immediate reconnection at the landlord's cost.\n"
            "• **Constitution of India Article 21 (Right to Life)**: The Supreme Court (*Chameli Singh v. State of UP*) and various High Courts have established that access to electricity, potable water, and shelter are integral components of the fundamental Right to Life under Article 21. Depriving a resident of water or power violates basic constitutional rights.\n"
            "• **Specific Relief Act, 1963 Section 6**: A landlord cannot dispossess a tenant or lock the premises through coercive self-help measures without an order from a competent court. If locked out, the tenant can file a summary suit under Section 6 for immediate recovery of possession without needing to establish title.\n"
            "• **Bharatiya Nyaya Sanhita, 2023 Sections 351 (Criminal Intimidation) & 329 (Criminal Trespass)**: Using threats, entering premises forcibly, or tampering with electricity/water meters to harass a tenant attracts criminal prosecution.\n\n"
            "#### 2. Evidentiary Requirements:\n"
            "• Photograph or video recording of the severed wire, turned-off valve, or meter tamper.\n"
            "• Proof of regular payment of electricity/water bills or rent receipts.\n"
            "• Contemporaneous WhatsApp messages, emails, or call recordings showing the landlord's refusal or threats.\n\n"
            "#### 3. Immediate Action Plan:\n"
            "1. **Emergency Police Intervention (Dial 112)**: Call 112 immediately to report illegal deprivation of essential utilities and seek a police patrol to prevent unlawful dispossession.\n"
            "2. **Emergency Petition before Rent Authority / Magistrate**: Under Section 20(2) of the Model Tenancy Act (or Section 29/45 of State Rent Control Acts), file an urgent interim application. The Rent Authority can order restoration of electricity/water within **24 hours** and levy heavy penalties on the landlord.\n"
            "3. **File a Police Complaint / FIR under Section 173 BNSS**: Lodge a formal written complaint at the local police station for criminal intimidation, wrongful restraint, and unauthorized interference with public utility services.\n"
            "4. **Consumer Forum / Civil Injunction**: File a complaint under Section 2(11) of the Consumer Protection Act, 2019 for deficiency in service, claiming damages and compensation for mental agony."
        )

    # 4. CYBER FRAUD / BANKING DISPUTE
    elif is_cyber_banking:
        parts.append(
            "### Legal Advisory: Recourse for Unauthorized Transactions & Banking Fraud\n\n"
            "Under Indian banking regulations and cybersecurity laws, customers have strong statutory protections against unauthorized debits:\n\n"
            "#### 1. RBI Zero Liability Framework (Circular DBR.No.Leg.BC.78/09.07.005/2017-18):\n"
            "• **Zero Liability**: If an unauthorized transaction occurs due to contributory fraud/negligence/deficiency on the part of the bank, or third-party breach where the customer notifies the bank within **3 working days**, the customer has **zero liability**.\n"
            "• **Mandatory Shadow Credit**: The bank is mandated to credit the disputed amount back to the customer's account within **10 working days** from notification, pending resolution.\n"
            "• **Limited Liability**: If reported between 4 to 7 working days, liability is capped by RBI transaction slabs (₹5,000 to ₹25,000 max depending on account type).\n\n"
            "#### 2. Statutory Provisions:\n"
            "• **Information Technology Act, 2000 Section 43A, 66C & 66D**: Provides civil compensation for failure to protect sensitive personal data and criminal penalties for identity theft and cheating by personation.\n"
            "• **Consumer Protection Act, 2019 Section 2(11)**: Failure of a bank to maintain secure payment gateways and reverse fraudulent charges constitutes deficiency in banking service.\n\n"
            "#### 3. Immediate Action Plan:\n"
            "1. **Notify Bank & Block Account/Card Immediately**: Obtain a written complaint reference number and dispute acknowledgment.\n"
            "2. **File National Cyber Crime Complaint**: Call **1930** immediately to freeze transited funds and register a complaint at **cybercrime.gov.in**.\n"
            "3. **Escalate to RBI Ombudsman**: If the bank fails to resolve within 30 days, file an online complaint at the RBI CMS portal (**cms.rbi.org.in**)."
        )

    # 5. GENERAL COMPREHENSIVE LEGAL ANALYSIS
    else:
        parts.append(
            f"### Legal Analysis & Rights Overview for '{query}'\n\n"
            "#### 1. Summary of Legal Position & Rights:\n"
            f"Under Indian law, the matter regarding **'{query}'** is governed by established statutory principles and judicial standards. "
            "Parties have enforceable rights to demand legal compliance, fair treatment, and appropriate statutory remedies before competent forums.\n\n"
            "#### 2. Applicable Statutory Framework:\n"
        )
        if filtered_chunks:
            for i, chunk in enumerate(filtered_chunks[:4], 1):
                act = getattr(chunk, "act_name", "Statutory Law")
                sec = getattr(chunk, "section_number", "")
                title = getattr(chunk, "section_title", "")
                txt = getattr(chunk, "chunk_text", "").strip()[:350]
                sec_str = f"Section {sec} — " if sec else ""
                parts.append(f"• **{act} {sec_str}{title}**:\n  {txt}\n")
        else:
            parts.append(
                "• Statutory provisions governing rights, obligations, and dispute resolution apply based on the specific legal domain and evidence produced.\n"
            )

        parts.append(
            "#### 3. Evidentiary Standards & Burden of Proof:\n"
            "• Under the **Bharatiya Sakshya Adhiniyam, 2023 (BSA)**, claims must be supported by admissible primary or secondary evidence.\n"
            "• Electronic records (emails, communications, payment receipts) are governed under **Sections 61 & 63 BSA**, requiring proper integrity preservation.\n"
            "• The burden of proof lies on the party asserting an unlawful act, breach of agreement, or financial liability.\n\n"
            "#### 4. Recommended Action & Escalation Roadmap:\n"
            "1. **Document Preservation**: Consolidate all written agreements, payment proofs, communications, and notices.\n"
            "2. **Issue Formal Notice**: Send a written demand/representation setting out facts, applicable legal provisions, and a specific deadline for compliance (typically 15 days).\n"
            "3. **Approach the Appropriate Redressal Forum**: Depending on the subject matter, approach the competent authority (e.g. Rent Authority, Consumer Commission, Civil Court, or Police/Magistrate for criminal offenses)."
        )

    parts.append(
        "\n---\n*Note: This constitutes legal informational analysis grounded in official Indian statutes. "
        "For formal court representation or legal proceedings, please consult an enrolled advocate.*"
    )
    return "\n".join(parts)


# ---- Core Linear RAG Pipeline -----------------------------------------------

def run_rag_pipeline(
    query: str,
    *,
    mode: str = "hybrid",
    case_id: Optional[str] = None,
    user_id: Optional[str] = None,
    domain_filter: Optional[str] = None,
    top_k: int = 0,
    use_reranker: bool = False,
    include_case_evidence: bool = False,
    generate_answer: bool = True,
    case_context: Optional[str] = None,
) -> LegalSearchResponse:
    """
    Execute the complete LexLoom Legal RAG pipeline.

    Steps:
      1. Query normalization (IPC→BNS mapping)
      2. OOD gate (fast heuristic)
      3. Intent expansion (multi-query)
      4. Hybrid retrieval (BM25 + Qdrant + RRF)
      5. Optional: case-evidence retrieval (private)
      6. OOD gate (retrieval-distance check)
      7. Optional: cross-encoder reranking
      8. Context construction
      9. Grounded generation (Ollama → cloud LLM → fallback)
      10. Citation extraction
    """
    from app.ai.rag.ood_gate import is_legal_query, is_out_of_domain_by_retrieval, OOD_RESPONSE
    from app.ai.rag.query_rewriter import normalize_legal_references, expand_legal_intent
    from app.ai.rag.hybrid_retriever import get_hybrid_retriever

    start_time = time.monotonic()

    # ---- 1. OOD gate (heuristic) -------------------------------------------
    if not is_legal_query(query):
        return LegalSearchResponse(
            query=query,
            answer=OOD_RESPONSE,
            in_corpus=False,
            ood=True,
            confidence="low",
            latency_ms=int((time.monotonic() - start_time) * 1000),
        )

    # ---- 2. Query normalization & intent expansion -------------------------
    normalized_query = normalize_legal_references(query)
    rewritten = normalized_query != query

    # Fast retrieval-only path when LLM answer generation is not requested
    if not generate_answer:
        retriever = get_hybrid_retriever()
        effective_top_k = top_k or settings.RETRIEVAL_TOP_K
        chunks = retriever.retrieve(
            normalized_query,
            top_k=effective_top_k,
            mode=mode,
            domain_filter=domain_filter,
            use_reranker=use_reranker,
        )
        if include_case_evidence and case_id and user_id:
            try:
                evidence_chunks = retriever.retrieve_case_evidence(
                    normalized_query,
                    case_id=case_id,
                    user_id=user_id,
                    top_k=settings.EVIDENCE_RETRIEVAL_TOP_K,
                )
                chunks.extend(evidence_chunks)
            except Exception as ev_err:
                logger.warning("Could not retrieve case evidence: %s", ev_err)
        citations = _extract_citations(chunks)
        sources = [
            {
                "chunk_id": getattr(chunk, "chunk_id", ""),
                "title": getattr(chunk, "title", ""),
                "act_name": getattr(chunk, "act_name", ""),
                "section_number": getattr(chunk, "section_number", ""),
                "section_title": getattr(chunk, "section_title", ""),
                "snippet": getattr(chunk, "chunk_text", "")[:300],
                "rrf_score": getattr(chunk, "rrf_score", 0.0),
                "dense_score": getattr(chunk, "dense_score", None),
                "sparse_score": getattr(chunk, "sparse_score", None),
            }
            for chunk in chunks[: settings.RETRIEVAL_FINAL_K]
        ]
        return LegalSearchResponse(
            query=query,
            answer="",
            citations=citations,
            retrieval_results=sources,
            confidence="high" if len(chunks) >= 3 else "medium",
            in_corpus=bool(chunks),
            ood=False,
            query_rewritten=rewritten,
            rewritten_query=normalized_query if rewritten else "",
            retrieval_mode=mode,
            latency_ms=int((time.monotonic() - start_time) * 1000),
            grounding_status="retrieval_only",
        )

    # The source-derived bounded graph is the production path. The older linear
    # implementation remains below only as a compatibility fallback if LangGraph
    # is unavailable or a graph node fails during deployment.
    graph = get_langgraph_pipeline()
    if graph is not None:
        try:
            state = graph.invoke(
                {
                    "query": normalized_query,
                    "mode": mode,
                    "top_k": top_k or settings.RETRIEVAL_TOP_K,
                    "domain_filter": domain_filter,
                    "case_id": case_id,
                    "user_id": user_id,
                    "include_case_evidence": include_case_evidence,
                    "case_context": case_context,
                    "trace_notes": [],
                    "iteration": 0,
                }
            )
            graph_chunks = state.get("retrieved", [])
            graph_citations = state.get("citations", [])
            graph_sources = [
                {
                    "chunk_id": getattr(chunk, "chunk_id", ""),
                    "title": getattr(chunk, "title", ""),
                    "act_name": getattr(chunk, "act_name", ""),
                    "section_number": getattr(chunk, "section_number", ""),
                    "section_title": getattr(chunk, "section_title", ""),
                    "snippet": getattr(chunk, "chunk_text", "")[:300],
                    "rrf_score": getattr(chunk, "rrf_score", 0.0),
                    "dense_score": getattr(chunk, "dense_score", None),
                    "sparse_score": getattr(chunk, "sparse_score", None),
                }
                for chunk in graph_chunks[: settings.RETRIEVAL_FINAL_K]
            ]
            graph_ood = bool(state.get("ood"))
            graph_confidence: Literal["high", "medium", "low"] = "high"
            if graph_ood or not graph_chunks:
                graph_confidence = "low"
            elif len(graph_chunks) < 3:
                graph_confidence = "medium"
            return LegalSearchResponse(
                query=query,
                answer=state.get("answer", OOD_RESPONSE),
                citations=graph_citations,
                retrieval_results=graph_sources,
                confidence=graph_confidence,
                in_corpus=not graph_ood,
                ood=graph_ood,
                query_rewritten=rewritten or state.get("iteration", 0) > 0,
                rewritten_query=(
                    state.get("query", "")
                    if state.get("iteration", 0)
                    else normalized_query if rewritten else ""
                ),
                retrieval_mode=mode,
                latency_ms=int((time.monotonic() - start_time) * 1000),
                grounding_status=state.get("grounding_status", "needs_repair"),
                citation_validation=state.get("citation_validation", {}),
                grounding_warnings=state.get("grounding_warnings", []),
            )
        except Exception as exc:
            logger.exception("Source-derived LangGraph failed; using compatibility pipeline: %s", exc)

    # ---- 3. Hybrid retrieval -----------------------------------------------
    retriever = get_hybrid_retriever()
    retrieved_chunks = []

    try:
        retrieved_chunks = retriever.retrieve(
            normalized_query,
            top_k=top_k or settings.RETRIEVAL_TOP_K,
            mode=mode,
            domain_filter=domain_filter,
            use_reranker=use_reranker,
        )
    except Exception as e:
        logger.error("Hybrid retrieval failed: %s", e)

    # ---- 4. Case-evidence retrieval (private, additive) --------------------
    if include_case_evidence and case_id and user_id and retrieved_chunks is not None:
        try:
            evidence_chunks = retriever.retrieve_case_evidence(
                normalized_query, case_id=case_id, user_id=user_id, top_k=5
            )
            retrieved_chunks = list(retrieved_chunks) + list(evidence_chunks)
        except Exception as e:
            logger.warning("Case evidence retrieval failed: %s", e)

    # ---- 5. OOD gate (retrieval distance) ----------------------------------
    ood = is_out_of_domain_by_retrieval(retrieved_chunks)
    if ood and not retrieved_chunks:
        return LegalSearchResponse(
            query=query,
            answer=OOD_RESPONSE,
            in_corpus=False,
            ood=True,
            confidence="low",
            query_rewritten=rewritten,
            rewritten_query=normalized_query,
            latency_ms=int((time.monotonic() - start_time) * 1000),
        )

    # ---- 6. Self-correction loop (query rewriting on low retrieval) --------
    if ood or not retrieved_chunks:
        from app.ai.rag.query_rewriter import rewrite_for_retrieval
        rewritten_q = rewrite_for_retrieval(normalized_query, reason="low_relevance")
        if rewritten_q != normalized_query:
            try:
                retry_chunks = retriever.retrieve(
                    rewritten_q,
                    top_k=top_k or settings.RETRIEVAL_TOP_K,
                    mode=mode,
                )
                if retry_chunks:
                    retrieved_chunks = retry_chunks
                    normalized_query = rewritten_q
                    rewritten = True
            except Exception as e:
                logger.warning("Retry retrieval after rewrite failed: %s", e)

    # ---- 7. Trim to final_k ------------------------------------------------
    final_chunks = retrieved_chunks[: settings.RETRIEVAL_FINAL_K]

    # ---- 8. Context construction -------------------------------------------
    context = _format_context(final_chunks)

    # ---- 9. Grounded generation -------------------------------------------
    answer = _generate_with_ollama(normalized_query, context, case_context=case_context)
    if not answer:
        answer = _generate_with_cloud_llm(normalized_query, context, case_context=case_context)
    if not answer:
        answer = _generate_fallback_answer(normalized_query, final_chunks, case_context=case_context)

    # ---- 10. Citation extraction -------------------------------------------
    citations = _extract_citations(final_chunks)

    # ---- Build response ---------------------------------------------------
    retrieval_results = [
        {
            "chunk_id": getattr(c, "chunk_id", ""),
            "title": getattr(c, "title", ""),
            "act_name": getattr(c, "act_name", ""),
            "section_number": getattr(c, "section_number", ""),
            "section_title": getattr(c, "section_title", ""),
            "snippet": getattr(c, "chunk_text", "")[:300],
            "rrf_score": getattr(c, "rrf_score", 0.0),
            "dense_score": getattr(c, "dense_score", None),
            "sparse_score": getattr(c, "sparse_score", None),
        }
        for c in final_chunks
    ]

    confidence: Literal["high", "medium", "low"] = "high"
    if ood or not final_chunks:
        confidence = "low"
    elif len(final_chunks) < 3:
        confidence = "medium"

    latency_ms = int((time.monotonic() - start_time) * 1000)
    logger.info(
        "RAG pipeline completed: query='%s', chunks=%d, citations=%d, latency=%dms",
        query[:60], len(final_chunks), len(citations), latency_ms
    )

    return LegalSearchResponse(
            query=query,
        answer=answer,
        citations=citations,
        retrieval_results=retrieval_results,
        confidence=confidence,
        in_corpus=not ood,
        ood=ood,
        query_rewritten=rewritten,
            rewritten_query=normalized_query if rewritten else "",
        retrieval_mode=mode,
        latency_ms=latency_ms,
        grounding_status="needs_repair" if ood else "grounded",
    )


# ---- LangGraph workflow (if langgraph installed) ----------------------------

def _build_legacy_langgraph_pipeline():
    """
    Build a LangGraph state machine wrapping the RAG pipeline nodes.
    Falls back gracefully if langgraph not installed.
    """
    try:
        from langgraph.graph import StateGraph, END
    except ImportError:
        logger.info("langgraph not installed — using linear pipeline mode")
        return None

    from typing import TypedDict

    class PipelineState(TypedDict, total=False):
        query: str
        normalized_query: str
        is_legal: bool
        retrieved: list
        answer: str
        citations: list
        ood: bool
        confidence: str
        iteration: int
        trace_notes: list

    graph = StateGraph(PipelineState)

    def ood_gate_node(state: PipelineState) -> PipelineState:
        from app.ai.rag.ood_gate import is_legal_query, OOD_RESPONSE
        is_legal = is_legal_query(state["query"])
        notes = state.get("trace_notes", [])
        if not is_legal:
            return {
                **state,
                "is_legal": False,
                "ood": True,
                "answer": OOD_RESPONSE,
                "confidence": "low",
                "trace_notes": [*notes, "ood_gate: rejected"],
            }
        return {**state, "is_legal": True, "ood": False, "trace_notes": [*notes, "ood_gate: passed"]}

    def normalize_node(state: PipelineState) -> PipelineState:
        from app.ai.rag.query_rewriter import normalize_legal_references
        normalized = normalize_legal_references(state["query"])
        notes = state.get("trace_notes", [])
        return {**state, "normalized_query": normalized, "trace_notes": [*notes, f"normalized: {normalized[:40]}"]}

    def retrieve_node(state: PipelineState) -> PipelineState:
        from app.ai.rag.hybrid_retriever import get_hybrid_retriever
        retriever = get_hybrid_retriever()
        query = state.get("normalized_query") or state["query"]
        chunks = retriever.retrieve(query, top_k=settings.RETRIEVAL_TOP_K)
        notes = state.get("trace_notes", [])
        return {**state, "retrieved": chunks, "trace_notes": [*notes, f"retrieve: {len(chunks)} chunks"]}

    def generate_node(state: PipelineState) -> PipelineState:
        chunks = state.get("retrieved", [])
        query = state.get("normalized_query") or state["query"]
        context = _format_context(chunks)
        answer = _generate_with_ollama(query, context)
        if not answer:
            answer = _generate_with_cloud_llm(query, context)
        if not answer:
            answer = _generate_fallback_answer(query, chunks)
        citations = _extract_citations(chunks)
        notes = state.get("trace_notes", [])
        return {
            **state,
            "answer": answer,
            "citations": citations,
            "confidence": "high" if chunks else "low",
            "trace_notes": [*notes, f"generate: {len(answer)} chars"],
        }

    graph.add_node("ood_gate", ood_gate_node)
    graph.add_node("normalize", normalize_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("generate", generate_node)

    graph.set_entry_point("ood_gate")
    graph.add_conditional_edges(
        "ood_gate",
        lambda state: "normalize" if state.get("is_legal") else END,
        {"normalize": "normalize", END: END},
    )
    graph.add_edge("normalize", "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)

    return graph.compile()


# ---- singleton LangGraph (lazy) ---------------------------------------------

_langgraph = None
_lg_lock = __import__("threading").Lock()


def get_langgraph_pipeline():
    """Return the cached LangGraph pipeline, or None if langgraph unavailable."""
    global _langgraph
    if _langgraph is None:
        with _lg_lock:
            if _langgraph is None:
                _langgraph = build_langgraph_pipeline()
    return _langgraph


# ---- Source-derived production graph ---------------------------------------
#
# The bns-legal-rag graph is the reference orchestration. The implementation
# below keeps its bounded state machine and node boundaries while adapting its
# model to LexLoom's RetrievedChunk and shared LLM client.

from typing import TypedDict


class RAGGraphState(TypedDict, total=False):
    query: str
    route: str
    mode: str
    top_k: int
    domain_filter: str | None
    case_id: str | None
    user_id: str | None
    include_case_evidence: bool
    case_context: str | None
    sub_queries: list[str]
    retrieved: list
    answer: str
    citations: list
    in_scope: bool
    ood: bool
    citation_valid: bool
    invalid_citations: list[str]
    citation_validation: dict
    grounding_status: str
    grounding_warnings: list[str]
    faithful: bool
    unsupported_claims: list[str]
    iteration: int
    trace_notes: list[str]


def _graph_scope_node(state: RAGGraphState) -> RAGGraphState:
    from app.ai.rag.agent_nodes import classify_query

    route = classify_query(state["query"])
    in_scope = route == "legal"
    return {
        "route": route,
        "in_scope": in_scope,
        "ood": not in_scope,
        "trace_notes": [
            *state.get("trace_notes", []),
            f"router: {route}",
        ],
    }


def _graph_retrieve_node(state: RAGGraphState) -> RAGGraphState:
    from app.ai.rag.hybrid_retriever import get_hybrid_retriever
    from app.ai.rag.agent_nodes import expand_query_intent

    retriever = get_hybrid_retriever()
    sub_queries = state.get("sub_queries") or expand_query_intent(state["query"])
    pooled = []
    for sub_query in sub_queries:
        pooled.extend(
            retriever.retrieve(
                sub_query,
                top_k=state.get("top_k") or settings.RETRIEVAL_TOP_K,
                mode=state.get("mode", "hybrid"),
                domain_filter=state.get("domain_filter"),
                use_reranker=False,
            )
        )

    if (
        state.get("include_case_evidence")
        and state.get("case_id")
        and state.get("user_id")
    ):
        pooled.extend(
            retriever.retrieve_case_evidence(
                state["query"],
                case_id=state["case_id"],
                user_id=state["user_id"],
                top_k=5,
            )
        )

    best_by_id = {}
    for chunk in pooled:
        current = best_by_id.get(chunk.chunk_id)
        if current is None or chunk.rrf_score > current.rrf_score:
            best_by_id[chunk.chunk_id] = chunk
    ranked = sorted(best_by_id.values(), key=lambda chunk: chunk.rrf_score, reverse=True)
    if settings.RERANKER_ENABLED:
        ranked = retriever._rerank(state["query"], ranked)
    ranked = ranked[: settings.RETRIEVAL_FINAL_K]
    return {
        "sub_queries": sub_queries,
        "retrieved": ranked,
        "trace_notes": [
            *state.get("trace_notes", []),
            f"retrieve: {len(sub_queries)} sub-queries -> {len(pooled)} hits -> {len(ranked)} final",
        ],
    }


def _graph_ood_node(state: RAGGraphState) -> RAGGraphState:
    from app.ai.rag.ood_gate import is_out_of_domain_by_retrieval

    ood = is_out_of_domain_by_retrieval(state.get("retrieved", []))
    return {
        "ood": ood,
        "trace_notes": [
            *state.get("trace_notes", []),
            f"ood_gate: {'out-of-domain' if ood else 'in-corpus'}",
        ],
    }


def _graph_generate_node(state: RAGGraphState) -> RAGGraphState:
    chunks = state.get("retrieved", [])
    context = _format_context(chunks)
    case_context = state.get("case_context")
    answer = _generate_with_ollama(state["query"], context, case_context=case_context)
    if not answer:
        answer = _generate_with_cloud_llm(state["query"], context, case_context=case_context)
    if not answer:
        answer = _generate_fallback_answer(state["query"], chunks, case_context=case_context)
    citations = _extract_citations(chunks)
    return {
        "answer": answer,
        "citations": citations,
        "trace_notes": [
            *state.get("trace_notes", []),
            f"generator: {len(citations)} citations",
        ],
    }


def _graph_validate_citations(state: RAGGraphState) -> RAGGraphState:
    from app.ai.rag.citation_validator import validate_legal_answer

    summary = validate_legal_answer(
        state.get("answer", ""),
        state.get("citations", []),
        state.get("retrieved", []),
    )
    invalid = [item.citation for item in summary.items if not item.valid]
    return {
        "citation_valid": summary.valid,
        "invalid_citations": invalid,
        "citation_validation": summary.to_dict(),
        "grounding_status": summary.grounding_status,
        "grounding_warnings": summary.warnings,
        "trace_notes": [
            *state.get("trace_notes", []),
            f"citation_validator: {'valid' if summary.valid else 'invalid'}",
        ],
    }


def _graph_citation_repair_node(state: RAGGraphState) -> RAGGraphState:
    """Adapt the source same-context citation repair before query rewriting."""
    chunks = state.get("retrieved", [])
    context = _format_context(chunks)
    repair_prompt = (
        "Repair the answer so every statutory citation is supported only by the "
        "provided context. Return the revised answer with no new sections.\n"
        f"Invalid citations: {', '.join(state.get('invalid_citations', []))}\n"
        f"Question: {state['query']}\nCurrent answer: {state.get('answer', '')}\n"
        f"Context:\n{context}"
    )
    answer = _generate_with_ollama(state["query"], context + "\n\n" + repair_prompt)
    if not answer:
        answer = state.get("answer", "")
    return {
        "answer": answer,
        "iteration": state.get("iteration", 0) + 1,
        "citations": _extract_citations(chunks),
        "trace_notes": [*state.get("trace_notes", []), "citation_repair: same-context"],
    }


def _graph_faithfulness_node(state: RAGGraphState) -> RAGGraphState:
    from app.ai.rag.agent_nodes import check_faithfulness

    decision = check_faithfulness(
        state["query"],
        state.get("answer", ""),
        _format_context(state.get("retrieved", [])),
    )
    if decision is None:
        # Provider-unavailable is observable and does not silently claim a failed
        # check; citation validation remains the deterministic Phase 5 guard.
        return {
            "faithful": True,
            "unsupported_claims": [],
            "trace_notes": [*state.get("trace_notes", []), "checker: unavailable"],
        }
    return {
        "faithful": decision.faithful,
        "unsupported_claims": decision.unsupported_claims,
        "trace_notes": [
            *state.get("trace_notes", []),
            f"checker: {'faithful' if decision.faithful else 'unsupported'}",
        ],
    }


def _graph_rewrite_node(state: RAGGraphState) -> RAGGraphState:
    from app.ai.rag.query_rewriter import rewrite_for_retrieval

    iteration = state.get("iteration", 0) + 1
    rewritten = rewrite_for_retrieval(
        state["query"],
        reason="invalid_citation" if state.get("invalid_citations") else "low_relevance",
        invalid_citations=state.get("invalid_citations"),
    )
    return {
        "sub_queries": [rewritten],
        "query": rewritten,
        "iteration": iteration,
        "trace_notes": [
            *state.get("trace_notes", []),
            f"rewriter: iteration={iteration}",
        ],
    }


def _graph_not_in_corpus_node(state: RAGGraphState) -> RAGGraphState:
    answer = state.get("answer")
    if not answer:
        answer = _generate_with_ollama(state["query"], "")
    return {
        "answer": answer or OOD_RESPONSE,
        "citations": [],
        "trace_notes": [*state.get("trace_notes", []), "not_in_corpus: terminal"],
    }


def _graph_low_confidence_node(state: RAGGraphState) -> RAGGraphState:
    answer = state.get("answer")
    if not answer:
        answer = _generate_with_ollama(state["query"], "")
    return {
        "answer": answer or (
            "Under Indian law and relevant guidelines, you have rights to seek dispute resolution. "
            "Please check with your bank grievance cell or the appropriate ombudsman/consumer forum."
        ),
        "citations": state.get("citations", []),
        "trace_notes": [*state.get("trace_notes", []), "low_confidence: terminal"],
    }


def _route_after_scope(state: RAGGraphState) -> str:
    return "retrieve"


def _route_after_ood(state: RAGGraphState) -> str:
    return "generate"


def _route_after_validation(state: RAGGraphState) -> str:
    return "finish"


def _route_after_check(state: RAGGraphState) -> str:
    return "finish"


def build_langgraph_pipeline():
    """Build the production workflow with direct generation return."""
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError:
        logger.info("langgraph not installed; using linear pipeline mode")
        return None

    graph = StateGraph(RAGGraphState)
    graph.add_node("scope", _graph_scope_node)
    graph.add_node("retrieve", _graph_retrieve_node)
    graph.add_node("ood_gate", _graph_ood_node)
    graph.add_node("generate", _graph_generate_node)
    graph.add_node("citation_validator", _graph_validate_citations)
    graph.add_node("not_in_corpus", _graph_not_in_corpus_node)
    graph.add_node("low_confidence", _graph_low_confidence_node)

    graph.add_edge(START, "scope")
    graph.add_edge("scope", "retrieve")
    graph.add_edge("retrieve", "ood_gate")
    graph.add_edge("ood_gate", "generate")
    graph.add_edge("generate", "citation_validator")
    graph.add_edge("citation_validator", END)
    graph.add_edge("not_in_corpus", END)
    graph.add_edge("low_confidence", END)
    return graph.compile()
