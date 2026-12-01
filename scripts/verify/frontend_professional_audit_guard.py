#!/usr/bin/env python3
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]

def audit_timeline_ownership_errors(
    driver: str,
    surface: str,
    collaboration: str,
    collaboration_model: str,
) -> list[str]:
    errors = []
    for source, enabled, owner in ((driver, "false", "task compatibility"), (surface, "auditVisible", "native surface")):
        template = re.sub(r"<!--[\s\S]*?-->", "", source.split("<script", 1)[0])
        panels = re.findall(r"<NativeCollaborationPanel\b[\s\S]*?/>", template)
        if len(panels) != 1:
            errors.append(f"{owner} must retain exactly one collaboration panel")
            continue
        attrs = {key: value for key, _, value in re.findall(r'''([:@\w-]+)\s*=\s*(["'])(.*?)\2''', panels[0], re.S)}
        if attrs.get(":show-audit-timeline") != enabled:
            errors.append(f"{owner} audit timeline ownership must be {enabled}")
        if attrs.get("v-bind") != "collaborationPanelProps":
            errors.append(f"{owner} must forward authoritative collaboration props")
    # The role-gated audit sub-region is owned by the contract authorization the
    # surface forwards, and it must not fall back to "the timeline happens to be
    # non-empty": a declared and allowed region renders its own empty state.
    surface_template = re.sub(r"<!--[\s\S]*?-->", "", surface.split("<script", 1)[0])
    if ':audit-declared="auditDeclared"' not in surface_template:
        errors.append("native surface must forward the declared audit authorization")
    collaboration_template = re.sub(r"<!--[\s\S]*?-->", "", collaboration.split("<script", 1)[0])
    collaboration_script = collaboration.split("<script", 1)[1]
    if "auditAuthorized: props.showAuditTimeline !== false && props.auditDeclared === true" not in collaboration_script:
        errors.append("declared audit scope must consume contract authorization")
    if "auditEvents.length" in collaboration_template:
        errors.append("declared audit scope must not depend on runtime events")
    if "scope !== 'audit' || input.auditAuthorized" not in collaboration_model:
        errors.append("audit scope must be filtered by contract authorization")
    return errors

def validate(read_text=lambda path: (ROOT / path).read_text(encoding="utf-8")) -> list[str]:
    failures: list[str] = []
    event = read_text("frontend/apps/web/src/pages/contractForm/ProfessionalAuditEvent.vue")
    timeline = read_text("frontend/apps/web/src/pages/contractForm/ProfessionalAuditTimeline.vue")
    model = read_text("frontend/apps/web/src/pages/contractForm/professionalAuditModel.ts")
    collaboration_model = read_text("frontend/apps/web/src/pages/contractForm/professionalCollaborationModel.ts")
    driver = read_text("frontend/apps/web/src/pages/contractForm/ContractFormDriverHost.vue")
    surface = read_text("frontend/apps/web/src/pages/contractForm/CanonicalNativeFormSurface.vue")
    task = read_text("frontend/apps/web/src/pages/contractForm/ObjectTaskPage.vue")
    collaboration = read_text("frontend/apps/web/src/pages/contractForm/NativeCollaborationPanel.vue")
    for marker in ("data-professional-audit-event", "data-audit-event-name", "data-audit-result", "data-audit-actor", "data-audit-time"):
        if marker not in event: failures.append(f"audit event missing {marker}")
    for marker in ("data-professional-audit-timeline", "ScEmptyState", "data-audit-readable-fallback"):
        if marker not in timeline: failures.append(f"audit timeline missing {marker}")
    if "resolveProfessionalAuditEvents" not in driver or "ProfessionalAuditTimeline" not in task:
        failures.append("task audit surface bypasses professional audit authority")
    if "ProfessionalAuditTimeline" not in collaboration or "resolveProfessionalAuditEvents" not in collaboration:
        failures.append("workspace collaboration hides or bypasses professional audit events")
    failures.extend(audit_timeline_ownership_errors(driver, surface, collaboration, collaboration_model))
    for forbidden in ("payment.request", "project.project", "action_id", "menu_id", "付款", "项目"):
        if forbidden in model or forbidden in event or forbidden in timeline:
            failures.append(f"audit components contain forbidden product special case {forbidden}")
    return failures

def main() -> int:
    failures = validate()
    if failures:
        print("[frontend_professional_audit_guard] FAIL")
        for failure in failures: print(f" - {failure}")
        return 1
    print("[frontend_professional_audit_guard] PASS components=2")
    return 0

if __name__ == "__main__": raise SystemExit(main())
