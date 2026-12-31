#!/usr/bin/env python3
"""Unit tests for branch-local tools/port.py (Java 21 Yarn branch)."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port


def _touch_file(path: Path, content: str = "", executable: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if executable and os.name != "nt":
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _make_fake_jdk(base_dir: Path, name: str, *, windows: bool = False) -> Path:
    jdk_home = base_dir / name
    javac_name = "javac.exe" if windows else "javac"
    _touch_file(jdk_home / "bin" / javac_name, "#!/bin/sh\n", executable=True)
    return jdk_home


def _make_fixture_repo(
    base_dir: Path,
    *,
    versions: tuple[str, ...] = (),
    create_wrappers: bool = True,
) -> Path:
    repo = base_dir / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    if create_wrappers:
        _touch_file(repo / "gradlew", "#!/bin/sh\n", executable=True)
        _touch_file(repo / "gradlew.bat", "@echo off\r\n")

    for version in versions:
        _touch_file(repo / "versions" / f"{version}.properties", f"minecraft_version={version}\n")

    return repo


class FakeProcessRunner:
    """Mock subprocess.run that responds to javac -version and records Gradle invocations."""

    def __init__(
        self,
        javac_outputs: dict[Path, tuple[int, str, str]] | None = None,
        gradle_returncode: int = 0,
        gradle_oserror: OSError | None = None,
    ) -> None:
        self.javac_outputs = {p.resolve(): v for p, v in (javac_outputs or {}).items()}
        self.gradle_returncode = gradle_returncode
        self.gradle_oserror = gradle_oserror
        self.javac_calls: list[list[str]] = []
        self.gradle_calls: list[dict[str, object]] = []

    def __call__(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if len(args) == 2 and args[1] == "-version" and Path(args[0]).name in ("javac", "javac.exe"):
            self.javac_calls.append(list(args))
            key = Path(args[0]).resolve()
            if key not in self.javac_outputs:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="unexpected javac")
            rc, stdout, stderr = self.javac_outputs[key]
            return subprocess.CompletedProcess(args, rc, stdout=stdout, stderr=stderr)

        self.gradle_calls.append(
            {
                "args": list(args),
                "cwd": kwargs.get("cwd"),
                "env": dict(kwargs["env"]) if isinstance(kwargs.get("env"), dict) else None,
            }
        )
        if self.gradle_oserror is not None:
            raise self.gradle_oserror
        return subprocess.CompletedProcess(args, self.gradle_returncode, stdout="", stderr="")


class DiscoveryTests(unittest.TestCase):
    def test_empty_without_versions_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_fixture_repo(Path(tmp))
            self.assertEqual(port.discover_targets(repo), [])

            out = io.StringIO()
            err = io.StringIO()
            rc = port.main(["list", "--json"], repo_root=repo, stdout=out, stderr=err)
            self.assertEqual(rc, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(out.getvalue().strip(), '{"include":[]}')

    def test_discovers_and_sorts_root_versions_ignoring_non_numeric_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_fixture_repo(Path(tmp), versions=("1.21.11", "1.21.4"))
            _touch_file(repo / "versions" / "common.properties", "")
            _touch_file(repo / "versions" / "1.21.5-rc1.properties", "")
            _touch_file(repo / "versions" / "1.21.6.txt", "")
            _touch_file(repo / "versions" / "1.properties", "")
            (repo / "versions" / "1.21.8.properties").mkdir(parents=True)

            targets = port.discover_targets(repo)
            self.assertEqual(
                [(t.version, t.java_major, t.rel_path) for t in targets],
                [
                    ("1.21.4", 21, "."),
                    ("1.21.11", 21, "."),
                ],
            )

    def test_list_cli_plain_and_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_fixture_repo(Path(tmp), versions=("1.21.11", "1.21.4"))

            out = io.StringIO()
            err = io.StringIO()
            rc = port.main(["list"], repo_root=repo, stdout=out, stderr=err)
            self.assertEqual(rc, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(
                out.getvalue().strip().splitlines(),
                [
                    "1.21.4\tjava=21\tpath=.",
                    "1.21.11\tjava=21\tpath=.",
                ],
            )

            out_json = io.StringIO()
            err_json = io.StringIO()
            rc_json = port.main(["list", "--json"], repo_root=repo, stdout=out_json, stderr=err_json)
            self.assertEqual(rc_json, 0)
            self.assertEqual(err_json.getvalue(), "")
            raw = out_json.getvalue().strip()
            self.assertEqual(
                raw,
                '{"include":[{"version":"1.21.4","java":21},{"version":"1.21.11","java":21}]}',
            )
            self.assertEqual(
                json.loads(raw),
                {
                    "include": [
                        {"version": "1.21.4", "java": 21},
                        {"version": "1.21.11", "java": 21},
                    ]
                },
            )

    def test_ignores_symlink_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = _make_fixture_repo(base, versions=("1.21.11",))
            external_profile = _touch_file(base / "external.properties", "minecraft_version=1.21.9\n")
            versions_dir = repo / "versions"
            try:
                os.symlink(external_profile, versions_dir / "1.21.9.properties")
                os.symlink(base / "missing.properties", versions_dir / "1.21.10.properties")
            except OSError as exc:
                if os.name == "nt":
                    self.skipTest(f"symlinks unavailable on Windows: {exc}")
                raise

            targets = port.discover_targets(repo)
            self.assertEqual([(t.version, t.java_major, t.rel_path) for t in targets], [("1.21.11", 21, ".")])


class ValidationAndRefusalTests(unittest.TestCase):
    def test_refuses_unknown_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_fixture_repo(Path(tmp), versions=("1.21.11",))
            out = io.StringIO()
            err = io.StringIO()
            rc = port.main(["build", "1.21.1"], repo_root=repo, env={}, stdout=out, stderr=err)
            self.assertEqual(rc, 1)
            self.assertIn("Unknown target version '1.21.1'", err.getvalue())

    def test_refuses_path_traversal_and_invalid_versions(self) -> None:
        bad_versions = [
            "../1.21.11",
            "..\\1.21.11",
            "1.21.11/../../etc/passwd",
            "..",
            ".",
            "1.21..11",
            "1.21.11-rc1",
            "yarn",
            "1.21.11;echo",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_fixture_repo(Path(tmp), versions=("1.21.11",))
            for bad in bad_versions:
                out = io.StringIO()
                err = io.StringIO()
                rc = port.main(["build", bad], repo_root=repo, env={}, stdout=out, stderr=err)
                self.assertEqual(rc, 1, f"Expected failure for {bad!r}")
                self.assertIn("Invalid target version", err.getvalue(), f"Bad stderr for {bad!r}")

    def test_refuses_arbitrary_gradle_args(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_fixture_repo(Path(tmp), versions=("1.21.11",))
            for extra in (["--stacktrace"], ["clean"], ["-Pfoo=bar"]):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    rc = port.main(["build", "1.21.11", *extra], repo_root=repo, env={})
                self.assertEqual(rc, 2, f"Expected argparse refusal for {extra!r}")


class DispatchTests(unittest.TestCase):
    def test_build_default_both_unix_passes_mc_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = _make_fixture_repo(base, versions=("1.21.11",))
            jdk21 = _make_fake_jdk(base, "jdk21")
            runner = FakeProcessRunner({jdk21 / "bin" / "javac": (0, "javac 21.0.5\n", "")})

            out = io.StringIO()
            err = io.StringIO()
            rc = port.main(
                ["build", "1.21.11"],
                repo_root=repo,
                env={"JAVA21_HOME": str(jdk21)},
                is_windows=False,
                runner=runner,
                stdout=out,
                stderr=err,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(len(runner.gradle_calls), 1)
            call = runner.gradle_calls[0]
            self.assertEqual(
                call["args"],
                ["sh", str(repo.resolve() / "gradlew"), "-PmcTarget=1.21.11", ":fabric:build", ":neoforge:build"],
            )
            self.assertEqual(call["cwd"], str(repo.resolve()))
            self.assertEqual(call["env"]["JAVA_HOME"], str(jdk21))

    def test_build_windows_uses_bat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = _make_fixture_repo(base, versions=("1.21.11",))
            jdk21 = _make_fake_jdk(base, "jdk21", windows=True)
            runner = FakeProcessRunner({jdk21 / "bin" / "javac.exe": (0, "javac 21.0.6\n", "")})

            rc = port.main(
                ["build", "1.21.11", "--loader", "fabric"],
                repo_root=repo,
                env={"JAVA21_HOME": str(jdk21)},
                is_windows=True,
                runner=runner,
                stdout=io.StringIO(),
                stderr=io.StringIO(),
            )
            self.assertEqual(rc, 0)
            self.assertEqual(len(runner.gradle_calls), 1)
            call = runner.gradle_calls[0]
            self.assertEqual(
                call["args"],
                [str(repo.resolve() / "gradlew.bat"), "-PmcTarget=1.21.11", ":fabric:build"],
            )
            self.assertEqual(call["cwd"], str(repo.resolve()))

    def test_dry_run_does_not_invoke_gradle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = _make_fixture_repo(base, versions=("1.21.11",))
            jdk21 = _make_fake_jdk(base, "jdk21")
            runner = FakeProcessRunner({jdk21 / "bin" / "javac": (0, "javac 21\n", "")})

            out = io.StringIO()
            err = io.StringIO()
            rc = port.main(
                ["build", "1.21.11", "--dry-run"],
                repo_root=repo,
                env={"JAVA21_HOME": str(jdk21)},
                is_windows=False,
                runner=runner,
                stdout=out,
                stderr=err,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(len(runner.javac_calls), 1)
            self.assertEqual(len(runner.gradle_calls), 0)
            self.assertIn("-PmcTarget=1.21.11 :fabric:build :neoforge:build", out.getvalue())
            self.assertIn(f"JAVA_HOME={jdk21}", out.getvalue())

    def test_missing_wrapper_fails_before_gradle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = _make_fixture_repo(base, versions=("1.21.11",), create_wrappers=False)
            jdk21 = _make_fake_jdk(base, "jdk21")
            runner = FakeProcessRunner({jdk21 / "bin" / "javac": (0, "javac 21.0.5\n", "")})

            err = io.StringIO()
            rc = port.main(
                ["build", "1.21.11"],
                repo_root=repo,
                env={"JAVA21_HOME": str(jdk21)},
                is_windows=False,
                runner=runner,
                stdout=io.StringIO(),
                stderr=err,
            )
            self.assertEqual(rc, 1)
            self.assertIn("gradlew", err.getvalue())
            self.assertEqual(len(runner.gradle_calls), 0)


class JavaSelectionTests(unittest.TestCase):
    def test_specific_env_takes_precedence_over_java_home_and_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            jdk21 = _make_fake_jdk(base, "jdk21")
            jdk17 = _make_fake_jdk(base, "jdk17")
            jdk_path = _make_fake_jdk(base, "jdk_path")
            runner = FakeProcessRunner(
                {
                    jdk21 / "bin" / "javac": (0, "javac 21.0.5\n", ""),
                    jdk17 / "bin" / "javac": (0, "javac 17.0.10\n", ""),
                    jdk_path / "bin" / "javac": (0, "javac 17.0.10\n", ""),
                }
            )
            selection = port.resolve_java(
                21,
                {
                    "JAVA21_HOME": str(jdk21),
                    "JAVA_HOME": str(jdk17),
                    "PATH": str(jdk_path / "bin"),
                },
                is_windows=False,
                runner=runner,
            )
            self.assertEqual(selection.java_home, jdk21)
            self.assertEqual(selection.source, "JAVA21_HOME")
            self.assertEqual(selection.major, 21)

    def test_wrong_javac_major_is_rejected_before_gradle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = _make_fixture_repo(base, versions=("1.21.11",))
            jdk25 = _make_fake_jdk(base, "jdk25")
            runner = FakeProcessRunner({jdk25 / "bin" / "javac": (0, "javac 25.0.1\n", "")})

            err = io.StringIO()
            rc = port.main(
                ["build", "1.21.11"],
                repo_root=repo,
                env={"JAVA_HOME": str(jdk25)},
                is_windows=False,
                runner=runner,
                stdout=io.StringIO(),
                stderr=err,
            )
            self.assertEqual(rc, 1)
            self.assertIn("Java 21 is required", err.getvalue())
            self.assertIn("provides Java 25", err.getvalue())
            self.assertEqual(len(runner.gradle_calls), 0)

    def test_parse_javac_major_legacy_and_modern(self) -> None:
        self.assertEqual(port.parse_javac_major("javac 1.8.0_402\n"), 8)
        self.assertEqual(port.parse_javac_major("javac 21.0.5\n"), 21)
        self.assertEqual(port.parse_javac_major("javac 25+36-LTS\n"), 25)
        with self.assertRaises(port.PortError):
            port.parse_javac_major("unexpected output")


class ErrorForwardingTests(unittest.TestCase):
    def test_gradle_nonzero_exit_code_is_forwarded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = _make_fixture_repo(base, versions=("1.21.11",))
            jdk21 = _make_fake_jdk(base, "jdk21")
            runner = FakeProcessRunner(
                {jdk21 / "bin" / "javac": (0, "javac 21.0.5\n", "")},
                gradle_returncode=42,
            )

            rc = port.main(
                ["build", "1.21.11"],
                repo_root=repo,
                env={"JAVA21_HOME": str(jdk21)},
                is_windows=False,
                runner=runner,
                stdout=io.StringIO(),
                stderr=io.StringIO(),
            )
            self.assertEqual(rc, 42)
            self.assertEqual(len(runner.gradle_calls), 1)

    def test_gradle_oserror_returns_nonzero_with_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = _make_fixture_repo(base, versions=("1.21.11",))
            jdk21 = _make_fake_jdk(base, "jdk21")
            runner = FakeProcessRunner(
                {jdk21 / "bin" / "javac": (0, "javac 21.0.5\n", "")},
                gradle_oserror=OSError("spawn failed"),
            )

            err = io.StringIO()
            rc = port.main(
                ["build", "1.21.11"],
                repo_root=repo,
                env={"JAVA21_HOME": str(jdk21)},
                is_windows=False,
                runner=runner,
                stdout=io.StringIO(),
                stderr=err,
            )
            self.assertEqual(rc, 1)
            self.assertIn("spawn failed", err.getvalue())


if __name__ == "__main__":
    unittest.main()
