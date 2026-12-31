#!/usr/bin/env python3
"""Isolated EMI performance measurement runner (Python stdlib only).

Prepares disposable git archives for refs 1.1.24+1.20.1, 1.21.11, and 26.4,
applies checked-anchor Java instrumentation to temporary copies only, compiles
Fabric using JDK 17 / 21 / 25, and summarizes JSONL measurement records.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from instrument import AnchorMismatchError, InstrumentationResult, apply_instrumentation
from profiles import (
    DEFAULT_PROFILE_ORDER,
    PROFILES,
    TargetProfile,
    get_profile,
    resolve_jdk_home,
)
from summarize import format_markdown_summary, load_jsonl_records, summarize_records


DEFAULT_WORK_ROOT = Path(tempfile.gettempdir()) / "emi-perf-workspaces"
WORKSPACE_MARKER_FILENAME = ".emi-perf-workspace-owner.json"
WORKSPACE_MARKER_TOOL = "emi-performance-runner"
WORKSPACE_MARKER_SCHEMA_VERSION = 1


class UnsafeWorkspaceError(ValueError):
    """Raised when a workspace path is unsafe, symlinked, or lacks valid tool ownership."""


def _repo_root_from_script() -> Path:
    return SCRIPT_DIR.parent.parent


def _safe_profile_dirname(profile_name: str) -> str:
    return profile_name.replace("/", "_").replace(" ", "_")


def _validate_not_symlink(path: Path, label: str) -> None:
    if path.is_symlink():
        raise UnsafeWorkspaceError(f"Refusing symlink {label}: {path}")


def _validate_workspace_path(path: Path, repo_root: Path, label: str) -> Path:
    """Ensure path is not a symlink, filesystem root, repo root, repo ancestor, or inside repo."""
    _validate_not_symlink(path, label)
    resolved_repo = repo_root.resolve()
    resolved_path = path.resolve()
    if resolved_path == resolved_path.parent:
        raise UnsafeWorkspaceError(f"Refusing filesystem root as {label}: {resolved_path}")
    if resolved_path == resolved_repo:
        raise UnsafeWorkspaceError(f"Refusing repository root as {label}: {resolved_path}")
    if resolved_path in resolved_repo.parents:
        raise UnsafeWorkspaceError(f"Refusing repository ancestor as {label}: {resolved_path}")
    if resolved_repo in resolved_path.parents:
        raise UnsafeWorkspaceError(f"Refusing path inside repository checkout as {label}: {resolved_path}")
    return resolved_path


def _write_ownership_marker(
    workspace_dir: Path,
    *,
    profile_name: str,
    canonical_path: Path,
    git_ref: str,
    commit_sha: str,
) -> Path:
    marker_path = workspace_dir / WORKSPACE_MARKER_FILENAME
    if marker_path.is_symlink():
        marker_path.unlink()
    payload = {
        "tool": WORKSPACE_MARKER_TOOL,
        "schema_version": WORKSPACE_MARKER_SCHEMA_VERSION,
        "profile": profile_name,
        "canonical_path": str(canonical_path),
        "git_ref": git_ref,
        "commit_sha": commit_sha,
    }
    marker_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return marker_path


def _verify_workspace_ownership(dest_dir: Path, *, expected_profile: str) -> Dict[str, Any]:
    _validate_not_symlink(dest_dir, "profile workspace")
    if not dest_dir.is_dir():
        raise UnsafeWorkspaceError(f"Refusing non-directory workspace path: {dest_dir}")

    marker_path = dest_dir / WORKSPACE_MARKER_FILENAME
    if marker_path.is_symlink():
        raise UnsafeWorkspaceError(f"Refusing symlink ownership marker: {marker_path}")
    if not marker_path.is_file():
        raise UnsafeWorkspaceError(
            f"Refusing unowned directory (missing {WORKSPACE_MARKER_FILENAME}): {dest_dir}"
        )

    try:
        data = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UnsafeWorkspaceError(
            f"Refusing directory with unreadable ownership marker {marker_path}: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise UnsafeWorkspaceError(f"Refusing directory with invalid ownership marker: {marker_path}")

    if data.get("tool") != WORKSPACE_MARKER_TOOL or data.get("schema_version") != WORKSPACE_MARKER_SCHEMA_VERSION:
        raise UnsafeWorkspaceError(f"Refusing directory with foreign ownership marker in {dest_dir}")

    if data.get("profile") != expected_profile:
        raise UnsafeWorkspaceError(
            f"Refusing directory owned by profile {data.get('profile')!r}, "
            f"expected {expected_profile!r}: {dest_dir}"
        )

    expected_canonical = str(dest_dir.resolve())
    if data.get("canonical_path") != expected_canonical:
        raise UnsafeWorkspaceError(
            f"Refusing directory with mismatched canonical location in marker "
            f"({data.get('canonical_path')!r} != {expected_canonical!r}): {dest_dir}"
        )

    return data


def resolve_git_commit(repo_root: Path, git_ref: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--verify", f"{git_ref}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to resolve git ref {git_ref!r}: {proc.stderr.strip()}")
    return proc.stdout.strip()


def extract_git_archive(
    repo_root: Path,
    git_ref: str,
    dest_dir: Path,
    *,
    profile_name: str,
) -> str:
    """Create or safely replace a disposable directory from `git archive <resolved_sha>`."""
    if not profile_name:
        raise UnsafeWorkspaceError("profile_name must be non-empty")

    _validate_workspace_path(dest_dir.parent, repo_root, "work root")
    resolved_dest = _validate_workspace_path(dest_dir, repo_root, "profile workspace")

    if dest_dir.exists():
        _verify_workspace_ownership(dest_dir, expected_profile=profile_name)

    commit_sha = resolve_git_commit(repo_root, git_ref)
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "archive", "--format=tar", commit_sha],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git archive failed for ref {git_ref!r} ({commit_sha}): {stderr}")

    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    resolved_dest = _validate_workspace_path(dest_dir, repo_root, "profile workspace")

    staging_dir = Path(tempfile.mkdtemp(prefix=f".{dest_dir.name}.staging-", dir=str(dest_dir.parent)))
    backup_dir: Optional[Path] = None
    try:
        with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tar:
            try:
                tar.extractall(path=staging_dir, filter="data")
            except TypeError:
                tar.extractall(path=staging_dir)

        gradlew = staging_dir / "gradlew"
        if gradlew.is_file():
            gradlew.chmod(gradlew.stat().st_mode | 0o111)

        _write_ownership_marker(
            staging_dir,
            profile_name=profile_name,
            canonical_path=resolved_dest,
            git_ref=git_ref,
            commit_sha=commit_sha,
        )

        if dest_dir.is_symlink() or dest_dir.exists():
            _verify_workspace_ownership(dest_dir, expected_profile=profile_name)
            backup_dir = Path(tempfile.mkdtemp(prefix=f".{dest_dir.name}.old-", dir=str(dest_dir.parent)))
            backup_dir.rmdir()
            dest_dir.rename(backup_dir)

        try:
            staging_dir.rename(dest_dir)
        except Exception:
            if backup_dir is not None and backup_dir.exists() and not dest_dir.exists():
                backup_dir.rename(dest_dir)
            raise

        if backup_dir is not None and backup_dir.exists():
            shutil.rmtree(backup_dir)
    except Exception:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise

    return commit_sha


def prepare_workspace(
    *,
    repo_root: Path,
    profile: TargetProfile,
    work_root: Path,
    jdk_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Export git archive for profile, apply checked-anchor instrumentation, write manifest."""
    _validate_workspace_path(work_root, repo_root, "work root")
    dest_dir = work_root / _safe_profile_dirname(profile.name)
    _validate_workspace_path(dest_dir, repo_root, "profile workspace")

    commit_sha = extract_git_archive(
        repo_root,
        profile.git_ref,
        dest_dir,
        profile_name=profile.name,
    )
    inst: InstrumentationResult = apply_instrumentation(dest_dir, profile)

    jdk_home_str: Optional[str] = None
    jdk_error: Optional[str] = None
    try:
        jdk_home_str = str(resolve_jdk_home(profile.jdk_major, override=jdk_override))
    except RuntimeError as exc:
        jdk_error = str(exc)

    manifest = {
        "profile": profile.name,
        "git_ref": profile.git_ref,
        "commit_sha": commit_sha,
        "workspace_dir": str(dest_dir),
        "jdk_major": profile.jdk_major,
        "jdk_home": jdk_home_str,
        "jdk_error": jdk_error,
        "mapping_flavor": profile.mapping_flavor,
        "compile_tasks": list(profile.compile_tasks),
        "run_client_task": profile.run_client_task,
        "probe_rel_path": inst.probe_rel_path,
        "modified_files": list(inst.modified_files),
        "applied_anchors": list(inst.applied_anchors),
    }
    manifest_path = dest_dir / "emi-perf-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def compile_workspace(
    *,
    workspace_dir: Path,
    profile: TargetProfile,
    jdk_home: Path,
    extra_gradle_args: Sequence[str] = (),
) -> Dict[str, Any]:
    """Run Fabric compilation in the prepared disposable workspace with the target JDK."""
    gradlew = workspace_dir / "gradlew"
    if not gradlew.is_file():
        raise FileNotFoundError(f"gradlew not found in {workspace_dir}")

    cmd = [str(gradlew), *profile.compile_tasks, *profile.gradle_args, *extra_gradle_args]
    env = os.environ.copy()
    env["JAVA_HOME"] = str(jdk_home)
    env["PATH"] = f"{jdk_home / 'bin'}{os.pathsep}{env.get('PATH', '')}"

    log_path = workspace_dir / "emi-perf-compile.log"
    started = time.monotonic()
    proc = subprocess.run(
        cmd,
        cwd=str(workspace_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    elapsed_s = round(time.monotonic() - started, 3)
    log_path.write_text(proc.stdout or "", encoding="utf-8")

    return {
        "profile": profile.name,
        "git_ref": profile.git_ref,
        "workspace_dir": str(workspace_dir),
        "jdk_major": profile.jdk_major,
        "jdk_home": str(jdk_home),
        "command": cmd,
        "exit_code": proc.returncode,
        "elapsed_seconds": elapsed_s,
        "log_path": str(log_path),
    }


def _jdk_override_for(args: argparse.Namespace, jdk_major: int) -> Optional[Path]:
    attr = f"jdk_{jdk_major}"
    val = getattr(args, attr, None)
    return Path(val) if val else None


def _select_profiles(names: Optional[Sequence[str]]) -> List[TargetProfile]:
    if not names:
        return [PROFILES[name] for name in DEFAULT_PROFILE_ORDER]
    return [get_profile(name) for name in names]


def _add_common_workspace_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=_repo_root_from_script(),
        help="Path to EMI git repository (read-only via git archive)",
    )
    parser.add_argument(
        "--work-root",
        type=Path,
        default=DEFAULT_WORK_ROOT,
        help=f"Disposable workspace root (default: {DEFAULT_WORK_ROOT})",
    )
    parser.add_argument(
        "--profiles",
        nargs="+",
        choices=DEFAULT_PROFILE_ORDER,
        default=None,
        help="Subset of target profiles (default: all three)",
    )
    parser.add_argument("--jdk-17", type=Path, default=None, help="Explicit JDK 17 home")
    parser.add_argument("--jdk-21", type=Path, default=None, help="Explicit JDK 21 home")
    parser.add_argument("--jdk-25", type=Path, default=None, help="Explicit JDK 25 home")


def cmd_list_profiles(args: argparse.Namespace) -> int:
    rows = []
    for name in DEFAULT_PROFILE_ORDER:
        profile = PROFILES[name]
        try:
            jdk_home = str(resolve_jdk_home(profile.jdk_major, override=_jdk_override_for(args, profile.jdk_major)))
        except RuntimeError as exc:
            jdk_home = f"MISSING ({exc})"
        rows.append(
            {
                **asdict(profile),
                "detected_jdk_home": jdk_home,
            }
        )
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def cmd_prepare(args: argparse.Namespace) -> int:
    selected = _select_profiles(args.profiles)
    results = []
    for profile in selected:
        manifest = prepare_workspace(
            repo_root=args.repo_root,
            profile=profile,
            work_root=args.work_root,
            jdk_override=_jdk_override_for(args, profile.jdk_major),
        )
        results.append(manifest)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def cmd_compile(args: argparse.Namespace) -> int:
    selected = _select_profiles(args.profiles)
    report: List[Dict[str, Any]] = []
    overall_rc = 0
    for profile in selected:
        if not args.skip_prepare:
            manifest = prepare_workspace(
                repo_root=args.repo_root,
                profile=profile,
                work_root=args.work_root,
                jdk_override=_jdk_override_for(args, profile.jdk_major),
            )
            workspace_dir = Path(manifest["workspace_dir"])
        else:
            workspace_dir = args.work_root / _safe_profile_dirname(profile.name)

        jdk_home = resolve_jdk_home(
            profile.jdk_major,
            override=_jdk_override_for(args, profile.jdk_major),
        )
        res = compile_workspace(
            workspace_dir=workspace_dir,
            profile=profile,
            jdk_home=jdk_home,
            extra_gradle_args=args.gradle_arg or (),
        )
        report.append(res)
        if res["exit_code"] != 0:
            overall_rc = res["exit_code"]
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return overall_rc


def cmd_summarize(args: argparse.Namespace) -> int:
    records = load_jsonl_records(args.inputs)
    summary = summarize_records(records)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(format_markdown_summary(summary), encoding="utf-8")
    if args.format == "json":
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(format_markdown_summary(summary))
    return 0


def clean_workspaces(
    *,
    work_root: Path,
    profiles: Sequence[TargetProfile],
    repo_root: Path,
) -> List[Path]:
    """Remove only verified tool-owned per-profile workspaces; never rmtree work_root."""
    _validate_workspace_path(work_root, repo_root, "work root")
    if not work_root.exists():
        return []
    if not work_root.is_dir():
        raise UnsafeWorkspaceError(f"Refusing non-directory work root: {work_root}")

    targets: List[Path] = []
    for profile in profiles:
        dest_dir = work_root / _safe_profile_dirname(profile.name)
        _validate_not_symlink(dest_dir, "profile workspace")
        if not dest_dir.exists():
            continue
        _validate_workspace_path(dest_dir, repo_root, "profile workspace")
        _verify_workspace_ownership(dest_dir, expected_profile=profile.name)
        targets.append(dest_dir)

    removed: List[Path] = []
    for dest_dir in targets:
        shutil.rmtree(dest_dir)
        removed.append(dest_dir)
    return removed


def cmd_clean(args: argparse.Namespace) -> int:
    selected = _select_profiles(args.profiles)
    removed = clean_workspaces(
        work_root=args.work_root,
        profiles=selected,
        repo_root=args.repo_root,
    )
    if removed:
        for path in removed:
            print(f"Removed {path}")
    else:
        print(f"Nothing to remove under {args.work_root}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Isolated EMI performance measurement runner (prepare, compile Fabric, summarize JSONL)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list-profiles", help="Show target profiles and detected JDKs")
    p_list.add_argument("--jdk-17", type=Path, default=None)
    p_list.add_argument("--jdk-21", type=Path, default=None)
    p_list.add_argument("--jdk-25", type=Path, default=None)
    p_list.set_defaults(func=cmd_list_profiles)

    p_prep = sub.add_parser("prepare", help="Prepare disposable git archives and instrument temp Java copies")
    _add_common_workspace_args(p_prep)
    p_prep.set_defaults(func=cmd_prepare)

    p_comp = sub.add_parser("compile", help="Prepare (unless --skip-prepare) and compile Fabric on selected refs")
    _add_common_workspace_args(p_comp)
    p_comp.add_argument("--skip-prepare", action="store_true", help="Reuse existing prepared workspaces")
    p_comp.add_argument("--gradle-arg", action="append", default=[], help="Extra argument forwarded to gradlew")
    p_comp.set_defaults(func=cmd_compile)

    p_sum = sub.add_parser("summarize", help="Summarize JSONL raw records (counts, median, p95)")
    p_sum.add_argument("inputs", nargs="+", type=Path, help="Input JSONL file(s)")
    p_sum.add_argument("--json-out", type=Path, default=None)
    p_sum.add_argument("--md-out", type=Path, default=None)
    p_sum.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_sum.set_defaults(func=cmd_summarize)

    p_clean = sub.add_parser("clean", help="Remove verified tool-owned per-profile workspaces")
    p_clean.add_argument(
        "--repo-root",
        type=Path,
        default=_repo_root_from_script(),
        help="Path to EMI git repository (guarded against deletion)",
    )
    p_clean.add_argument(
        "--work-root",
        type=Path,
        default=DEFAULT_WORK_ROOT,
        help=f"Disposable workspace root (default: {DEFAULT_WORK_ROOT})",
    )
    p_clean.add_argument(
        "--profiles",
        nargs="+",
        choices=DEFAULT_PROFILE_ORDER,
        default=None,
        help="Subset of target profiles to clean (default: all three)",
    )
    p_clean.set_defaults(func=cmd_clean)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except AnchorMismatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
