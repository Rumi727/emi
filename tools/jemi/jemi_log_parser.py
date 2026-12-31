#!/usr/bin/env python3
"""
Log parser and invariant validator for the real JEMI ghost-ingredient drag-and-drop
integration test (`[JEMI-DRAG-FIXTURE]` telemetry).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Iterable


JEP_INDEX_RE = re.compile(
    r"(?:\[JEMI-DRAG-FIXTURE\]\s+JEP_INDEX\s+)?"
    r"totalRecipes=(?P<total>\d+)\s+"
    r"jepCategories=(?P<cats>\d+)\s+"
    r"jepRecipes=(?P<recipes>\d+)\s+"
    r"categories=\[(?P<cat_list>[^\]]*)\]"
)

CATEGORY_ENTRY_RE = re.compile(r"^\s*(?P<id>[^()\s,]+)\((?P<count>\d+)\)\s*$")

CALLBACK_RE = re.compile(
    r"\[JEMI-DRAG-FIXTURE\]\s+CALLBACK\s+"
    r"seq=(?P<seq>\d+)\s+"
    r"event=(?P<event>\S+)\s+"
    r"handler=(?P<handler>\S+)\s+"
    r"slot=(?P<slot>\S+)"
    r"(?P<rest>.*)$"
)

DO_START_RE = re.compile(r"\bdoStart=(true|false)\b")
INGREDIENT_RE = re.compile(r"\bingredient=(.+?)(?=\s+rect=|$)")
RECT_RE = re.compile(r"\brect=(-?\d+),(-?\d+),(-?\d+),(-?\d+)\b")

EXPECTED_HANDLERS: tuple[tuple[str, str], ...] = (
    ("handler-1", "slot1"),
    ("handler-2", "slot2"),
)
EXPECTED_ACCEPT_HANDLER = ("handler-2", "slot2")
VALID_EVENT_TYPES = frozenset({"start", "accept", "complete"})


@dataclass(frozen=True)
class JepIndexInfo:
    total_recipes: int
    jep_categories: int
    jep_recipes: int
    categories: list[tuple[str, int]]
    raw: str


@dataclass(frozen=True)
class CallbackEvent:
    seq: int
    event: str
    handler: str
    slot: str
    do_start: bool | None = None
    ingredient: str | None = None
    rect: tuple[int, int, int, int] | None = None
    raw: str = ""


@dataclass
class ValidationResult:
    passed: bool
    errors: list[str] = field(default_factory=list)
    jep_index: JepIndexInfo | None = None
    test1_events: list[CallbackEvent] = field(default_factory=list)
    test2_events: list[CallbackEvent] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "errors": list(self.errors),
            "jep_index": asdict(self.jep_index) if self.jep_index is not None else None,
            "test1_events": [asdict(ev) for ev in self.test1_events],
            "test2_events": [asdict(ev) for ev in self.test2_events],
        }


def parse_jep_index(text: str | None) -> JepIndexInfo | None:
    if not text:
        return None
    m = JEP_INDEX_RE.search(text)
    if not m:
        return None
    categories: list[tuple[str, int]] = []
    cat_list = m.group("cat_list").strip()
    if cat_list:
        for item in cat_list.split(","):
            cm = CATEGORY_ENTRY_RE.match(item)
            if not cm:
                return None
            categories.append((cm.group("id"), int(cm.group("count"))))
    return JepIndexInfo(
        total_recipes=int(m.group("total")),
        jep_categories=int(m.group("cats")),
        jep_recipes=int(m.group("recipes")),
        categories=categories,
        raw=m.group(0),
    )


def parse_callback_line(line: str) -> CallbackEvent | None:
    m = CALLBACK_RE.search(line)
    if not m:
        return None
    rest = m.group("rest") or ""

    do_start: bool | None = None
    m_ds = DO_START_RE.search(rest)
    if m_ds:
        do_start = m_ds.group(1) == "true"

    ingredient: str | None = None
    m_ing = INGREDIENT_RE.search(rest)
    if m_ing:
        ingredient = m_ing.group(1).strip()

    rect: tuple[int, int, int, int] | None = None
    m_rect = RECT_RE.search(rest)
    if m_rect:
        rect = (
            int(m_rect.group(1)),
            int(m_rect.group(2)),
            int(m_rect.group(3)),
            int(m_rect.group(4)),
        )

    return CallbackEvent(
        seq=int(m.group("seq")),
        event=m.group("event"),
        handler=m.group("handler"),
        slot=m.group("slot"),
        do_start=do_start,
        ingredient=ingredient,
        rect=rect,
        raw=m.group(0),
    )


def parse_callbacks(lines: Iterable[str] | str) -> list[CallbackEvent]:
    if isinstance(lines, str):
        raw_lines: Iterable[str] = lines.splitlines()
    else:
        raw_lines = lines
    events: list[CallbackEvent] = []
    for line in raw_lines:
        ev = parse_callback_line(line)
        if ev is not None:
            events.append(ev)
    return events


def validate_jep_index(jep: JepIndexInfo | None) -> list[str]:
    errors: list[str] = []
    if jep is None:
        return ["JEP_INDEX event is missing or malformed"]
    if jep.total_recipes <= 0:
        errors.append(f"JEP_INDEX totalRecipes must be > 0, got {jep.total_recipes}")
    if jep.jep_categories <= 0:
        errors.append(f"JEP_INDEX jepCategories must be > 0, got {jep.jep_categories}")
    if jep.jep_recipes <= 0:
        errors.append(f"JEP_INDEX jepRecipes must be > 0, got {jep.jep_recipes}")
    if not jep.categories:
        errors.append("JEP_INDEX categories list must be non-empty")
    else:
        if len(jep.categories) != jep.jep_categories:
            errors.append(
                f"JEP_INDEX categories count ({len(jep.categories)}) does not match jepCategories ({jep.jep_categories})"
            )
        non_positive = [f"{cid}({cnt})" for cid, cnt in jep.categories if cnt <= 0]
        if non_positive:
            errors.append(f"JEP_INDEX categories must have positive counts, got {non_positive}")
    return errors


def _validate_common_phase(events: list[CallbackEvent], phase: str) -> tuple[list[str], list[CallbackEvent], list[CallbackEvent], list[CallbackEvent]]:
    errors: list[str] = []
    if not events:
        return [f"{phase}: no callback events recorded"], [], [], []

    prev_seq = -1
    for ev in events:
        if ev.seq <= prev_seq:
            errors.append(f"{phase}: callback seq numbers must strictly increase (saw {ev.seq} after {prev_seq})")
        prev_seq = ev.seq
        if ev.event not in VALID_EVENT_TYPES:
            errors.append(f"{phase}: unknown callback event type {ev.event!r} (seq={ev.seq})")

    starts = [ev for ev in events if ev.event == "start"]
    accepts = [ev for ev in events if ev.event == "accept"]
    completes = [ev for ev in events if ev.event == "complete"]

    # Validate start events: both handlers once with doStart=true
    if len(starts) != len(EXPECTED_HANDLERS):
        errors.append(f"{phase}: expected exactly {len(EXPECTED_HANDLERS)} start events, got {len(starts)}")
    for handler, slot in EXPECTED_HANDLERS:
        matching = [ev for ev in starts if (ev.handler, ev.slot) == (handler, slot)]
        if len(matching) != 1:
            errors.append(f"{phase}: expected exactly 1 start for {handler}/{slot}, got {len(matching)}")
        else:
            st = matching[0]
            if st.do_start is not True:
                errors.append(f"{phase}: expected doStart=true for {handler}/{slot}, got {st.do_start}")
            if not st.ingredient:
                errors.append(f"{phase}: missing ingredient on start for {handler}/{slot}")
            if st.rect is None or st.rect[2] <= 0 or st.rect[3] <= 0:
                errors.append(f"{phase}: invalid rect on start for {handler}/{slot}: {st.rect}")

    # Validate complete events: both handlers once
    if len(completes) != len(EXPECTED_HANDLERS):
        errors.append(f"{phase}: expected exactly {len(EXPECTED_HANDLERS)} complete events, got {len(completes)}")
    for handler, slot in EXPECTED_HANDLERS:
        matching = [ev for ev in completes if (ev.handler, ev.slot) == (handler, slot)]
        if len(matching) != 1:
            errors.append(f"{phase}: expected exactly 1 complete for {handler}/{slot}, got {len(matching)}")

    unexpected_completes = [
        ev for ev in completes if (ev.handler, ev.slot) not in EXPECTED_HANDLERS
    ]
    if unexpected_completes:
        errors.append(
            f"{phase}: unexpected complete handler(s): {[(ev.handler, ev.slot) for ev in unexpected_completes]}"
        )

    if starts and completes:
        max_start_seq = max(ev.seq for ev in starts)
        min_complete_seq = min(ev.seq for ev in completes)
        if min_complete_seq <= max_start_seq:
            errors.append(
                f"{phase}: complete event (seq={min_complete_seq}) occurred before all starts finished (max start seq={max_start_seq})"
            )

    return errors, starts, accepts, completes


def validate_drag_drop_phase(events: list[CallbackEvent], phase: str = "test1_drag_drop") -> list[str]:
    errors, starts, accepts, completes = _validate_common_phase(events, phase)

    if len(accepts) != 1:
        errors.append(
            f"{phase}: expected exactly 1 accept event (handler-2/slot2), got {len(accepts)}: "
            f"{[(ev.handler, ev.slot, ev.seq) for ev in accepts]}"
        )
    else:
        acc = accepts[0]
        if (acc.handler, acc.slot) != EXPECTED_ACCEPT_HANDLER:
            errors.append(
                f"{phase}: expected accept on {EXPECTED_ACCEPT_HANDLER[0]}/{EXPECTED_ACCEPT_HANDLER[1]}, "
                f"got {acc.handler}/{acc.slot}"
            )
        if not acc.ingredient:
            errors.append(f"{phase}: missing ingredient on accept event (seq={acc.seq})")
        if starts:
            max_start_seq = max(ev.seq for ev in starts)
            if acc.seq <= max_start_seq:
                errors.append(
                    f"{phase}: accept (seq={acc.seq}) must occur after all starts (max start seq={max_start_seq})"
                )
        if completes:
            min_complete_seq = min(ev.seq for ev in completes)
            if acc.seq >= min_complete_seq:
                errors.append(
                    f"{phase}: accept (seq={acc.seq}) must occur before completes (min complete seq={min_complete_seq})"
                )

    return errors


def validate_drag_cancel_phase(events: list[CallbackEvent], phase: str = "test2_drag_cancel") -> list[str]:
    errors, _starts, accepts, _completes = _validate_common_phase(events, phase)

    if accepts:
        errors.append(
            f"{phase}: expected 0 accept events on cancel, got {len(accepts)}: "
            f"{[(ev.handler, ev.slot, ev.seq) for ev in accepts]}"
        )

    return errors


def validate_run_result(
    jep_index_raw: str | None,
    test1_lines: Iterable[str] | str,
    test2_lines: Iterable[str] | str,
) -> ValidationResult:
    jep = parse_jep_index(jep_index_raw)
    t1_events = parse_callbacks(test1_lines)
    t2_events = parse_callbacks(test2_lines)

    errors: list[str] = []
    errors.extend(validate_jep_index(jep))
    errors.extend(validate_drag_drop_phase(t1_events, "test1_drag_drop"))
    errors.extend(validate_drag_cancel_phase(t2_events, "test2_drag_cancel"))

    if t1_events and t2_events:
        max_t1 = max(ev.seq for ev in t1_events)
        min_t2 = min(ev.seq for ev in t2_events)
        if min_t2 <= max_t1:
            errors.append(
                f"test2_drag_cancel seq ({min_t2}) must be greater than test1_drag_drop max seq ({max_t1})"
            )

    return ValidationResult(
        passed=len(errors) == 0,
        errors=errors,
        jep_index=jep,
        test1_events=t1_events,
        test2_events=t2_events,
    )


def evaluate_session_outcome(
    driver_exit_code: int | None,
    compositor_exit_code: int | None,
    validation: ValidationResult | None,
) -> dict:
    """
    Separate headless compositor (gamescope) exit status from the XTest driver and
    telemetry validation verdict.

    gamescope --backend headless can exit with a signal during teardown even after
    the driver and Minecraft client finished cleanly. Therefore:
      - Overall PASS requires driver_exit_code == 0 and validation.passed == True.
      - Non-zero compositor_exit_code when driver & validation succeeded is recorded
        separately as a teardown warning instead of masking a valid test result.
      - Missing driver_exit_code (e.g. compositor failed before driver ran) fails.
    """
    failure_reasons: list[str] = []
    if driver_exit_code is None:
        failure_reasons.append(
            f"driver did not produce an exit status (compositor_exit_code={compositor_exit_code})"
        )
    elif driver_exit_code != 0:
        failure_reasons.append(f"driver exited with non-zero code {driver_exit_code}")

    if validation is None:
        failure_reasons.append("driver result was missing or could not be validated")
    elif not validation.passed:
        failure_reasons.extend(validation.errors)

    passed = len(failure_reasons) == 0
    compositor_teardown_warning = (
        passed and compositor_exit_code is not None and compositor_exit_code != 0
    )

    return {
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "driver_exit_code": driver_exit_code,
        "compositor_exit_code": compositor_exit_code,
        "compositor_teardown_warning": compositor_teardown_warning,
        "failure_reasons": failure_reasons,
    }
