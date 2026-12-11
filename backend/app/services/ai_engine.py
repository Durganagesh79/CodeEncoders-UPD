from __future__ import annotations

import json
import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from google import genai
from google.genai import types

from ..config import Settings, get_settings
from ..prompts.analysis_prompt import (
    PROMPT_VERSION,
    STAGE_1_SYSTEM_PROMPT,
    STAGE_2_SYSTEM_PROMPT,
)
from ..schemas import (
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
    ClarificationQuestion,
    DISCLAIMER_TEXT,
    MissingInfoItem,
    Priority,
    ProjectInfo,
    RequirementCategory,
    RequirementItem,
    RequirementStatus,
    VagueTerm,
)
from .brief_generator import build_deliverables_checklist, build_project_brief
from .completeness import calculate_completeness
from .evidence_validator import (
    validate_requirements_evidence,
    validate_vague_terms_evidence,
)
from .missing_detector import detect_missing_information
from .question_generator import generate_clarification_questions
from .risk_analyzer import analyze_scope_risks
from .vague_detector import VAGUE_RULES, detect_vague_terms_deterministic

logger = logging.getLogger("briefready.ai")


class AIServiceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
    raise ValueError("AI output is not a valid JSON object.")


def _safe_category(val: Any) -> RequirementCategory:
    try:
        return RequirementCategory(str(val).lower().strip())
    except ValueError:
        return RequirementCategory.SCOPE


def _safe_status(val: Any) -> RequirementStatus:
    try:
        return RequirementStatus(str(val).lower().strip())
    except ValueError:
        return RequirementStatus.UNCLEAR


def _safe_priority(val: Any) -> Priority:
    try:
        return Priority(str(val).lower().strip())
    except ValueError:
        return Priority.MEDIUM


FALLBACK_GEMINI_MODEL = "gemini-3.5-flash-lite"
TRANSIENT_FALLBACK_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-flash-lite-latest",
)


def _is_transient_gemini_error(exc: Exception) -> bool:
    exc_name = type(exc).__name__
    if exc_name in {"ServerError", "RemoteProtocolError", "ReadError", "ReadTimeout"}:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "503",
            "unavailable",
            "high demand",
            "overloaded",
            "502",
            "504",
            "500 internal",
            "remoteprotocolerror",
        )
    )


def _call_gemini_json(
    client: genai.Client,
    model: str,
    system_prompt: str,
    user_payload: str,
    timeout_seconds: int,
) -> Dict[str, Any]:
    active_model = model
    fallback_chain: List[str] = []
    for candidate in (model, *TRANSIENT_FALLBACK_MODELS):
        if candidate and candidate not in fallback_chain:
            fallback_chain.append(candidate)
    fallback_idx = 0

    def _invoke(target_model: str) -> str:
        response = client.models.generate_content(
            model=target_model,
            contents=user_payload,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.1,
                response_mime_type="application/json",
            ),
        )
        return response.text or ""

    last_error: Optional[Exception] = None
    attempt = 0
    while attempt < 3:
        executor = ThreadPoolExecutor(max_workers=1)
        try:
            future = executor.submit(_invoke, active_model)
            raw = future.result(timeout=timeout_seconds)
            return _extract_json_object(raw)
        except FuturesTimeoutError as exc:
            last_error = exc
            logger.warning("Gemini call timed out on model=%s attempt=%d", active_model, attempt + 1)
            if attempt >= 1:
                raise AIServiceError(
                    "AI_TIMEOUT",
                    "The AI analysis request timed out. Please retry.",
                    status_code=504,
                ) from exc
            attempt += 1
        except Exception as exc:
            msg = str(exc).lower()
            if "api key" in msg or "permission_denied" in msg or "unauthenticated" in msg or "401" in msg:
                raise AIServiceError(
                    "API_KEY_INVALID",
                    "The configured Gemini API key was rejected. Check GEMINI_API_KEY in backend/.env.",
                    status_code=401,
                ) from exc
            if "quota" in msg or "resource_exhausted" in msg or "429" in msg:
                raise AIServiceError(
                    "QUOTA_EXCEEDED",
                    "Gemini API quota or rate limit exceeded. Wait briefly or switch to Demo Mode.",
                    status_code=429,
                ) from exc
            if "404" in msg or "not_found" in msg or "no longer available" in msg:
                logger.warning("Gemini model=%s unavailable (404): %s", active_model, exc)
                if attempt == 0 and active_model != FALLBACK_GEMINI_MODEL:
                    active_model = FALLBACK_GEMINI_MODEL
                    attempt += 1
                    continue
                raise AIServiceError(
                    "MODEL_NOT_FOUND",
                    f"Configured Gemini model '{active_model}' is unavailable. Update GEMINI_MODEL in backend/.env (e.g., gemini-3.5-flash-lite).",
                    status_code=502,
                ) from exc
            if "getaddrinfo" in msg or "connecterror" in msg or "connection" in msg:
                logger.warning("Gemini network connection error: %s", type(exc).__name__)
                if attempt >= 1:
                    raise AIServiceError(
                        "AI_NETWORK_ERROR",
                        "Unable to reach the Gemini API over the network. Check your internet connection or use Demo Mode.",
                        status_code=503,
                    ) from exc
                attempt += 1
                continue
            if _is_transient_gemini_error(exc):
                last_error = exc
                logger.warning(
                    "Gemini transient error on model=%s attempt=%d: %s",
                    active_model,
                    attempt + 1,
                    type(exc).__name__,
                )
                if attempt >= 2:
                    raise AIServiceError(
                        "AI_SERVICE_UNAVAILABLE",
                        "The Gemini AI service is temporarily experiencing high demand. Please retry in a few seconds or switch to Demo Mode.",
                        status_code=503,
                    ) from last_error
                time.sleep(0.6 * (attempt + 1))
                if fallback_idx + 1 < len(fallback_chain):
                    fallback_idx += 1
                    active_model = fallback_chain[fallback_idx]
                attempt += 1
                continue

            last_error = exc
            logger.warning("Gemini parse/response error on attempt=%d: %s", attempt + 1, type(exc).__name__)
            if attempt >= 1:
                raise AIServiceError(
                    "INVALID_AI_RESPONSE",
                    "The AI service returned an unreadable or invalid response. Please try again.",
                    status_code=502,
                ) from last_error
            attempt += 1
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    raise AIServiceError(
        "INVALID_AI_RESPONSE",
        "AI analysis could not be completed.",
        status_code=502,
    )


def _run_gemini_two_stage(
    request_text: str,
    settings: Settings,
    custom_title: Optional[str] = None,
) -> Tuple[
    ProjectInfo,
    List[RequirementItem],
    List[VagueTerm],
    List[MissingInfoItem],
    List[ClarificationQuestion],
]:
    client = genai.Client(api_key=settings.effective_gemini_key)
    fenced_request = f"<client_request>\n{request_text}\n</client_request>"

    # Stage 1: Fact & verbatim evidence extraction
    stage1_data = _call_gemini_json(
        client=client,
        model=settings.gemini_model,
        system_prompt=STAGE_1_SYSTEM_PROMPT,
        user_payload=f"Prompt version: {PROMPT_VERSION}\nAnalyze this client request:\n{fenced_request}",
        timeout_seconds=settings.ai_timeout_seconds,
    )

    p_raw = stage1_data.get("project_info") or {}
    project_info = ProjectInfo(
        project_title=(custom_title or p_raw.get("project_title") or "Untitled Project Brief")[:160],
        project_type=p_raw.get("project_type"),
        main_objective=p_raw.get("main_objective"),
        target_audience=p_raw.get("target_audience"),
    )

    reqs: List[RequirementItem] = []
    for idx, r in enumerate(stage1_data.get("requirements") or [], start=1):
        if not isinstance(r, dict) or not r.get("item"):
            continue
        conf = r.get("confidence")
        try:
            conf_val = float(conf) if conf is not None else None
            if conf_val is not None:
                conf_val = max(0.0, min(1.0, conf_val))
        except (TypeError, ValueError):
            conf_val = None

        reqs.append(
            RequirementItem(
                id=str(r.get("id") or f"REQ-{idx:03d}"),
                item=str(r["item"]).strip(),
                category=_safe_category(r.get("category")),
                status=_safe_status(r.get("status")),
                evidence=r.get("evidence"),
                explanation=str(r.get("explanation") or "Extracted from request."),
                priority=_safe_priority(r.get("priority")),
                confidence=conf_val,
            )
        )

    vague_raw: List[VagueTerm] = []
    for idx, v in enumerate(stage1_data.get("vague_terms") or [], start=1):
        if not isinstance(v, dict) or not v.get("term") or not v.get("evidence"):
            continue
        vague_raw.append(
            VagueTerm(
                id=f"VAG-{idx:03d}",
                term=str(v["term"]),
                evidence=str(v["evidence"]),
                why_vague=str(v.get("why_vague") or "Subjective or unquantified term."),
                decision_needed=str(v.get("decision_needed") or "Concrete criteria required."),
                suggested_question=str(
                    v.get("suggested_question")
                    or f'Could you clarify what "{v["term"]}" means for this project?'
                ),
            )
        )

    # Stage 2: Quality check, missing decisions & clarification questions
    stage2_payload = (
        f"Original request:\n{fenced_request}\n\n"
        f"Stage 1 extracted JSON:\n{json.dumps(stage1_data, ensure_ascii=False)}"
    )
    stage2_data = _call_gemini_json(
        client=client,
        model=settings.gemini_model,
        system_prompt=STAGE_2_SYSTEM_PROMPT,
        user_payload=stage2_payload,
        timeout_seconds=settings.ai_timeout_seconds,
    )

    missing_raw: List[MissingInfoItem] = []
    for idx, m in enumerate(stage2_data.get("missing_information") or [], start=1):
        if not isinstance(m, dict) or not m.get("item"):
            continue
        missing_raw.append(
            MissingInfoItem(
                id=f"MIS-{idx:03d}",
                item=str(m["item"]),
                category=_safe_category(m.get("category")),
                why_relevant=str(m.get("why_relevant") or "Important decision missing from request."),
                priority=_safe_priority(m.get("priority")),
            )
        )

    questions_raw: List[ClarificationQuestion] = []
    for idx, q in enumerate(stage2_data.get("clarification_questions") or [], start=1):
        if not isinstance(q, dict) or not q.get("question"):
            continue
        questions_raw.append(
            ClarificationQuestion(
                question_id=f"Q-{idx:03d}",
                question=str(q["question"]),
                related_requirement_id=q.get("related_requirement_id"),
                category=_safe_category(q.get("category")),
                priority=_safe_priority(q.get("priority")),
                reason=str(q.get("reason") or "Resolves an open project question."),
            )
        )

    return project_info, reqs, vague_raw, missing_raw, questions_raw


def _find_match(text: str, pattern: str) -> Optional[str]:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if match:
        return text[match.start() : match.end()]
    return None


def _run_deterministic_demo_analysis(
    request_text: str, custom_title: Optional[str] = None
) -> Tuple[ProjectInfo, List[RequirementItem]]:
    """
    Deterministic evidence-backed extractor used ONLY when Demo Mode is explicitly enabled.
    Extracts exact verbatim phrases without inventing unstated requirements or converting
    explicit facts into vague assumptions.
    """
    reqs: List[RequirementItem] = []
    seen_req_keys: set[tuple[str, RequirementStatus]] = set()

    def add_req(
        item: str,
        category: RequirementCategory,
        status: RequirementStatus,
        evidence: Optional[str],
        explanation: str,
        priority: Priority = Priority.MEDIUM,
        confidence: float = 0.92,
    ) -> None:
        key = (item.lower().strip(), status)
        if key in seen_req_keys:
            return
        seen_req_keys.add(key)
        reqs.append(
            RequirementItem(
                id=f"REQ-{len(reqs) + 1:03d}",
                item=item,
                category=category,
                status=status,
                evidence=evidence,
                explanation=explanation,
                priority=priority,
                confidence=confidence,
            )
        )

    # 1. Project type detection (ordered specific -> general)
    project_type = None
    title_guess = "Project Brief"

    type_rules = [
        (r"\b(?:modern\s+)?e-?commerce\s+(?:website|store|platform)\b", "E-commerce Website", "E-commerce website"),
        (r"\b(?:\d+[-\s]?page\s+)?portfolio\s+website\b", "Portfolio Website", "Portfolio website"),
        (r"\bcollege\s+management\s+system(?:\s+web\s+portal)?\b", "College Management System", "College management system"),
        (r"\bsaas\s+(?:dashboard|product|platform)(?:\s+mvp)?\b", "SaaS Product", "SaaS product"),
        (r"\b(?:appointment\s+)?booking\s+(?:platform|system|website|app)\b", "Booking Platform", "Booking platform"),
        (r"\blearning\s+management\s+system\b|\blms\b", "Learning Management System", "Learning management system"),
        (r"\binventory\s+management\s+(?:system|app|tool)\b", "Inventory Management System", "Inventory management system"),
        (r"\brest\s+api\b|\bgraphql\s+api\b|\bbackend\s+(?:service|api)\b|\bmicroservice\b", "Backend API Service", "Backend API service"),
        (r"\bchrome\s+extension\b|\bbrowser\s+extension\b", "Browser Extension", "Browser extension"),
        (r"\bdesktop\s+application\b|\bdesktop\s+app\b", "Desktop Application", "Desktop application"),
        (r"\bmobile\s+application\b|\bmobile\s+app\b", "Mobile Application", "Mobile application"),
        (r"\b(?:single[-\s]?page\s+)?landing\s+page\b", "Landing Page", "Landing page"),
        (r"\bbusiness\s+website\b", "Business Website", "Business website"),
        (r"\bweb\s+portal\b|\bpatient\s+portal\b|\bclient\s+portal\b", "Web Portal", "Web portal"),
        (r"\bcrm\b", "CRM System", "CRM system"),
        (r"\bmarketplace\b", "Marketplace Platform", "Marketplace platform"),
        (r"\bchatbot\b|\bai\s+assistant\b", "AI Chatbot", "AI chatbot"),
        (r"\bweb\s+application\b|\bweb\s+app\b", "Web Application", "Web application"),
        (r"\bwebsite\b", "Website", "Website"),
        (r"\bplatform\b", "Software Platform", "Software platform"),
    ]
    for pattern, ptype, item_label in type_rules:
        ev = _find_match(request_text, pattern)
        if ev:
            project_type = ptype
            title_guess = ptype
            add_req(
                item=item_label,
                category=RequirementCategory.DELIVERABLE,
                status=RequirementStatus.CONFIRMED,
                evidence=ev,
                explanation=f"Project type ({item_label}) is explicitly stated in the request.",
                priority=Priority.HIGH,
                confidence=0.96,
            )
            break

    # 2. Target audience & domain extraction
    audience = None
    audience_rules = [
        (r"\bfor\s+students(?:\s+and\s+faculty)?\b", "Students", "Student-facing project"),
        (r"\bfor\s+(?:small\s+)?logistics\s+teams\b", "Small logistics teams", "Logistics Team SaaS"),
        (r"\bfor\s+(?:doctors|clinicians)\s+and\s+patients\b|\bfor\s+patients\b", "Patients / Healthcare staff", "Healthcare Portal"),
        (r"\bfor\s+(?:our\s+)?internal\s+(?:hr|sales|operations|support)\s+team\b", "Internal team", "Internal Operations Tool"),
        (r"\bfor\s+(?:my\s+)?clothing\s+business\b", None, "Clothing Business E-commerce"),
        (r"\bfor\s+(?:our\s+)?accounting\s+firm\b", None, "Accounting Firm Website"),
        (r"\bfor\s+(?:our\s+)?(?:restaurant|bakery|cafe)\b", "Restaurant customers", "Restaurant Digital Platform"),
        (r"\bfor\s+(?:real\s+estate\s+agents|property\s+buyers)\b", "Real estate agents / buyers", "Real Estate Platform"),
        (r"\bfor\s+non-?profit\b|\bfor\s+our\s+charity\b", "Donors & supporters", "Non-profit Website"),
    ]
    for dom_pattern, aud_label, title_suffix in audience_rules:
        ev = _find_match(request_text, dom_pattern)
        if ev:
            title_guess = title_suffix
            if aud_label:
                audience = aud_label
                add_req(
                    item=f"Target audience ({aud_label})",
                    category=RequirementCategory.SCOPE,
                    status=RequirementStatus.CONFIRMED,
                    evidence=ev,
                    explanation="Target user group is explicitly specified.",
                    priority=Priority.HIGH,
                )
            break

    # 3. Page / Screen / Endpoint count & named lists
    page_count_ev = _find_match(request_text, r"\b\d+[-\s]?(?:pages?|screens?)\b")
    if page_count_ev:
        unit = "Screen" if "screen" in page_count_ev.lower() else "Page"
        add_req(
            item=f"{unit} count ({page_count_ev.strip()})",
            category=RequirementCategory.SCOPE,
            status=RequirementStatus.CONFIRMED,
            evidence=page_count_ev,
            explanation=f"Exact {unit.lower()} count is explicitly specified.",
            priority=Priority.HIGH,
        )

    named_pages_ev = _find_match(
        request_text,
        r"(?:\bpages?\s*(?::|include)\s*[A-Za-z0-9,\s]+|\bscreens?\s*(?::|include)\s*[A-Za-z0-9,\s]+|\bwith\s+[A-Za-z0-9,\s]+and\s+[A-Za-z0-9\s]+pages\b)",
    )
    if named_pages_ev and any(
        sep in named_pages_ev for sep in (",", " and ", ":")
    ) and any(
        w in named_pages_ev.lower()
        for w in ("home", "about", "contact", "login", "dashboard", "profile", "settings", "pricing", "services", "projects", "workouts")
    ):
        add_req(
            item="Named pages or screens list",
            category=RequirementCategory.SCOPE,
            status=RequirementStatus.CONFIRMED,
            evidence=named_pages_ev,
            explanation="Specific page or screen names are explicitly listed in the request.",
            priority=Priority.HIGH,
        )

    # 4. Explicit functional requirements & payment integrations
    func_patterns = [
        (r"\bpayment\s+integration\b|\bonline\s+payments?\b|\bdonation\s+checkout\b", "Payment integration", Priority.HIGH),
        (r"\b(?:stripe|paypal|razorpay|square|adyen)\b(?:\s+(?:integration|checkout|payments?|webhooks?))?", "Explicit payment provider", Priority.HIGH),
        (r"\boffline\s+support\b|\boffline\s+mode\b", "Offline support", Priority.HIGH),
        (r"\bpush\s+notifications?\b|\bemail\s+reminders?\b|\bsms\s+reminders?\b", "Notifications / reminders", Priority.MEDIUM),
        (r"\bcontact\s+form\b", "Contact form", Priority.MEDIUM),
        (r"\bservice\s+overview\s+pages\b", "Service overview pages", Priority.MEDIUM),
        (r"\bclient\s+testimonial\s+section\b|\btestimonials?\b", "Testimonials section", Priority.LOW),
        (r"\brole-based\s+access(?:\s+control)?\b|\brbac\b", "Role-based access control", Priority.HIGH),
        (r"\bcsv\s+export\b|\bpdf\s+export\b", "Data export", Priority.MEDIUM),
        (r"\btrack\s+shipments\s+and\s+driver\s+assignments\b", "Shipment & driver assignment tracking", Priority.HIGH),
        (r"\bstudent\s+attendance\b", "Student attendance tracking", Priority.HIGH),
        (r"\bexam\s+results\b", "Exam results management", Priority.HIGH),
        (r"\bfee\s+status\s+tracking\b", "Fee status tracking", Priority.HIGH),
        (r"\badmin\s+and\s+faculty\s+roles\b", "Admin and faculty user roles", Priority.HIGH),
        (r"\borganize\s+class\s+notes\s+and\s+assignment\s+reminders\b", "Class notes & assignment reminders", Priority.HIGH),
        (r"\bappointment\s+(?:booking|scheduling)\b|\bcalendar\s+sync\b|\bgoogle\s+calendar\b", "Appointment scheduling / calendar integration", Priority.HIGH),
        (r"\bsearch\s+and\s+filter(?:ing|s)?\b|\bmap\s+view\b", "Search & filtering", Priority.MEDIUM),
        (r"\bshopping\s+cart\b|\bproduct\s+catalog\b", "E-commerce catalog / shopping cart", Priority.HIGH),
        (r"\border\s+tracking\b", "Order tracking", Priority.HIGH),
        (r"\buser\s+authentication\b|\boauth2?\b|\bsso\b|\b2fa\b|\bmfa\b|\blogin\b", "User authentication", Priority.HIGH),
        (r"\bcrud\s+endpoints?\b|\brest\s+endpoints?\b|\bwebhook\s+delivery\b", "API endpoints / webhooks", Priority.HIGH),
        (r"\bvideo\s+lessons?\b|\bquizzes?\b|\bprogress\s+tracking\b", "Course lessons, quizzes & progress tracking", Priority.HIGH),
        (r"\bmenu\s+management\b|\bonline\s+ordering\b|\btable\s+reservations?\b", "Ordering / menu / reservation features", Priority.HIGH),
    ]
    for pat, label, prio in func_patterns:
        ev = _find_match(request_text, pat)
        if ev:
            add_req(
                item=label,
                category=RequirementCategory.FUNCTIONALITY,
                status=RequirementStatus.CONFIRMED,
                evidence=ev,
                explanation=f'"{label}" is explicitly requested in the client prompt.',
                priority=prio,
            )

    # 5. Explicit technology, platform & compliance constraints (confirmed facts)
    tech_patterns = [
        (r"\b(?:react(?:\s+native)?|next\.?js|vue|angular|flutter|shopify|wordpress|woocommerce|webflow)\b", "Frontend / platform stack", Priority.MEDIUM),
        (r"\b(?:python|fastapi|django|flask|node\.?js|express)\b", "Backend stack", Priority.MEDIUM),
        (r"\b(?:postgresql|postgres|mysql|mongodb|firebase|supabase)\b", "Database / BaaS stack", Priority.MEDIUM),
        (r"\b(?:aws|gcp|azure|vercel|render|docker)\b", "Cloud / hosting stack", Priority.MEDIUM),
        (r"\bios\s+and\s+android\b|\bios\b|\bandroid\b", "Target mobile platform(s)", Priority.HIGH),
        (r"\b(?:hipaa|gdpr|soc2|pci[-\s]?dss|wcag\s*2\.[01](?:\s*aa)?)\b", "Compliance / accessibility standard", Priority.HIGH),
        (r"(?:\bunder\s+|<\s*)\d+\s*(?:ms|s|sec|seconds)\b", "Concrete latency / load speed target", Priority.MEDIUM),
        (r"\b\d[\d,]*\s*(?:concurrent\s+)?(?:users|requests|orders)\b", "Quantified capacity target", Priority.MEDIUM),
    ]
    for pat, label, prio in tech_patterns:
        for match in re.finditer(pat, request_text, flags=re.IGNORECASE):
            ev = request_text[match.start() : match.end()]
            add_req(
                item=f"{label} ({ev.strip()})",
                category=RequirementCategory.TECHNICAL,
                status=RequirementStatus.CONFIRMED,
                evidence=ev,
                explanation=f'Explicitly specifies "{ev.strip()}".',
                priority=prio,
            )

    # 6. Explicit design / responsiveness requirements
    resp_ev = _find_match(
        request_text,
        r"\bmobile\s+responsiveness\b|\bresponsive\s+(?:across\s+)?desktop,\s*tablet,\s*and\s+mobile\b",
    )
    if resp_ev:
        add_req(
            item="Mobile responsiveness",
            category=RequirementCategory.DESIGN,
            status=RequirementStatus.CONFIRMED,
            evidence=resp_ev,
            explanation="Responsive device compatibility is explicitly specified as a requirement.",
            priority=Priority.HIGH,
        )

    design_ref_ev = _find_match(
        request_text, r"\b(?:figma\s+(?:designs?|files?|mockups?)|brand\s+guidelines|style\s+guide)\b"
    )
    if design_ref_ev:
        add_req(
            item=f"Design assets ({design_ref_ev.strip()})",
            category=RequirementCategory.DESIGN,
            status=RequirementStatus.CONFIRMED,
            evidence=design_ref_ev,
            explanation="Design assets or guidelines are explicitly referenced.",
            priority=Priority.MEDIUM,
        )

    # 7. Explicit deadlines (Calendar date, ISO date, numeric date, quarter, or fixed weeks/months)
    deadline_ev = _find_match(
        request_text,
        r"\b(?:deliver(?:y)?\s+by\s+|launch\s+by\s+|deadline\s*:?\s*)?(?:(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|Q[1-4]\s+\d{4}|(?:within|in)\s+\d+\s+(?:weeks?|months?|days?))\b",
    )
    if deadline_ev:
        add_req(
            item="Delivery deadline / timeframe",
            category=RequirementCategory.TIMELINE,
            status=RequirementStatus.CONFIRMED,
            evidence=deadline_ev,
            explanation="A concrete delivery date or fixed duration is explicitly stated.",
            priority=Priority.HIGH,
        )

    # 8. Explicit budget
    budget_ev = _find_match(
        request_text,
        r"(?:budget\s*(?:of|is|:)?\s*)?(?:[\$€£₹]\s*\d[\d,]*(?:\.\d+)?[kKmM]?|\b\d+[kKmM]?\s*(?:usd|eur|gbp|inr)\b)",
    )
    if budget_ev:
        add_req(
            item=f"Project budget ({budget_ev.strip()})",
            category=RequirementCategory.SCOPE,
            status=RequirementStatus.CONFIRMED,
            evidence=budget_ev,
            explanation="Project budget is explicitly stated in the request.",
            priority=Priority.HIGH,
        )

    # 9. Client responsibilities & content ownership
    client_asset_ev = _find_match(
        request_text,
        r"\b(?:i|we|client)\s+(?:will\s+(?:provide|supply)|already\s+have)\s+[A-Za-z0-9,\s&-]{3,60}\b",
    )
    if client_asset_ev:
        add_req(
            item="Client-supplied assets / materials",
            category=RequirementCategory.RESPONSIBILITY,
            status=RequirementStatus.CONFIRMED,
            evidence=client_asset_ev,
            explanation="Client explicitly stated what materials or assets they will provide.",
            priority=Priority.MEDIUM,
        )

    # 10. Explicit acceptance / QA criteria
    qa_ev = _find_match(
        request_text,
        r"\b(?:unit\s+tests?|automated\s+tests?|e2e\s+tests?|uat\s+sign[- ]?off|wcag\s*2\.[01](?:\s*aa)?)\b",
    )
    if qa_ev:
        add_req(
            item=f"Acceptance / testing expectation ({qa_ev.strip()})",
            category=RequirementCategory.ACCEPTANCE,
            status=RequirementStatus.CONFIRMED,
            evidence=qa_ev,
            explanation="Testing or acceptance expectation is explicitly stated.",
            priority=Priority.MEDIUM,
        )

    # 11. Unclear items derived strictly from context-aware VAGUE_RULES
    for rule in VAGUE_RULES:
        match = re.search(rule.pattern, request_text, flags=re.IGNORECASE)
        if not match:
            continue
        window_start = max(0, match.start() - 45)
        window_end = min(len(request_text), match.end() + 75)
        context_slice = request_text[window_start:window_end]
        if rule.concrete_bypass_pattern and re.search(
            rule.concrete_bypass_pattern, context_slice, flags=re.IGNORECASE
        ):
            continue
        ev = request_text[match.start() : match.end()]
        add_req(
            item=rule.unclear_item_label,
            category=rule.category,
            status=RequirementStatus.UNCLEAR,
            evidence=ev,
            explanation=rule.why_vague,
            priority=Priority.HIGH if rule.category == RequirementCategory.TIMELINE else Priority.MEDIUM,
            confidence=0.88,
        )

    first_sentence = request_text.split(".")[0].strip()
    # Avoid copying prompt-injection attempts into main_objective
    if re.search(r"ignore\s+(?:all\s+)?previous\s+instructions", first_sentence, flags=re.IGNORECASE):
        first_sentence = ""

    project_info = ProjectInfo(
        project_title=custom_title or title_guess,
        project_type=project_type,
        main_objective=first_sentence if first_sentence else None,
        target_audience=audience,
    )
    return project_info, reqs


def run_project_analysis(
    request_text: str,
    project_title: Optional[str] = None,
    demo_mode: bool = False,
    settings: Optional[Settings] = None,
) -> AnalysisResult:
    """
    Full BriefReady analysis pipeline:
    1. Run Gemini two-stage extraction OR explicit Demo deterministic extraction.
    2. Validate every confirmed/unclear evidence quote against exact substrings of request_text.
    3. Run deterministic vague language detector & domain-aware missing decision detector.
    4. Generate prioritized clarification questions, potential scope risks, completeness score,
       deliverables checklist, and 14-section editable brief.
    """
    cfg = settings or get_settings()
    analysis_id = f"anl-{uuid.uuid4().hex[:12]}"
    generated_at = datetime.now(timezone.utc).isoformat()

    if demo_mode:
        mode = AnalysisMode.DEMO
        model_used = "deterministic-demo-v1"
        project_info, raw_reqs = _run_deterministic_demo_analysis(request_text, project_title)
        raw_vague: List[VagueTerm] = []
        raw_missing: List[MissingInfoItem] = []
        raw_questions: List[ClarificationQuestion] = []
        logger.info("Running deterministic demo analysis id=%s length=%d", analysis_id, len(request_text))
    else:
        if not cfg.is_gemini_configured:
            raise AIServiceError(
                "API_KEY_MISSING",
                (
                    "GEMINI_API_KEY is not configured on the backend. "
                    "Add a valid key to backend/.env or switch to Demo Mode to test with deterministic sample analysis."
                ),
                status_code=503,
            )
        mode = AnalysisMode.GEMINI
        model_used = cfg.gemini_model
        logger.info(
            "Running Gemini analysis id=%s model=%s length=%d",
            analysis_id,
            cfg.gemini_model,
            len(request_text),
        )
        project_info, raw_reqs, raw_vague, raw_missing, raw_questions = _run_gemini_two_stage(
            request_text=request_text,
            settings=cfg,
            custom_title=project_title,
        )

    # Deterministic Evidence Traceability Enforcement
    validated_reqs = validate_requirements_evidence(request_text, raw_reqs)
    validated_vague = validate_vague_terms_evidence(request_text, raw_vague)
    vague_terms = detect_vague_terms_deterministic(request_text, validated_vague)

    # Missing decisions & Clarification questions
    missing_info = detect_missing_information(request_text, validated_reqs, raw_missing)

    # Also surface top missing items as explicit MISSING requirements if not already represented
    existing_missing_names = {
        r.item.lower() for r in validated_reqs if r.status == RequirementStatus.MISSING
    }
    for mis in missing_info:
        if mis.priority == Priority.HIGH and mis.item.lower() not in existing_missing_names:
            validated_reqs.append(
                RequirementItem(
                    id=f"REQ-{len(validated_reqs) + 1:03d}",
                    item=mis.item,
                    category=mis.category,
                    status=RequirementStatus.MISSING,
                    evidence=None,
                    evidence_verified=False,
                    needs_review=False,
                    explanation=mis.why_relevant,
                    priority=mis.priority,
                    confidence=None,
                )
            )

    questions = generate_clarification_questions(
        requirements=validated_reqs,
        vague_terms=vague_terms,
        missing_info=missing_info,
        existing_questions=raw_questions,
    )
    risks = analyze_scope_risks(validated_reqs, vague_terms, missing_info)
    completeness = calculate_completeness(validated_reqs, missing_info)
    deliverables = build_deliverables_checklist(validated_reqs, missing_info, project_info)
    brief = build_project_brief(
        analysis_id=analysis_id,
        project_info=project_info,
        requirements=validated_reqs,
        vague_terms=vague_terms,
        missing_info=missing_info,
        questions=questions,
        deliverables=deliverables,
    )

    return AnalysisResult(
        analysis_id=analysis_id,
        project_title=project_info.project_title,
        original_request=request_text,
        analysis_mode=mode,
        model_used=model_used,
        project_info=project_info,
        requirements=validated_reqs,
        vague_terms=vague_terms,
        missing_information=missing_info,
        clarification_questions=questions,
        deliverables=deliverables,
        risks=risks,
        completeness=completeness,
        brief=brief,
        status=AnalysisStatus.DRAFT,
        generated_at=generated_at,
        disclaimer=DISCLAIMER_TEXT,
    )

