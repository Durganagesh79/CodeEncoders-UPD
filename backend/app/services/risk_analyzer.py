from __future__ import annotations

from typing import List
from ..schemas import (
    MissingInfoItem,
    Priority,
    RequirementItem,
    RequirementStatus,
    ScopeRisk,
    VagueTerm,
)


def analyze_scope_risks(
    requirements: List[RequirementItem],
    vague_terms: List[VagueTerm],
    missing_info: List[MissingInfoItem],
) -> List[ScopeRisk]:
    """
    Identify potential project scope risks caused by unresolved decisions or vague terms.
    Always frames risks as potential risks based on provided information.
    """
    risks: List[ScopeRisk] = []
    seen_titles: set[str] = set()

    def add_risk(
        title: str,
        related_req: str | None,
        explanation: str,
        impact: str,
        severity: Priority,
        mitigation: str,
    ) -> None:
        if title.lower() in seen_titles:
            return
        seen_titles.add(title.lower())
        risks.append(
            ScopeRisk(
                id=f"RSK-{len(risks) + 1:03d}",
                title=title,
                related_requirement=related_req,
                explanation=explanation,
                potential_impact=impact,
                severity=severity,
                suggested_mitigation=mitigation,
            )
        )

    # Check missing items for high/medium scope risks
    for item in missing_info:
        lower = item.item.lower()
        if "payment provider" in lower:
            add_risk(
                "Payment provider unspecified",
                None,
                "Payment functionality is mentioned without specifying the payment gateway or supported currencies.",
                "Integration architecture, fees, compliance checks, and testing timelines may be delayed.",
                Priority.HIGH,
                "Confirm the target payment gateway (e.g., Stripe, PayPal) and sandbox credentials before implementation.",
            )
        elif "page" in lower or "screen" in lower:
            add_risk(
                "Page or screen scope unspecified",
                None,
                "The request does not define the exact number of pages, screens, or navigation hierarchy.",
                "Development effort, UI design work, and delivery estimates cannot be scoped reliably.",
                Priority.HIGH,
                "Agree on a numbered sitemap or screen list prior to finalizing quote and timeline.",
            )
        elif "deadline" in lower:
            add_risk(
                "Delivery deadline unspecified",
                None,
                "No launch date or milestone schedule was stated in the request.",
                "Team capacity planning and phased release expectations remain unaligned.",
                Priority.HIGH,
                "Establish a target launch window and review checkpoints with the client.",
            )
        elif "content" in lower:
            add_risk(
                "Content and media ownership unclear",
                None,
                "It is not specified who will deliver copy, imagery, or domain content.",
                "Launch could stall waiting on client-provided text, images, or legal pages.",
                Priority.MEDIUM,
                "Define a content delivery deadline and assign ownership for each asset type.",
            )
        elif "acceptance" in lower:
            add_risk(
                "Acceptance criteria unspecified",
                None,
                "No completion conditions, QA targets, or approval workflow were specified.",
                "Sign-off disagreements may occur at handoff if completion criteria are subjective.",
                Priority.MEDIUM,
                "Document explicit QA checks, supported devices, and sign-off steps in the brief.",
            )
        elif "detailed functional" in lower or "primary purpose" in lower or "endpoint" in lower:
            add_risk(
                "Core functional scope undefined",
                None,
                "Key user workflows, core domain purpose, or required API endpoints were not specified.",
                "Engineering effort and feature priorities cannot be reliably estimated or implemented.",
                Priority.HIGH,
                "Run a short discovery session to list mandatory release features before quoting.",
            )
        elif "budget" in lower:
            add_risk(
                "Project budget range unspecified",
                None,
                "No budget envelope or milestone funding constraint was stated in the request.",
                "Recommended architecture or feature tiers may exceed the client's budget expectations.",
                Priority.MEDIUM,
                "Confirm a target budget bracket or phased MVP budget before finalizing technical architecture.",
            )
        elif "technology" in lower or "hosting" in lower:
            add_risk(
                "Technology and hosting stack unspecified",
                None,
                "No preferred frameworks, CMS, database, or hosting environment were mentioned.",
                "Deployment ownership, licensing costs, or team handoff expectations could misalign.",
                Priority.MEDIUM,
                "Confirm whether existing hosting/stack constraints apply or propose a standard stack in writing.",
            )

    # Check vague terms for timeline / subjective design / security risks
    for term in vague_terms:
        lower = term.term.lower()
        linked_req = next(
            (
                r.id
                for r in requirements
                if r.status == RequirementStatus.UNCLEAR
                and r.evidence
                and term.evidence.lower() in r.evidence.lower()
            ),
            None,
        )
        if any(k in lower for k in ("asap", "soon", "quickly", "next month")):
            add_risk(
                f'Unmeasurable deadline wording ("{term.term}")',
                linked_req,
                f'The request states "{term.evidence}", which expresses urgency without a calendar target.',
                "Delivery expectations are not measurable and may create schedule friction.",
                Priority.HIGH,
                "Replace relative urgency with an agreed calendar launch date and milestone dates.",
            )
        elif any(k in lower for k in ("modern", "attractive", "beautiful", "clean", "professional")):
            add_risk(
                f'Subjective design expectation ("{term.term}")',
                linked_req,
                f'Design direction relies on subjective term "{term.evidence}" without visual references.',
                "Visual revisions and redesign cycles may increase if style expectations diverge.",
                Priority.MEDIUM,
                "Collect 2–3 approved reference sites and confirm brand assets before UI design starts.",
            )
        elif any(k in lower for k in ("scalable", "secure", "fast")):
            add_risk(
                f'Unquantified non-functional requirement ("{term.term}")',
                linked_req,
                f'The term "{term.evidence}" lacks measurable performance, traffic, or security criteria.',
                "Architecture choices and testing scope may be under- or over-engineered.",
                Priority.MEDIUM,
                "Agree on concrete benchmarks (e.g., expected user volume, auth method, or load target).",
            )
        elif any(k in lower for k in ("simple", "easy to use", "user-friendly")):
            add_risk(
                f'Ambiguous scope or usability wording ("{term.term}")',
                linked_req,
                f'The phrase "{term.evidence}" leaves feature complexity or priority workflows open to interpretation.',
                "Scope creep or UX rework may occur if 'simple' is interpreted differently by client and developer.",
                Priority.MEDIUM,
                "List the exact core user actions and confirm what is out of scope for v1.",
            )
        elif any(k in lower for k in ("responsive", "mobile-friendly")):
            add_risk(
                f'Unspecified device and browser matrix ("{term.term}")',
                linked_req,
                f'The phrase "{term.evidence}" mentions mobile support without specifying target viewports or browsers.',
                "QA testing gaps across specific tablets, phones, or older browsers may surface late.",
                Priority.MEDIUM,
                "Define supported viewport breakpoints and target browsers in the acceptance criteria.",
            )
        elif "high quality" in lower or "high-quality" in lower:
            add_risk(
                f'Subjective quality target ("{term.term}")',
                linked_req,
                f'The phrase "{term.evidence}" does not define measurable test coverage or QA standards.',
                "Deliverable sign-off expectations may remain ambiguous.",
                Priority.MEDIUM,
                "Specify required automated tests, accessibility targets, and UAT sign-off rules.",
            )

    # Flag any requirements whose AI quotation failed substring validation and require human review
    for req in requirements:
        if req.needs_review:
            add_risk(
                f'Unverified AI extraction requires review ("{req.item}")',
                req.id,
                "The AI output for this item lacked an exact verbatim quote in the original client request and was automatically downgraded from confirmed scope.",
                "Treating unverified extractions as agreed scope could introduce hallucinated commitments.",
                Priority.HIGH,
                "Verify directly against the original client text or confirm with the client before adding to agreed scope.",
            )

    severity_rank = {Priority.HIGH: 0, Priority.MEDIUM: 1, Priority.LOW: 2}
    risks.sort(key=lambda r: severity_rank[r.severity])
    return [r.model_copy(update={"id": f"RSK-{idx:03d}"}) for idx, r in enumerate(risks, start=1)]

