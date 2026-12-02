"""Exercise the native sidebar's production contract selector without Odoo UI boot."""
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "addons/smart_construction_core/static/src/js/sc_sidebar.js"


class NativeSidebarSceneContractTest(unittest.TestCase):
    def run_js(self, assertion):
        source = SOURCE.read_text()
        match = re.search(r"export function declaredSceneTiles\(payload\) \{.*?\n\}", source, re.S)
        self.assertIsNotNone(match)
        code = "const assert = require('node:assert/strict');\n" + match[0].replace("export ", "", 1) + "\n" + assertion
        result = subprocess.run(["node", "-e", code], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_explicit_default_wins_over_first_row_and_is_default_flag(self):
        self.run_js('const tiles=[{key:"selected"}]; assert.equal(declaredSceneTiles({scenes:[{code:"first",is_default:true,tiles:[]},{code:"selected",tiles}],default_scene:"selected"}),tiles);')

    def test_missing_contract_rejects(self):
        self.run_js('assert.throws(()=>declaredSceneTiles(null),/SCENE_CATALOG_MISSING/);')

    def test_missing_or_hidden_default_rejects(self):
        self.run_js('for (const default_scene of [null,"hidden"]) assert.throws(()=>declaredSceneTiles({scenes:[{code:"visible",tiles:[]}],default_scene}),/SCENE_DEFAULT_NOT_DECLARED/);')

    def test_empty_declared_catalog_is_valid(self):
        self.run_js('assert.deepEqual(declaredSceneTiles({scenes:[],default_scene:null}),[]);')


if __name__ == "__main__":
    unittest.main()
