# Volcano Protocol — binding contract

Simulation, labelled everywhere. Python stdlib only. Deterministic per seed.
Never fabricate benchmark results: bench refuses (exit 2) if core absent.

## Model
A pressure system for accumulating work. Jobs arrive into a magma chamber
(backlog). Pressure = stored volume / chamber capacity. Downstream drains at
a finite rate. Vents open at pressure thresholds and release pressure in a
controlled way (shedding/expediting a bounded amount, counted, never silent).
If pressure crosses the eruption threshold, the chamber flushes catastrophically:
a large burst hits downstream at once, a fraction of flushed work is lost,
and ash fall degrades downstream capacity for a while afterwards. Lava flows
are slow irreversible writes: work committed through the lava channel cannot
be rolled back and partially clogs downstream capacity while it cools.
Conservation: volume_in = volume_completed + volume_lost + volume_vented_shed
+ stored at end (within float tolerance). Nothing disappears silently.

## Slice A (core) — volcano/core.py, volcano/sim.py, tests/test_core.py
Public API (binding for Slice B):
- `POLICIES = ("steady", "volcano", "sealed", "no_ash")`
  - steady = steady backpressure: admission capped at downstream rate,
    excess waits upstream (latency counted) / is shed past an upstream cap.
  - volcano = chamber + threshold vents + eruption + ash + lava channel.
  - sealed = chamber with no vents (ablation: pressure only erupts).
  - no_ash = volcano without ash degradation (ablation).
- `SCENARIOS = ("steady", "accumulating", "surge", "pulsing", "chronic")`
  - steady: inflow ~= drain. accumulating: inflow modestly above drain,
    growing. surge: brief large burst. pulsing: periodic bursts.
    chronic: inflow well above drain for the whole run.
- `run_scenario(policy, scenario, seed=42, ticks=300) -> dict` with keys:
  policy, scenario, seed, jobs_in, volume_in, volume_completed, volume_lost,
  volume_vented, eruptions, peak_downstream_rate, mean_latency, p95_latency,
  max_pressure, ash_integral (degradation x ticks), lava_writes,
  stored_volume, series_pressure (list per tick),
  series_downstream (list per tick)
- Invalid policy/scenario raises ValueError. Deterministic: same seed, same dict.
- Tests: conservation, determinism, sealed erupts at least as often as volcano
  under accumulating/chronic, steady peak downstream <= volcano eruption peak,
  ash integral zero for no_ash and steady, vented counted not silent,
  invalid inputs.

## Slice B (SPEC/bench/CLI) — SPEC.md, bench/bench.py, bin/volcano, tests/test_bench_cli.py
- RFC-style SPEC.md (explicitly not IETF): chamber/pressure model, vent
  thresholds, eruption semantics, lava irreversible writes, ash degradation,
  abuse (pressure spoofing, vent gaming, eruption forcing, ash denial),
  measurement rules, honest limits.
- bench/bench.py: all policies x scenarios, >=5 seeds, writes bench/results.json
  ONLY from real core runs; refuses exit 2 without core. No committed results
  until integration runs it against merged core.
- bin/volcano demo|bench|sim [--policy P] [--scenario S] [--seed N],
  exit 0 ok / 2 usage-or-refusal / 1 error. Executable bit set.

## Slice C (demo) — web/index.html, web/volcano.js, web/style.css (or inline), tests/test_demo.py
- Self-contained, zero external resources. Volcano cross-section: magma
  chamber filling, pressure gauge, vents releasing, eruption flush, ash fall,
  lava flow; policy toggle (steady backpressure vs volcano) on same seeded
  inflow, counters in words (completed/lost/eruptions/peak downstream),
  honest "in-browser simulation" label, loading state,
  keyboard + prefers-reduced-motion support, status not colour-alone.
- Root index.html redirects to web/.

## Integration
Real benchmark, screenshots/GIF (headless Chromium, unique port, ffmpeg),
full README with honest losses, exec-bit fix if API push drops it,
fresh-clone tests, CI green final main, Pages 200 by curl.
