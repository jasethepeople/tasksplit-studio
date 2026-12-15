from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any

REQUIREMENT_CUES = re.compile(
    r"\b(must|shall|should|need(?:s)? to|require(?:s|d)?|can|allow(?:s)?|support(?:s)?|provide(?:s)?|enable(?:s)?|ensure(?:s)?|do not|don't|never|only|at least|no more than|able to)\b",
    re.I,
)
NONFUNCTIONAL_CUES = re.compile(
    r"\b(performance|latency|throughput|scalab|availability|reliab|secure|security|privacy|offline|accessibility|responsive|retention|audit|encrypted|backup|restore|resource limit|timeout|rate limit)\w*\b",
    re.I,
)
CONSTRAINT_CUES = re.compile(r"\b(must use|must not|do not|don't|only|without|compatible with|support(?:s)? python|on[- ]prem|local[- ]first|no telemetry)\b", re.I)

COMPONENTS = [
    {"key": "frontend", "name": "User interface", "category": "Frontend", "purpose": "Present project workflows and information to users.", "patterns": r"\b(frontend|front-end|user interface|web interface|browser|dashboard|web app|responsive|tablet|mobile app|ui)\b"},
    {"key": "backend", "name": "Application services", "category": "Backend", "purpose": "Implement application behavior and coordinate domain operations.", "patterns": r"\b(backend|back-end|server|service layer|business logic|application service)\b"},
    {"key": "api", "name": "Service interfaces", "category": "API", "purpose": "Define and serve stable interfaces between clients and services.", "patterns": r"\b(api|rest endpoint|graphql|webhook|interface contract|openapi|grpc)\b"},
    {"key": "database", "name": "Structured data store", "category": "Database", "purpose": "Persist and query structured application data.", "patterns": r"\b(database|sqlite|postgres|mysql|relational|schema|sql|data store|persistence)\b"},
    {"key": "authn", "name": "Authentication", "category": "Authentication", "purpose": "Verify the identity of users or services.", "patterns": r"\b(authentication|authenticate|sign[- ]?in|log[- ]?in|identity provider|oauth|oidc|single sign)\b"},
    {"key": "authz", "name": "Authorization", "category": "Authorization", "purpose": "Enforce roles, permissions, and access boundaries.", "patterns": r"\b(authorization|authori[sz]e|role[- ]based|permissions?|access control|tenant isolation)\b"},
    {"key": "security", "name": "Security and privacy controls", "category": "Security", "purpose": "Protect data, credentials, and application boundaries.", "patterns": r"\b(security|privacy|encrypt(?:ion|ed)?|secret(?:s)?|threat model|csrf|rate limit|audit\w*|sensitive data|data protection)\b"},
    {"key": "data-processing", "name": "Data processing and ingestion", "category": "Data processing", "purpose": "Import, validate, transform, and export project data.", "patterns": r"\b(data processing|import|ingest|validat\w*|etl|transform|csv|geojson|dataset|batch processing|data pipeline)\b"},
    {"key": "ai-integration", "name": "AI and model integration", "category": "AI integration", "purpose": "Connect model providers through explicit, reviewable interfaces.", "patterns": r"\b(ai|llm|language model|model provider|ollama|inference|prompt|embedding|generative)\b"},
    {"key": "algorithms", "name": "Specialized algorithms", "category": "Algorithms", "purpose": "Implement domain-specific calculations or decision logic.", "patterns": r"\b(algorithm|recommendation|ranking|matching|optimization|forecast|prediction|classifier|solver|simulation)\b"},
    {"key": "infrastructure", "name": "Infrastructure and operations", "category": "Infrastructure", "purpose": "Describe runtime, environments, packaging, and operational foundations.", "patterns": r"\b(infrastructure|container|docker|kubernetes|cloud|server|deployment|deploy|ci/cd|build pipeline|hosting|managed server|environment)\b"},
    {"key": "integrations", "name": "External integrations", "category": "Integrations", "purpose": "Connect explicitly named external systems and services.", "patterns": r"\b(integration|third[- ]party|external service|synchronize|sync with|provider|stripe|slack|github|webhook)\b"},
    {"key": "testing", "name": "Testing and quality", "category": "Testing", "purpose": "Verify behavior with repeatable automated and manual checks.", "patterns": r"\b(test(?:s|ing)?|quality assurance|regression|static analysis|acceptance criteria|validation|coverage)\b"},
    {"key": "documentation", "name": "Documentation", "category": "Documentation", "purpose": "Document interfaces, workflows, operation, and decisions.", "patterns": r"\b(documentation|documented|readme|user guide|installation instructions|runbook|technical specification)\b"},
    {"key": "monitoring", "name": "Monitoring and observability", "category": "Monitoring", "purpose": "Capture operational health, events, and diagnostics.", "patterns": r"\b(monitoring|observability|metrics|logging|logs|tracing|alerting|diagnostics)\b"},
    {"key": "research", "name": "Research and experiments", "category": "Research", "purpose": "Record research questions, experiments, evidence, and limitations.", "patterns": r"\b(research|experiment(?:al)?|hypothesis|study|prototype|scientific|investigation|field observation)\b"},
]

REVIEW_CUES = re.compile(r"\b(medical|healthcare|biometric|safety[- ]critical|payment card|children|precise location|gps coordinates|personal data|sensitive data|cryptographic key)\b", re.I)
RESEARCH_CUES = re.compile(r"\b(research|experiment(?:al)?|hypothesis|study|prototype|scientific|investigation)\b", re.I)


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[^\w]+", " ", value).strip()


def _clauses(text: str) -> list[tuple[int, str]]:
    result: list[tuple[int, str]] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or re.fullmatch(r"[#*=_`-]{1,6}", line):
            continue
        line = re.sub(r"^\s{0,3}(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)", "", line)
        pieces = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", line)
        for piece in pieces:
            clause = piece.strip(" \t-•")
            if len(clause) < 12:
                continue
            result.append((line_no, clause[:3000]))
    return result


def classify_requirement(text: str) -> tuple[str, str]:
    if re.search(r"\b(undecided|unknown|tbd|to be decided|not specified|open question|unclear|not yet chosen)\b", text, re.I):
        return "unknown", "medium"
    if CONSTRAINT_CUES.search(text):
        return "constraint", "high" if re.search(r"\b(must|shall|only|do not|don't)\b", text, re.I) else "medium"
    if NONFUNCTIONAL_CUES.search(text):
        return "nonfunctional", "high" if re.search(r"\b(must|shall)\b", text, re.I) else "medium"
    if REQUIREMENT_CUES.search(text):
        return "functional", "high" if re.search(r"\b(must|shall|required)\b", text, re.I) else "medium"
    if re.match(r"^(?:the system|the application|users?|researchers?|administrators?)\b", text, re.I):
        return "functional", "low"
    return "context", "low"


def _related_component_keys(text: str, candidates: list[dict], definitions: dict[str, dict] | None = None) -> list[str]:
    lookup = definitions or COMPONENTS_BY_KEY
    keys = []
    for item in candidates:
        definition = lookup.get(item.get("component_key", ""))
        if definition and re.search(definition["patterns"], text, re.I):
            keys.append(item["component_key"])
    return keys


COMPONENTS_BY_KEY = {item["key"]: item for item in COMPONENTS}


def build_analysis(sources: list[dict], project_name: str = "", catalog: str | dict | None = None) -> dict[str, Any]:
    from .catalogs import load_catalogs

    available_catalogs, catalog_warnings = load_catalogs()
    selected_catalog = None
    if isinstance(catalog, str):
        selected_catalog = next((item for item in available_catalogs if item["id"] == catalog), None)
    elif isinstance(catalog, dict):
        catalog_id = catalog.get("id")
        selected_catalog = next((item for item in available_catalogs if item["id"] == catalog_id), None)
    warnings = list(catalog_warnings)
    if catalog is not None and selected_catalog is None:
        requested_id = catalog if isinstance(catalog, str) else (catalog.get("id") if isinstance(catalog, dict) else "")
        warnings.append(f"Catalog {requested_id!r} was unavailable or invalid; built-in definitions were used.")
    definitions = COMPONENTS + (selected_catalog["components"] if selected_catalog else [])
    definitions_by_key = {item["key"]: item for item in definitions}
    usable = [source for source in sources if source.get("extracted_text", "").strip()]
    if not usable:
        warnings.append("No readable text was available. Original source files are preserved; manually add a text description or install pdftotext for PDFs.")
    combined_clauses: list[tuple[dict, int, str]] = []
    source_text = {}
    for source in usable:
        text = source["extracted_text"]
        if len(text) > 350_000:
            text = text[:350_000]
            warnings.append(f"Analysis used the first 350,000 characters of {source['filename']}; the original source remains intact.")
        source_text[source["id"]] = text
        combined_clauses.extend((source, line, clause) for line, clause in _clauses(text))

    # All distinct non-heading clauses are candidates; generated rows remain proposed and traceable.
    requirements = []
    seen = set()
    for source, line_no, clause in combined_clauses:
        classification, confidence = classify_requirement(clause)
        if classification == "context":
            continue
        normalized = _normalize(clause)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        requirements.append({
            "requirement_key": f"REQ-{len(requirements) + 1:04d}",
            "description": clause,
            "classification": classification,
            "confidence": confidence,
            "status": "needs_clarification" if classification == "unknown" else "proposed",
            "source_ref": {"source_id": source["id"], "filename": source["filename"], "line": line_no, "excerpt": clause[:500], "origin": "source"},
            "related_component_keys": [],
            "validation_method": "",
        })

    full_text = "\n".join(source_text.values())
    first_source = usable[0] if usable else None
    gap_questions = []
    if first_source and len(full_text) >= 180:
        lower = full_text.casefold()
        checks = [
            (r"\b(user|account|sign[- ]?in|login|researcher|administrator)\w*\b", r"\b(role|permission|authorization|access control)\b", "How should user roles and access permissions be defined?"),
            (r"\b(database|persist|storage|save|record|data)\w*\b", r"\b(backup|restore|retention|delete|retention policy)\b", "What backup, retention, and deletion policy should apply to stored data?"),
            (r"\b(application|system|service|deploy|hosting)\w*\b", r"\b(deploy|deployment|hosting|production|server|cloud|on[- ]prem)\b", "What is the intended deployment environment and operational owner?"),
        ]
        for evidence_pattern, missing_pattern, question in checks:
            if re.search(evidence_pattern, lower) and not re.search(missing_pattern, lower):
                gap_questions.append(question)
    for question in gap_questions:
        key = f"REQ-{len(requirements) + 1:04d}"
        requirements.append({
            "requirement_key": key,
            "description": question,
            "classification": "unknown",
            "confidence": "low",
            "status": "needs_clarification",
            "source_ref": {"source_id": first_source["id"], "filename": first_source["filename"], "line": None, "excerpt": "", "origin": "analysis_gap", "note": "Not stated in the inspected text; this is a review question, not a user requirement."},
            "related_component_keys": [],
            "validation_method": "Resolve with the project owner before implementation.",
        })

    component_candidates = []
    for definition in definitions:
        matches = [clause for _, _, clause in combined_clauses if re.search(definition["patterns"], clause, re.I)]
        # Require mention in source text; do not invent whole layers by default.
        if not matches:
            continue
        matched_requirements = []
        for requirement in requirements:
            if requirement["classification"] == "unknown":
                continue
            ref = requirement["source_ref"]
            clause = ref.get("excerpt", "")
            if re.search(definition["patterns"], clause, re.I):
                matched_requirements.append(requirement["requirement_key"])
        review = bool(REVIEW_CUES.search(" ".join(matches)))
        research = bool(RESEARCH_CUES.search(" ".join(matches)))
        classification = "review_required" if review else ("research" if research else "standard")
        component_candidates.append({
            "component_key": definition["key"], "name": definition["name"], "category": definition["category"],
            "purpose": definition["purpose"],
            "description": "\n".join(dict.fromkeys(matches))[:5000],
            "source_requirement_keys": matched_requirements,
            "source_refs": [req["source_ref"] for req in requirements if req["requirement_key"] in matched_requirements],
            "inputs": [], "outputs": [], "interfaces": [], "data_models": [], "error_handling": [],
            "security_considerations": ["Review sensitive inputs, access boundaries, and data handling; generated notes are not a security assessment."],
            "edge_cases": [], "acceptance_criteria": [], "unit_tests": [], "integration_tests": [],
            "technologies": [], "limitations": "Heuristic decomposition: confirm scope, interfaces, and technologies with a reviewer.",
            "complexity": "high" if len(matches) >= 6 else ("medium" if len(matches) >= 2 else "low"),
            "review_classification": classification,
            "review_note": "Potentially sensitive or safety-relevant words detected; this is a review flag, not a legal or policy determination." if review else "",
        })

    if not component_candidates and usable:
        first = usable[0]
        component_candidates.append({
            "component_key": "core-application", "name": "Core application", "category": "Backend",
            "purpose": "Implement the explicitly described project behavior.",
            "description": "No specialized component category was confidently identified. Review the source and split this component if needed.",
            "source_requirement_keys": [req["requirement_key"] for req in requirements if req["classification"] != "unknown"],
            "source_refs": [{"source_id": first["id"], "filename": first["filename"], "line": None, "excerpt": "", "origin": "source"}],
            "inputs": [], "outputs": [], "interfaces": [], "data_models": [], "error_handling": [], "security_considerations": [],
            "edge_cases": [], "acceptance_criteria": [], "unit_tests": [], "integration_tests": [], "technologies": [],
            "limitations": "Generic fallback candidate; refine after reviewing requirements.", "complexity": "medium", "review_classification": "standard", "review_note": "",
        })

    key_to_component = {component["component_key"]: component for component in component_candidates}
    for requirement in requirements:
        if requirement["classification"] == "unknown":
            continue
        requirement["related_component_keys"] = _related_component_keys(requirement["description"], component_candidates, definitions_by_key)
        if not requirement["related_component_keys"] and component_candidates:
            requirement["related_component_keys"] = [component_candidates[0]["component_key"]]
    for component in component_candidates:
        component["acceptance_criteria"] = [
            f"The reviewed requirements linked to {component['name']} are implemented and verified with recorded evidence."
        ] if component["source_requirement_keys"] else ["Reviewer defines measurable acceptance criteria before implementation."]
        component["unit_tests"] = ["Unit tests cover each component behavior and its documented edge cases."]
        component["integration_tests"] = ["Integration tests verify declared interfaces and dependencies."]

    substantive = [clause for _, _, clause in combined_clauses if len(clause) > 30 and classify_requirement(clause)[0] != "context"]
    if not substantive:
        substantive = [clause for _, _, clause in combined_clauses if len(clause) > 30]
    summary = " ".join(substantive[:2])[:700] if substantive else (f"Engineering workspace for {project_name}." if project_name else "Project summary requires review.")
    if len(requirements) == 0 and usable:
        warnings.append("No explicit requirement cues were found. The source was preserved, but the analysis needs human review.")

    return {
        "summary": summary,
        "requirements": requirements,
        "components": component_candidates,
        "questions": [item["description"] for item in requirements if item["classification"] == "unknown"],
        "warnings": list(dict.fromkeys(warnings)),
        "sources_truncated": any("used the first 350,000" in warning for warning in warnings),
        "method": f"deterministic heuristic analysis (catalog: {selected_catalog['id']})" if selected_catalog else "deterministic heuristic analysis",
        "catalog": selected_catalog["id"] if selected_catalog else None,
    }
