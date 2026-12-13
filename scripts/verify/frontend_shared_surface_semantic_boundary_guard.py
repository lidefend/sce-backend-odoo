#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# These files and directories form the reusable product surface. Business
# packages may carry industry semantics; the shared renderer may not.
PROTECTED_FILES = (
    ROOT / "frontend/apps/web/src/layouts/AppShell.vue",
    ROOT / "frontend/apps/web/src/views/HomeView.vue",
    ROOT / "frontend/apps/web/src/views/MyWorkView.vue",
    ROOT / "frontend/apps/web/src/pages/ListPage.vue",
    ROOT / "frontend/apps/web/src/pages/ContractFormPage.vue",
    ROOT / "frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue",
    ROOT / "frontend/apps/web/src/components/template/formSection.adapter.ts",
    ROOT / "frontend/apps/web/src/components/action/HierarchyBrowser.vue",
    ROOT / "frontend/apps/web/src/components/action/HierarchyPlanner.vue",
    ROOT / "frontend/apps/web/src/components/business/MyWorkApprovalWorkspace.vue",
    ROOT / "frontend/apps/web/src/api/myWork.ts",
    ROOT / "frontend/apps/web/src/app/presentation/canonicalFormFloorplan.ts",
)
PROTECTED_DIRS = (
    ROOT / "frontend/apps/web/src/components/page",
    ROOT / "frontend/apps/web/src/components/product-shell",
    ROOT / "frontend/apps/web/src/components/product-list",
    ROOT / "frontend/apps/web/src/components/role-home",
    ROOT / "frontend/apps/web/src/app/shared-surface",
    ROOT / "frontend/apps/web/src/composables/shared-surface",
)

RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "role-presentation-map",
        re.compile(r"(?:ROLE|role)[A-Za-z_]*(?:LABEL|TITLE|PRESENTATION|HOME)[A-Za-z_]*\s*(?::[^=]+)?=\s*[{[]"),
        "共享层不得维护角色到标题、说明或首页内容的映射。",
    ),
    (
        "business-domain-map",
        re.compile(r"(?:DOMAIN|domain)[A-Za-z_]*(?:LABEL|GROUP|MAP|BY_)[A-Za-z_]*\s*(?::[^=]+)?=\s*[{[]"),
        "共享层不得维护菜单分组到业务域的映射。",
    ),
    (
        "role-code-branch",
        re.compile(r"\b(?:role_code|roleCode|role)\s*(?:===|==|includes\(|startsWith\(|match\(|\.test\()"),
        "共享层不得按角色码分支。",
    ),
    (
        "model-branch",
        re.compile(
            r"(?:\b(?:model|res_model)\s*(?:===|==|!==|!=)\s*(?:['\"`]|\[[^\]]*['\"`]))"
            r"|(?:['\"`][^'\"`\r\n]+['\"`]\s*(?:===|==|!==|!=)\s*\b(?:model|res_model)\b)"
            r"|(?:\b(?:model|res_model)\s*\.?\s*(?:includes|startsWith|match)\(\s*(?:['\"`]|\[))"
            r"|(?:\[[^\]]*['\"`][^\]]*\]\s*\.includes\(\s*(?:model|res_model)\b)"
        ),
        "共享层不得按业务模型分支。",
    ),
    (
        "metadata-business-inference",
        re.compile(r"(?:sceneKey|scene_key|groupKey|group_key|zoneKey|zone_key|zone|xmlid|xml_id)\s*\.?(?:includes|startsWith|match)\("),
        "共享层不得从 scene/group/zone/XML ID 推导业务语义。",
    ),
    (
        "field-name-literal-branch",
        re.compile(r"\b(?:props\.)?(?:field|fieldSchema|descriptor)\.name\s*(?:===|==|!==|!=)\s*['\"`]"),
        "共享表单不得按字段名分支；字段身份必须来自声明或 occurrence。",
    ),
    (
        "route-metadata-presentation-map",
        re.compile(r"\[[^\]]*['\"][^'\"]+['\"][^\]]*\]\.includes\(String\(routeSceneKey", re.DOTALL),
        "共享层不得用场景键清单决定页面展示方式。",
    ),
    (
        "industry-literal",
        re.compile(r"['\"`]([^'\"`]*(?:项目|合同|结算|付款|财务|经营|施工|税务|WBS|LBS|清单|定额|工作包|分项|标段)[^'\"`]*)['\"`]"),
        "共享层不得硬编码行业标题、说明或 fallback。",
    ),
    (
        "business-identifier-literal",
        re.compile(r"['\"`][^'\"`]*(?:smart_construction|project\.project|payment[._-]|settlement[._-]|finance[._-]|construction\.)[^'\"`]*['\"`]"),
        "共享层不得硬编码行业模块、模型或 XML ID。",
    ),
    (
        "business-fact-field",
        re.compile(r"item\.(?:project|contract|settlement|payment|partner|amount|company)(?:\?|\.|\[)"),
        "共享列表与任务组件不得直接读取行业事实字段，必须渲染契约 facts。",
    ),
    (
        "business-field-literal",
        re.compile(r"['\"`](?:project_id|parent_id|work_id|boq_line_id|execution_scope_id)['\"`]"),
        "共享渲染器不得硬编码行业业务字段，字段绑定必须来自后端契约。",
    ),
    (
        "label-to-method-inference",
        re.compile(r"(?:METHOD|method)[A-Za-z_]*(?:BY_LABEL|LABEL)[A-Za-z_]*\s*(?::[^=]+)?=\s*[{[]"),
        "共享前端不得把显示标签反向映射为业务方法；动作必须来自后端契约。",
    ),
)


def source_files() -> list[Path]:
    files = [path for path in PROTECTED_FILES if path.is_file()]
    for directory in PROTECTED_DIRS:
        if not directory.is_dir():
            continue
        files.extend(path for path in directory.rglob("*") if path.suffix in {".ts", ".vue"})
    return sorted(set(files))


def findings_for_text(relative: str, text: str) -> list[tuple[str, str, int, str]]:
    findings: list[tuple[str, str, int, str]] = []
    for rule_id, pattern, message in RULES:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            findings.append((rule_id, relative, line, message))
    return findings


def main() -> int:
    findings: list[tuple[str, str, int, str]] = []
    for path in source_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(ROOT).as_posix()
        findings.extend(findings_for_text(rel, text))

    if findings:
        print("[frontend_shared_surface_semantic_boundary_guard] FAIL")
        for rule_id, rel, line, message in findings:
            print(f"- {rel}:{line} [{rule_id}] {message}")
        return 1

    shell_text = (ROOT / "frontend/apps/web/src/layouts/AppShell.vue").read_text(encoding="utf-8")
    if "isPlatformAdmin.value && hudEnabled.value" not in shell_text:
        print("[frontend_shared_surface_semantic_boundary_guard] FAIL")
        print("- frontend/apps/web/src/layouts/AppShell.vue [diagnostic-admin-boundary] 诊断界面必须同时受平台管理员身份约束。")
        return 1

    print("[frontend_shared_surface_semantic_boundary_guard] PASS")
    print(f"files_scanned={len(source_files())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
