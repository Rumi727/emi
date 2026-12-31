#!/usr/bin/env python3
"""
Portable Fabric / NeoForge 26.4.x multiplayer EMI recipe sync & reload integration test runner.

Creates a completely self-contained temporary run directory containing fresh server and
client copies of the current git working tree (tracked + untracked non-ignored files,
including xplat/src/fallbackTest), injects the shared test-only client probe exclusively
into the temporary client fixture, runs a loopback-only local server on an ephemeral free
port, and verifies actual client EMI recipe index state across:
  1. Initial join (target recipe absent)
  2. Datapack add dirt -> diamond + /reload
  3. Datapack edit dirt -> emerald + /reload
  4. Datapack remove + /reload
  5. Disconnect and reconnect
  6-7. (Optional, --empty-sync) Datapack filter blocking recipe/ resources + /reload,
       then filter removal + /reload in the same client (verifying non-null raw RecipeMap
       size >0 -> 0 -> restored and minecraft:crafting_table absent -> restored while
       allowing synthetic EMI categories)

Never modifies repository sources or touches user Minecraft settings, credentials, or worlds.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_REPO_DIR = SCRIPT_DIR.parents[1]
PROBE_SOURCE = SCRIPT_DIR / "probe" / "EmiMpTestProbe.java"

SUPPORTED_LOADERS = ("fabric", "neoforge")
LOADER_LABELS = {
    "fabric": "Fabric",
    "neoforge": "NeoForge",
}

TARGET_RECIPE_ID = "emi_test:dirt_to_diamond"
KNOWN_CRAFTING_RECIPE_ID = "minecraft:crafting_table"
DATAPACK_NAME = "emi_test_recipes"

DIAMOND_RECIPE = {
    "type": "minecraft:crafting_shapeless",
    "category": "misc",
    "ingredients": ["minecraft:dirt"],
    "result": {
        "id": "minecraft:diamond",
        "count": 1,
    },
}

EMERALD_RECIPE = {
    "type": "minecraft:crafting_shapeless",
    "category": "misc",
    "ingredients": ["minecraft:dirt"],
    "result": {
        "id": "minecraft:emerald",
        "count": 1,
    },
}

DATAPACK_MCMETA = {
    "pack": {
        "description": "EMI multiplayer regression test datapack",
        "min_format": 1,
        "max_format": 9999,
    }
}

DATAPACK_MCMETA_EMPTY_SYNC_FILTERED = {
    "pack": {
        "description": "EMI multiplayer regression test datapack (blocks lower-pack recipes for empty-sync test)",
        "min_format": 1,
        "max_format": 9999,
    },
    "filter": {
        "block": [
            {
                "namespace": ".*",
                "path": "recipe/.*",
            },
            {
                "namespace": ".*",
                "path": "advancement/.*",
            },
        ]
    },
}


def log_step(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def groovy_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$")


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


def validate_mc_target(repo_dir: Path, mc_target: str, loader: str) -> None:
    profile = repo_dir / "versions" / f"{mc_target}.properties"
    if not profile.is_file():
        available = sorted(p.stem for p in (repo_dir / "versions").glob("*.properties"))
        raise RuntimeError(
            f"Unsupported mcTarget '{mc_target}' (missing {profile}). "
            f"Available targets: {', '.join(available)}"
        )
    content = profile.read_text(encoding="utf-8")
    if loader == "neoforge" and "neoforge_version=" not in content:
        raise RuntimeError(
            f"Target '{mc_target}' ({profile}) does not define neoforge_version."
        )
    if loader == "fabric" and "fabric_loader_version=" not in content:
        raise RuntimeError(
            f"Target '{mc_target}' ({profile}) does not define fabric_loader_version."
        )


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
        res = subprocess.run(
            [str(java_bin), "-version"],
            capture_output=True,
            text=True,
        )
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


def resolve_display_mode(requested: str) -> str:
    if requested == "direct":
        return "direct"
    if requested == "gamescope":
        if not shutil.which("gamescope"):
            raise RuntimeError("--display-mode=gamescope requested, but 'gamescope' was not found in PATH")
        return "gamescope"
    if requested == "xvfb":
        if not shutil.which("xvfb-run"):
            raise RuntimeError("--display-mode=xvfb requested, but 'xvfb-run' was not found in PATH")
        return "xvfb"
    if requested == "auto":
        if shutil.which("gamescope"):
            return "gamescope"
        if shutil.which("xvfb-run"):
            return "xvfb"
        raise RuntimeError(
            "No headless display wrapper found in PATH (tried 'gamescope' and 'xvfb-run'). "
            "Install gamescope or xvfb-run, or pass --display-mode=direct if running with an active display."
        )
    raise RuntimeError(f"Unknown --display-mode: {requested}")


def find_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def list_repo_source_files(repo_dir: Path) -> list[str]:
    res = subprocess.run(
        ["git", "-C", str(repo_dir), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        capture_output=True,
        check=True,
    )
    raw_entries = res.stdout.split(b"\x00")
    rel_paths: list[str] = []
    for entry in raw_entries:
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
            linkto = os.readlink(src)
            if os.path.lexists(dst):
                os.unlink(dst)
            os.symlink(linkto, dst)
            copied += 1
        elif src.is_file():
            shutil.copy2(src, dst)
            copied += 1
    return copied


def patch_loom_runs(gradle_file: Path, runs_block: str, label: str) -> None:
    text = gradle_file.read_text(encoding="utf-8")
    loom_target = 'loom {\n\taccessWidenerPath = project(":xplat").loom.accessWidenerPath'
    if loom_target not in text:
        raise RuntimeError(f"Failed to patch temporary {label} loom block in {gradle_file}")
    replacement = loom_target + "\n" + runs_block
    gradle_file.write_text(text.replace(loom_target, replacement, 1), encoding="utf-8")


def configure_server_fixture(server_src: Path, loader: str, port: int, mc_target: str) -> tuple[Path, Path]:
    run_dir = server_src / loader / "run"
    run_dir.mkdir(parents=True, exist_ok=True)

    (run_dir / "eula.txt").write_text(
        "# Accepted explicitly via --accept-eula for local automated testing\neula=true\n",
        encoding="utf-8",
    )

    loader_label = LOADER_LABELS[loader]
    server_properties = "\n".join(
        [
            "# Auto-generated isolated loopback test server properties",
            "server-ip=127.0.0.1",
            f"server-port={port}",
            "online-mode=false",
            "white-list=true",
            "enforce-whitelist=false",
            "enforce-secure-profile=false",
            "max-players=4",
            "view-distance=6",
            "simulation-distance=6",
            "spawn-protection=0",
            "difficulty=easy",
            "gamemode=survival",
            "level-name=world",
            "level-type=minecraft\\:flat",
            f"motd=EMI {mc_target} {loader_label} Local Regression Test Server",
            "enable-query=false",
            "enable-rcon=false",
            "management-server-enabled=false",
            "sync-chunk-writes=true",
            "pause-when-empty-seconds=0",
            "",
        ]
    )
    (run_dir / "server.properties").write_text(server_properties, encoding="utf-8")

    if loader == "neoforge":
        patch_loom_runs(
            server_src / "neoforge" / "build.gradle",
            "\truns {\n"
            "\t\tserver {\n"
            '\t\t\tprogramArgs "--nogui"\n'
            "\t\t}\n"
            "\t}",
            "neoforge/build.gradle (server)",
        )

    datapack_dir = run_dir / "world" / "datapacks" / DATAPACK_NAME
    datapack_dir.mkdir(parents=True, exist_ok=True)
    pack_mcmeta = datapack_dir / "pack.mcmeta"
    pack_mcmeta.write_text(
        json.dumps(DATAPACK_MCMETA, indent=2) + "\n",
        encoding="utf-8",
    )

    recipe_dest = datapack_dir / "data" / "emi_test" / "recipe" / "dirt_to_diamond.json"
    return recipe_dest, pack_mcmeta


def configure_and_instrument_client_fixture(
    client_src: Path,
    loader: str,
    server_addr: str,
    player_name: str,
    probe_log: Path,
    stop_file: Path,
) -> None:
    if not PROBE_SOURCE.is_file():
        raise RuntimeError(f"Missing external probe source file: {PROBE_SOURCE}")

    # Pre-configure isolated client options.txt to skip onboarding and multiplayer warning
    client_run_dir = client_src / loader / "run"
    client_run_dir.mkdir(parents=True, exist_ok=True)
    (client_run_dir / "options.txt").write_text(
        "\n".join(
            [
                "onboardAccessibility:false",
                "skipMultiplayerWarning:true",
                "tutorialStep:none",
                "narrator:0",
                "pauseOnLostFocus:false",
                "fullscreen:false",
                "soundCategory_master:0.0",
                "",
            ]
        ),
        encoding="utf-8",
    )

    if loader == "neoforge":
        # Disable NeoForge load warning screen (e.g. deprecated logoFile) so quickPlayMultiplayer connects automatically
        client_config_dir = client_run_dir / "config"
        client_config_dir.mkdir(parents=True, exist_ok=True)
        (client_config_dir / "neoforge-client.toml").write_text(
            "showLoadWarnings = false\n",
            encoding="utf-8",
        )

    # Inject shared test-only probe class into the temporary client copy only
    probe_dest = client_src / "xplat/src/main/java/dev/emi/emi/runtime/EmiMpTestProbe.java"
    shutil.copy2(PROBE_SOURCE, probe_dest)

    # Hook EmiReloadManager.java after EMI finishes baking
    reload_mgr = client_src / "xplat/src/main/java/dev/emi/emi/runtime/EmiReloadManager.java"
    text = reload_mgr.read_text(encoding="utf-8")
    reload_target = (
        '\t\t\t\t\tEmiLog.info("Reloaded EMI in " + (System.currentTimeMillis() - reloadStart) + "ms");\n'
        "\t\t\t\t\tstatus = 2;"
    )
    reload_replacement = reload_target + "\n\t\t\t\t\tEmiMpTestProbe.onBakeComplete();"
    if reload_target not in text:
        raise RuntimeError("Failed to instrument temporary EmiReloadManager.java: target snippet not found")
    reload_mgr.write_text(text.replace(reload_target, reload_replacement, 1), encoding="utf-8")

    # Hook PingS2CPacket.java when EMI server handshake arrives
    ping_pkt = client_src / "xplat/src/main/java/dev/emi/emi/network/PingS2CPacket.java"
    text = ping_pkt.read_text(encoding="utf-8")
    ping_target = "\t\tEmiClientRecipeFallback.onServerDetected();"
    ping_replacement = ping_target + "\n\t\tdev.emi.emi.runtime.EmiMpTestProbe.onPingReceived();"
    if ping_target not in text:
        raise RuntimeError("Failed to instrument temporary PingS2CPacket.java: target snippet not found")
    ping_pkt.write_text(text.replace(ping_target, ping_replacement, 1), encoding="utf-8")

    # Hook xplat MinecraftClientMixin.java for loader-agnostic clean tick-based stop and disconnect logging
    mc_mixin = client_src / "xplat/src/main/java/dev/emi/emi/mixin/MinecraftClientMixin.java"
    text = mc_mixin.read_text(encoding="utf-8")
    mixin_import_target = "import dev.emi.emi.runtime.EmiLog;"
    mixin_import_replacement = mixin_import_target + "\nimport dev.emi.emi.runtime.EmiMpTestProbe;"
    if mixin_import_target not in text:
        raise RuntimeError("Failed to add EmiMpTestProbe import to temporary MinecraftClientMixin.java")
    text = text.replace(mixin_import_target, mixin_import_replacement, 1)

    tick_target = (
        "\t\tMinecraft client = Minecraft.getInstance();\n"
        "\t\tEmiScreenManager.checkActiveScreen(client.gui != null ? client.gui.screen() : null);"
    )
    tick_replacement = tick_target + "\n\t\tEmiMpTestProbe.onClientTick(client);"
    if tick_target not in text:
        raise RuntimeError("Failed to instrument tick hook in temporary MinecraftClientMixin.java")
    text = text.replace(tick_target, tick_replacement, 1)

    disconnect_target = "\t\tEmiClient.onServer = false;"
    disconnect_replacement = disconnect_target + "\n\t\tEmiMpTestProbe.onDisconnect();"
    if disconnect_target not in text:
        raise RuntimeError("Failed to instrument disconnect hook in temporary MinecraftClientMixin.java")
    text = text.replace(disconnect_target, disconnect_replacement, 1)
    mc_mixin.write_text(text, encoding="utf-8")

    # Patch temporary loader build.gradle loom runs block
    runs_block = (
        "\truns {\n"
        "\t\tclient {\n"
        f'\t\t\tprogramArgs "--quickPlayMultiplayer", "{groovy_escape(server_addr)}", '
        f'"--username", "{groovy_escape(player_name)}"\n'
        f'\t\t\tvmArg "-Demi.mp.probe.log={groovy_escape(str(probe_log))}"\n'
        f'\t\t\tvmArg "-Demi.mp.stop.file={groovy_escape(str(stop_file))}"\n'
        "\t\t}\n"
        "\t}"
    )
    patch_loom_runs(
        client_src / loader / "build.gradle",
        runs_block,
        f"{loader}/build.gradle (client)",
    )


def gradle_cmd(project_dir: Path, mc_target: str, task: str) -> list[str]:
    gradlew = str(project_dir / ("gradlew.bat" if os.name == "nt" else "gradlew"))
    return [gradlew, f"-PmcTarget={mc_target}", task, "--no-daemon", "--console=plain"]


def run_compile(
    project_dir: Path,
    loader: str,
    mc_target: str,
    java_home: Path,
    log_path: Path,
    label: str,
) -> int:
    task = f":{loader}:compileJava"
    log_step(f"Compiling {label} ({task} -PmcTarget={mc_target})")
    cmd = gradle_cmd(project_dir, mc_target, task)
    with log_path.open("w", encoding="utf-8") as log_f:
        proc = subprocess.Popen(
            cmd,
            cwd=str(project_dir),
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
        raise RuntimeError(f"{label} compile failed with exit code {rc}. See {log_path}")
    log_step(f"{label} compiled successfully (exit 0)")
    return rc


def wait_for_pattern(
    log_path: Path,
    pattern: str,
    min_count: int = 1,
    timeout: float = 120.0,
    proc: subprocess.Popen | None = None,
) -> list[str]:
    regex = re.compile(pattern)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if log_path.exists():
            content = log_path.read_text(encoding="utf-8", errors="replace")
            matches = regex.findall(content)
            if len(matches) >= min_count:
                return matches
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(
                f"Process exited prematurely with code {proc.returncode} while waiting for "
                f"{pattern!r} in {log_path}"
            )
        time.sleep(0.5)
    raise TimeoutError(f"Timed out after {timeout:.1f}s waiting for {pattern!r} (count>={min_count}) in {log_path}")


def read_probe_events(probe_log: Path) -> list[str]:
    if not probe_log.exists():
        return []
    return [line.strip() for line in probe_log.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]


def read_bake_events(probe_log: Path) -> list[str]:
    return [line for line in read_probe_events(probe_log) if "event=bake " in line]


def parse_kv(line: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in re.finditer(r"(\w+)=(\[[^\]]*\]|\S+)", line):
        out[m.group(1)] = m.group(2)
    return out


def wait_for_new_bake(
    probe_log: Path,
    prev_count: int,
    timeout: float = 90.0,
    proc: subprocess.Popen | None = None,
) -> tuple[str, int]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        bakes = read_bake_events(probe_log)
        if len(bakes) > prev_count:
            # Allow a brief settle window in case a second immediate bake is queued
            time.sleep(1.5)
            bakes = read_bake_events(probe_log)
            return bakes[-1], len(bakes)
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(
                f"Client process exited prematurely with code {proc.returncode} while waiting for bake"
            )
        time.sleep(0.5)
    raise TimeoutError(f"Timed out after {timeout:.1f}s waiting for new bake (prev_count={prev_count})")


def launch_client(
    client_src: Path,
    loader: str,
    mc_target: str,
    java_home: Path,
    display_mode: str,
    stop_file: Path,
    log_path: Path,
) -> tuple[subprocess.Popen, object]:
    if stop_file.exists():
        stop_file.unlink()
    env = build_java_env(java_home)
    base_cmd = gradle_cmd(client_src, mc_target, f":{loader}:runClient")

    if display_mode == "gamescope":
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)
        cmd = [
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
            *base_cmd,
        ]
    elif display_mode == "xvfb":
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24", *base_cmd]
    else:
        cmd = base_cmd

    log_f = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd,
        cwd=str(client_src),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=log_f,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    return proc, log_f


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


def stop_client_cleanly(
    proc: subprocess.Popen,
    log_f,
    stop_file: Path,
    timeout: float = 45.0,
) -> int:
    log_step("Requesting clean client stop via stop file")
    stop_file.write_text("stop\n", encoding="utf-8")
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        log_step("Client did not exit in time; terminating process group")
        kill_pg_safe(proc)
        rc = proc.returncode if proc.returncode is not None else -1
    finally:
        if not log_f.closed:
            log_f.close()
        if stop_file.exists():
            stop_file.unlink()
    return rc


def assert_common_server_state(kv: dict[str, str], phase_name: str, raw_line: str) -> int:
    assert kv.get("onServer") == "true", f"{phase_name}: expected onServer=true: {raw_line}"
    assert kv.get("usingFallback") == "false", f"{phase_name}: expected usingFallback=false: {raw_line}"
    total = int(kv.get("totalRecipes", "-1"))
    assert total > 0, f"{phase_name}: expected totalRecipes>0: {raw_line}"
    return total


def parse_args(argv: list[str], default_loader: str = "fabric") -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Portable Fabric / NeoForge 26.4.x multiplayer EMI recipe sync & reload regression runner."
    )
    parser.add_argument(
        "--accept-eula",
        action="store_true",
        help="Required. Explicitly accept the Minecraft EULA (https://aka.ms/MinecraftEULA) for the temporary local test server.",
    )
    parser.add_argument(
        "--loader",
        choices=SUPPORTED_LOADERS,
        default=default_loader,
        help=f"Mod loader to test (default: {default_loader}).",
    )
    parser.add_argument(
        "--mc-target",
        default=None,
        help="Minecraft target version matching versions/<target>.properties (default: default_mc_target from gradle.properties).",
    )
    parser.add_argument(
        "--repo-dir",
        default=str(DEFAULT_REPO_DIR),
        help="Path to the EMI git repository root (default: auto-detected relative to this script).",
    )
    parser.add_argument(
        "--java-home",
        default=None,
        help="Path to a JDK 25 installation (default: JAVA25_HOME, then JAVA_HOME).",
    )
    parser.add_argument(
        "--work-dir",
        default=None,
        help="Optional parent directory for the unique per-run temp directory (default: OS temp directory).",
    )
    parser.add_argument(
        "--display-mode",
        choices=("auto", "gamescope", "xvfb", "direct"),
        default="auto",
        help="Headless display wrapper for the client (default: auto).",
    )
    parser.add_argument(
        "--player-name",
        default="emitestplayer",
        help="Local offline-mode test player name (default: emitestplayer).",
    )
    parser.add_argument(
        "--timeout-scale",
        type=float,
        default=1.0,
        help="Multiplier applied to phase timeouts (default: 1.0).",
    )
    parser.add_argument(
        "--empty-sync",
        action="store_true",
        help="Also run empty-sync regression phases (block all recipe/ resources via pack.mcmeta filter + /reload, then remove filter + /reload in the same client).",
    )
    parser.add_argument(
        "--cleanup-sources",
        action="store_true",
        help="Delete temporary server-src and client-src after completion while preserving logs and summary.json.",
    )
    parser.add_argument(
        "--cleanup-all",
        action="store_true",
        help="Delete the entire temporary run directory if the test passes.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, default_loader: str = "fabric") -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv, default_loader=default_loader)

    if not args.accept_eula:
        print(
            "ERROR: --accept-eula is required to launch a local Minecraft dedicated server.\n"
            "By passing --accept-eula, you indicate your agreement to the Minecraft EULA "
            "(https://aka.ms/MinecraftEULA).",
            file=sys.stderr,
        )
        return 2

    if args.timeout_scale <= 0:
        print("ERROR: --timeout-scale must be > 0", file=sys.stderr)
        return 2

    loader: str = args.loader
    loader_label = LOADER_LABELS[loader]
    repo_dir = Path(args.repo_dir).resolve()
    mc_target = args.mc_target or read_default_mc_target(repo_dir)
    validate_mc_target(repo_dir, mc_target, loader)
    java_home, java_desc = resolve_java25_home(args.java_home)
    display_mode = resolve_display_mode(args.display_mode)
    port = find_free_loopback_port()
    server_addr = f"127.0.0.1:{port}"
    scale = args.timeout_scale

    parent_dir = Path(args.work_dir).expanduser().resolve() if args.work_dir else None
    if parent_dir is not None:
        parent_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(
        tempfile.mkdtemp(
            prefix=f"emi-{loader}-{mc_target}-mp-",
            dir=str(parent_dir) if parent_dir is not None else None,
        )
    )

    server_src = run_dir / "server-src"
    client_src = run_dir / "client-src"
    server_compile_log = run_dir / "server-compile.log"
    client_compile_log = run_dir / "client-compile.log"
    server_log = run_dir / "server.log"
    client_log_1 = run_dir / "client-session1.log"
    client_log_2 = run_dir / "client-session2-reconnect.log"
    probe_log = run_dir / "probe.log"
    stop_file = run_dir / "stop-client"
    summary_json = run_dir / "summary.json"

    summary: dict[str, object] = {
        "loader": loader,
        "mc_target": mc_target,
        "empty_sync": bool(args.empty_sync),
        "server_addr": server_addr,
        "display_mode": display_mode,
        "java": java_desc,
        "run_dir": str(run_dir),
        "evidence": {
            "summary": str(summary_json),
            "probe_log": str(probe_log),
            "server_compile_log": str(server_compile_log),
            "client_compile_log": str(client_compile_log),
            "server_log": str(server_log),
            "client_session1_log": str(client_log_1),
            "client_session2_log": str(client_log_2),
        },
        "exit_codes": {},
        "relative_counts": {},
        "phases": {},
        "probe_events": [],
    }

    server_proc: subprocess.Popen | None = None
    server_log_f = None
    client_proc: subprocess.Popen | None = None
    client_log_f = None
    recipe_dest: Path | None = None
    pack_mcmeta: Path | None = None
    passed = False

    def handle_signal(signum, _frame):
        raise KeyboardInterrupt(f"Received signal {signum}")

    prev_sigint = signal.signal(signal.SIGINT, handle_signal)
    prev_sigterm = signal.signal(signal.SIGTERM, handle_signal)

    try:
        log_step(f"Run directory: {run_dir}")
        log_step(f"Target: {loader_label} {mc_target} | Server: {server_addr} | Display: {display_mode} | {java_desc}")

        rel_paths = list_repo_source_files(repo_dir)
        has_fallback_test = any(p.startswith("xplat/src/fallbackTest/") for p in rel_paths)
        log_step(f"Snapshotting {len(rel_paths)} repo files (fallbackTest included={has_fallback_test})")
        server_copied = copy_repo_snapshot(repo_dir, rel_paths, server_src)
        shutil.copytree(server_src, client_src, symlinks=True)
        log_step(f"Prepared isolated server-src and client-src ({server_copied} files each)")

        recipe_dest, pack_mcmeta = configure_server_fixture(server_src, loader, port, mc_target)
        configure_and_instrument_client_fixture(
            client_src=client_src,
            loader=loader,
            server_addr=server_addr,
            player_name=args.player_name,
            probe_log=probe_log,
            stop_file=stop_file,
        )

        # Pre-compile server and client sequentially so Loom caches warm cleanly
        exit_codes = summary["exit_codes"]
        assert isinstance(exit_codes, dict)
        exit_codes["server_compile"] = run_compile(
            server_src, loader, mc_target, java_home, server_compile_log, "temp server"
        )
        exit_codes["client_compile"] = run_compile(
            client_src, loader, mc_target, java_home, client_compile_log, "temp client"
        )

        # Start isolated loopback server
        log_step(f"Starting isolated {loader_label} {mc_target} server on {server_addr}")
        server_log_f = server_log.open("w", encoding="utf-8")
        server_proc = subprocess.Popen(
            gradle_cmd(server_src, mc_target, f":{loader}:runServer"),
            cwd=str(server_src),
            env=build_java_env(java_home),
            stdin=subprocess.PIPE,
            stdout=server_log_f,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )

        wait_for_pattern(
            server_log,
            r'Done \([0-9.]+s\)! For help, type "help"',
            1,
            timeout=240.0 * scale,
            proc=server_proc,
        )
        log_step("Server ready; whitelisting test player and verifying datapack")
        assert server_proc.stdin is not None
        server_proc.stdin.write(f"whitelist add {args.player_name}\n")
        server_proc.stdin.write("datapack list\n")
        server_proc.stdin.flush()
        wait_for_pattern(
            server_log,
            rf"(?i)(Added {re.escape(args.player_name)} to the whitelist|Player is already whitelisted)",
            1,
            timeout=30.0 * scale,
            proc=server_proc,
        )
        wait_for_pattern(
            server_log,
            rf"file/{re.escape(DATAPACK_NAME)} \(world\)",
            1,
            timeout=30.0 * scale,
            proc=server_proc,
        )

        phases = summary["phases"]
        rel_counts = summary["relative_counts"]
        assert isinstance(phases, dict) and isinstance(rel_counts, dict)

        # Phase 1: Initial join (recipe absent)
        log_step("Phase 1: Launching isolated client (session 1) for initial join")
        client_proc, client_log_f = launch_client(
            client_src, loader, mc_target, java_home, display_mode, stop_file, client_log_1
        )
        wait_for_pattern(
            server_log,
            rf"{re.escape(args.player_name)} joined the game",
            1,
            timeout=240.0 * scale,
            proc=client_proc,
        )
        wait_for_pattern(probe_log, r"event=ping_received", 1, timeout=60.0 * scale, proc=client_proc)
        bake1, bake_count = wait_for_new_bake(probe_log, 0, timeout=90.0 * scale, proc=client_proc)
        kv1 = parse_kv(bake1)
        log_step(f"Phase 1 bake: {bake1}")
        phases["1_initial_connect"] = kv1
        base_count = assert_common_server_state(kv1, "Phase 1 (initial connect)", bake1)
        assert kv1.get("present") == "false", f"Phase 1 expected recipe absent: {bake1}"
        assert kv1.get("inDiamondOutputs") == "false" and kv1.get("inEmeraldOutputs") == "false", (
            f"Phase 1 expected no output index entry: {bake1}"
        )
        rel_counts["baseline_total_recipes"] = base_count

        # Phase 2: Add dirt -> diamond and reload
        log_step("Phase 2: Adding emi_test:dirt_to_diamond (diamond) and reloading server")
        recipe_dest.parent.mkdir(parents=True, exist_ok=True)
        recipe_dest.write_text(json.dumps(DIAMOND_RECIPE, indent=2) + "\n", encoding="utf-8")
        prev_bakes = bake_count
        server_proc.stdin.write("reload\n")
        server_proc.stdin.flush()
        wait_for_pattern(server_log, r"Reloading!", 1, timeout=30.0 * scale, proc=server_proc)
        bake2, bake_count = wait_for_new_bake(probe_log, prev_bakes, timeout=90.0 * scale, proc=client_proc)
        kv2 = parse_kv(bake2)
        log_step(f"Phase 2 bake: {bake2}")
        phases["2_add_diamond_reload"] = kv2
        count2 = assert_common_server_state(kv2, "Phase 2 (add diamond)", bake2)
        assert count2 == base_count + 1, (
            f"Phase 2 expected totalRecipes == baseline+1 ({base_count + 1}), got {count2}: {bake2}"
        )
        assert kv2.get("present") == "true", f"Phase 2 expected recipe present: {bake2}"
        assert kv2.get("recipeId") == TARGET_RECIPE_ID, f"Phase 2 recipeId mismatch: {bake2}"
        assert kv2.get("outputs") == "[minecraft:diamond*1]", f"Phase 2 expected diamond output: {bake2}"
        assert kv2.get("inDiamondOutputs") == "true" and kv2.get("inEmeraldOutputs") == "false", (
            f"Phase 2 output index mismatch: {bake2}"
        )
        rel_counts["after_add_diamond_delta"] = count2 - base_count

        # Phase 3: Change to dirt -> emerald and reload
        log_step("Phase 3: Changing emi_test:dirt_to_diamond output to emerald and reloading server")
        recipe_dest.write_text(json.dumps(EMERALD_RECIPE, indent=2) + "\n", encoding="utf-8")
        prev_bakes = bake_count
        server_proc.stdin.write("reload\n")
        server_proc.stdin.flush()
        wait_for_pattern(server_log, r"Reloading!", 2, timeout=30.0 * scale, proc=server_proc)
        bake3, bake_count = wait_for_new_bake(probe_log, prev_bakes, timeout=90.0 * scale, proc=client_proc)
        kv3 = parse_kv(bake3)
        log_step(f"Phase 3 bake: {bake3}")
        phases["3_change_emerald_reload"] = kv3
        count3 = assert_common_server_state(kv3, "Phase 3 (change emerald)", bake3)
        assert count3 == base_count + 1, (
            f"Phase 3 expected totalRecipes == baseline+1 ({base_count + 1}), got {count3}: {bake3}"
        )
        assert kv3.get("present") == "true", f"Phase 3 expected recipe present: {bake3}"
        assert kv3.get("recipeId") == TARGET_RECIPE_ID, f"Phase 3 recipeId mismatch: {bake3}"
        assert kv3.get("outputs") == "[minecraft:emerald*1]", f"Phase 3 expected emerald output: {bake3}"
        assert kv3.get("inDiamondOutputs") == "false" and kv3.get("inEmeraldOutputs") == "true", (
            f"Phase 3 output index mismatch: {bake3}"
        )
        rel_counts["after_change_emerald_delta"] = count3 - base_count

        # Phase 4: Remove recipe and reload
        log_step("Phase 4: Removing emi_test:dirt_to_diamond and reloading server")
        recipe_dest.unlink()
        prev_bakes = bake_count
        server_proc.stdin.write("reload\n")
        server_proc.stdin.flush()
        wait_for_pattern(server_log, r"Reloading!", 3, timeout=30.0 * scale, proc=server_proc)
        bake4, bake_count = wait_for_new_bake(probe_log, prev_bakes, timeout=90.0 * scale, proc=client_proc)
        kv4 = parse_kv(bake4)
        log_step(f"Phase 4 bake: {bake4}")
        phases["4_remove_reload"] = kv4
        count4 = assert_common_server_state(kv4, "Phase 4 (remove reload)", bake4)
        assert count4 == base_count, (
            f"Phase 4 expected totalRecipes == baseline ({base_count}), got {count4}: {bake4}"
        )
        assert kv4.get("present") == "false", f"Phase 4 expected recipe absent: {bake4}"
        assert kv4.get("inDiamondOutputs") == "false" and kv4.get("inEmeraldOutputs") == "false", (
            f"Phase 4 output index mismatch: {bake4}"
        )
        rel_counts["after_remove_delta"] = count4 - base_count

        # Phase 5: Disconnect and reconnect
        log_step("Phase 5: Stopping client session 1 cleanly and reconnecting in session 2")
        exit_codes["client_session1"] = stop_client_cleanly(
            client_proc, client_log_f, stop_file, timeout=45.0 * scale
        )
        client_proc = None
        client_log_f = None
        log_step(f"Client session 1 exited with code {exit_codes['client_session1']}")
        wait_for_pattern(
            server_log,
            rf"{re.escape(args.player_name)} left the game",
            1,
            timeout=30.0 * scale,
            proc=server_proc,
        )

        prev_bakes = bake_count
        client_proc, client_log_f = launch_client(
            client_src, loader, mc_target, java_home, display_mode, stop_file, client_log_2
        )
        wait_for_pattern(
            server_log,
            rf"{re.escape(args.player_name)} joined the game",
            2,
            timeout=240.0 * scale,
            proc=client_proc,
        )
        wait_for_pattern(probe_log, r"event=ping_received", 2, timeout=60.0 * scale, proc=client_proc)
        bake5, bake_count = wait_for_new_bake(probe_log, prev_bakes, timeout=90.0 * scale, proc=client_proc)
        kv5 = parse_kv(bake5)
        log_step(f"Phase 5 reconnect bake: {bake5}")
        phases["5_reconnect"] = kv5
        count5 = assert_common_server_state(kv5, "Phase 5 (reconnect)", bake5)
        assert count5 == base_count, (
            f"Phase 5 expected totalRecipes == baseline ({base_count}), got {count5}: {bake5}"
        )
        assert kv5.get("present") == "false", f"Phase 5 expected recipe absent after reconnect: {bake5}"
        assert kv5.get("inDiamondOutputs") == "false" and kv5.get("inEmeraldOutputs") == "false", (
            f"Phase 5 output index mismatch: {bake5}"
        )
        rel_counts["after_reconnect_delta"] = count5 - base_count

        if args.empty_sync:
            assert pack_mcmeta is not None
            assert kv5.get("rawRecipeMapNonNull") == "true", (
                f"Phase 5 (empty-sync baseline) expected rawRecipeMapNonNull=true: {bake5}"
            )
            baseline_raw_size = int(kv5.get("rawRecipeMapSize", "-1"))
            assert baseline_raw_size > 0, (
                f"Phase 5 (empty-sync baseline) expected rawRecipeMapSize>0: {bake5}"
            )
            assert kv5.get("knownRecipeId") == KNOWN_CRAFTING_RECIPE_ID, (
                f"Phase 5 (empty-sync baseline) knownRecipeId mismatch: {bake5}"
            )
            assert kv5.get("rawHasKnownRecipe") == "true", (
                f"Phase 5 (empty-sync baseline) expected rawHasKnownRecipe=true: {bake5}"
            )
            assert kv5.get("knownRecipePresent") == "true", (
                f"Phase 5 (empty-sync baseline) expected knownRecipePresent=true: {bake5}"
            )
            rel_counts["baseline_raw_recipe_map_size"] = baseline_raw_size

            # Phase 6: Apply datapack filter blocking all recipe/ resources and reload
            log_step("Phase 6 (--empty-sync): Applying pack.mcmeta recipe/ filter and reloading server")
            pack_mcmeta.write_text(
                json.dumps(DATAPACK_MCMETA_EMPTY_SYNC_FILTERED, indent=2) + "\n",
                encoding="utf-8",
            )
            prev_bakes = bake_count
            server_proc.stdin.write("reload\n")
            server_proc.stdin.flush()
            wait_for_pattern(server_log, r"Reloading!", 4, timeout=30.0 * scale, proc=server_proc)
            bake6, bake_count = wait_for_new_bake(probe_log, prev_bakes, timeout=90.0 * scale, proc=client_proc)
            kv6 = parse_kv(bake6)
            log_step(f"Phase 6 empty-sync bake: {bake6}")
            phases["6_empty_sync_filtered"] = kv6
            assert kv6.get("onServer") == "true", f"Phase 6 (empty-sync) expected onServer=true: {bake6}"
            assert kv6.get("usingFallback") == "false", f"Phase 6 (empty-sync) expected usingFallback=false: {bake6}"
            assert kv6.get("rawRecipeMapNonNull") == "true", (
                f"Phase 6 (empty-sync) expected non-null raw RecipeMap: {bake6}"
            )
            empty_raw_size = int(kv6.get("rawRecipeMapSize", "-1"))
            assert empty_raw_size == 0, (
                f"Phase 6 (empty-sync) expected rawRecipeMapSize==0, got {empty_raw_size}: {bake6}"
            )
            assert kv6.get("rawHasKnownRecipe") == "false", (
                f"Phase 6 (empty-sync) expected rawHasKnownRecipe=false: {bake6}"
            )
            assert kv6.get("knownRecipePresent") == "false", (
                f"Phase 6 (empty-sync) expected {KNOWN_CRAFTING_RECIPE_ID} absent in baked EMI: {bake6}"
            )
            assert kv6.get("present") == "false", f"Phase 6 (empty-sync) expected custom recipe absent: {bake6}"
            empty_total_recipes = int(kv6.get("totalRecipes", "-1"))
            assert empty_total_recipes >= 0, (
                f"Phase 6 (empty-sync) expected valid totalRecipes>=0 (synthetic categories allowed): {bake6}"
            )
            rel_counts["empty_sync_raw_recipe_map_size"] = empty_raw_size
            rel_counts["empty_sync_total_recipes"] = empty_total_recipes

            # Phase 7: Remove filter from pack.mcmeta and reload in the same client
            log_step("Phase 7 (--empty-sync): Removing pack.mcmeta recipe/ filter and reloading server")
            pack_mcmeta.write_text(
                json.dumps(DATAPACK_MCMETA, indent=2) + "\n",
                encoding="utf-8",
            )
            prev_bakes = bake_count
            server_proc.stdin.write("reload\n")
            server_proc.stdin.flush()
            wait_for_pattern(server_log, r"Reloading!", 5, timeout=30.0 * scale, proc=server_proc)
            bake7, bake_count = wait_for_new_bake(probe_log, prev_bakes, timeout=90.0 * scale, proc=client_proc)
            kv7 = parse_kv(bake7)
            log_step(f"Phase 7 empty-sync restore bake: {bake7}")
            phases["7_empty_sync_restored"] = kv7
            count7 = assert_common_server_state(kv7, "Phase 7 (empty-sync restored)", bake7)
            assert count7 == base_count, (
                f"Phase 7 (empty-sync restored) expected totalRecipes == baseline ({base_count}), got {count7}: {bake7}"
            )
            assert kv7.get("rawRecipeMapNonNull") == "true", (
                f"Phase 7 (empty-sync restored) expected non-null raw RecipeMap: {bake7}"
            )
            restored_raw_size = int(kv7.get("rawRecipeMapSize", "-1"))
            assert restored_raw_size == baseline_raw_size and restored_raw_size > 0, (
                f"Phase 7 (empty-sync restored) expected rawRecipeMapSize == baseline ({baseline_raw_size}), got {restored_raw_size}: {bake7}"
            )
            assert kv7.get("rawHasKnownRecipe") == "true", (
                f"Phase 7 (empty-sync restored) expected rawHasKnownRecipe=true: {bake7}"
            )
            assert kv7.get("knownRecipePresent") == "true", (
                f"Phase 7 (empty-sync restored) expected {KNOWN_CRAFTING_RECIPE_ID} restored in baked EMI: {bake7}"
            )
            assert kv7.get("present") == "false", (
                f"Phase 7 (empty-sync restored) expected custom recipe absent: {bake7}"
            )
            assert kv7.get("inDiamondOutputs") == "false" and kv7.get("inEmeraldOutputs") == "false", (
                f"Phase 7 (empty-sync restored) output index mismatch: {bake7}"
            )
            rel_counts["restored_raw_recipe_map_size"] = restored_raw_size
            rel_counts["after_empty_sync_restore_delta"] = count7 - base_count

        exit_codes["client_session2"] = stop_client_cleanly(
            client_proc, client_log_f, stop_file, timeout=45.0 * scale
        )
        client_proc = None
        client_log_f = None
        log_step(f"Client session 2 exited with code {exit_codes['client_session2']}")
        wait_for_pattern(
            server_log,
            rf"{re.escape(args.player_name)} left the game",
            2,
            timeout=30.0 * scale,
            proc=server_proc,
        )

        # Clean server shutdown
        log_step("Stopping isolated server cleanly")
        server_proc.stdin.write("stop\n")
        server_proc.stdin.flush()
        exit_codes["server"] = server_proc.wait(timeout=60.0 * scale)
        server_proc = None
        log_step(f"Server exited with code {exit_codes['server']}")

        summary["probe_events"] = read_probe_events(probe_log)
        summary["status"] = "PASS"
        summary_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        passed = True
        log_step(f"ALL PHASES PASSED for {loader_label} {mc_target}! Summary: {summary_json}")
        return 0

    except BaseException as exc:
        summary["status"] = "FAIL"
        summary["error"] = f"{type(exc).__name__}: {exc}"
        summary["probe_events"] = read_probe_events(probe_log)
        try:
            summary_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        log_step(f"TEST FAILED ({type(exc).__name__}): {exc}")
        log_step(f"Evidence preserved in: {run_dir}")
        return 1

    finally:
        signal.signal(signal.SIGINT, prev_sigint)
        signal.signal(signal.SIGTERM, prev_sigterm)

        if recipe_dest is not None and recipe_dest.exists():
            try:
                recipe_dest.unlink()
            except Exception:
                pass

        if client_proc is not None:
            kill_pg_safe(client_proc)
        if client_log_f is not None and not client_log_f.closed:
            client_log_f.close()

        if server_proc is not None:
            try:
                if server_proc.stdin and not server_proc.stdin.closed:
                    server_proc.stdin.write("stop\n")
                    server_proc.stdin.flush()
                server_proc.wait(timeout=20)
            except Exception:
                kill_pg_safe(server_proc)
        if server_log_f is not None and not server_log_f.closed:
            server_log_f.close()

        if args.cleanup_all and passed:
            shutil.rmtree(run_dir, ignore_errors=True)
        elif args.cleanup_sources:
            shutil.rmtree(server_src, ignore_errors=True)
            shutil.rmtree(client_src, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
