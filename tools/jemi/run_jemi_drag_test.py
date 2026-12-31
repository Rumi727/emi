#!/usr/bin/env python3
"""
Portable Fabric 26.4 real JEMI ghost-ingredient drag-and-drop integration test runner.

Creates an isolated fresh snapshot of the current git working tree (tracked + untracked
non-ignored files) in a unique temporary directory, injects JemiGhostDragFixturePlugin
exclusively into that temporary snapshot, installs explicitly supplied JEI, mezz_config,
and JEP Fabric jars into the isolated run/mods directory, runs Fabric runClient + the
XTest input driver inside headless gamescope, separates compositor exit from driver exit,
and enforces:
  - Positive JEP recipe index (totalRecipes > 0, jepCategories > 0, jepRecipes > 0)
  - Drag-and-drop onto slot2: single acceptance on handler-2/slot2, both handlers start
    once and complete once
  - Drag-and-cancel via Escape: zero acceptances, both handlers start once and complete once

Never modifies repository sources and never touches user Minecraft settings, credentials,
or worlds.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_REPO_DIR = SCRIPT_DIR.parents[1]
FIXTURE_SOURCE = SCRIPT_DIR / "fixture" / "JemiGhostDragFixturePlugin.java"
DRIVER_SCRIPT = SCRIPT_DIR / "drive_jemi_drag_test.py"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from jemi_log_parser import evaluate_session_outcome, validate_run_result

FIXTURE_CLASS_FQN = "dev.emi.emi.jemi.test.JemiGhostDragFixturePlugin"

ISOLATED_OPTIONS_TXT = "\n".join(
    [
        "fullscreen:false",
        "guiScale:2",
        "pauseOnLostFocus:false",
        "overrideWidth:0",
        "overrideHeight:0",
        "tutorialStep:none",
        "onboardAccessibility:false",
    ]
) + "\n"


def log_step(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def read_default_mc_target(repo_dir: Path) -> str:
    props = repo_dir / "gradle.properties"
    if props.is_file():
        for raw in props.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith("default_mc_target="):
                val = line.split("=", 1)[1].strip()
                if val:
                    return val
    raise RuntimeError(f"Could not determine default_mc_target from {props}")


def validate_mc_target(repo_dir: Path, mc_target: str) -> None:
    profile = repo_dir / "versions" / f"{mc_target}.properties"
    if not profile.is_file():
        available = sorted(p.stem for p in (repo_dir / "versions").glob("*.properties"))
        raise RuntimeError(
            f"Unsupported mcTarget '{mc_target}' (missing {profile}). "
            f"Available targets: {', '.join(available)}"
        )
    content = profile.read_text(encoding="utf-8")
    if "fabric_loader_version=" not in content:
        raise RuntimeError(f"Target '{mc_target}' ({profile}) does not define fabric_loader_version.")


def resolve_java25_home(cli_java_home: str | None) -> tuple[Path, str]:
    candidates: list[tuple[str, str]] = []
    if cli_java_home:
        candidates.append(("--java-home", cli_java_home))
    if os.environ.get("JAVA25_HOME"):
        candidates.append(("JAVA25_HOME", os.environ["JAVA25_HOME"]))
    if os.environ.get("JAVA_HOME"):
        candidates.append(("JAVA_HOME", os.environ["JAVA_HOME"]))

    if not candidates:
        raise RuntimeError(
            "JDK 25 is required. Set JAVA25_HOME or JAVA_HOME (or pass --java-home) "
            "to a valid JDK 25 installation."
        )

    errors: list[str] = []
    for source, raw_path in candidates:
        java_home = Path(raw_path).expanduser().resolve()
        java_bin = java_home / "bin" / ("java.exe" if os.name == "nt" else "java")
        if not java_bin.is_file():
            errors.append(f"{source}={raw_path} (missing {java_bin})")
            continue
        res = subprocess.run([str(java_bin), "-version"], capture_output=True, text=True)
        ver_out = (res.stderr or "") + "\n" + (res.stdout or "")
        m = re.search(r'version "(\d+)(?:\.(\d+))?', ver_out)
        if not m:
            errors.append(f"{source}={raw_path} (unable to parse java -version output)")
            continue
        major = int(m.group(1))
        if major != 25:
            errors.append(f"{source}={raw_path} (found Java {major}, require Java 25)")
            continue
        first_line = next((l.strip() for l in ver_out.splitlines() if l.strip()), "Java 25")
        return java_home, f"{source}: {first_line}"

    raise RuntimeError(
        "No valid JDK 25 found. Checked: " + "; ".join(errors) + ". "
        "Set JAVA25_HOME or JAVA_HOME (or pass --java-home) to a JDK 25 installation."
    )


def build_java_env(java_home: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["JAVA_HOME"] = str(java_home)
    env["PATH"] = f"{java_home / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    if extra:
        env.update(extra)
    return env


def validate_jar_arg(raw_path: str, label: str) -> Path:
    jar_path = Path(raw_path).expanduser().resolve()
    if not jar_path.is_file():
        raise RuntimeError(f"{label} jar not found or not a regular file: {jar_path}")
    if jar_path.suffix.lower() != ".jar":
        raise RuntimeError(f"{label} path must be a .jar file: {jar_path}")
    return jar_path


def validate_explicit_jars(jei_jar: str, mezz_config_jar: str, jep_jar: str) -> dict[str, Path]:
    resolved = {
        "jei": validate_jar_arg(jei_jar, "--jei-jar"),
        "mezz_config": validate_jar_arg(mezz_config_jar, "--mezz-config-jar"),
        "jep": validate_jar_arg(jep_jar, "--jep-jar"),
    }
    if len(set(resolved.values())) != 3:
        raise RuntimeError("--jei-jar, --mezz-config-jar, and --jep-jar must refer to three distinct jar files")
    return resolved


def list_repo_source_files(repo_dir: Path) -> list[str]:
    res = subprocess.run(
        ["git", "-C", str(repo_dir), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        capture_output=True,
        check=True,
    )
    rel_paths: list[str] = []
    for entry in res.stdout.split(b"\x00"):
        if not entry:
            continue
        rel = entry.decode("utf-8", errors="surrogateescape")
        src = repo_dir / rel
        if os.path.lexists(src):
            rel_paths.append(rel)
    return rel_paths


def copy_repo_snapshot(repo_dir: Path, rel_paths: list[str], dest_dir: Path) -> int:
    dest_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for rel in rel_paths:
        src = repo_dir / rel
        dst = dest_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if os.path.islink(src):
            os.symlink(os.readlink(src), dst)
            copied += 1
        elif src.is_file():
            shutil.copy2(src, dst)
            copied += 1
    return copied


def inject_fixture_plugin(snapshot_repo: Path) -> None:
    if not FIXTURE_SOURCE.is_file():
        raise RuntimeError(f"Missing fixture plugin template: {FIXTURE_SOURCE}")

    # 1) Copy JemiGhostDragFixturePlugin.java into temporary fabric sources
    fixture_dst = (
        snapshot_repo
        / "fabric"
        / "src"
        / "main"
        / "java"
        / "dev"
        / "emi"
        / "emi"
        / "jemi"
        / "test"
        / "JemiGhostDragFixturePlugin.java"
    )
    fixture_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(FIXTURE_SOURCE, fixture_dst)

    # 2) Register fixture plugin in temporary xplat/src/main/resources/fabric.mod.json
    mod_json_path = snapshot_repo / "xplat" / "src" / "main" / "resources" / "fabric.mod.json"
    if not mod_json_path.is_file():
        raise RuntimeError(f"Missing fabric.mod.json in snapshot: {mod_json_path}")
    mod_data = json.loads(mod_json_path.read_text(encoding="utf-8"))
    entrypoints = mod_data.get("entrypoints")
    if not isinstance(entrypoints, dict) or not isinstance(entrypoints.get("jei_mod_plugin"), list):
        raise RuntimeError(f"Unexpected entrypoints.jei_mod_plugin structure in {mod_json_path}")
    jei_plugins = entrypoints["jei_mod_plugin"]
    if FIXTURE_CLASS_FQN not in jei_plugins:
        jei_plugins.append(FIXTURE_CLASS_FQN)
    mod_json_path.write_text(json.dumps(mod_data, indent=2) + "\n", encoding="utf-8")

    # 3) Wire read-only tick telemetry in temporary EmiClientFabric.java using checked anchors
    client_fabric_path = (
        snapshot_repo
        / "fabric"
        / "src"
        / "main"
        / "java"
        / "dev"
        / "emi"
        / "emi"
        / "platform"
        / "fabric"
        / "EmiClientFabric.java"
    )
    if not client_fabric_path.is_file():
        raise RuntimeError(f"Missing EmiClientFabric.java in snapshot: {client_fabric_path}")
    text = client_fabric_path.read_text(encoding="utf-8")

    import_anchor = (
        "import dev.emi.emi.runtime.EmiReloadManager;\n"
        "import net.fabricmc.api.ClientModInitializer;\n"
    )
    import_replacement = (
        "import dev.emi.emi.runtime.EmiReloadManager;\n"
        f"import {FIXTURE_CLASS_FQN};\n"
        "import net.fabricmc.api.ClientModInitializer;\n"
        "import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;\n"
    )
    if text.count(import_anchor) != 1:
        raise RuntimeError("Failed to match unique import anchor in temporary EmiClientFabric.java")
    text = text.replace(import_anchor, import_replacement, 1)

    disconnect_anchor = (
        "\t\tClientPlayConnectionEvents.DISCONNECT.register((handler, client) -> {\n"
        "\t\t\tRECIPE_SYNC_BOUNDARY.onDisconnect();\n"
        "\t\t\tEmiAgnosFabric.setReceivedRecipeMap(null);\n"
        "\t\t\tEmiClientRecipeFallback.reset();\n"
        "\t\t});\n"
    )
    disconnect_replacement = (
        disconnect_anchor
        + "\n\t\tClientTickEvents.END_CLIENT_TICK.register(JemiGhostDragFixturePlugin::onClientTick);\n"
    )
    if text.count(disconnect_anchor) != 1:
        raise RuntimeError("Failed to match unique disconnect anchor in temporary EmiClientFabric.java")
    text = text.replace(disconnect_anchor, disconnect_replacement, 1)
    client_fabric_path.write_text(text, encoding="utf-8")


def prepare_isolated_run_dir(snapshot_repo: Path, jars: dict[str, Path]) -> Path:
    run_dir = snapshot_repo / "fabric" / "run"
    mods_dir = run_dir / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    for jar_path in jars.values():
        shutil.copy2(jar_path, mods_dir / jar_path.name)
    (run_dir / "options.txt").write_text(ISOLATED_OPTIONS_TXT, encoding="utf-8")
    return run_dir


def gradle_cmd(project_dir: Path, mc_target: str, task: str) -> list[str]:
    gradlew = str(project_dir / ("gradlew.bat" if os.name == "nt" else "gradlew"))
    return [gradlew, f"-PmcTarget={mc_target}", task, "--no-daemon", "--console=plain"]


def kill_pg_safe(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name != "nt":
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        try:
            if os.name != "nt":
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass


def run_compile(
    snapshot_repo: Path,
    mc_target: str,
    java_home: Path,
    log_path: Path,
) -> int:
    log_step(f"Compiling temporary Fabric snapshot (:fabric:compileJava -PmcTarget={mc_target})")
    cmd = gradle_cmd(snapshot_repo, mc_target, ":fabric:compileJava")
    with log_path.open("w", encoding="utf-8") as log_f:
        proc = subprocess.Popen(
            cmd,
            cwd=str(snapshot_repo),
            env=build_java_env(java_home),
            stdin=subprocess.DEVNULL,
            stdout=log_f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            rc = proc.wait()
        except BaseException:
            kill_pg_safe(proc)
            raise
    if rc != 0:
        raise RuntimeError(f"Temporary snapshot compile failed with exit code {rc}. See {log_path}")
    log_step("Temporary Fabric snapshot compiled successfully (exit 0)")
    return rc


def run_inner_gamescope_session(
    run_root: Path,
    mc_target: str,
    timeout_scale: float,
) -> int:
    """
    Executed inside headless gamescope. Launches Fabric runClient, runs the XTest driver,
    persists driver_status.json before terminating the client process tree, and exits
    with the driver's exit code.
    """
    logs_dir = run_root / "logs"
    shots_dir = run_root / "screenshots"
    logs_dir.mkdir(parents=True, exist_ok=True)
    shots_dir.mkdir(parents=True, exist_ok=True)

    runner_log = logs_dir / "runner.log"
    client_log = logs_dir / "client.log"
    driver_result_path = run_root / "driver_result.json"
    driver_status_path = run_root / "driver_status.json"
    snapshot_repo = run_root / "repo"

    def write_runner_log(line: str) -> None:
        with runner_log.open("a", encoding="utf-8") as rf:
            rf.write(line + "\n")

    runner_log.write_text(
        f"[runner] Inside gamescope DISPLAY={os.environ.get('DISPLAY', 'unset')}\n",
        encoding="utf-8",
    )

    client_proc: subprocess.Popen | None = None
    driver_rc = 1
    client_terminated = False
    try:
        with client_log.open("w", encoding="utf-8") as cf:
            client_proc = subprocess.Popen(
                gradle_cmd(snapshot_repo, mc_target, ":fabric:runClient"),
                cwd=str(snapshot_repo),
                env=os.environ.copy(),
                stdin=subprocess.DEVNULL,
                stdout=cf,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            write_runner_log(f"[runner] Started gradle runClient pid={client_proc.pid}")

            driver_cmd = [
                sys.executable,
                str(DRIVER_SCRIPT),
                "--work-dir",
                str(run_root),
                "--client-pid",
                str(client_proc.pid),
                "--log-path",
                str(client_log),
                "--mc-screenshots-dir",
                str(snapshot_repo / "fabric" / "run" / "screenshots"),
                "--screenshots-dir",
                str(shots_dir),
                "--result-json",
                str(driver_result_path),
                "--timeout-scale",
                str(timeout_scale),
            ]
            with runner_log.open("a", encoding="utf-8") as rf:
                driver_res = subprocess.run(
                    driver_cmd,
                    cwd=str(run_root),
                    env=os.environ.copy(),
                    stdin=subprocess.DEVNULL,
                    stdout=rf,
                    stderr=subprocess.STDOUT,
                )
            driver_rc = int(driver_res.returncode)
            write_runner_log(f"[runner] Driver exited with rc={driver_rc}")
    finally:
        if client_proc is not None:
            kill_pg_safe(client_proc)
            client_terminated = client_proc.poll() is not None
        status_payload = {
            "driver_exit_code": driver_rc,
            "client_terminated": client_terminated,
            "driver_result_path": str(driver_result_path),
            "display": os.environ.get("DISPLAY"),
        }
        driver_status_path.write_text(json.dumps(status_payload, indent=2) + "\n", encoding="utf-8")
        write_runner_log(
            f"[runner] Client terminated={client_terminated}, exiting gamescope child with {driver_rc}"
        )

    return driver_rc


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Portable Fabric 26.4 real JEMI ghost-ingredient drag integration test runner."
    )
    parser.add_argument("--jei-jar", help="Path to JEI Fabric jar (required unless --inner-session)")
    parser.add_argument(
        "--mezz-config-jar",
        help="Path to mezz_config Fabric jar (required unless --inner-session)",
    )
    parser.add_argument(
        "--jep-jar",
        help="Path to Just Enough Professions Fabric jar (required unless --inner-session)",
    )
    parser.add_argument(
        "--mc-target",
        default=None,
        help="Minecraft target version matching versions/<target>.properties (default: default_mc_target from gradle.properties)",
    )
    parser.add_argument(
        "--java-home",
        default=None,
        help="Path to JDK 25 installation (default: JAVA25_HOME or JAVA_HOME)",
    )
    parser.add_argument(
        "--work-dir",
        default=None,
        help="Parent directory where a unique temporary run directory will be created (default: OS temp dir)",
    )
    parser.add_argument(
        "--timeout-scale",
        type=float,
        default=1.0,
        help="Multiplier for driver step timeouts (default: 1.0)",
    )
    parser.add_argument(
        "--cleanup-repo",
        action="store_true",
        help="Remove temporary snapshot repo after the run while keeping logs, screenshots, and JSON summaries",
    )
    parser.add_argument(
        "--cleanup-all",
        action="store_true",
        help="Remove the entire temporary run directory when the test passes",
    )
    # Internal entrypoint used inside headless gamescope
    parser.add_argument("--inner-session", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--run-root", default=None, help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])

    if args.inner_session:
        if not args.run_root or not args.mc_target:
            raise RuntimeError("--inner-session requires --run-root and --mc-target")
        return run_inner_gamescope_session(
            run_root=Path(args.run_root).resolve(),
            mc_target=args.mc_target,
            timeout_scale=args.timeout_scale,
        )

    if not args.jei_jar or not args.mezz_config_jar or not args.jep_jar:
        raise SystemExit(
            "ERROR: --jei-jar, --mezz-config-jar, and --jep-jar are all required explicit arguments."
        )

    if not shutil.which("gamescope"):
        raise RuntimeError("'gamescope' was not found in PATH; headless gamescope is required.")

    repo_dir = DEFAULT_REPO_DIR
    mc_target = args.mc_target or read_default_mc_target(repo_dir)
    validate_mc_target(repo_dir, mc_target)
    java_home, java_desc = resolve_java25_home(args.java_home)
    jars = validate_explicit_jars(args.jei_jar, args.mezz_config_jar, args.jep_jar)

    parent_dir = Path(args.work_dir).expanduser().resolve() if args.work_dir else None
    if parent_dir is not None:
        parent_dir.mkdir(parents=True, exist_ok=True)
    run_root = Path(
        tempfile.mkdtemp(prefix=f"emi-jemi-{mc_target}-drag-", dir=str(parent_dir) if parent_dir else None)
    ).resolve()

    logs_dir = run_root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    snapshot_repo = run_root / "repo"

    log_step(f"Run directory: {run_root}")
    log_step(f"Target: Fabric {mc_target} | JDK: {java_desc}")

    rel_paths = list_repo_source_files(repo_dir)
    copied = copy_repo_snapshot(repo_dir, rel_paths, snapshot_repo)
    log_step(f"Copied {copied} working-tree files into isolated snapshot {snapshot_repo}")

    inject_fixture_plugin(snapshot_repo)
    prepare_isolated_run_dir(snapshot_repo, jars)
    log_step("Injected JemiGhostDragFixturePlugin and staged explicit jars in isolated fabric/run/mods")

    compile_log = logs_dir / "compile.log"
    run_compile(snapshot_repo, mc_target, java_home, compile_log)

    gamescope_log = logs_dir / "gamescope.log"
    env = build_java_env(java_home)
    env.pop("WAYLAND_DISPLAY", None)
    env.pop("DISPLAY", None)

    gamescope_cmd = [
        "gamescope",
        "--backend",
        "headless",
        "-W",
        "1280",
        "-H",
        "720",
        "-w",
        "1280",
        "-h",
        "720",
        "--force-windows-fullscreen",
        "--",
        sys.executable,
        str(Path(__file__).resolve()),
        "--inner-session",
        "--run-root",
        str(run_root),
        "--mc-target",
        mc_target,
        "--timeout-scale",
        str(args.timeout_scale),
    ]

    log_step("Launching isolated headless gamescope session...")
    gamescope_proc: subprocess.Popen | None = None
    try:
        with gamescope_log.open("w", encoding="utf-8") as gf:
            gamescope_proc = subprocess.Popen(
                gamescope_cmd,
                cwd=str(run_root),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=gf,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            compositor_exit_code = gamescope_proc.wait()
    except BaseException:
        kill_pg_safe(gamescope_proc)
        raise

    driver_status_path = run_root / "driver_status.json"
    driver_result_path = run_root / "driver_result.json"

    driver_exit_code: int | None = None
    driver_status: dict | None = None
    if driver_status_path.is_file():
        driver_status = json.loads(driver_status_path.read_text(encoding="utf-8"))
        if isinstance(driver_status.get("driver_exit_code"), int):
            driver_exit_code = driver_status["driver_exit_code"]

    validation = None
    driver_result: dict | None = None
    if driver_result_path.is_file():
        driver_result = json.loads(driver_result_path.read_text(encoding="utf-8"))
        if "jep_index" in driver_result or "test1_callbacks" in driver_result or "test2_callbacks" in driver_result:
            validation = validate_run_result(
                driver_result.get("jep_index"),
                driver_result.get("test1_callbacks", []),
                driver_result.get("test2_callbacks", []),
            )

    outcome = evaluate_session_outcome(
        driver_exit_code=driver_exit_code,
        compositor_exit_code=compositor_exit_code,
        validation=validation,
    )

    summary = {
        "mc_target": mc_target,
        "run_dir": str(run_root),
        "jars": {name: {"path": str(path), "filename": path.name} for name, path in jars.items()},
        "outcome": outcome,
        "driver_status": driver_status,
        "validation": validation.to_dict() if validation is not None else None,
        "paths": {
            "compile_log": str(compile_log),
            "gamescope_log": str(gamescope_log),
            "runner_log": str(logs_dir / "runner.log"),
            "client_log": str(logs_dir / "client.log"),
            "driver_status": str(driver_status_path),
            "driver_result": str(driver_result_path),
            "screenshots_dir": str(run_root / "screenshots"),
        },
    }
    summary_path = run_root / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    log_step(
        f"Session finished: status={outcome['status']} "
        f"driver_exit={driver_exit_code} compositor_exit={compositor_exit_code} "
        f"compositor_teardown_warning={outcome['compositor_teardown_warning']}"
    )
    if outcome["failure_reasons"]:
        for reason in outcome["failure_reasons"]:
            log_step(f"FAIL: {reason}")
    log_step(f"Summary written to {summary_path}")

    if args.cleanup_all and outcome["passed"]:
        shutil.rmtree(run_root, ignore_errors=True)
    elif args.cleanup_repo:
        shutil.rmtree(snapshot_repo, ignore_errors=True)

    return 0 if outcome["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
