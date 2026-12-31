"""JSONL raw performance record reader and statistical summarizer (stdlib only)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


METRIC_LABELS: Dict[str, str] = {
    "search_apply": "EmiSearch.search -> accepted apply (same worker only)",
    "search_sidebar_recalculate": "First sidebar recalculate consuming applied search result (apply -> recalculate)",
    "search_sidebar_recalculate_work": "First sidebar recalculate repopulate work only",
    "search_bake": "EmiSearch.bake duration",
    "reload_complete": "EMI reload completion duration",
    "inventory_frame_cpu_wall_interval": "Inventory frame-to-frame CPU wall interval (NOT GPU frame time)",
}


def percentile_nearest_rank(values: Sequence[float], pct: float) -> float:
    """Compute percentile (0..100) using linear interpolation on sorted values."""
    if not values:
        raise ValueError("Cannot compute percentile of empty sequence")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def compute_stats_ms(durations_ns: Sequence[int | float]) -> Dict[str, Any]:
    """Compute count, min, median, p95, max, mean in milliseconds from nanosecond samples."""
    count = len(durations_ns)
    if count == 0:
        return {
            "count": 0,
            "min_ms": None,
            "median_ms": None,
            "p95_ms": None,
            "max_ms": None,
            "mean_ms": None,
        }
    ms_values = [float(ns) / 1_000_000.0 for ns in durations_ns]
    return {
        "count": count,
        "min_ms": round(min(ms_values), 4),
        "median_ms": round(percentile_nearest_rank(ms_values, 50.0), 4),
        "p95_ms": round(percentile_nearest_rank(ms_values, 95.0), 4),
        "max_ms": round(max(ms_values), 4),
        "mean_ms": round(sum(ms_values) / count, 4),
    }


def load_jsonl_records(paths: Iterable[Path]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for path in paths:
        with path.open("r", encoding="utf-8") as handle:
            for line_no, raw_line in enumerate(handle, start=1):
                stripped = raw_line.strip()
                if not stripped:
                    continue
                try:
                    record = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{line_no}: {exc}") from exc
                if not isinstance(record, dict):
                    raise ValueError(f"Expected JSON object at {path}:{line_no}")
                records.append(record)
    return records


def summarize_records(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize JSONL records grouped by profile/ref.

    Important invariants:
    - Only search_apply records with worker_matched != False are included in search_apply stats.
    - Discarded stale workers / superseded searches (search_cancelled, or worker_matched == False)
      are reported separately under cancellations and excluded from accepted search_apply stats.
    - Inventory frame intervals are explicitly labeled as CPU wall intervals (not GPU).
    """
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in records:
        profile = str(rec.get("profile") or rec.get("ref") or "unknown")
        grouped[profile].append(rec)

    profiles_summary: Dict[str, Any] = {}
    for profile, items in sorted(grouped.items()):
        ref = str(items[0].get("ref") or profile) if items else profile
        metric_samples: Dict[str, List[float]] = {key: [] for key in METRIC_LABELS}
        cancelled_reasons: Counter[str] = Counter()
        cancelled_durations_ns: List[float] = []
        discarded_mismatched_apply = 0
        unknown_events: Counter[str] = Counter()

        for rec in items:
            event = rec.get("event")
            duration_ns = rec.get("duration_ns")

            if event == "search_apply":
                if rec.get("worker_matched", True) is False:
                    discarded_mismatched_apply += 1
                    cancelled_reasons["mismatched_worker_apply"] += 1
                    if isinstance(duration_ns, (int, float)):
                        cancelled_durations_ns.append(float(duration_ns))
                    continue
                if isinstance(duration_ns, (int, float)):
                    metric_samples["search_apply"].append(float(duration_ns))
            elif event == "search_cancelled":
                reason = str(rec.get("reason") or "unknown")
                cancelled_reasons[reason] += 1
                if isinstance(duration_ns, (int, float)):
                    cancelled_durations_ns.append(float(duration_ns))
            elif event == "search_sidebar_recalculate":
                apply_to_recalc = rec.get("apply_to_recalculate_ns", duration_ns)
                if isinstance(apply_to_recalc, (int, float)):
                    metric_samples["search_sidebar_recalculate"].append(float(apply_to_recalc))
                work_ns = rec.get("recalculate_work_ns")
                if isinstance(work_ns, (int, float)):
                    metric_samples["search_sidebar_recalculate_work"].append(float(work_ns))
            elif event == "search_bake":
                if isinstance(duration_ns, (int, float)):
                    metric_samples["search_bake"].append(float(duration_ns))
            elif event == "reload_complete":
                if isinstance(duration_ns, (int, float)):
                    metric_samples["reload_complete"].append(float(duration_ns))
            elif event == "inventory_frame_cpu_wall_interval":
                if isinstance(duration_ns, (int, float)):
                    metric_samples["inventory_frame_cpu_wall_interval"].append(float(duration_ns))
            else:
                unknown_events[str(event)] += 1

        metrics_out: Dict[str, Any] = {}
        for key, label in METRIC_LABELS.items():
            entry = {
                "label": label,
                **compute_stats_ms(metric_samples[key]),
            }
            if key == "inventory_frame_cpu_wall_interval":
                entry["timing_domain"] = "cpu_wall_interval_not_gpu"
            metrics_out[key] = entry

        profiles_summary[profile] = {
            "profile": profile,
            "ref": ref,
            "total_records": len(items),
            "metrics": metrics_out,
            "search_cancellations": {
                "total": sum(cancelled_reasons.values()),
                "by_reason": dict(sorted(cancelled_reasons.items())),
                "discarded_mismatched_apply": discarded_mismatched_apply,
                "duration_ms": compute_stats_ms(cancelled_durations_ns),
            },
            "unknown_events": dict(sorted(unknown_events.items())),
        }

    return {
        "schema_version": 1,
        "total_records": len(records),
        "profiles": profiles_summary,
    }


def format_markdown_summary(summary: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# EMI Performance Measurement Summary",
        "",
        f"- Total raw records: `{summary['total_records']}`",
        "",
    ]
    for profile, data in summary["profiles"].items():
        lines.append(f"## Profile: `{profile}` (ref: `{data['ref']}`)")
        lines.append("")
        lines.append("| Metric | Count | Median (ms) | p95 (ms) | Min (ms) | Max (ms) |")
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
        for key, metric in data["metrics"].items():
            med = "-" if metric["median_ms"] is None else f"{metric['median_ms']:.4f}"
            p95 = "-" if metric["p95_ms"] is None else f"{metric['p95_ms']:.4f}"
            mn = "-" if metric["min_ms"] is None else f"{metric['min_ms']:.4f}"
            mx = "-" if metric["max_ms"] is None else f"{metric['max_ms']:.4f}"
            lines.append(f"| {metric['label']} | {metric['count']} | {med} | {p95} | {mn} | {mx} |")
        canc = data["search_cancellations"]
        lines.append("")
        lines.append(
            f"- Search cancellations (excluded from accepted `search_apply`): "
            f"`{canc['total']}` ({canc['by_reason']})"
        )
        lines.append(
            "- Note: `inventory_frame_cpu_wall_interval` measures CPU wall-clock frame-to-frame "
            "intervals (`System.nanoTime`), NOT GPU frame time."
        )
        lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize EMI performance JSONL records.")
    parser.add_argument("inputs", nargs="+", type=Path, help="One or more JSONL files")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON summary output path")
    parser.add_argument("--md-out", type=Path, default=None, help="Optional Markdown summary output path")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args(argv)

    records = load_jsonl_records(args.inputs)
    summary = summarize_records(records)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(format_markdown_summary(summary), encoding="utf-8")

    if args.format == "json":
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(format_markdown_summary(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
