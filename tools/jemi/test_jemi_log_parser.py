#!/usr/bin/env python3
"""
Unit tests for the JEMI ghost-ingredient drag-and-drop log parser, invariant validator,
and compositor-vs-driver exit evaluation.

Uses anonymized events modeled after a real 26.4 Fabric JEMI run plus negative controls
for every enforced invariant.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from jemi_log_parser import (
    evaluate_session_outcome,
    parse_callback_line,
    parse_jep_index,
    validate_run_result,
)
from run_jemi_drag_test import (
    FIXTURE_CLASS_FQN,
    inject_fixture_plugin,
    validate_explicit_jars,
)


ANONYMIZED_JEP_INDEX = (
    "[00:00:10] [Render thread/INFO] (EMI) [EMI] [JEMI-DRAG-FIXTURE] "
    "JEP_INDEX totalRecipes=4100 jepCategories=1 jepRecipes=13 "
    "categories=[justenoughprofessions:professions(13)]"
)

ANONYMIZED_TEST1_CALLBACKS = [
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=1 event=start handler=handler-1 slot=slot1 doStart=true ingredient=1 minecraft:oak_log rect=240,108,24,24",
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=2 event=start handler=handler-2 slot=slot2 doStart=true ingredient=1 minecraft:oak_log rect=240,142,24,24",
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=3 event=accept handler=handler-2 slot=slot2 ingredient=1 minecraft:oak_log",
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=4 event=complete handler=handler-1 slot=slot1",
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=5 event=complete handler=handler-2 slot=slot2",
]

ANONYMIZED_TEST2_CALLBACKS = [
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=6 event=start handler=handler-1 slot=slot1 doStart=true ingredient=1 minecraft:oak_log rect=240,108,24,24",
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=7 event=start handler=handler-2 slot=slot2 doStart=true ingredient=1 minecraft:oak_log rect=240,142,24,24",
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=8 event=complete handler=handler-1 slot=slot1",
    "[JEMI-DRAG-FIXTURE] CALLBACK seq=9 event=complete handler=handler-2 slot=slot2",
]


class JemiLogParserTests(unittest.TestCase):
    def test_anonymized_positive_run_passes(self) -> None:
        result = validate_run_result(
            ANONYMIZED_JEP_INDEX,
            ANONYMIZED_TEST1_CALLBACKS,
            ANONYMIZED_TEST2_CALLBACKS,
        )
        self.assertTrue(result.passed, f"Expected pass, got errors: {result.errors}")
        self.assertEqual(result.errors, [])
        self.assertIsNotNone(result.jep_index)
        assert result.jep_index is not None
        self.assertEqual(result.jep_index.total_recipes, 4100)
        self.assertEqual(result.jep_index.jep_categories, 1)
        self.assertEqual(result.jep_index.jep_recipes, 13)
        self.assertEqual(result.jep_index.categories, [("justenoughprofessions:professions", 13)])
        self.assertEqual(len(result.test1_events), 5)
        self.assertEqual(len(result.test2_events), 4)

    def test_parse_callback_line_preserves_spaced_ingredient_and_rect(self) -> None:
        ev = parse_callback_line(ANONYMIZED_TEST1_CALLBACKS[1])
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev.seq, 2)
        self.assertEqual(ev.event, "start")
        self.assertEqual(ev.handler, "handler-2")
        self.assertEqual(ev.slot, "slot2")
        self.assertTrue(ev.do_start)
        self.assertEqual(ev.ingredient, "1 minecraft:oak_log")
        self.assertEqual(ev.rect, (240, 142, 24, 24))

    def test_parse_jep_index_bare_payload(self) -> None:
        jep = parse_jep_index(
            "totalRecipes=100 jepCategories=2 jepRecipes=5 categories=[mod:a(2),mod:b(3)]"
        )
        self.assertIsNotNone(jep)
        assert jep is not None
        self.assertEqual(jep.categories, [("mod:a", 2), ("mod:b", 3)])

    # --- Negative controls: JEP index ---

    def test_negative_missing_jep_index(self) -> None:
        result = validate_run_result(None, ANONYMIZED_TEST1_CALLBACKS, ANONYMIZED_TEST2_CALLBACKS)
        self.assertFalse(result.passed)
        self.assertTrue(any("JEP_INDEX" in err for err in result.errors))

    def test_negative_zero_jep_recipes_and_categories(self) -> None:
        zero_jep = "totalRecipes=4100 jepCategories=0 jepRecipes=0 categories=[]"
        result = validate_run_result(zero_jep, ANONYMIZED_TEST1_CALLBACKS, ANONYMIZED_TEST2_CALLBACKS)
        self.assertFalse(result.passed)
        self.assertTrue(any("jepCategories" in err for err in result.errors))
        self.assertTrue(any("jepRecipes" in err for err in result.errors))

    def test_negative_zero_total_recipes(self) -> None:
        zero_total = "totalRecipes=0 jepCategories=1 jepRecipes=13 categories=[justenoughprofessions:professions(13)]"
        result = validate_run_result(zero_total, ANONYMIZED_TEST1_CALLBACKS, ANONYMIZED_TEST2_CALLBACKS)
        self.assertFalse(result.passed)
        self.assertTrue(any("totalRecipes" in err for err in result.errors))

    # --- Negative controls: single acceptance on handler-2 ---

    def test_negative_wrong_handler_accepted(self) -> None:
        bad_t1 = list(ANONYMIZED_TEST1_CALLBACKS)
        bad_t1[2] = "[JEMI-DRAG-FIXTURE] CALLBACK seq=3 event=accept handler=handler-1 slot=slot1 ingredient=1 minecraft:oak_log"
        result = validate_run_result(ANONYMIZED_JEP_INDEX, bad_t1, ANONYMIZED_TEST2_CALLBACKS)
        self.assertFalse(result.passed)
        self.assertTrue(any("handler-2/slot2" in err for err in result.errors))

    def test_negative_double_accept_both_handlers(self) -> None:
        bad_t1 = [
            ANONYMIZED_TEST1_CALLBACKS[0],
            ANONYMIZED_TEST1_CALLBACKS[1],
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=3 event=accept handler=handler-1 slot=slot1 ingredient=1 minecraft:oak_log",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=4 event=accept handler=handler-2 slot=slot2 ingredient=1 minecraft:oak_log",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=5 event=complete handler=handler-1 slot=slot1",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=6 event=complete handler=handler-2 slot=slot2",
        ]
        bad_t2 = [
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=7 event=start handler=handler-1 slot=slot1 doStart=true ingredient=1 minecraft:oak_log rect=240,108,24,24",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=8 event=start handler=handler-2 slot=slot2 doStart=true ingredient=1 minecraft:oak_log rect=240,142,24,24",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=9 event=complete handler=handler-1 slot=slot1",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=10 event=complete handler=handler-2 slot=slot2",
        ]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, bad_t1, bad_t2)
        self.assertFalse(result.passed)
        self.assertTrue(any("expected exactly 1 accept" in err for err in result.errors))

    def test_negative_zero_accept_on_drag_drop(self) -> None:
        bad_t1 = [line for line in ANONYMIZED_TEST1_CALLBACKS if "event=accept" not in line]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, bad_t1, ANONYMIZED_TEST2_CALLBACKS)
        self.assertFalse(result.passed)
        self.assertTrue(any("expected exactly 1 accept" in err for err in result.errors))

    def test_negative_unexpected_accept_on_cancel(self) -> None:
        bad_t2 = [
            ANONYMIZED_TEST2_CALLBACKS[0],
            ANONYMIZED_TEST2_CALLBACKS[1],
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=8 event=accept handler=handler-2 slot=slot2 ingredient=1 minecraft:oak_log",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=9 event=complete handler=handler-1 slot=slot1",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=10 event=complete handler=handler-2 slot=slot2",
        ]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, ANONYMIZED_TEST1_CALLBACKS, bad_t2)
        self.assertFalse(result.passed)
        self.assertTrue(any("expected 0 accept events on cancel" in err for err in result.errors))

    # --- Negative controls: completions both once per drag and cancel ---

    def test_negative_missing_completion_in_drag(self) -> None:
        bad_t1 = [line for line in ANONYMIZED_TEST1_CALLBACKS if "event=complete handler=handler-1" not in line]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, bad_t1, ANONYMIZED_TEST2_CALLBACKS)
        self.assertFalse(result.passed)
        self.assertTrue(any("complete" in err and "handler-1/slot1" in err for err in result.errors))

    def test_negative_duplicate_completion_in_drag(self) -> None:
        bad_t1 = [
            *ANONYMIZED_TEST1_CALLBACKS,
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=6 event=complete handler=handler-2 slot=slot2",
        ]
        bad_t2 = [
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=7 event=start handler=handler-1 slot=slot1 doStart=true ingredient=1 minecraft:oak_log rect=240,108,24,24",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=8 event=start handler=handler-2 slot=slot2 doStart=true ingredient=1 minecraft:oak_log rect=240,142,24,24",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=9 event=complete handler=handler-1 slot=slot1",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=10 event=complete handler=handler-2 slot=slot2",
        ]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, bad_t1, bad_t2)
        self.assertFalse(result.passed)
        self.assertTrue(any("expected exactly 1 complete for handler-2/slot2" in err for err in result.errors))

    def test_negative_missing_completion_in_cancel(self) -> None:
        bad_t2 = [line for line in ANONYMIZED_TEST2_CALLBACKS if "event=complete handler=handler-2" not in line]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, ANONYMIZED_TEST1_CALLBACKS, bad_t2)
        self.assertFalse(result.passed)
        self.assertTrue(any("complete" in err and "handler-2/slot2" in err for err in result.errors))

    def test_negative_duplicate_completion_in_cancel(self) -> None:
        bad_t2 = [
            *ANONYMIZED_TEST2_CALLBACKS,
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=10 event=complete handler=handler-1 slot=slot1",
        ]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, ANONYMIZED_TEST1_CALLBACKS, bad_t2)
        self.assertFalse(result.passed)
        self.assertTrue(any("expected exactly 1 complete for handler-1/slot1" in err for err in result.errors))

    def test_negative_accept_after_complete_ordering(self) -> None:
        bad_t1 = [
            ANONYMIZED_TEST1_CALLBACKS[0],
            ANONYMIZED_TEST1_CALLBACKS[1],
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=3 event=complete handler=handler-1 slot=slot1",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=4 event=accept handler=handler-2 slot=slot2 ingredient=1 minecraft:oak_log",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=5 event=complete handler=handler-2 slot=slot2",
        ]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, bad_t1, ANONYMIZED_TEST2_CALLBACKS)
        self.assertFalse(result.passed)
        self.assertTrue(any("must occur before completes" in err for err in result.errors))

    def test_negative_non_monotonic_seq(self) -> None:
        bad_t2 = [
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=4 event=start handler=handler-1 slot=slot1 doStart=true ingredient=1 minecraft:oak_log rect=240,108,24,24",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=5 event=start handler=handler-2 slot=slot2 doStart=true ingredient=1 minecraft:oak_log rect=240,142,24,24",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=6 event=complete handler=handler-1 slot=slot1",
            "[JEMI-DRAG-FIXTURE] CALLBACK seq=7 event=complete handler=handler-2 slot=slot2",
        ]
        result = validate_run_result(ANONYMIZED_JEP_INDEX, ANONYMIZED_TEST1_CALLBACKS, bad_t2)
        self.assertFalse(result.passed)
        self.assertTrue(any("must be greater than test1_drag_drop max seq" in err for err in result.errors))


class CompositorAndRunnerHelperTests(unittest.TestCase):
    def test_compositor_teardown_signal_does_not_mask_driver_pass(self) -> None:
        validation = validate_run_result(
            ANONYMIZED_JEP_INDEX,
            ANONYMIZED_TEST1_CALLBACKS,
            ANONYMIZED_TEST2_CALLBACKS,
        )
        outcome = evaluate_session_outcome(
            driver_exit_code=0,
            compositor_exit_code=-11,
            validation=validation,
        )
        self.assertTrue(outcome["passed"])
        self.assertEqual(outcome["status"], "PASS")
        self.assertEqual(outcome["driver_exit_code"], 0)
        self.assertEqual(outcome["compositor_exit_code"], -11)
        self.assertTrue(outcome["compositor_teardown_warning"])

    def test_driver_failure_fails_even_if_compositor_zero(self) -> None:
        validation = validate_run_result(
            ANONYMIZED_JEP_INDEX,
            ANONYMIZED_TEST1_CALLBACKS,
            ANONYMIZED_TEST2_CALLBACKS,
        )
        outcome = evaluate_session_outcome(
            driver_exit_code=1,
            compositor_exit_code=0,
            validation=validation,
        )
        self.assertFalse(outcome["passed"])
        self.assertEqual(outcome["status"], "FAIL")
        self.assertFalse(outcome["compositor_teardown_warning"])

    def test_missing_driver_status_fails_when_compositor_dies_early(self) -> None:
        outcome = evaluate_session_outcome(
            driver_exit_code=None,
            compositor_exit_code=1,
            validation=None,
        )
        self.assertFalse(outcome["passed"])
        self.assertEqual(outcome["status"], "FAIL")
        self.assertTrue(any("driver did not produce an exit status" in r for r in outcome["failure_reasons"]))

    def test_explicit_jar_validation_rejects_missing_or_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = root / "a.jar"
            b = root / "b.jar"
            c = root / "c.jar"
            for p in (a, b, c):
                p.write_bytes(b"")
            resolved = validate_explicit_jars(str(a), str(b), str(c))
            self.assertEqual(set(resolved.keys()), {"jei", "mezz_config", "jep"})
            with self.assertRaises(RuntimeError):
                validate_explicit_jars(str(a), str(a), str(c))
            with self.assertRaises(RuntimeError):
                validate_explicit_jars(str(root / "missing.jar"), str(b), str(c))

    def test_inject_fixture_plugin_patches_temp_snapshot_cleanly(self) -> None:
        repo_root = SCRIPT_DIR.parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp) / "repo"
            mod_json_dst = snap / "xplat" / "src" / "main" / "resources" / "fabric.mod.json"
            mod_json_dst.parent.mkdir(parents=True, exist_ok=True)
            mod_json_dst.write_text(
                (repo_root / "xplat" / "src" / "main" / "resources" / "fabric.mod.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            client_dst = snap / "fabric" / "src" / "main" / "java" / "dev" / "emi" / "emi" / "platform" / "fabric" / "EmiClientFabric.java"
            client_dst.parent.mkdir(parents=True, exist_ok=True)
            client_dst.write_text(
                (repo_root / "fabric" / "src" / "main" / "java" / "dev" / "emi" / "emi" / "platform" / "fabric" / "EmiClientFabric.java").read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            inject_fixture_plugin(snap)

            fixture_java = snap / "fabric" / "src" / "main" / "java" / "dev" / "emi" / "emi" / "jemi" / "test" / "JemiGhostDragFixturePlugin.java"
            self.assertTrue(fixture_java.is_file())
            mod_data = json.loads(mod_json_dst.read_text(encoding="utf-8"))
            self.assertIn(FIXTURE_CLASS_FQN, mod_data["entrypoints"]["jei_mod_plugin"])
            patched_client = client_dst.read_text(encoding="utf-8")
            self.assertIn("ClientTickEvents.END_CLIENT_TICK.register(JemiGhostDragFixturePlugin::onClientTick);", patched_client)


if __name__ == "__main__":
    unittest.main()
