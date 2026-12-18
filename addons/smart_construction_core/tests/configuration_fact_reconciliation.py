"""Scoped configuration-fact assertions reused by the sole product closure test."""

import ast
import hashlib
import re
from pathlib import Path

from lxml import etree

from odoo.tools.safe_eval import safe_eval


CONFIGURATION_MODULE = "smart_construction_core"
CONFIGURATION_PREFIX = "addons/smart_construction_core/"
NATIVE_CONFIGURATION_MODELS = {
    "ir.ui.view",
    "ir.ui.menu",
    "ir.actions.act_window",
    "ir.actions.act_window.view",
    "ui.business.config.contract",
    "ir.model.access",
    "ir.rule",
}


class ConfigurationFactReconciliationMixin:
    """Reconcile only the changed installed configuration declarations."""

    def assert_scoped_configuration_facts(self, scope):
        scope = scope or {}
        if scope.get("unresolved_fact_scope"):
            self.fail(
                "configuration result mapping required: "
                + str(scope["unresolved_fact_scope"])
            )
        if scope.get("module") != CONFIGURATION_MODULE or not scope.get("paths"):
            self.fail("invalid configuration fact scope")

        root = Path(__file__).resolve().parents[1]
        manifest = ast.literal_eval((root / "__manifest__.py").read_text())
        checked = 0
        previous_scope = getattr(self, "fact_scope", None)
        self.fact_scope = scope
        try:
            for path in scope["paths"]:
                if not path.startswith(CONFIGURATION_PREFIX):
                    self.fail("configuration path is outside its owning module: " + path)
                relative = path.removeprefix(CONFIGURATION_PREFIX)
                if relative not in manifest["data"] or ".." in Path(relative).parts:
                    self.fail("configuration path is not installed: " + path)
                source = root / relative
                if (
                    hashlib.sha256(source.read_bytes()).hexdigest()
                    != scope["source_sha256"][path]
                ):
                    self.fail("configuration source changed after planning: " + path)

                identities = scope.get("record_identities", {}).get(path, [])
                for identity, model in identities:
                    xmlid = (
                        identity
                        if "." in identity
                        else CONFIGURATION_MODULE + "." + identity
                    )
                    record = self.env.ref(xmlid)
                    self.assertEqual(record._name, model)
                    self._assert_source_values(relative, identity, record)
                    checked += 1

                if relative.endswith(".csv") or not relative.startswith(
                    ("views/", "data/", "security/")
                ):
                    continue
                tree = etree.parse(str(source))
                for declaration in tree.xpath("//record[@id] | //menuitem[@id]"):
                    model = (
                        "ir.ui.menu"
                        if declaration.tag == "menuitem"
                        else declaration.get("model")
                    )
                    if model not in NATIVE_CONFIGURATION_MODELS:
                        continue
                    identity = declaration.get("id")
                    xmlid = (
                        identity
                        if "." in identity
                        else CONFIGURATION_MODULE + "." + identity
                    )
                    record = self.env.ref(xmlid, raise_if_not_found=False)
                    self.assertTrue(
                        record and record.exists(),
                        "missing configured fact: " + xmlid,
                    )
                    self.assertEqual(model, record._name)
                    self._assert_source_values(relative, identity, record)
                    if model == "ir.ui.view":
                        record._check_xml()
                    elif model == "ir.actions.act_window":
                        self.assertIn(record.res_model, self.env)
                        self.assertTrue(record.view_mode)
                    elif model == "ir.actions.act_window.view":
                        self.assertTrue(record.act_window_id)
                    checked += 1
        finally:
            if previous_scope is None:
                if hasattr(self, "fact_scope"):
                    del self.fact_scope
            else:
                self.fact_scope = previous_scope

        self.assertGreater(
            checked,
            0,
            "no installed native configuration facts checked",
        )

    def _assert_source_values(self, relative, identity, record):
        if not self.fact_scope:
            return
        path = CONFIGURATION_PREFIX + relative
        changes = self.fact_scope["changed_values"][path][identity]
        for name, source in changes.items():
            if record._name == "ir.ui.menu":
                field_name = {"parent": "parent_id"}.get(name, name)
                expected = source
                if name in ("parent", "action"):
                    xmlid = (
                        source
                        if "." in source
                        else CONFIGURATION_MODULE + "." + source
                    )
                    expected = self.env.ref(xmlid)
                elif name == "groups":
                    for token in source.split(","):
                        excluded = token.startswith("-")
                        xmlid = token.lstrip("-")
                        self.assertEqual(
                            self.env.ref(xmlid) in record.groups_id,
                            not excluded,
                        )
                    continue
                elif name == "sequence":
                    expected = int(source)
                elif name == "active":
                    expected = source.lower() not in ("false", "0")
            else:
                field = etree.fromstring(source.encode())
                field_name = name
                if field.get("ref"):
                    xmlid = field.get("ref")
                    expected = self.env.ref(
                        xmlid
                        if "." in xmlid
                        else CONFIGURATION_MODULE + "." + xmlid
                    )
                elif field.get("type") == "xml":
                    expected = "".join(
                        etree.tostring(child, encoding="unicode")
                        for child in field
                    )
                    expected = re.sub(
                        r"%\(([^)]+)\)d",
                        lambda match: str(
                            self.env.ref(
                                match.group(1)
                                if "." in match.group(1)
                                else CONFIGURATION_MODULE + "." + match.group(1)
                            ).id
                        ),
                        expected,
                    )
                    parser = etree.XMLParser(remove_blank_text=True)
                    actual = record.with_context(lang=None)[name]
                    self.assertEqual(
                        etree.tostring(
                            etree.fromstring(actual.encode(), parser)
                        ),
                        etree.tostring(
                            etree.fromstring(expected.encode(), parser)
                        ),
                        (identity, name, "installed XML differs from source"),
                    )
                    continue
                elif field.get("eval") is not None:
                    expected = safe_eval(
                        field.get("eval"),
                        {
                            "ref": lambda value: self.env.ref(
                                value
                                if "." in value
                                else CONFIGURATION_MODULE + "." + value
                            ).id
                        },
                    )
                    if (
                        isinstance(expected, (list, tuple))
                        and record._fields[name].type
                        in ("many2many", "one2many")
                    ):
                        for command in expected:
                            if command[0] == 6:
                                self.assertEqual(
                                    set(record[name].ids),
                                    set(command[2]),
                                )
                            elif command[0] in (3, 4):
                                self.assertEqual(
                                    command[1] in record[name].ids,
                                    command[0] == 4,
                                )
                            else:
                                self.fail(
                                    "unsupported relational result obligation: "
                                    + repr(command)
                                )
                        continue
                    if (
                        isinstance(expected, (list, tuple, dict))
                        and record._fields[name].type != "json"
                    ):
                        self.fail(
                            "structured value requires explicit result comparison"
                        )
                else:
                    expected = field.text or False
                    descriptor = record._fields[name]
                    if descriptor.type == "integer":
                        expected = int(expected)
                    elif descriptor.type == "boolean":
                        expected = str(expected).lower() not in ("false", "0", "")
            actual = record.with_context(lang=None)[field_name]
            if record._fields[field_name].type == "many2one" and expected is False:
                actual = bool(actual)
            self.assertEqual(
                actual,
                expected,
                (
                    identity,
                    field_name,
                    "installed value differs from changed declaration",
                ),
            )
