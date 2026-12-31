#!/usr/bin/env python3
"""Cross-platform CLI dispatcher for branch-local EMI Gradle builds."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Callable, Mapping, Sequence


REQUIRED_JAVA_MAJOR = 21
LOADER_TASKS: dict[str, tuple[str, ...]] = {
    "fabric": (":fabric:build",),
    "neoforge": (":neoforge:build",),
    "both": (":fabric:build", ":neoforge:build"),
}

VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)+$")
JAVAC_VERSION_RE = re.compile(r"(?m)^javac\s+(?:1\.)?([0-9]+)\b")


class PortError(Exception):
    """Domain error raised for invalid configuration, targets, or Java setup."""


@dataclass(frozen=True)
class Target:
    """A discoverable branch-local Minecraft build target."""

    version: str
    java_major: int
    build_root: Path
    rel_path: str


@dataclass(frozen=True)
class JavaSelection:
    """Resolved JDK home and verified javac executable."""

    java_home: Path
    javac_path: Path
    major: int
    source: str


@dataclass(frozen=True)
class BuildPlan:
    """Fully validated Gradle build invocation plan."""

    target: Target
    loader: str
    command: tuple[str, ...]
    cwd: Path
    java: JavaSelection
    env: dict[str, str]


ProcessRunner = Callable[..., subprocess.CompletedProcess[str]]


def default_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def is_windows_platform(is_windows: bool | None = None) -> bool:
    if is_windows is None:
        return os.name == "nt"
    return is_windows


def version_sort_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def validate_version_input(version: str) -> str:
    if (
        not version
        or "/" in version
        or "\\" in version
        or ".." in version
        or not VERSION_RE.fullmatch(version)
    ):
        raise PortError(
            f"Invalid target version {version!r}: expected numeric dotted version (e.g. '1.21.11')."
        )
    return version


def discover_targets(repo_root: Path) -> list[Target]:
    root = repo_root.resolve()
    versions_dir = root / "versions"
    if not versions_dir.is_dir():
        return []

    targets: dict[str, Target] = {}
    for entry in sorted(versions_dir.iterdir(), key=lambda p: p.name):
        if entry.is_symlink() or not entry.is_file() or entry.suffix != ".properties":
            continue
        version = entry.stem
        if not VERSION_RE.fullmatch(version):
            continue
        targets[version] = Target(
            version=version,
            java_major=REQUIRED_JAVA_MAJOR,
            build_root=root,
            rel_path=".",
        )

    return sorted(targets.values(), key=lambda t: version_sort_key(t.version))


def parse_javac_major(output: str) -> int:
    match = JAVAC_VERSION_RE.search(output)
    if not match:
        raise PortError(f"Unable to parse javac major version from output: {output.strip()!r}")
    return int(match.group(1))


def _find_javac_on_path(path_value: str, windows: bool) -> Path | None:
    if not path_value:
        return None
    javac_name = "javac.exe" if windows else "javac"
    sep = ";" if windows else ":"
    for raw_entry in path_value.split(sep):
        entry = raw_entry.strip().strip('"')
        if not entry:
            continue
        candidate = Path(entry) / javac_name
        if candidate.is_file():
            if windows or os.name == "nt" or os.access(candidate, os.X_OK):
                return candidate
    return None


def _derive_java_home_from_javac(javac_path: Path) -> Path:
    resolved = javac_path.resolve()
    if resolved.parent.name.lower() == "bin":
        return resolved.parent.parent
    return resolved.parent


def resolve_java(
    required_major: int,
    env: Mapping[str, str],
    *,
    is_windows: bool | None = None,
    runner: ProcessRunner = subprocess.run,
) -> JavaSelection:
    windows = is_windows_platform(is_windows)
    javac_name = "javac.exe" if windows else "javac"
    specific_var = f"JAVA{required_major}_HOME"

    java_home: Path | None = None
    javac_path: Path | None = None
    source: str | None = None

    specific_home = env.get(specific_var, "").strip()
    generic_home = env.get("JAVA_HOME", "").strip()

    if specific_home:
        java_home = Path(specific_home)
        javac_path = java_home / "bin" / javac_name
        source = specific_var
    elif generic_home:
        java_home = Path(generic_home)
        javac_path = java_home / "bin" / javac_name
        source = "JAVA_HOME"
    else:
        found_javac = _find_javac_on_path(env.get("PATH", ""), windows)
        if found_javac is not None:
            javac_path = found_javac
            java_home = _derive_java_home_from_javac(found_javac)
            source = "PATH"

    if java_home is None or javac_path is None or source is None:
        raise PortError(
            f"Java {required_major} is required, but neither {specific_var}, JAVA_HOME, nor '{javac_name}' on PATH was found."
        )

    if not javac_path.is_file():
        raise PortError(
            f"Selected {source}={java_home} does not contain '{javac_name}' at '{javac_path}'."
        )

    try:
        result = runner(
            [str(javac_path), "-version"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise PortError(f"Failed to execute '{javac_path} -version' (from {source}): {exc}") from exc

    combined_output = "\n".join(part for part in (result.stdout, result.stderr) if part)
    if result.returncode != 0:
        detail = combined_output.strip() or f"exit code {result.returncode}"
        raise PortError(
            f"'{javac_path} -version' (from {source}) failed with exit code {result.returncode}: {detail}"
        )

    actual_major = parse_javac_major(combined_output)
    if actual_major != required_major:
        raise PortError(
            f"Java {required_major} is required, but {source} ('{java_home}') provides Java {actual_major}."
        )

    return JavaSelection(
        java_home=java_home,
        javac_path=javac_path,
        major=actual_major,
        source=source,
    )


def build_gradle_plan(
    version: str,
    loader: str,
    repo_root: Path,
    env: Mapping[str, str],
    *,
    is_windows: bool | None = None,
    runner: ProcessRunner = subprocess.run,
) -> BuildPlan:
    validated_version = validate_version_input(version)
    if loader not in LOADER_TASKS:
        raise PortError(f"Invalid loader {loader!r}: expected one of {', '.join(LOADER_TASKS)}.")

    targets = discover_targets(repo_root)
    target_map = {t.version: t for t in targets}
    if validated_version not in target_map:
        available = ", ".join(t.version for t in targets) or "(none)"
        raise PortError(
            f"Unknown target version {validated_version!r}. Available targets: {available}."
        )
    target = target_map[validated_version]

    windows = is_windows_platform(is_windows)
    wrapper_name = "gradlew.bat" if windows else "gradlew"
    wrapper_path = target.build_root / wrapper_name
    if not wrapper_path.is_file():
        raise PortError(
            f"Gradle wrapper '{wrapper_name}' not found in build root '{target.build_root}'."
        )

    java = resolve_java(
        target.java_major,
        env,
        is_windows=windows,
        runner=runner,
    )

    gradle_args = [f"-PmcTarget={target.version}", *LOADER_TASKS[loader]]
    if windows:
        command = (str(wrapper_path), *gradle_args)
    else:
        command = ("sh", str(wrapper_path), *gradle_args)

    child_env = dict(env)
    child_env["JAVA_HOME"] = str(java.java_home)
    sep = ";" if windows else ":"
    java_bin = str(java.java_home / "bin")
    existing_path = child_env.get("PATH", "")
    child_env["PATH"] = f"{java_bin}{sep}{existing_path}" if existing_path else java_bin

    return BuildPlan(
        target=target,
        loader=loader,
        command=command,
        cwd=target.build_root,
        java=java,
        env=child_env,
    )


def format_target_list(targets: Sequence[Target]) -> str:
    lines = []
    for target in targets:
        lines.append(f"{target.version}\tjava={target.java_major}\tpath={target.rel_path}")
    return "\n".join(lines)


def format_target_matrix_json(targets: Sequence[Target]) -> str:
    payload = {
        "include": [
            {"version": target.version, "java": target.java_major}
            for target in targets
        ]
    }
    return json.dumps(payload, separators=(",", ":"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="port.py",
        description="Cross-platform Gradle build dispatcher for branch-local EMI targets.",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    list_parser_cmd = subparsers.add_parser(
        "list",
        help="List discovered branch-local Minecraft targets with Java major version and root path.",
    )
    list_parser_cmd.add_argument(
        "--json",
        action="store_true",
        help="Output targets as a compact JSON GitHub Actions matrix object.",
    )

    build_parser_cmd = subparsers.add_parser(
        "build",
        help="Build a discovered Minecraft target using the root Gradle wrapper.",
    )
    build_parser_cmd.add_argument(
        "version",
        help="Numeric dotted Minecraft target version (e.g. 1.21.11).",
    )
    build_parser_cmd.add_argument(
        "--loader",
        choices=("fabric", "neoforge", "both"),
        default="both",
        help="Loader subproject(s) to build (default: both).",
    )
    build_parser_cmd.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the resolved build command, cwd, and JAVA_HOME without executing Gradle.",
    )

    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    repo_root: Path | None = None,
    env: Mapping[str, str] | None = None,
    is_windows: bool | None = None,
    runner: ProcessRunner = subprocess.run,
    stdout=None,
    stderr=None,
) -> int:
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    root = default_repo_root() if repo_root is None else repo_root
    environ = os.environ if env is None else env

    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2

    try:
        if args.subcommand == "list":
            targets = discover_targets(root)
            if args.json:
                print(format_target_matrix_json(targets), file=out)
            else:
                formatted = format_target_list(targets)
                if formatted:
                    print(formatted, file=out)
            return 0

        if args.subcommand == "build":
            plan = build_gradle_plan(
                args.version,
                args.loader,
                root,
                environ,
                is_windows=is_windows,
                runner=runner,
            )
            if args.dry_run:
                print(f"target={plan.target.version}", file=out)
                print(f"cwd={plan.cwd}", file=out)
                print(f"JAVA_HOME={plan.java.java_home}", file=out)
                print(f"command={' '.join(plan.command)}", file=out)
                return 0

            try:
                completed = runner(
                    list(plan.command),
                    cwd=str(plan.cwd),
                    env=plan.env,
                    check=False,
                )
            except OSError as exc:
                print(f"error: failed to launch Gradle wrapper: {exc}", file=err)
                return 1
            return int(completed.returncode)

        raise PortError(f"Unsupported subcommand: {args.subcommand!r}")
    except PortError as exc:
        print(f"error: {exc}", file=err)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
