"""Checked-anchor Java instrumentation for disposable EMI performance workspaces.

This module NEVER touches the repository checkout. It only mutates files inside
an explicitly provided disposable archive directory.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from profiles import TargetProfile


class AnchorMismatchError(RuntimeError):
    """Raised when a required instrumentation anchor is missing or ambiguous."""

    def __init__(
        self,
        *,
        profile_name: str,
        rel_path: str,
        anchor_name: str,
        expected_count: int,
        actual_count: int,
    ) -> None:
        self.profile_name = profile_name
        self.rel_path = rel_path
        self.anchor_name = anchor_name
        self.expected_count = expected_count
        self.actual_count = actual_count
        super().__init__(
            f"Anchor mismatch in profile '{profile_name}' for '{rel_path}' "
            f"[{anchor_name}]: expected {expected_count} match(es), found {actual_count}"
        )


@dataclass(frozen=True)
class AnchorEdit:
    """Single checked string replacement in a target Java source file."""

    name: str
    rel_path: str
    target: str
    replacement: str
    expected_count: int = 1


@dataclass(frozen=True)
class InstrumentationResult:
    """Record of applied probe and anchor edits for a prepared workspace."""

    profile_name: str
    git_ref: str
    probe_rel_path: str
    modified_files: Tuple[str, ...]
    applied_anchors: Tuple[str, ...]


PROBE_REL_PATH = "xplat/src/main/java/dev/emi/emi/runtime/perf/EmiPerfProbe.java"


def _escape_java_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def render_probe_java(profile_name: str, git_ref: str) -> str:
    """Generate self-contained pure-Java EmiPerfProbe source (JDK 17+ compatible)."""
    esc_profile = _escape_java_string(profile_name)
    esc_ref = _escape_java_string(git_ref)
    template = r"""package dev.emi.emi.runtime.perf;

import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;
import java.util.Collection;
import java.util.IdentityHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Disposable performance measurement probe injected only into temporary git archives.
 *
 * Uses System.nanoTime() for all durations and writes UTF-8 JSONL records.
 * Inventory frame intervals are CPU wall-clock frame-to-frame intervals, NOT GPU frame times.
 */
public final class EmiPerfProbe {
	public static final int SCHEMA_VERSION = 1;
	private static final String DEFAULT_PROFILE = "__DEFAULT_PROFILE__";
	private static final String DEFAULT_REF = "__DEFAULT_REF__";
	private static final int FRAME_FLUSH_INTERVAL = 60;

	private static final Object SEARCH_LOCK = new Object();
	private static final Object FRAME_LOCK = new Object();
	private static final Object IO_LOCK = new Object();

	private static final AtomicLong SEARCH_ID_SEQ = new AtomicLong(0L);
	private static final Map<Object, SearchAttempt> ACTIVE_SEARCHES = new IdentityHashMap<>();

	private static Object pendingAppliedStacks = null;
	private static long pendingSearchId = -1L;
	private static String pendingQuery = "";
	private static long pendingSearchStartNs = 0L;
	private static long pendingApplyNs = 0L;
	private static boolean pendingConsumed = true;

	private static int lastInventoryScreenId = 0;
	private static long lastInventoryFrameNs = 0L;
	private static int unflushedFrames = 0;

	private static BufferedWriter writer = null;
	private static boolean shutdownHookRegistered = false;
	private static boolean ioFailed = false;

	private EmiPerfProbe() {}

	private static final class SearchAttempt {
		final long searchId;
		final String query;
		final int sourceSize;
		final long startNs;

		SearchAttempt(long searchId, String query, int sourceSize, long startNs) {
			this.searchId = searchId;
			this.query = query == null ? "" : query;
			this.sourceSize = sourceSize;
			this.startNs = startNs;
		}
	}

	private static boolean isEnabled() {
		String prop = System.getProperty("emi.perf.enabled");
		if (prop == null || prop.isEmpty()) {
			prop = System.getenv("EMI_PERF_ENABLED");
		}
		return prop == null || !"false".equalsIgnoreCase(prop.trim());
	}

	private static String getProfile() {
		String prop = System.getProperty("emi.perf.profile");
		if (prop != null && !prop.isEmpty()) {
			return prop;
		}
		String env = System.getenv("EMI_PERF_PROFILE");
		return (env != null && !env.isEmpty()) ? env : DEFAULT_PROFILE;
	}

	private static String getRef() {
		String prop = System.getProperty("emi.perf.ref");
		if (prop != null && !prop.isEmpty()) {
			return prop;
		}
		String env = System.getenv("EMI_PERF_REF");
		return (env != null && !env.isEmpty()) ? env : DEFAULT_REF;
	}

	private static Path getOutputPath() {
		String prop = System.getProperty("emi.perf.output");
		if (prop == null || prop.isEmpty()) {
			prop = System.getenv("EMI_PERF_OUTPUT");
		}
		if (prop == null || prop.isEmpty()) {
			prop = "emi-perf-records.jsonl";
		}
		return Paths.get(prop);
	}

	public static void onSearchStart(Object worker, String query, Object source) {
		if (!isEnabled() || worker == null) {
			return;
		}
		long startNs = System.nanoTime();
		int sourceSize = (source instanceof Collection<?>) ? ((Collection<?>) source).size() : -1;
		long searchId = SEARCH_ID_SEQ.incrementAndGet();
		synchronized (SEARCH_LOCK) {
			ACTIVE_SEARCHES.put(worker, new SearchAttempt(searchId, query, sourceSize, startNs));
		}
	}

	public static void onSearchApplied(Object worker, Object stacks) {
		if (!isEnabled() || worker == null) {
			return;
		}
		long applyNs = System.nanoTime();
		SearchAttempt attempt;
		int resultSize = (stacks instanceof Collection<?>) ? ((Collection<?>) stacks).size() : -1;
		synchronized (SEARCH_LOCK) {
			attempt = ACTIVE_SEARCHES.remove(worker);
			if (attempt == null) {
				return;
			}
			pendingAppliedStacks = stacks;
			pendingSearchId = attempt.searchId;
			pendingQuery = attempt.query;
			pendingSearchStartNs = attempt.startNs;
			pendingApplyNs = applyNs;
			pendingConsumed = false;
		}
		long durationNs = Math.max(0L, applyNs - attempt.startNs);
		StringBuilder sb = beginRecord("search_apply", applyNs, durationNs);
		appendLongField(sb, "search_id", attempt.searchId);
		appendStringField(sb, "query", attempt.query);
		appendLongField(sb, "source_size", attempt.sourceSize);
		appendLongField(sb, "result_size", resultSize);
		appendBoolField(sb, "worker_matched", true);
		finishAndWrite(sb, true);
	}

	public static void onSearchCancelled(Object worker, String reason) {
		if (!isEnabled() || worker == null) {
			return;
		}
		long cancelNs = System.nanoTime();
		SearchAttempt attempt;
		synchronized (SEARCH_LOCK) {
			attempt = ACTIVE_SEARCHES.remove(worker);
		}
		if (attempt == null) {
			return;
		}
		long durationNs = Math.max(0L, cancelNs - attempt.startNs);
		StringBuilder sb = beginRecord("search_cancelled", cancelNs, durationNs);
		appendLongField(sb, "search_id", attempt.searchId);
		appendStringField(sb, "query", attempt.query);
		appendLongField(sb, "source_size", attempt.sourceSize);
		appendStringField(sb, "reason", reason == null ? "unknown" : reason);
		appendBoolField(sb, "worker_matched", false);
		finishAndWrite(sb, true);
	}

	public static void onSidebarRecalculateConsumed(Object consumedStacks, long recalcStartNs) {
		if (!isEnabled() || consumedStacks == null) {
			return;
		}
		long recalcEndNs = System.nanoTime();
		long searchId;
		String query;
		long applyNs;
		long searchStartNs;
		synchronized (SEARCH_LOCK) {
			if (pendingConsumed || pendingAppliedStacks != consumedStacks) {
				return;
			}
			pendingConsumed = true;
			searchId = pendingSearchId;
			query = pendingQuery;
			applyNs = pendingApplyNs;
			searchStartNs = pendingSearchStartNs;
		}
		long applyToRecalcNs = Math.max(0L, recalcEndNs - applyNs);
		long recalcWorkNs = Math.max(0L, recalcEndNs - recalcStartNs);
		long endToEndNs = Math.max(0L, recalcEndNs - searchStartNs);
		int resultSize = (consumedStacks instanceof Collection<?>) ? ((Collection<?>) consumedStacks).size() : -1;
		StringBuilder sb = beginRecord("search_sidebar_recalculate", recalcEndNs, applyToRecalcNs);
		appendLongField(sb, "search_id", searchId);
		appendStringField(sb, "query", query);
		appendLongField(sb, "apply_to_recalculate_ns", applyToRecalcNs);
		appendLongField(sb, "recalculate_work_ns", recalcWorkNs);
		appendLongField(sb, "end_to_end_ns", endToEndNs);
		appendLongField(sb, "result_size", resultSize);
		finishAndWrite(sb, true);
	}

	public static void recordSearchBake(long bakeStartNs, int bakedStackCount) {
		if (!isEnabled()) {
			return;
		}
		long endNs = System.nanoTime();
		long durationNs = Math.max(0L, endNs - bakeStartNs);
		StringBuilder sb = beginRecord("search_bake", endNs, durationNs);
		appendLongField(sb, "baked_stacks", bakedStackCount);
		finishAndWrite(sb, true);
	}

	public static void recordReloadComplete(long reloadStartNs, int status) {
		if (!isEnabled()) {
			return;
		}
		long endNs = System.nanoTime();
		long durationNs = Math.max(0L, endNs - reloadStartNs);
		StringBuilder sb = beginRecord("reload_complete", endNs, durationNs);
		appendLongField(sb, "status", status);
		finishAndWrite(sb, true);
	}

	public static void onInventoryFrame(Object screen) {
		if (!isEnabled() || screen == null) {
			return;
		}
		long nowNs = System.nanoTime();
		int screenId = System.identityHashCode(screen);
		long intervalNs = -1L;
		boolean shouldFlush = false;
		synchronized (FRAME_LOCK) {
			if (screenId == lastInventoryScreenId && lastInventoryFrameNs != 0L) {
				intervalNs = Math.max(0L, nowNs - lastInventoryFrameNs);
				unflushedFrames++;
				if (unflushedFrames >= FRAME_FLUSH_INTERVAL) {
					unflushedFrames = 0;
					shouldFlush = true;
				}
			} else {
				lastInventoryScreenId = screenId;
			}
			lastInventoryFrameNs = nowNs;
		}
		if (intervalNs < 0L) {
			return;
		}
		StringBuilder sb = beginRecord("inventory_frame_cpu_wall_interval", nowNs, intervalNs);
		appendStringField(sb, "timing_domain", "cpu_wall_interval_not_gpu");
		appendStringField(sb, "screen_class", screen.getClass().getSimpleName());
		finishAndWrite(sb, shouldFlush);
	}

	private static StringBuilder beginRecord(String event, long monoNs, long durationNs) {
		StringBuilder sb = new StringBuilder(256);
		sb.append('{');
		sb.append("\"schema_version\":").append(SCHEMA_VERSION);
		appendStringField(sb, "event", event);
		appendStringField(sb, "profile", getProfile());
		appendStringField(sb, "ref", getRef());
		appendStringField(sb, "clock", "System.nanoTime");
		appendLongField(sb, "ts_epoch_ms", System.currentTimeMillis());
		appendLongField(sb, "mono_ns", monoNs);
		appendLongField(sb, "duration_ns", durationNs);
		return sb;
	}

	private static void appendStringField(StringBuilder sb, String key, String value) {
		sb.append(",\"").append(key).append("\":\"");
		appendEscaped(sb, value == null ? "" : value);
		sb.append('"');
	}

	private static void appendLongField(StringBuilder sb, String key, long value) {
		sb.append(",\"").append(key).append("\":").append(value);
	}

	private static void appendBoolField(StringBuilder sb, String key, boolean value) {
		sb.append(",\"").append(key).append("\":").append(value ? "true" : "false");
	}

	private static void appendEscaped(StringBuilder sb, String value) {
		for (int i = 0; i < value.length(); i++) {
			char c = value.charAt(i);
			switch (c) {
				case '\\' -> sb.append("\\\\");
				case '"' -> sb.append("\\\"");
				case '\n' -> sb.append("\\n");
				case '\r' -> sb.append("\\r");
				case '\t' -> sb.append("\\t");
				default -> {
					if (c < 0x20) {
						sb.append(String.format("\\u%04x", (int) c));
					} else {
						sb.append(c);
					}
				}
			}
		}
	}

	private static void finishAndWrite(StringBuilder sb, boolean flushNow) {
		sb.append("}\n");
		String line = sb.toString();
		synchronized (IO_LOCK) {
			if (ioFailed) {
				return;
			}
			try {
				if (writer == null) {
					Path output = getOutputPath();
					Path parent = output.toAbsolutePath().getParent();
					if (parent != null) {
						Files.createDirectories(parent);
					}
					writer = Files.newBufferedWriter(
						output,
						StandardCharsets.UTF_8,
						StandardOpenOption.CREATE,
						StandardOpenOption.APPEND,
						StandardOpenOption.WRITE
					);
					if (!shutdownHookRegistered) {
						shutdownHookRegistered = true;
						Runtime.getRuntime().addShutdownHook(new Thread(EmiPerfProbe::flushQuietly, "emi-perf-probe-flush"));
					}
				}
				writer.write(line);
				if (flushNow) {
					writer.flush();
				}
			} catch (IOException e) {
				ioFailed = true;
			}
		}
	}

	public static void flushQuietly() {
		synchronized (IO_LOCK) {
			if (writer != null) {
				try {
					writer.flush();
				} catch (IOException ignored) {
				}
			}
		}
	}
}
"""
    return template.replace("__DEFAULT_PROFILE__", esc_profile).replace("__DEFAULT_REF__", esc_ref)


def get_anchor_edits(profile: TargetProfile) -> List[AnchorEdit]:
    """Return exact checked anchor edits for the given target profile."""
    emi_search = "xplat/src/main/java/dev/emi/emi/search/EmiSearch.java"
    emi_screen = "xplat/src/main/java/dev/emi/emi/screen/EmiScreenManager.java"
    emi_reload = "xplat/src/main/java/dev/emi/emi/runtime/EmiReloadManager.java"
    handled_mixin = "xplat/src/main/java/dev/emi/emi/mixin/HandledScreenMixin.java"

    if profile.anchor_variant in ("legacy_yarn", "mc_1_21_11_yarn"):
        search_apply_target = (
            "\t\t\tif (worker == currentWorker) {\n"
            "\t\t\t\tEmiSearch.stacks = stacks;\n"
            "\t\t\t\tcurrentWorker = null;\n"
            "\t\t\t\tsearchThread = null;\n"
            "\t\t\t}"
        )
        search_apply_replacement = (
            "\t\t\tif (worker == currentWorker) {\n"
            "\t\t\t\tEmiSearch.stacks = stacks;\n"
            "\t\t\t\tcurrentWorker = null;\n"
            "\t\t\t\tsearchThread = null;\n"
            "\t\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onSearchApplied(worker, stacks);\n"
            "\t\t\t} else {\n"
            '\t\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onSearchCancelled(worker, "stale_worker_discarded");\n'
            "\t\t\t}"
        )
        handled_render_target = "\t\tEmiScreenManager.render(context, mouseX, mouseY, delta);"
        handled_render_replacement = (
            "\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onInventoryFrame(this);\n"
            "\t\tEmiScreenManager.render(context, mouseX, mouseY, delta);"
        )
    elif profile.anchor_variant == "mc_26_4_mojmap":
        search_apply_target = (
            "\t\t\tif (worker == currentWorker) {\n"
            "\t\t\t\tEmiSearch.stacks = stacks;\n"
            "\t\t\t\t// Publish the matching query and its results together. An obsolete\n"
            "\t\t\t\t// worker must never replace the active query after a newer search.\n"
            "\t\t\t\tcompiledQuery = worker.compiled;\n"
            "\t\t\t\tcurrentWorker = null;\n"
            "\t\t\t\tsearchThread = null;\n"
            "\t\t\t}"
        )
        search_apply_replacement = (
            "\t\t\tif (worker == currentWorker) {\n"
            "\t\t\t\tEmiSearch.stacks = stacks;\n"
            "\t\t\t\t// Publish the matching query and its results together. An obsolete\n"
            "\t\t\t\t// worker must never replace the active query after a newer search.\n"
            "\t\t\t\tcompiledQuery = worker.compiled;\n"
            "\t\t\t\tcurrentWorker = null;\n"
            "\t\t\t\tsearchThread = null;\n"
            "\t\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onSearchApplied(worker, stacks);\n"
            "\t\t\t} else {\n"
            '\t\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onSearchCancelled(worker, "stale_worker_discarded");\n'
            "\t\t\t}"
        )
        handled_render_target = "        EmiScreenManager.render(context, mouseX, mouseY, delta);"
        handled_render_replacement = (
            "        dev.emi.emi.runtime.perf.EmiPerfProbe.onInventoryFrame(this);\n"
            "        EmiScreenManager.render(context, mouseX, mouseY, delta);"
        )
    else:
        raise ValueError(f"Unsupported anchor_variant: {profile.anchor_variant!r}")

    return [
        AnchorEdit(
            name="search_bake_start",
            rel_path=emi_search,
            target="\tpublic static void bake() {",
            replacement=(
                "\tpublic static void bake() {\n"
                "\t\tlong __emiPerfBakeStartNs = System.nanoTime();"
            ),
        ),
        AnchorEdit(
            name="search_bake_end",
            rel_path=emi_search,
            target="\t\tEmiSearch.bakedStacks = bakedStacks;",
            replacement=(
                "\t\tEmiSearch.bakedStacks = bakedStacks;\n"
                "\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.recordSearchBake(__emiPerfBakeStartNs, bakedStacks.size());"
            ),
        ),
        AnchorEdit(
            name="search_start",
            rel_path=emi_search,
            target="\t\t\tSearchWorker worker = new SearchWorker(query, EmiScreenManager.getSearchSource());",
            replacement=(
                "\t\t\tList<? extends EmiIngredient> __emiPerfSource = EmiScreenManager.getSearchSource();\n"
                "\t\t\tSearchWorker worker = new SearchWorker(query, __emiPerfSource);\n"
                "\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onSearchStart(worker, query, __emiPerfSource);"
            ),
        ),
        AnchorEdit(
            name="search_apply",
            rel_path=emi_search,
            target=search_apply_target,
            replacement=search_apply_replacement,
        ),
        AnchorEdit(
            name="search_worker_loop_cancel",
            rel_path=emi_search,
            target=(
                "\t\t\t\t\t\tif (this != currentWorker) {\n"
                "\t\t\t\t\t\t\treturn;\n"
                "\t\t\t\t\t\t}"
            ),
            replacement=(
                "\t\t\t\t\t\tif (this != currentWorker) {\n"
                '\t\t\t\t\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onSearchCancelled(this, "superseded_in_loop");\n'
                "\t\t\t\t\t\t\treturn;\n"
                "\t\t\t\t\t\t}"
            ),
        ),
        AnchorEdit(
            name="search_worker_exception_cancel",
            rel_path=emi_search,
            target='\t\t\t\tEmiLog.error("Error when attempting to search:", e);',
            replacement=(
                '\t\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onSearchCancelled(this, "worker_exception");\n'
                '\t\t\t\tEmiLog.error("Error when attempting to search:", e);'
            ),
        ),
        AnchorEdit(
            name="sidebar_recalculate_consume",
            rel_path=emi_screen,
            target=(
                "\t\t\tif (searchedStacks != EmiSearch.stacks) {\n"
                "\t\t\t\tsearchPanel.space.batcher.repopulate();\n"
                "\t\t\t\tsearchedStacks = EmiSearch.stacks;\n"
                "\t\t\t}"
            ),
            replacement=(
                "\t\t\tif (searchedStacks != EmiSearch.stacks) {\n"
                "\t\t\t\tlong __emiPerfRecalcStartNs = System.nanoTime();\n"
                "\t\t\t\tList<? extends EmiIngredient> __emiPerfConsumed = EmiSearch.stacks;\n"
                "\t\t\t\tsearchPanel.space.batcher.repopulate();\n"
                "\t\t\t\tsearchedStacks = __emiPerfConsumed;\n"
                "\t\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.onSidebarRecalculateConsumed(__emiPerfConsumed, __emiPerfRecalcStartNs);\n"
                "\t\t\t}"
            ),
        ),
        AnchorEdit(
            name="reload_start",
            rel_path=emi_reload,
            target="\t\t\t\t\tlong reloadStart = System.currentTimeMillis();",
            replacement=(
                "\t\t\t\t\tlong reloadStart = System.currentTimeMillis();\n"
                "\t\t\t\t\tlong __emiPerfReloadStartNs = System.nanoTime();"
            ),
        ),
        AnchorEdit(
            name="reload_complete",
            rel_path=emi_reload,
            target=(
                '\t\t\t\t\tEmiLog.info("Reloaded EMI in " + (System.currentTimeMillis() - reloadStart) + "ms");\n'
                "\t\t\t\t\tstatus = 2;"
            ),
            replacement=(
                '\t\t\t\t\tEmiLog.info("Reloaded EMI in " + (System.currentTimeMillis() - reloadStart) + "ms");\n'
                "\t\t\t\t\tstatus = 2;\n"
                "\t\t\t\t\tdev.emi.emi.runtime.perf.EmiPerfProbe.recordReloadComplete(__emiPerfReloadStartNs, status);"
            ),
        ),
        AnchorEdit(
            name="inventory_frame_interval",
            rel_path=handled_mixin,
            target=handled_render_target,
            replacement=handled_render_replacement,
        ),
    ]


def apply_instrumentation(
    workspace_dir: Path,
    profile: TargetProfile,
    edits: Sequence[AnchorEdit] | None = None,
) -> InstrumentationResult:
    """Validate all anchors first, then write EmiPerfProbe and patched Java copies.

    Validation runs across all files before any file is written, so a failed anchor
    never leaves partial instrumentation behind.
    """
    anchor_edits = list(edits if edits is not None else get_anchor_edits(profile))

    grouped: Dict[str, List[AnchorEdit]] = {}
    for edit in anchor_edits:
        grouped.setdefault(edit.rel_path, []).append(edit)

    prepared_writes: List[Tuple[Path, str]] = []
    applied_anchor_names: List[str] = []

    for rel_path, file_edits in grouped.items():
        abs_path = workspace_dir / rel_path
        if not abs_path.is_file():
            raise FileNotFoundError(
                f"Expected target Java file not found in disposable workspace: {abs_path}"
            )
        raw_text = abs_path.read_text(encoding="utf-8")
        line_ending = "\r\n" if "\r\n" in raw_text else "\n"
        normalized = raw_text.replace("\r\n", "\n")

        for edit in file_edits:
            count = normalized.count(edit.target)
            if count != edit.expected_count:
                raise AnchorMismatchError(
                    profile_name=profile.name,
                    rel_path=rel_path,
                    anchor_name=edit.name,
                    expected_count=edit.expected_count,
                    actual_count=count,
                )
            normalized = normalized.replace(edit.target, edit.replacement, edit.expected_count)
            applied_anchor_names.append(f"{rel_path}:{edit.name}")

        final_text = normalized.replace("\n", line_ending) if line_ending == "\r\n" else normalized
        prepared_writes.append((abs_path, final_text))

    probe_path = workspace_dir / PROBE_REL_PATH
    probe_path.parent.mkdir(parents=True, exist_ok=True)
    probe_path.write_text(render_probe_java(profile.name, profile.git_ref), encoding="utf-8")

    modified_files: List[str] = []
    for abs_path, content in prepared_writes:
        abs_path.write_text(content, encoding="utf-8")
        modified_files.append(abs_path.relative_to(workspace_dir).as_posix())

    return InstrumentationResult(
        profile_name=profile.name,
        git_ref=profile.git_ref,
        probe_rel_path=PROBE_REL_PATH,
        modified_files=tuple(modified_files),
        applied_anchors=tuple(applied_anchor_names),
    )
