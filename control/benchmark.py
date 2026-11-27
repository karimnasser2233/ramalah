"""benchmark.py — measure human-likeness honestly (v3b #50).

Scores Ramalah's own control on self-hosted test pages / recorded
traces: movement-path curvature, timing distributions, pause
patterns, scroll behaviour. The score verifies Ramalah's own realism
and catches regressions after an update.

It is a REPORT, never a deception tool: it is never used to evade
a check or impersonate a person. The measurement exists so the team
can say "our control is human-like" with evidence, and so Karim can
see the number move as the proposals land.
"""

from __future__ import annotations

import json
import math
import os
import statistics

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPORTS_DIR = os.path.join(_HERE, "benchmarks")


def _path_curvature(points):
    """How curved is a mouse path? 0.0 = perfectly straight (a
    script), higher = more bow. Human paths bow a little (0.02–0.15
    of the path length); a teleport has no path at all."""
    if not points or len(points) < 3:
        return 0.0
    (x0, y0), (x1, y1) = points[0], points[-1]
    straight = math.hypot(x1 - x0, y1 - y0)
    if straight < 1:
        return 0.0
    # Max perpendicular deviation from the straight line, normalised.
    max_dev = 0.0
    for (x, y) in points[1:-1]:
        dev = abs((y1 - y0) * x - (x1 - x0) * y + x1 * y0 - y1 * x0) \
            / straight
        max_dev = max(max_dev, dev)
    return max_dev / straight


def _timing_variation(delays):
    """Coefficient of variation of inter-key / inter-move delays.
    A fixed interval (machine) has ~0 variation; human typing is
    0.3–0.8."""
    if not delays or len(delays) < 2:
        return 0.0
    mean = statistics.mean(delays)
    if mean <= 0:
        return 0.0
    return statistics.pstdev(delays) / mean


def _score_component(value, low, high):
    """Map a measurement to 0–100: full marks inside [low, high],
    falling off linearly outside it."""
    if low <= value <= high:
        return 100.0
    if value < low:
        return max(0.0, 100.0 * value / low) if low > 0 else 0.0
    return max(0.0, 100.0 * (1.0 - (value - high) / max(high, 0.01)))


def score_trace(trace):
    """Score one recorded trace.

    trace = {"paths": [[(x, y), ...], ...],
             "typing_delays": [seconds, ...],
             "hover_pauses": [seconds, ...],
             "scroll_chunks": [lines, ...],
             "double_click_intervals": [seconds, ...]}
    Returns {"score": 0–100, "components": {...}, "verdict": str}.
    """
    paths = trace.get("paths", [])
    curvatures = [_path_curvature(p) for p in paths]
    curvature = statistics.mean(curvatures) if curvatures else 0.0
    typing_cv = _timing_variation(trace.get("typing_delays", []))
    hovers = trace.get("hover_pauses", [])
    hover_ok = (statistics.mean(hovers) if hovers else 0.0)
    chunks = trace.get("scroll_chunks", [])
    chunk_cv = _timing_variation([abs(c) for c in chunks]) if chunks else 0.0
    dbl = trace.get("double_click_intervals", [])
    dbl_cv = _timing_variation(dbl) if len(dbl) >= 2 else \
        (0.5 if dbl else 0.0)

    components = {
        "movement_curvature": round(_score_component(curvature, 0.02, 0.20), 1),
        "typing_variation": round(_score_component(typing_cv, 0.3, 0.9), 1),
        "hover_pause": round(_score_component(hover_ok, 0.08, 0.25), 1),
        "scroll_variation": round(_score_component(chunk_cv, 0.2, 0.9), 1),
        "double_click_variation": round(_score_component(dbl_cv, 0.1, 0.6), 1),
    }
    score = round(sum(components.values()) / len(components), 1)
    if score >= 80:
        verdict = "human-like — the trace reads like a person"
    elif score >= 55:
        verdict = "mixed — some machine-like habits remain"
    else:
        verdict = "machine-like — straight paths / fixed timing dominate"
    return {"score": score, "components": components, "verdict": verdict,
            "measurements": {
                "mean_curvature": round(curvature, 4),
                "typing_cv": round(typing_cv, 3),
                "mean_hover_pause_s": round(hover_ok, 3),
                "scroll_chunk_cv": round(chunk_cv, 3),
                "double_click_cv": round(dbl_cv, 3),
                "paths_scored": len(paths)}}


def run_self_test(dry_run=True):
    """Generate a dry-run trace with the real human_input helpers
    and score it. No real mouse moves; proves the pipeline end to
    end on any machine (including this Linux VM)."""
    import sys
    sys.path.insert(0, _HERE)
    import human_input as hi

    paths, delays, hovers, chunks, dbl = [], [], [], [], []
    rng_seed = 7
    import random
    rng = random.Random(rng_seed)
    for (a, b) in [((100, 100), (900, 500)), ((900, 500), (300, 700)),
                   ((300, 700), (1200, 200))]:
        paths.append(hi.bezier_path(a, b, steps=24, rng=rng))
        hovers.append(hi.sample_hover_pause(rng))
    for ch in "hello, world 123":
        delays.append(hi.sample_typing_delay(ch, rng=rng))
    for _ in range(6):
        chunks.append(rng.randint(2, 5))
    for _ in range(3):
        dbl.append(hi.sample_double_click_interval(rng))
    result = score_trace({"paths": paths, "typing_delays": delays,
                          "hover_pauses": hovers, "scroll_chunks": chunks,
                          "double_click_intervals": dbl})
    result["dry_run"] = bool(dry_run)
    return result


def save_report(result, name="latest"):
    """Save a benchmark report to control/benchmarks/<name>.json."""
    os.makedirs(_REPORTS_DIR, exist_ok=True)
    path = os.path.join(_REPORTS_DIR, "%s.json" % name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return path


if __name__ == "__main__":
    import sys
    result = run_self_test()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("report:", save_report(result))
    sys.exit(0 if result["score"] >= 55 else 1)
