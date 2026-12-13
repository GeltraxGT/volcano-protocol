# Volcano Protocol — Specification

```
Title:    Volcano Protocol: a pressure system for accumulating work
Status:   Experimental — simulation / research toy
Author:   GeltraxGT
Date:     2026-12-13
```

> **This is not an IETF document.** It has no RFC number, was not reviewed
> by the IETF, and the RFC-style layout is borrowed only because it is a
> clear way to write a specification. Nothing here is a standard, a wire
> protocol, or a recommendation for production systems.
>
> **Simulation / research-toy status, plainly:** Volcano Protocol is a
> discrete-time simulation of an idea — treating a backlog as pressure in
> a magma chamber — built so the idea can be measured against steady
> backpressure and, where it loses, seen to lose. It does not move real
> traffic, store real jobs, or protect a real downstream. Every number
> associated with it comes from the simulator in this repository or it
> does not exist.

## Abstract

Work arrives into a magma chamber (a backlog). Pressure is the stored
volume divided by chamber capacity. A downstream drains the chamber at a
finite rate. Vents open at pressure thresholds and release pressure in a
controlled, counted way. If pressure crosses an eruption threshold, the
chamber flushes catastrophically: a large burst hits downstream at once, a
fraction of the flushed work is lost, and ash fall degrades downstream
capacity for a while afterwards. Lava flows are slow irreversible writes:
work committed through the lava channel cannot be rolled back and
partially clogs downstream capacity while it cools. The protocol is
benchmarked against steady backpressure, which caps admission at the
downstream rate and makes excess wait upstream.

The research question is narrow: does absorbing bursts in a chamber and
releasing pressure through vents ever beat simply refusing work at a
steady rate — and what do eruptions, ash, and irreversible lava writes
cost when it does not?

## 1. Introduction

Most queueing advice is, correctly, "apply backpressure early and
steadily." Volcano Protocol exists to test the opposite instinct under
controlled conditions: accumulate, let pressure build, vent deliberately,
and accept that a chamber left to over-pressurise fails all at once
rather than gradually. The geology is a metaphor with unusually honest
failure modes — vents, eruptions, ash, and lava each map to a real
systems behaviour (load shedding, thundering-herd flush, post-incident
degradation, irreversible commit) — and the specification keeps those
mappings explicit so the metaphor cannot smuggle in claims the model
does not support.

### 1.1 Conventions

The key words MUST, MUST NOT, SHOULD, and MAY are used in their ordinary
RFC 2119 sense to describe what an implementation of this simulation
does. They create no interoperability obligation: there is no wire
format and nothing to interoperate with.

### 1.2 Scope

In scope: the chamber/pressure model, the four policies, the five
scenarios, vent/eruption/lava/ash semantics, abuse considerations, and
the measurement rules that keep results honest.

Out of scope: networking, persistence, scheduling fairness between
tenants, priority classes, retries, and any claim about real workloads.
See Section 13, Honest Limits.

## 2. Terminology

- **Job / volume.** Arriving work. Jobs have volume; all accounting is in
  volume units unless stated otherwise.
- **Magma chamber.** The backlog buffer that stores admitted work not yet
  drained downstream.
- **Pressure.** Stored volume divided by chamber capacity. Dimensionless;
  pressure 1.0 means the chamber is exactly full.
- **Downstream.** The consumer that drains the chamber at a finite rate
  (volume per tick). Its nominal rate may be degraded by ash or lava
  cooling (Sections 7 and 8).
- **Vent.** A controlled release at a pressure threshold: a bounded
  amount of stored work is shed or expedited, and the amount is counted
  as vented. Venting is never silent.
- **Eruption.** The catastrophic flush when pressure crosses the eruption
  threshold (Section 6).
- **Lava flow / lava write.** Work committed through the slow lava
  channel: irreversible once committed, and clogging downstream capacity
  while it cools (Section 7).
- **Ash.** Post-eruption degradation of downstream capacity that decays
  over time (Section 8).
- **Tick.** One discrete simulation step. All rates are per tick.
- **Steady backpressure.** The baseline policy: admission capped at the
  downstream rate, excess waits upstream (Section 9).

## 3. Chamber and Pressure Model

### 3.1 State

The chamber holds `stored_volume` against a fixed `capacity`.
Pressure is defined at every tick as:

```
pressure = stored_volume / capacity
```

Pressure is a derived quantity, not an independent input: anything that
changes stored volume changes pressure, and nothing else may. (This
matters for pressure spoofing, Section 12.1.)

### 3.2 Tick order

Each tick, in order:

1. New work arrives according to the scenario's inflow process.
2. Admission applies the active policy (Section 4): work enters the
   chamber, waits upstream, or is shed, depending on policy and state.
3. Vents are evaluated against current pressure (Section 5).
4. Eruption is evaluated: if pressure is at or above the eruption
   threshold, the chamber erupts (Section 6) instead of draining
   normally.
5. Otherwise the downstream drains up to its current effective rate
   (nominal rate reduced by ash and lava cooling), completing work.
6. Ash decays and lava cools; latency of completed work is recorded.

An implementation MAY use a different internal order only if the
observable semantics — thresholds, counting, conservation — are
unchanged and the difference is documented.

### 3.3 Conservation

Nothing disappears silently. For every run, within float tolerance:

```
volume_in = volume_completed
          + volume_lost
          + volume_vented (shed through vents)
          + stored_volume at end of run
```

Work shed upstream under steady backpressure past its upstream cap, work
lost in an eruption, and work shed through a vent are all counted in
their respective terms; there is no fourth, uncounted exit. A run that
violates conservation is a bug, not a result, and MUST NOT be reported
as a benchmark outcome.

### 3.4 Determinism

The simulation is deterministic per seed: the same policy, scenario,
seed, and tick count MUST produce the identical result. Randomness
(inflow jitter, job sizes, eruption loss selection) is drawn only from a
generator seeded by the run's seed.

## 4. Policies

Four policies are defined. Two are the contenders; two are ablations
that exist to attribute costs to individual mechanisms.

- **`steady`** — steady backpressure (Section 9). No chamber dynamics:
  admission is capped at the downstream rate.
- **`volcano`** — the full protocol: chamber, threshold vents, eruption,
  ash, and the lava channel.
- **`sealed`** — ablation: a chamber with no vents. Pressure can only
  drain normally or erupt. Comparing `sealed` with `volcano` isolates
  what venting buys.
- **`no_ash`** — ablation: `volcano` without ash degradation. Comparing
  `no_ash` with `volcano` isolates what ash costs.

Ablations are first-class policies in every benchmark matrix; reporting
`volcano` without its ablations hides which mechanism earned or lost the
difference.

## 5. Vent Thresholds

### 5.1 Threshold structure

The volcano policy defines an ordered set of vent thresholds below the
eruption threshold:

```
0 < vent_threshold(s) < eruption_threshold
```

Pressure below the lowest vent threshold vents nothing. As pressure
crosses each vent threshold, the corresponding vent opens. Thresholds
are model parameters: an implementation MUST document the values it
uses, and results MUST NOT be quoted without them, because moving a
threshold moves the conclusion.

### 5.2 Vent behaviour

When a vent opens it releases a **bounded** amount of pressure per tick:
it sheds (or expedites downstream, if the implementation defines an
expedite path) at most a documented maximum volume, and every unit shed
is added to `volume_vented`. Requirements:

- Venting MUST be counted, never silent (Section 3.3).
- A vent MUST NOT release unbounded volume in one tick; an unbounded
  vent is an eruption with better marketing.
- Higher thresholds MAY release more per tick (wider vents at higher
  pressure), but the release at any threshold remains bounded.
- Vents SHOULD have hysteresis or a cooldown — a vent that opens and
  closes on consecutive ticks at a boundary pressure oscillates and
  makes vented volume hard to attribute. If an implementation omits
  hysteresis, it MUST say so.
- Venting sheds stored work; it does not create downstream capacity and
  MUST NOT be modelled as doing so.

### 5.3 What venting is for

Venting trades counted, bounded loss now against uncounted-looking,
unbounded loss later (eruption). Whether that trade is worth it is an
empirical question the benchmark answers per scenario; the
specification does not presume the answer. Under chronic overload
(Section 10) vents are expected to shed continuously, and that shed
volume is a real cost to report, not a rounding error.

## 6. Eruption Semantics

### 6.1 Trigger

If pressure at the eruption check (Section 3.2, step 4) is at or above
the eruption threshold, the chamber erupts that tick. Eruption is not
probabilistic and not optional: a chamber that crosses the threshold
erupts, every time. (Probabilistic eruption would let a policy gamble;
the model deliberately forbids it.)

### 6.2 Flush

On eruption:

1. A large fraction of stored volume flushes downstream at once. The
   downstream rate for that tick spikes far above its nominal rate;
   this spike is recorded in `peak_downstream_rate` and the per-tick
   downstream series, not smoothed away.
2. A fraction of the flushed work is **lost** — counted in
   `volume_lost`, subject to conservation (Section 3.3).
3. Stored volume drops to the unflushed remainder; pressure falls
   accordingly.
4. Ash fall begins (Section 8), except under `no_ash`.
5. The eruption is counted in `eruptions`.

### 6.3 Aftermath

An eruption is not a reset to a clean state. Ash degrades downstream
capacity afterwards, so the chamber refills against a weakened drain —
which is how one eruption begets the next under sustained overload.
Latency, loss, and peak downstream rate from the eruption tick are part
of the run's results in full; an implementation MUST NOT exclude
eruption ticks from latency or rate statistics as "outliers."

## 7. Lava: Irreversible Writes

### 7.1 The lava channel

Some work is committed through the lava channel instead of the normal
drain: slow, deliberate writes (the model analogue of migrations,
compactions, schema changes, or any commit that cannot be taken back).
A lava write:

- takes multiple ticks to commit, during which its volume occupies the
  channel;
- is **irreversible** once committed: it cannot be rolled back, shed
  through a vent, or lost in an eruption. Work in the lava channel is
  committed work, and the accounting MUST treat it as such;
- **partially clogs downstream capacity while it cools**: for a cooling
  period after commit, the downstream's effective rate is reduced by a
  documented fraction, then recovers.

### 7.2 Admission to the lava channel

Because a lava write cannot be undone and taxes downstream capacity,
admission SHOULD be conservative: an implementation SHOULD NOT start
lava writes while pressure is above the lowest vent threshold, and MUST
document its admission rule. Starting irreversible writes into an
already-pressurised chamber converts a recoverable backlog into a
permanent capacity tax — the model exists partly to make that cost
visible. The number of lava writes in a run is reported as
`lava_writes`.

### 7.3 Interaction with eruption and ash

Lava already committed survives an eruption (it is not in the chamber
to be flushed), and its cooling clog stacks with ash degradation: both
reduce effective downstream rate, and the combined reduction is what the
chamber drains against. An implementation MUST define whether the
reductions add or multiply and document the choice.

## 8. Ash Degradation

After an eruption, ash fall degrades downstream capacity: the effective
drain rate is the nominal rate multiplied by `(1 - ash_level)`, where
`ash_level` jumps up at eruption and decays back toward zero over
subsequent ticks. Requirements:

- Ash level is bounded in `[0, 1)`; downstream capacity is degraded,
  never negative and never quite zero unless the implementation
  documents a total-blackout variant.
- Decay is gradual (per-tick), not a cliff-edge recovery, unless
  documented otherwise.
- Repeated eruptions stack ash (subject to the bound), so eruption
  frequency and ash depth compound.
- The run reports `ash_integral`: degradation summed over ticks
  (ash_level × ticks). Two runs with the same eruption count can have
  very different ash integrals; the integral is the honest cost measure.
- Under `no_ash` and `steady`, `ash_integral` is exactly zero. A
  nonzero value under either is a bug.

## 9. Steady Backpressure Comparison

The baseline is steady backpressure (`steady`): admission is capped at
the downstream rate, so the downstream never sees more than it can
drain. Excess work waits upstream, and that waiting latency is counted
in the run's latency statistics — the baseline does not get to hide its
queue outside the measurement. Past a documented upstream cap, excess
is shed and counted as lost.

Properties the comparison is designed to expose:

- `steady` has no eruptions, no ash, and a peak downstream rate at or
  below nominal drain. Its costs are upstream latency and upstream
  shedding under sustained overload.
- `volcano` can absorb a burst without upstream latency and drain it
  over time — if the burst fits the chamber and vents keep pressure
  below eruption. Its costs are vented volume, eruption loss, ash, and
  downstream rate spikes.
- Neither policy creates capacity. Under chronic overload (inflow well
  above drain for the whole run), both lose or shed work; the question
  is only how, how visibly, and at what downstream peak.

A comparison that reports only completed volume, or only latency,
without peak downstream rate, loss, vented volume, and ash, is
incomplete and MUST NOT be presented as the protocol "winning."

## 10. Scenarios

Five inflow scenarios are defined; every policy is measured against
every scenario on identical seeded inflow:

- **`steady`** — inflow approximately equals drain. The control case:
  nothing interesting should happen, and if it does, that is a finding.
- **`accumulating`** — inflow modestly above drain and growing. Pressure
  builds slowly; vents and eruption thresholds are crossed in order.
- **`surge`** — a brief large burst against otherwise normal inflow.
  Tests burst absorption: chamber capacity vs. upstream waiting.
- **`pulsing`** — periodic bursts. Tests repeated venting, hysteresis,
  and whether ash from one pulse poisons the next.
- **`chronic`** — inflow well above drain for the whole run. The
  overload case: every policy sheds or loses; eruptions and ash
  compound under `volcano`, upstream shedding grows under `steady`.

Scenario parameters (inflow rates, burst sizes, durations) are model
parameters and MUST be documented alongside any quoted result.

## 11. Measurement Rules

These rules are part of the specification, not house style. Results
produced outside them are not Volcano Protocol results.

1. **Real runs only.** Benchmark output is written only from actual
   executions of the simulator core. If the core is absent, the
   benchmark MUST refuse (exit 2) and write nothing. Fabricated,
   hand-entered, or interpolated results are prohibited.
2. **Full matrix.** Every policy (including both ablations) × every
   scenario. Cherry-picked cells MUST NOT be reported as the result.
3. **Multiple seeds.** At least five seeds per cell; aggregates report
   the mean across seeds, and the seeds used are recorded with the
   results.
4. **Identical inflow.** Policies being compared see the same seeded
   inflow per scenario, so differences are policy differences, not
   workload luck.
5. **Conservation checked.** Every run satisfies Section 3.3 within
   float tolerance; a violating run invalidates the batch.
6. **Full cost accounting.** Reported metrics include, at minimum:
   jobs and volume in, volume completed, volume lost, volume vented,
   eruptions, peak downstream rate, mean and p95 latency, maximum
   pressure, ash integral, lava writes, and stored volume at end.
   Per-tick pressure and downstream series are retained for inspection.
7. **Latency includes waiting.** Upstream waiting under `steady` and
   chamber residence under `volcano` both count. Eruption ticks are
   not excluded (Section 6.3).
8. **Losses reported.** Where `volcano` loses to `steady` — on latency,
   loss, peak rate, or any other metric — the loss is reported with the
   same prominence as any win.
9. **Determinism.** Same seed, same result (Section 3.4). A result that
   cannot be reproduced from its recorded seed is withdrawn.

## 12. Abuse and Security Considerations

The simulation has no adversary, but the system it models would. These
considerations describe how the mechanisms can be gamed if anything
like them were built for real, and what the model assumes instead.

### 12.1 Pressure spoofing

If pressure were a reported value rather than a derived one, a tenant
could under-report stored volume to avoid venting its work, or
over-report to trigger vents that shed competitors' work. The model
therefore defines pressure strictly as stored volume over capacity
(Section 3.1), computed by the chamber, never asserted by arrivals. Any
real analogue MUST measure backlog itself and MUST NOT trust
client-reported load for threshold decisions.

### 12.2 Vent gaming

Vents shed stored work at known thresholds. A tenant who knows the
thresholds can time arrivals to land just after a vent (surviving while
earlier work is shed), split jobs to change which work a vent selects,
or flood briefly to push pressure over a threshold so the vent sheds
others' backlog. Mitigations a real system would need — per-tenant
accounting, vent selection that sheds the flooder's work first, jittered
thresholds — are out of scope here; the model assumes a single
undifferentiated backlog and says so. Results therefore say nothing
about multi-tenant fairness.

### 12.3 Eruption forcing

Because eruption flushes a large burst downstream and loses a fraction
of it, an attacker who can drive pressure over the eruption threshold
gains a denial-of-service primitive against the downstream (the flush
spike) plus destruction of stored work (the lost fraction) plus ash
degradation afterwards — a triple payoff for one flood. The defences
are the vents themselves (bounded, earlier shedding) and admission
control; a chamber with no vents (`sealed`) is exactly the
configuration an eruption-forcing attacker wants, which is one reason
the ablation exists. Any real analogue MUST treat "can a single tenant
force an eruption?" as a primary design question.

### 12.4 Ash denial

Ash degrades shared downstream capacity after an eruption. An attacker
who can force eruptions repeatedly keeps ash level permanently high,
denying downstream capacity to everyone long after each individual
flush — denial by aftermath rather than by flood. The model's bounds
(ash level capped below 1, gradual decay) limit but do not eliminate
this. A real analogue would need eruption rate-limiting, per-tenant ash
attribution, or capacity isolation; none is modelled here, and the
ash integral metric exists to make the cost of this attack shape
visible in simulation.

### 12.5 Lava abuse

Irreversible writes are a commitment primitive: a tenant who can start
lava writes can permanently tax downstream capacity (cooling clog) with
work that cannot be rolled back even after the abuse is detected.
Conservative lava admission (Section 7.2) is the model's only defence;
a real system would need authorisation and quotas on irreversible
operations specifically, separate from ordinary admission.

## 13. Honest Limits

- **It is a simulation.** Discrete ticks, a single chamber, a single
  downstream, undifferentiated jobs, no network, no persistence, no
  failures except the modelled ones. Nothing here validates a
  production design.
- **Parameters are chosen, not measured.** Chamber capacity, vent and
  eruption thresholds, eruption loss fraction, ash depth and decay,
  lava cooling cost, and scenario inflow shapes are modelling choices.
  Different choices can reverse conclusions; that sensitivity is a
  property of the toy, and results MUST be quoted with their
  parameters.
- **The metaphor is not evidence.** That real volcanoes vent, erupt,
  and drop ash does not make threshold venting good systems design. The
  benchmark against steady backpressure — including the cells where
  volcano loses — is the only evidence offered, and it is evidence
  about the model.
- **No fairness, no tenants, no priorities.** Abuse section
  notwithstanding, the model has one backlog. It cannot answer who
  should be shed, only how much is shed in aggregate.
- **Latency is modelled, not experienced.** Tick counts are not
  milliseconds; p95 latency here ranks policies inside the toy and
  predicts nothing about a real service's tail.
- **Steady backpressure is a strong baseline.** It is the industry
  default for good reasons. If the volcano policy wins anywhere, the
  win is narrow (burst absorption without upstream latency, at counted
  venting cost) and conditional on thresholds; if it wins nowhere, that
  is a publishable result of this toy, not a failure of it.

## 14. IANA Considerations

None. This document registers nothing, with anyone, ever. It is not an
IETF document (see the status block).

## 15. References

- `CONTRACT.md` in this repository — the binding build contract: model
  summary, policy and scenario names, the `run_scenario` result schema,
  and the slice boundaries this specification was written against.
- RFC 2119 — key words for use in specifications, borrowed for clarity
  only; no IETF process applies to this document.
