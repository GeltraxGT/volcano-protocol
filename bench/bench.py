#!/usr/bin/env python3
"""Volcano Protocol benchmark — simulation only.

Runs every policy x every scenario over >= 5 seeds against the real
simulator core (``volcano.core.run_scenario``), aggregates the mean of
each numeric metric per cell, and writes ``bench/results.json``.

Honesty rule (CONTRACT.md / SPEC.md Section 11): results are written
ONLY from real core runs. If the core cannot be imported, this script
prints a refusal, exits 2, and writes nothing. It never fabricates,
interpolates, or reuses stale numbers.

Exit codes: 0 ok, 2 usage error or refusal (no core), 1 run error.
"""

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "bench", "results.json")
DEFAULT_SEEDS = (42, 43, 44, 45, 46)
MIN_SEEDS = 5
DEFAULT_TICKS = 300

# Numeric result keys from the contract schema, aggregated as means.
# Series keys and identifiers (policy/scenario/seed) are not averaged.
METRIC_KEYS = (
    "jobs_in",
    "volume_in",
    "volume_completed",
    "volume_lost",
    "volume_vented",
    "eruptions",
    "peak_downstream_rate",
    "mean_latency",
    "p95_latency",
    "max_pressure",
    "ash_integral",
    "lava_writes",
    "stored_volume",
)

_UNSET = object()


def load_core():
    """Import volcano.core, returning the module or None if unavailable.

    The repository root is added to sys.path so this works both as
    ``python3 bench/bench.py`` and when imported from tests.
    """
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    try:
        from volcano import core
    except Exception:
        return None
    # A core missing the contract API is as good as no core.
    for attr in ("run_scenario", "POLICIES", "SCENARIOS"):
        if not hasattr(core, attr):
            return None
    return core


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def aggregate(runs):
    """Mean of each numeric metric across runs (missing keys skipped)."""
    mean = {}
    for key in METRIC_KEYS:
        values = [run[key] for run in runs if _is_number(run.get(key))]
        if values:
            mean[key] = sum(values) / len(values)
    return mean


def run_bench(core, seeds=DEFAULT_SEEDS, ticks=DEFAULT_TICKS):
    """Run the full policy x scenario matrix. Returns the results dict.

    Raises whatever run_scenario raises; callers decide the exit code.
    Nothing is written here — writing happens only after every run in
    the matrix has completed for real.
    """
    results = {}
    for policy in core.POLICIES:
        results[policy] = {}
        for scenario in core.SCENARIOS:
            runs = [
                core.run_scenario(policy, scenario, seed=seed, ticks=ticks)
                for seed in seeds
            ]
            results[policy][scenario] = {
                "runs": len(runs),
                "seeds": list(seeds),
                "mean": aggregate(runs),
            }
    return {
        "generated_by": "bench/bench.py",
        "note": (
            "Simulation results from real volcano.core runs only. "
            "Means over the recorded seeds; see SPEC.md Section 11."
        ),
        "ticks": ticks,
        "seeds": list(seeds),
        "policies": list(core.POLICIES),
        "scenarios": list(core.SCENARIOS),
        "results": results,
    }


def _print_summary(payload, out_path):
    print("Volcano Protocol benchmark (simulation, real core runs)")
    print(
        "ticks=%d seeds=%s -> %s"
        % (payload["ticks"], ",".join(str(s) for s in payload["seeds"]), out_path)
    )
    for policy in payload["policies"]:
        for scenario in payload["scenarios"]:
            mean = payload["results"][policy][scenario]["mean"]
            print(
                "%-8s %-13s completed=%9.2f lost=%8.2f vented=%8.2f "
                "eruptions=%5.2f peak_down=%8.2f mean_lat=%7.2f "
                "p95_lat=%7.2f ash=%8.2f"
                % (
                    policy,
                    scenario,
                    mean.get("volume_completed", float("nan")),
                    mean.get("volume_lost", float("nan")),
                    mean.get("volume_vented", float("nan")),
                    mean.get("eruptions", float("nan")),
                    mean.get("peak_downstream_rate", float("nan")),
                    mean.get("mean_latency", float("nan")),
                    mean.get("p95_latency", float("nan")),
                    mean.get("ash_integral", float("nan")),
                )
            )


def main(argv=None, core=_UNSET, out_path=None):
    """Bench entry point. Returns an exit code (0/1/2).

    ``core`` is injectable for tests: pass None to exercise the refusal
    path, or a fake core object to exercise aggregation. When omitted,
    the real ``volcano.core`` is imported. ``out_path`` overrides the
    default ``bench/results.json`` location.
    """
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description="Run all Volcano Protocol policies x scenarios "
        "(simulation) and write bench/results.json from real core runs.",
    )
    parser.add_argument(
        "--ticks", type=int, default=DEFAULT_TICKS,
        help="ticks per run (default %(default)s)",
    )
    parser.add_argument(
        "--seed-base", type=int, default=DEFAULT_SEEDS[0],
        help="first seed; seeds run consecutively (default %(default)s)",
    )
    parser.add_argument(
        "--seeds", type=int, default=len(DEFAULT_SEEDS),
        help="number of seeds per cell, minimum %d (default %%(default)s)"
        % MIN_SEEDS,
    )
    parser.add_argument(
        "--out", default=None,
        help="output path (default bench/results.json)",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse usage error / --help
        return int(exc.code or 0)

    if args.ticks <= 0:
        print("error: --ticks must be positive", file=sys.stderr)
        return 2
    if args.seeds < MIN_SEEDS:
        print(
            "error: --seeds must be at least %d (SPEC.md measurement rules)"
            % MIN_SEEDS,
            file=sys.stderr,
        )
        return 2

    if core is _UNSET:
        core = load_core()
    if core is None:
        print(
            "refusing to benchmark: volcano.core is not available, so "
            "there are no real runs to report. Writing nothing.",
            file=sys.stderr,
        )
        return 2

    seeds = tuple(args.seed_base + i for i in range(args.seeds))
    try:
        payload = run_bench(core, seeds=seeds, ticks=args.ticks)
    except Exception as exc:  # a failed run invalidates the batch
        print("error: benchmark run failed: %s" % exc, file=sys.stderr)
        return 1

    target = out_path or args.out or DEFAULT_OUT
    tmp_path = target + ".tmp"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
        with open(tmp_path, "w") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp_path, target)
    except OSError as exc:
        print("error: could not write %s: %s" % (target, exc), file=sys.stderr)
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        return 1

    _print_summary(payload, target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
