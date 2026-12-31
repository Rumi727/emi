#!/usr/bin/env python3
"""Fixture and anchor verification tests for tools/performance."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PERF_DIR = Path(__file__).resolve().parent
REPO_ROOT = PERF_DIR.parent.parent
if str(PERF_DIR) not in sys.path:
    sys.path.insert(0, str(PERF_DIR))

from instrument import (
    AnchorEdit,
    AnchorMismatchError,
    PROBE_REL_PATH,
    apply_instrumentation,
    get_anchor_edits,
    render_probe_java,
)
from profiles import DEFAULT_PROFILE_ORDER, PROFILES, resolve_jdk_home
from runner import (
    WORKSPACE_MARKER_FILENAME,
    WORKSPACE_MARKER_SCHEMA_VERSION,
    WORKSPACE_MARKER_TOOL,
    UnsafeWorkspaceError,
    clean_workspaces,
    extract_git_archive,
    main as runner_main,
    prepare_workspace,
    resolve_git_commit,
)
from summarize import format_markdown_summary, load_jsonl_records, summarize_records


class SummarizeFixtureTests(unittest.TestCase):
    def test_counts_median_p95_and_stale_worker_exclusion(self) -> None:
        fixture_records = [
            # Accepted search_apply durations (ms): 2, 4, 6, 8, 100
            {"schema_version": 1, "event": "search_apply", "profile": "26.4", "ref": "26.4", "duration_ns": 2_000_000, "worker_matched": True, "search_id": 1},
            {"schema_version": 1, "event": "search_apply", "profile": "26.4", "ref": "26.4", "duration_ns": 4_000_000, "worker_matched": True, "search_id": 2},
            {"schema_version": 1, "event": "search_apply", "profile": "26.4", "ref": "26.4", "duration_ns": 6_000_000, "worker_matched": True, "search_id": 3},
            {"schema_version": 1, "event": "search_apply", "profile": "26.4", "ref": "26.4", "duration_ns": 8_000_000, "worker_matched": True, "search_id": 4},
            {"schema_version": 1, "event": "search_apply", "profile": "26.4", "ref": "26.4", "duration_ns": 100_000_000, "worker_matched": True, "search_id": 5},
            # Discarded stale worker (must be excluded from search_apply and reported under cancellations)
            {"schema_version": 1, "event": "search_cancelled", "profile": "26.4", "ref": "26.4", "duration_ns": 999_000_000, "reason": "stale_worker_discarded", "worker_matched": False, "search_id": 6},
            {"schema_version": 1, "event": "search_cancelled", "profile": "26.4", "ref": "26.4", "duration_ns": 500_000_000, "reason": "superseded_in_loop", "worker_matched": False, "search_id": 7},
            # Defensive check: even a search_apply marked worker_matched=False is rejected from accepted stats
            {"schema_version": 1, "event": "search_apply", "profile": "26.4", "ref": "26.4", "duration_ns": 777_000_000, "worker_matched": False, "search_id": 8},
            # Separate first sidebar recalculate consuming search result
            {"schema_version": 1, "event": "search_sidebar_recalculate", "profile": "26.4", "ref": "26.4", "duration_ns": 12_000_000, "apply_to_recalculate_ns": 12_000_000, "recalculate_work_ns": 1_500_000, "search_id": 1},
            {"schema_version": 1, "event": "search_sidebar_recalculate", "profile": "26.4", "ref": "26.4", "duration_ns": 18_000_000, "apply_to_recalculate_ns": 18_000_000, "recalculate_work_ns": 2_500_000, "search_id": 2},
            # Bake and reload completion
            {"schema_version": 1, "event": "search_bake", "profile": "26.4", "ref": "26.4", "duration_ns": 450_000_000, "baked_stacks": 1800},
            {"schema_version": 1, "event": "reload_complete", "profile": "26.4", "ref": "26.4", "duration_ns": 1_250_000_000, "status": 2},
            # Inventory frame-to-frame CPU wall intervals (not GPU)
            {"schema_version": 1, "event": "inventory_frame_cpu_wall_interval", "profile": "26.4", "ref": "26.4", "duration_ns": 16_000_000, "timing_domain": "cpu_wall_interval_not_gpu"},
            {"schema_version": 1, "event": "inventory_frame_cpu_wall_interval", "profile": "26.4", "ref": "26.4", "duration_ns": 17_000_000, "timing_domain": "cpu_wall_interval_not_gpu"},
            {"schema_version": 1, "event": "inventory_frame_cpu_wall_interval", "profile": "26.4", "ref": "26.4", "duration_ns": 20_000_000, "timing_domain": "cpu_wall_interval_not_gpu"},
        ]

        with tempfile.TemporaryDirectory() as tmp:
            jsonl_path = Path(tmp) / "fixture.jsonl"
            jsonl_path.write_text(
                "\n".join(json.dumps(r) for r in fixture_records) + "\n",
                encoding="utf-8",
            )
            loaded = load_jsonl_records([jsonl_path])

        summary = summarize_records(loaded)
        self.assertEqual(summary["total_records"], len(fixture_records))

        prof = summary["profiles"]["26.4"]
        search_apply = prof["metrics"]["search_apply"]
        self.assertEqual(search_apply["count"], 5)
        self.assertEqual(search_apply["median_ms"], 6.0)
        # Linear interpolation at 95% on [2, 4, 6, 8, 100]: rank = 0.95 * 4 = 3.8 => 8 + 0.8 * 92 = 81.6
        self.assertAlmostEqual(search_apply["p95_ms"], 81.6, places=4)

        canc = prof["search_cancellations"]
        self.assertEqual(canc["total"], 3)
        self.assertEqual(canc["discarded_mismatched_apply"], 1)
        self.assertEqual(
            canc["by_reason"],
            {
                "mismatched_worker_apply": 1,
                "stale_worker_discarded": 1,
                "superseded_in_loop": 1,
            },
        )

        recalc = prof["metrics"]["search_sidebar_recalculate"]
        self.assertEqual(recalc["count"], 2)
        self.assertEqual(recalc["median_ms"], 15.0)
        recalc_work = prof["metrics"]["search_sidebar_recalculate_work"]
        self.assertEqual(recalc_work["count"], 2)
        self.assertEqual(recalc_work["median_ms"], 2.0)

        self.assertEqual(prof["metrics"]["search_bake"]["count"], 1)
        self.assertEqual(prof["metrics"]["search_bake"]["median_ms"], 450.0)
        self.assertEqual(prof["metrics"]["reload_complete"]["count"], 1)
        self.assertEqual(prof["metrics"]["reload_complete"]["median_ms"], 1250.0)

        frame = prof["metrics"]["inventory_frame_cpu_wall_interval"]
        self.assertEqual(frame["count"], 3)
        self.assertEqual(frame["median_ms"], 17.0)
        self.assertEqual(frame["timing_domain"], "cpu_wall_interval_not_gpu")
        self.assertIn("NOT GPU", frame["label"])

        md = format_markdown_summary(summary)
        self.assertIn("NOT GPU frame time", md)
        self.assertIn("stale_worker_discarded", md)


class AnchorValidationTests(unittest.TestCase):
    def test_failed_anchor_raises_and_does_not_partially_write(self) -> None:
        profile = PROFILES["26.4"]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            target_file = ws / "xplat/src/main/java/dev/emi/emi/search/EmiSearch.java"
            target_file.parent.mkdir(parents=True, exist_ok=True)
            original_content = "public class EmiSearch { /* missing anchor */ }\n"
            target_file.write_text(original_content, encoding="utf-8")

            edits = [
                AnchorEdit(
                    name="missing_test_anchor",
                    rel_path="xplat/src/main/java/dev/emi/emi/search/EmiSearch.java",
                    target="public static void bake() {",
                    replacement="public static void bake() { /* patched */",
                )
            ]

            with self.assertRaises(AnchorMismatchError) as ctx:
                apply_instrumentation(ws, profile, edits=edits)

            self.assertEqual(ctx.exception.anchor_name, "missing_test_anchor")
            self.assertEqual(ctx.exception.expected_count, 1)
            self.assertEqual(ctx.exception.actual_count, 0)
            # Atomic check: neither the probe nor the target file was modified
            self.assertFalse((ws / PROBE_REL_PATH).exists())
            self.assertEqual(target_file.read_text(encoding="utf-8"), original_content)

    def test_duplicate_anchor_fails_checked_count(self) -> None:
        profile = PROFILES["26.4"]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            target_file = ws / "xplat/src/main/java/dev/emi/emi/search/EmiSearch.java"
            target_file.parent.mkdir(parents=True, exist_ok=True)
            target_file.write_text("DUP\nDUP\n", encoding="utf-8")

            edits = [
                AnchorEdit(
                    name="ambiguous_anchor",
                    rel_path="xplat/src/main/java/dev/emi/emi/search/EmiSearch.java",
                    target="DUP",
                    replacement="REPLACED",
                    expected_count=1,
                )
            ]
            with self.assertRaises(AnchorMismatchError) as ctx:
                apply_instrumentation(ws, profile, edits=edits)
            self.assertEqual(ctx.exception.actual_count, 2)

    def test_prepare_workspace_all_three_refs_in_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work_root = Path(tmp)
            for name in DEFAULT_PROFILE_ORDER:
                profile = PROFILES[name]
                manifest = prepare_workspace(
                    repo_root=REPO_ROOT,
                    profile=profile,
                    work_root=work_root,
                )
                ws = Path(manifest["workspace_dir"])
                self.assertTrue((ws / PROBE_REL_PATH).is_file())
                self.assertEqual(len(manifest["applied_anchors"]), len(get_anchor_edits(profile)))
                self.assertEqual(manifest["git_ref"], profile.git_ref)
                marker_path = ws / WORKSPACE_MARKER_FILENAME
                self.assertTrue(marker_path.is_file())
                marker = json.loads(marker_path.read_text(encoding="utf-8"))
                self.assertEqual(marker["tool"], WORKSPACE_MARKER_TOOL)
                self.assertEqual(marker["schema_version"], WORKSPACE_MARKER_SCHEMA_VERSION)
                self.assertEqual(marker["profile"], profile.name)
                self.assertEqual(marker["canonical_path"], str(ws.resolve()))
                self.assertEqual(marker["commit_sha"], manifest["commit_sha"])


class WorkspaceSafetyTests(unittest.TestCase):
    def test_refuses_unowned_sentinel_dirs_on_prepare_and_clean(self) -> None:
        profile = PROFILES["26.4"]
        with tempfile.TemporaryDirectory() as tmp:
            work_root = Path(tmp) / "work"
            dest_dir = work_root / "26.4"
            dest_dir.mkdir(parents=True)
            sentinel = dest_dir / "sentinel.txt"
            sentinel.write_text("do-not-delete\n", encoding="utf-8")

            with self.assertRaises(UnsafeWorkspaceError):
                prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=work_root)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "do-not-delete\n")

            with self.assertRaises(UnsafeWorkspaceError):
                extract_git_archive(REPO_ROOT, profile.git_ref, dest_dir, profile_name=profile.name)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "do-not-delete\n")

            with self.assertRaises(UnsafeWorkspaceError):
                clean_workspaces(work_root=work_root, profiles=[profile], repo_root=REPO_ROOT)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "do-not-delete\n")

            rc = runner_main(["clean", "--work-root", str(work_root), "--repo-root", str(REPO_ROOT)])
            self.assertNotEqual(rc, 0)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "do-not-delete\n")

    def test_refuses_mismatched_profile_or_canonical_path_markers(self) -> None:
        profile = PROFILES["26.4"]
        with tempfile.TemporaryDirectory() as tmp:
            work_root = Path(tmp) / "work"
            dest_dir = work_root / "26.4"
            dest_dir.mkdir(parents=True)
            sentinel = dest_dir / "sentinel.txt"
            sentinel.write_text("keep\n", encoding="utf-8")
            marker_path = dest_dir / WORKSPACE_MARKER_FILENAME

            # Mismatched profile
            marker_path.write_text(
                json.dumps(
                    {
                        "tool": WORKSPACE_MARKER_TOOL,
                        "schema_version": WORKSPACE_MARKER_SCHEMA_VERSION,
                        "profile": "1.21.11",
                        "canonical_path": str(dest_dir.resolve()),
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(UnsafeWorkspaceError):
                prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=work_root)
            with self.assertRaises(UnsafeWorkspaceError):
                clean_workspaces(work_root=work_root, profiles=[profile], repo_root=REPO_ROOT)
            self.assertTrue(sentinel.is_file())

            # Mismatched canonical location (e.g. moved/copied workspace)
            marker_path.write_text(
                json.dumps(
                    {
                        "tool": WORKSPACE_MARKER_TOOL,
                        "schema_version": WORKSPACE_MARKER_SCHEMA_VERSION,
                        "profile": profile.name,
                        "canonical_path": str((Path(tmp) / "elsewhere" / "26.4").resolve()),
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(UnsafeWorkspaceError):
                prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=work_root)
            with self.assertRaises(UnsafeWorkspaceError):
                clean_workspaces(work_root=work_root, profiles=[profile], repo_root=REPO_ROOT)
            self.assertTrue(sentinel.is_file())

    def test_refuses_symlink_profile_dirs_and_work_root(self) -> None:
        profile = PROFILES["26.4"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work_root = root / "work"
            work_root.mkdir()
            target_dir = root / "real_target"
            target_dir.mkdir()
            sentinel = target_dir / "sentinel.txt"
            sentinel.write_text("symlink-target\n", encoding="utf-8")

            # Profile dir is a symlink to an existing directory
            link_profile = work_root / "26.4"
            os.symlink(target_dir, link_profile)

            with self.assertRaises(UnsafeWorkspaceError):
                prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=work_root)
            with self.assertRaises(UnsafeWorkspaceError):
                extract_git_archive(REPO_ROOT, profile.git_ref, link_profile, profile_name=profile.name)
            with self.assertRaises(UnsafeWorkspaceError):
                clean_workspaces(work_root=work_root, profiles=[profile], repo_root=REPO_ROOT)
            self.assertTrue(link_profile.is_symlink())
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "symlink-target\n")

            # Broken symlink profile dir
            link_profile.unlink()
            os.symlink(root / "does_not_exist", link_profile)
            with self.assertRaises(UnsafeWorkspaceError):
                prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=work_root)
            with self.assertRaises(UnsafeWorkspaceError):
                clean_workspaces(work_root=work_root, profiles=[profile], repo_root=REPO_ROOT)
            self.assertTrue(link_profile.is_symlink())

            # Symlink work root
            link_work_root = root / "work_link"
            os.symlink(target_dir, link_work_root)
            with self.assertRaises(UnsafeWorkspaceError):
                prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=link_work_root)
            with self.assertRaises(UnsafeWorkspaceError):
                clean_workspaces(work_root=link_work_root, profiles=[profile], repo_root=REPO_ROOT)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "symlink-target\n")

    def test_refuses_repo_root_ancestors_inside_repo_and_fs_root(self) -> None:
        profile = PROFILES["26.4"]
        forbidden_paths = [
            REPO_ROOT,
            REPO_ROOT.parent,
            REPO_ROOT / "tools" / "performance" / "nested",
            Path("/"),
        ]
        for bad_path in forbidden_paths:
            with self.assertRaises(UnsafeWorkspaceError, msg=f"prepare should refuse {bad_path}"):
                prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=bad_path)
            with self.assertRaises(UnsafeWorkspaceError, msg=f"clean should refuse {bad_path}"):
                clean_workspaces(work_root=bad_path, profiles=[profile], repo_root=REPO_ROOT)
            with self.assertRaises(UnsafeWorkspaceError, msg=f"extract should refuse {bad_path}"):
                extract_git_archive(REPO_ROOT, profile.git_ref, bad_path, profile_name=profile.name)

    def test_normal_owned_reprepare_and_clean_preserves_work_root(self) -> None:
        profile = PROFILES["26.4"]
        with tempfile.TemporaryDirectory() as tmp:
            work_root = Path(tmp) / "work"
            unrelated_dir = work_root / "unrelated-sentinel"
            unrelated_dir.mkdir(parents=True)
            unrelated_file = unrelated_dir / "keep.txt"
            unrelated_file.write_text("preserve-me\n", encoding="utf-8")

            # Initial prepare creates ownership marker
            manifest1 = prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=work_root)
            ws = Path(manifest1["workspace_dir"])
            marker_path = ws / WORKSPACE_MARKER_FILENAME
            self.assertTrue(marker_path.is_file())

            # Reprepare replaces the owned workspace cleanly
            ephemeral = ws / "ephemeral-before-reprepare.txt"
            ephemeral.write_text("stale\n", encoding="utf-8")
            manifest2 = prepare_workspace(repo_root=REPO_ROOT, profile=profile, work_root=work_root)
            self.assertEqual(manifest2["commit_sha"], manifest1["commit_sha"])
            self.assertFalse(ephemeral.exists())
            self.assertTrue(marker_path.is_file())
            self.assertTrue((ws / PROBE_REL_PATH).is_file())

            # Clean removes only the owned profile dir, never work_root or unrelated siblings
            rc = runner_main(["clean", "--work-root", str(work_root), "--repo-root", str(REPO_ROOT)])
            self.assertEqual(rc, 0)
            self.assertFalse(ws.exists())
            self.assertTrue(work_root.is_dir())
            self.assertEqual(unrelated_file.read_text(encoding="utf-8"), "preserve-me\n")

    def test_extract_git_archive_uses_resolved_commit_sha(self) -> None:
        profile = PROFILES["26.4"]
        expected_sha = resolve_git_commit(REPO_ROOT, profile.git_ref)
        self.assertEqual(len(expected_sha), 40)

        observed_archive_cmds: list[list[str]] = []
        real_run = subprocess.run

        def spy_run(cmd, *args, **kwargs):
            if isinstance(cmd, list) and "archive" in cmd:
                observed_archive_cmds.append(list(cmd))
            return real_run(cmd, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            dest_dir = Path(tmp) / "work" / "26.4"
            with mock.patch("runner.subprocess.run", side_effect=spy_run):
                sha = extract_git_archive(
                    REPO_ROOT,
                    profile.git_ref,
                    dest_dir,
                    profile_name=profile.name,
                )
            self.assertEqual(sha, expected_sha)
            self.assertEqual(len(observed_archive_cmds), 1)
            self.assertEqual(observed_archive_cmds[0][-1], expected_sha)


class JavaProbeRuntimeFixtureTests(unittest.TestCase):
    """Compile and execute EmiPerfProbe directly on JDK 17+ to verify runtime semantics."""

    def test_probe_runtime_stale_worker_recalc_once_and_frame_reset(self) -> None:
        jdk_home = resolve_jdk_home(17)
        javac = str(jdk_home / "bin" / "javac")
        java = str(jdk_home / "bin" / "java")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            probe_file = root / "dev/emi/emi/runtime/perf/EmiPerfProbe.java"
            probe_file.parent.mkdir(parents=True, exist_ok=True)
            probe_file.write_text(render_probe_java("fixture-profile", "fixture-ref"), encoding="utf-8")

            driver_file = root / "ProbeDriver.java"
            driver_file.write_text(
                """
import dev.emi.emi.runtime.perf.EmiPerfProbe;
import java.util.List;

public class ProbeDriver {
    public static void main(String[] args) throws Exception {
        Object staleWorker = new Object();
        Object activeWorker = new Object();
        List<String> source = List.of("a", "b", "c");
        List<String> result = List.of("a");

        // Start stale worker, then start newer worker
        EmiPerfProbe.onSearchStart(staleWorker, "iron", source);
        EmiPerfProbe.onSearchStart(activeWorker, "iron ingot", source);

        // Stale worker is discarded in apply -> must emit search_cancelled, NOT search_apply
        EmiPerfProbe.onSearchCancelled(staleWorker, "stale_worker_discarded");
        // Duplicate cancellation of same worker must be ignored
        EmiPerfProbe.onSearchCancelled(staleWorker, "stale_worker_discarded");

        // Active worker succeeds
        EmiPerfProbe.onSearchApplied(activeWorker, result);

        // First sidebar recalculate consumes the applied result
        long r1 = System.nanoTime();
        EmiPerfProbe.onSidebarRecalculateConsumed(result, r1);
        // Second sidebar recalculate with same list must NOT double-record
        long r2 = System.nanoTime();
        EmiPerfProbe.onSidebarRecalculateConsumed(result, r2);

        // Bake and reload completion
        long b0 = System.nanoTime();
        EmiPerfProbe.recordSearchBake(b0, 42);
        long rl0 = System.nanoTime();
        EmiPerfProbe.recordReloadComplete(rl0, 2);

        // Inventory frames: 3 frames on screenA => 2 intervals; then 1 frame on screenB => reset (0 new intervals)
        Object screenA = new Object();
        Object screenB = new Object();
        EmiPerfProbe.onInventoryFrame(screenA);
        EmiPerfProbe.onInventoryFrame(screenA);
        EmiPerfProbe.onInventoryFrame(screenA);
        EmiPerfProbe.onInventoryFrame(screenB);
        EmiPerfProbe.flushQuietly();
    }
}
""",
                encoding="utf-8",
            )

            out_jsonl = root / "records.jsonl"
            compile_proc = subprocess.run(
                [javac, str(probe_file), str(driver_file)],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(compile_proc.returncode, 0, msg=compile_proc.stderr)

            run_proc = subprocess.run(
                [
                    java,
                    f"-Demi.perf.output={out_jsonl}",
                    "-cp",
                    str(root),
                    "ProbeDriver",
                ],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run_proc.returncode, 0, msg=run_proc.stderr)

            records = load_jsonl_records([out_jsonl])
            summary = summarize_records(records)
            prof = summary["profiles"]["fixture-profile"]

            self.assertEqual(prof["metrics"]["search_apply"]["count"], 1)
            self.assertEqual(prof["search_cancellations"]["total"], 1)
            self.assertEqual(prof["search_cancellations"]["by_reason"], {"stale_worker_discarded": 1})
            self.assertEqual(prof["metrics"]["search_sidebar_recalculate"]["count"], 1)
            self.assertEqual(prof["metrics"]["search_bake"]["count"], 1)
            self.assertEqual(prof["metrics"]["reload_complete"]["count"], 1)
            self.assertEqual(prof["metrics"]["inventory_frame_cpu_wall_interval"]["count"], 2)


if __name__ == "__main__":
    unittest.main()
