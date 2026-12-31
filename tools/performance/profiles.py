"""Target profiles and JDK discovery for isolated EMI performance measurement."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


@dataclass(frozen=True)
class TargetProfile:
    """Build and instrumentation profile for a specific EMI git ref."""

    name: str
    git_ref: str
    jdk_major: int
    mapping_flavor: str
    compile_tasks: Tuple[str, ...]
    run_client_task: str
    gradle_args: Tuple[str, ...] = ("--no-daemon",)
    anchor_variant: str = "legacy_yarn"
    notes: str = ""


PROFILES: Dict[str, TargetProfile] = {
    "1.1.24+1.20.1": TargetProfile(
        name="1.1.24+1.20.1",
        git_ref="1.1.24+1.20.1",
        jdk_major=17,
        mapping_flavor="yarn",
        compile_tasks=(":xplat:compileJava", ":fabric:compileJava"),
        run_client_task=":fabric:runClient",
        anchor_variant="legacy_yarn",
        notes="EMI 1.1.24 on Minecraft 1.20.1 (Fabric, JDK 17, Yarn)",
    ),
    "1.21.11": TargetProfile(
        name="1.21.11",
        git_ref="1.21.11",
        jdk_major=21,
        mapping_flavor="yarn",
        compile_tasks=(":xplat:compileJava", ":fabric:compileJava"),
        run_client_task=":fabric:runClient",
        anchor_variant="mc_1_21_11_yarn",
        notes="EMI on Minecraft 1.21.11 (Fabric, JDK 21, Yarn)",
    ),
    "26.4": TargetProfile(
        name="26.4",
        git_ref="26.4",
        jdk_major=25,
        mapping_flavor="mojmap",
        compile_tasks=(":xplat:compileJava", ":fabric:compileJava"),
        run_client_task=":fabric:runClient",
        anchor_variant="mc_26_4_mojmap",
        notes="EMI on Minecraft 26.4 (Fabric, JDK 25, Mojmap / loom-no-remap)",
    ),
}

DEFAULT_PROFILE_ORDER: Tuple[str, ...] = ("1.1.24+1.20.1", "1.21.11", "26.4")


def get_profile(name: str) -> TargetProfile:
    if name not in PROFILES:
        valid = ", ".join(DEFAULT_PROFILE_ORDER)
        raise KeyError(f"Unknown profile {name!r}. Valid profiles: {valid}")
    return PROFILES[name]


def _parse_java_major_from_release(jdk_home: Path) -> Optional[int]:
    release_file = jdk_home / "release"
    if not release_file.is_file():
        return None
    try:
        text = release_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = re.search(r'^JAVA_VERSION="(\d+)(?:\.(\d+))?', text, re.MULTILINE)
    if not match:
        return None
    major = int(match.group(1))
    if major == 1 and match.group(2):
        return int(match.group(2))
    return major


def _parse_java_major_from_binary(jdk_home: Path) -> Optional[int]:
    java_bin = jdk_home / "bin" / "java"
    if not java_bin.is_file():
        return None
    try:
        proc = subprocess.run(
            [str(java_bin), "-version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = (proc.stderr or "") + "\n" + (proc.stdout or "")
    match = re.search(r'version "(\d+)(?:\.(\d+))?', output)
    if not match:
        return None
    major = int(match.group(1))
    if major == 1 and match.group(2):
        return int(match.group(2))
    return major


def detect_jdk_major(jdk_home: Path) -> Optional[int]:
    """Return the JDK major version for jdk_home, or None if invalid."""
    if not (jdk_home / "bin" / "javac").is_file():
        return None
    major = _parse_java_major_from_release(jdk_home)
    if major is not None:
        return major
    return _parse_java_major_from_binary(jdk_home)


def _candidate_jdk_dirs(extra_search_dirs: Iterable[Path] = ()) -> List[Path]:
    candidates: List[Path] = []
    seen: set[Path] = set()

    def add_dir(p: Path) -> None:
        try:
            resolved = p.resolve()
        except OSError:
            return
        if resolved not in seen and resolved.is_dir():
            seen.add(resolved)
            candidates.append(resolved)

    home = Path.home()
    roots = [
        *extra_search_dirs,
        home / ".gradle" / "jdks",
        home / ".jdks",
        Path("/usr/lib/jvm"),
        Path("/opt"),
        home / ".sdkman" / "candidates" / "java",
    ]
    java_home_env = os.environ.get("JAVA_HOME")
    if java_home_env:
        add_dir(Path(java_home_env))

    for root in roots:
        if not root.is_dir():
            continue
        if (root / "bin" / "javac").is_file():
            add_dir(root)
            continue
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir():
                continue
            if (child / "bin" / "javac").is_file():
                add_dir(child)
            elif (child / "Contents" / "Home" / "bin" / "javac").is_file():
                add_dir(child / "Contents" / "Home")
    return candidates


def resolve_jdk_home(
    jdk_major: int,
    override: Optional[Path] = None,
    extra_search_dirs: Iterable[Path] = (),
) -> Path:
    """Resolve a JDK installation matching jdk_major.

    Resolution order:
    1. Explicit override path (e.g. CLI --jdk-17 / --jdk-21 / --jdk-25)
    2. Environment variable EMI_PERF_JDK_<major>
    3. Auto-discovery across ~/.gradle/jdks, ~/.jdks, /usr/lib/jvm, JAVA_HOME, etc.
    """
    if override is not None:
        detected = detect_jdk_major(override)
        if detected != jdk_major:
            raise RuntimeError(
                f"Explicit JDK override {override} has major version {detected}, expected JDK {jdk_major}"
            )
        return override.resolve()

    env_key = f"EMI_PERF_JDK_{jdk_major}"
    env_val = os.environ.get(env_key)
    if env_val:
        env_path = Path(env_val)
        detected = detect_jdk_major(env_path)
        if detected != jdk_major:
            raise RuntimeError(
                f"Environment variable {env_key}={env_val} has major version {detected}, expected JDK {jdk_major}"
            )
        return env_path.resolve()

    for candidate in _candidate_jdk_dirs(extra_search_dirs):
        if detect_jdk_major(candidate) == jdk_major:
            return candidate

    raise RuntimeError(
        f"Could not locate JDK {jdk_major}. Set {env_key}=/path/to/jdk-{jdk_major} "
        f"or pass --jdk-{jdk_major} /path/to/jdk-{jdk_major}."
    )
