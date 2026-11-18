"""Regression coverage for PRTS-authoritative catalogue updates (no network)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audit_data as audit
import update_prts_data as update


def operator(material="源岩"):
    return {"rarity": 4, "elite_materials": {"0_to_1": [{"name": material, "quantity": 1}]},
            "mastery_materials": {}, "modules": {}}


class DataSyncTests(unittest.TestCase):
    def test_upstream_removals_are_applied_and_cached_costs_are_reparsed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            data.mkdir()
            paths = [data / "operator_material_requirements.json", data / "material_recipes.json",
                     data / "operator_metadata.json", root / "state.json"]
            metadata = {"operators": [{"name": "保留", "id": "char_keep"}], "by_name": {"保留": "char_keep"}}
            old_documents = [
                {"_meta": {}, "operators": {"保留": operator("旧材料"), "移除": operator()}},
                {"_meta": {}, "materials": {"源岩": {}, "旧材料": {}}},
                {"operators": [*metadata["operators"], {"name": "移除", "id": "char_remove"}],
                 "by_name": {"保留": "char_keep", "移除": "char_remove"}},
                {"operators": {"保留": 1, "移除": 1}, "materials": {"源岩": 1, "旧材料": 1}},
            ]
            for path, document in zip(paths, old_documents):
                update.write_json(path, document)
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.object(update, "DATA", data))
                stack.enter_context(patch.object(update, "STATE_PATH", paths[3]))
                stack.enter_context(patch.object(update, "REPORT_PATH", root / "report.json"))
                stack.enter_context(patch.object(update, "prts_catalogues", return_value=({"保留": 4}, {"源岩": 0})))
                stack.enter_context(patch.object(update, "page_revisions", side_effect=lambda names: dict.fromkeys(names, 1)))
                stack.enter_context(patch.object(update, "page_sources", side_effect=lambda names: {name: (1, "source") for name in names}))
                parse = stack.enter_context(patch.object(update, "parse_operator", return_value=operator()))
                stack.enter_context(patch.object(update, "parse_recipe", return_value={"rarity": 0, "craftable": False, "recipe": None}))
                stack.enter_context(patch.object(update, "build_metadata", return_value=(metadata, [])))
                stack.enter_context(patch.object(update, "download_new_avatars", return_value=[]))
                stack.enter_context(patch("sys.argv", ["update_prts_data.py"]))
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                self.assertEqual(update.main(), 0)
                report = json.loads((root / "report.json").read_text())
                self.assertEqual(report["removed_operators"], ["移除"])
                self.assertEqual(report["removed_materials"], ["旧材料"])
                self.assertEqual(json.loads(paths[0].read_text())["operators"], {"保留": operator()})
                self.assertEqual(json.loads(paths[1].read_text())["_meta"]["material_count"], 1)
                self.assertEqual(json.loads(paths[2].read_text())["operators"], metadata["operators"])
                self.assertEqual(json.loads(paths[3].read_text())["operators"], {"保留": 1})
                self.assertEqual(json.loads(paths[3].read_text())["materials"], {"源岩": 1})
                before = [path.read_bytes() for path in paths]
                self.assertEqual(update.main(), 0)
                self.assertEqual([path.read_bytes() for path in paths], before)
                parse.assert_called_once()

    def test_audit_uses_prts_and_detects_unsynced_removals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data").mkdir()
            for file in ("assets/operators/char_keep.webp", "assets/materials/源岩.png"):
                path = root / file
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            requirements = root / "data/operator_material_requirements.json"
            update.write_json(requirements, {"operators": {"保留": operator()}})
            update.write_json(root / "data/operator_metadata.json", {"operators": [{"name": "保留", "id": "char_keep"}]})
            update.write_json(root / "data/material_recipes.json", {"materials": {"源岩": {}}})
            report_path = root / "report.json"
            with patch.object(audit, "DIST", root), \
                 patch.object(audit, "prts_catalogues", return_value=({"保留": 4}, {"源岩": 0})), \
                 patch("sys.argv", ["audit_data.py", "--report", str(report_path)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(audit.main(), 0)
                update.write_json(requirements, {"operators": {"保留": operator(), "移除": operator()}})
                self.assertEqual(audit.main(), 1)
                self.assertEqual(json.loads(report_path.read_text())["removed_operators"], ["移除"])

    def test_invalid_api_responses_are_not_treated_as_removals(self):
        for payload in ({"error": {"info": "unavailable"}}, {}):
            with self.subTest(payload=payload), patch.object(update, "request_json", return_value=payload):
                with self.assertRaises(RuntimeError):
                    update.cargo_query("chara", "cn=name")

    def test_empty_catalogues_are_rejected(self):
        with patch.object(update, "cargo_query", return_value=[]):
            with self.assertRaises(RuntimeError):
                update.prts_catalogues()

    def test_invalid_material_references_still_fail(self):
        with self.assertRaisesRegex(ValueError, "invalid material cost"):
            update.validate({"保留": operator("不存在")}, {"源岩": {}}, {"operators": [{"name": "保留"}]})


if __name__ == "__main__":
    unittest.main()
