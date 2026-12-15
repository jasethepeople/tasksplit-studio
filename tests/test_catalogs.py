from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.services import analyzer
from backend.services import catalogs

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "call4me-brief.md"
SAMPLE = ROOT / "examples" / "sample-project.md"
REFERENCE_ANALYZER = ROOT / "context" / "backend" / "services" / "analyzer.py"


def source_for(path: Path, source_id: str) -> dict:
    return {
        "id": source_id,
        "filename": path.name,
        "extracted_text": path.read_text(encoding="utf-8"),
    }


def reference_module():
    spec = importlib.util.spec_from_file_location("reference_analyzer", REFERENCE_ANALYZER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CatalogTests(unittest.TestCase):
    def test_call4me_fixture_matches_at_least_five_domain_components(self):
        result = analyzer.build_analysis([source_for(FIXTURE, "call4me-brief")], "Call4Me", "call4me")
        keys = {item["component_key"] for item in result["components"]}
        expected = {item["key"] for item in catalogs.load_catalogs()[0][0]["components"]}
        self.assertGreaterEqual(len(expected & keys), 5)
        self.assertEqual(result["catalog"], "call4me")
        self.assertIn("catalog: call4me", result["method"])
        self.assertTrue(any(item["related_component_keys"] for item in result["requirements"]))

    def test_default_analysis_matches_original_and_sample_still_splits(self):
        original = reference_module()
        fixture_source = source_for(FIXTURE, "call4me-brief")
        default_result = analyzer.build_analysis([fixture_source], "Call4Me")
        reference_result = original.build_analysis([fixture_source], "Call4Me")
        self.assertEqual({key: value for key, value in default_result.items() if key != "catalog"}, reference_result)
        domain_keys = {item["key"] for item in catalogs.load_catalogs()[0][0]["components"]}
        self.assertFalse(domain_keys & {item["component_key"] for item in default_result["components"]})
        sample_result = analyzer.build_analysis([source_for(SAMPLE, "sample-project")], "Sample")
        self.assertGreater(len(sample_result["components"]), 1)

    def test_invalid_regex_catalog_is_skipped_with_analysis_warning(self):
        invalid = {
            "id": "broken-domain",
            "name": "Broken domain",
            "description": "Invalid regex test.",
            "components": [{
                "key": "broken-domain-component",
                "name": "Broken component",
                "category": "Testing",
                "purpose": "A malformed pattern must not stop analysis.",
                "patterns": "[",
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "broken-domain.json").write_text(json.dumps(invalid), encoding="utf-8")
            with patch.object(catalogs, "CATALOG_DIR", Path(directory)):
                loaded, warnings = catalogs.load_catalogs()
                self.assertEqual(loaded, [])
                self.assertTrue(any("invalid regex" in warning for warning in warnings))
                result = analyzer.build_analysis([source_for(FIXTURE, "call4me-brief")], "Call4Me")
        self.assertTrue(any("broken-domain.json" in warning for warning in result["warnings"]))
        self.assertEqual(result["catalog"], None)
        self.assertTrue(result["components"])

    def test_builtin_key_collision_is_skipped_with_warning(self):
        collision = {
            "id": "collision-check",
            "name": "Collision check",
            "description": "Built-in key collision test.",
            "components": [{
                "key": "frontend",
                "name": "Impostor",
                "category": "Testing",
                "purpose": "A collision must not replace built-in data.",
                "patterns": r"\b(frontend)\b",
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "collision-check.json").write_text(json.dumps(collision), encoding="utf-8")
            loaded, warnings = catalogs.load_catalogs(directory)
        self.assertEqual(loaded, [])
        self.assertTrue(any("collides with a built-in key" in warning for warning in warnings))

    def test_catalog_picker_includes_generic_and_both_shipped_catalogs(self):
        options, warnings = catalogs.catalog_options()
        self.assertEqual({item["id"] for item in options}, {None, "call4me", "telegram-bot"})
        self.assertFalse(warnings)
        self.assertTrue(all(isinstance(item["components"], list) for item in options))


if __name__ == "__main__":
    unittest.main()
