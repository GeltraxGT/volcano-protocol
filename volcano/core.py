"""Core pressure simulation for the Volcano Protocol.

This is a *simulation*, not a measurement of any real system.  It models
accumulating work as magma in a chamber:

* Jobs arrive into a chamber (backlog).  Pressure is stored volume divided
  by chamber capacity.
* Downstream drains the chamber at a finite nominal rate.
* Vents (``volcano`` / ``no_ash``) open at pressure thresholds and shed or
  expedite a bounded amount of work per tick.  Vented volume is counted in
  ``volume_vented`` -- it is never silently dropped.
* If pressure still reaches the eruption threshold, the chamber flushes a
  large fraction of its contents downstream at once.  A fraction of the
  flushed work is lost (``volume_lost``), the rest is delivered in a burst
  (so ``peak_downstream_rate`` spikes), and ash fall degrades downstream
  capacity for a while afterwards (except under ``no_ash``).
* The lava channel commits a slice of drained work as slow, irreversible
  writes.  Those writes cannot be rolled back and partially clog downstream
  capacity while they cool.
* ``steady`` is the honest baseline: admission is capped at the downstream
  rate, excess waits upstream (its latency is counted) and is shed --
  counted as vented -- only past an upstream cap.  It never erupts, never
  loses work in a flush and never degrades downstream, but under overload
  its upstream queue (and therefore latency) grows to the cap and it sheds
  everything beyond it.
* ``sealed`` is the ablation with no vents: pressure can only erupt.
* ``no_ash`` is the ablation with vents and eruptions but no ash.

Conservation invariant, for every policy and scenario::

    volume_in == volume_completed + volume_lost + volume_vented + stored_volume

(within float tolerance).  Nothing disappears silently.

Deterministic per seed: the inflow schedule depends only on
``(scenario, seed, ticks)``, so every policy faces exactly the same
arrivals for a given seed.  Python standard library only.
"""

from __future__ import annotations

import random
from collections import deque

POLICIES = ("steady", "volcano", "sealed", "no_ash")
SCENARIOS = ("steady", "accumulating", "surge", "pulsing", "chronic")

# --- Model constants (volume units; one tick is one time step) -----------
CHAMBER_CAPACITY = 120.0        # stored volume at pressure 1.0
DOWNSTREAM_RATE = 10.0          # nominal downstream drain, volume / tick
UPSTREAM_CAP = 150.0            # steady policy: shed past this upstream volume

VENT_LOW_THRESHOLD = 0.70       # pressure at which the first vent opens
VENT_HIGH_THRESHOLD = 0.85      # pressure at which the second vent opens
VENT_LOW_RATE = 1.5             # bounded vented volume / tick, low vent
VENT_HIGH_RATE = 5.0            # bounded vented volume / tick, both vents

ERUPTION_THRESHOLD = 1.00       # pressure at which the chamber flushes
ERUPTION_FLUSH_FRACTION = 0.70  # fraction of stored volume flushed
ERUPTION_LOSS_FRACTION = 0.35   # fraction of flushed volume lost

ASH_PER_ERUPTION = 0.30         # ash level added per eruption (0..ASH_MAX)
ASH_MAX = 0.55                  # ash can cut downstream rate by at most 55%
ASH_DECAY = 0.96                # ash level multiplier per tick

LAVA_PRESSURE_THRESHOLD = 0.65  # lava commits only under real pressure
LAVA_FRACTION_OF_DRAIN = 0.20   # slice of drained volume lava-committed
LAVA_MAX_PER_TICK = 1.5         # bounded lava-committed volume / tick
LAVA_CLOG_PER_VOLUME = 0.004     # downstream clog added per lava volume
LAVA_CLOG_MAX = 0.10            # lava can cut downstream rate by at most 10%
LAVA_CLOG_DECAY = 0.95          # clog multiplier per tick (cooling)


def _mean_inflow(scenario, tick, ticks):
    """Mean arrival volume for ``scenario`` at ``tick`` (before noise)."""
    if scenario == "steady":
        # Inflow just under drain: the system should mostly keep up.
        return 9.5
    if scenario == "accumulating":
        # Modestly above drain and growing over the run.
        return 10.5 + 3.0 * (tick / max(ticks - 1, 1))
    if scenario == "surge":
        # Quiet, then one brief large burst, then quiet again.
        if 100 <= tick < 120:
            return 28.0
        return 8.0
    if scenario == "pulsing":
        # Periodic bursts on a quieter base; average near drain.
        if tick % 60 < 10:
            return 19.0
        return 7.0
    if scenario == "chronic":
        # Well above drain for the whole run: everything degrades.
        return 15.0
    raise ValueError("unknown scenario: %r" % (scenario,))


def _inflow_schedule(scenario, seed, ticks):
    """Deterministic arrivals: a list (per tick) of lists of job volumes.

    Depends only on ``(scenario, seed, ticks)`` so all policies are
    compared on identical inflow.
    """
    rng = random.Random(seed)
    schedule = []
    for tick in range(ticks):
        target = _mean_inflow(scenario, tick, ticks) * rng.uniform(0.85, 1.15)
        jobs = []
        remaining = target
        while remaining > 0.0:
            size = min(remaining, rng.uniform(0.5, 2.5))
            jobs.append(size)
            remaining -= size
        schedule.append(jobs)
    return schedule


class _Queue:
    """FIFO queue of ``[arrival_tick, volume]`` chunks, splittable."""

    def __init__(self):
        self._chunks = deque()
        self.volume = 0.0

    def push(self, arrival_tick, volume):
        self._chunks.append([arrival_tick, volume])
        self.volume += volume

    def pop_oldest(self, amount):
        """Remove up to ``amount`` from the front; return taken chunks."""
        taken = []
        amount = min(amount, self.volume)
        while amount > 1e-12 and self._chunks:
            arrival, volume = self._chunks[0]
            take = min(volume, amount)
            taken.append((arrival, take))
            amount -= take
            self.volume -= take
            if take >= volume - 1e-12:
                self._chunks.popleft()
            else:
                self._chunks[0][1] = volume - take
        return taken

    def pop_newest(self, amount):
        """Remove up to ``amount`` from the back (shed the newest work)."""
        taken = []
        amount = min(amount, self.volume)
        while amount > 1e-12 and self._chunks:
            arrival, volume = self._chunks[-1]
            take = min(volume, amount)
            taken.append((arrival, take))
            amount -= take
            self.volume -= take
            if take >= volume - 1e-12:
                self._chunks.pop()
            else:
                self._chunks[-1][1] = volume - take
        return taken


def _weighted_p95(latency_events):
    """Volume-weighted 95th percentile of ``(latency, volume)`` events."""
    if not latency_events:
        return 0.0
    total = sum(volume for _, volume in latency_events)
    if total <= 0.0:
        return 0.0
    threshold = 0.95 * total
    cumulative = 0.0
    for latency, volume in sorted(latency_events):
        cumulative += volume
        if cumulative >= threshold:
            return float(latency)
    return float(max(latency for latency, _ in latency_events))


def run_scenario(policy, scenario, seed=42, ticks=300):
    """Run one simulated policy/scenario pair and return summary metrics.

    Keys: ``policy``, ``scenario``, ``seed``, ``jobs_in``, ``volume_in``,
    ``volume_completed``, ``volume_lost``, ``volume_vented``, ``eruptions``,
    ``peak_downstream_rate``, ``mean_latency``, ``p95_latency``,
    ``max_pressure``, ``ash_integral``, ``lava_writes``, ``stored_volume``,
    ``series_pressure`` (per tick, end of tick), ``series_downstream``
    (per tick, volume delivered downstream that tick).

    Latency is volume-weighted over completed work only, in ticks from
    arrival to completion (minimum 1).  Vented/shed and lost work is
    counted in its own volume field, not in latency.

    Raises ``ValueError`` for an unknown policy or scenario.
    """
    if policy not in POLICIES:
        raise ValueError(
            "unknown policy: %r (expected one of %s)" % (policy, POLICIES))
    if scenario not in SCENARIOS:
        raise ValueError(
            "unknown scenario: %r (expected one of %s)" % (scenario, SCENARIOS))
    if ticks <= 0:
        raise ValueError("ticks must be positive, got %r" % (ticks,))

    schedule = _inflow_schedule(scenario, seed, ticks)
    queue = _Queue()  # chamber for volcano-like policies, upstream for steady

    jobs_in = 0
    volume_in = 0.0
    volume_completed = 0.0
    volume_lost = 0.0
    volume_vented = 0.0
    eruptions = 0
    lava_writes = 0
    ash = 0.0
    ash_integral = 0.0
    lava_clog = 0.0
    max_pressure = 0.0
    latency_events = []
    series_pressure = []
    series_downstream = []

    has_vents = policy in ("volcano", "no_ash")
    has_ash = policy in ("volcano", "sealed")
    has_lava = policy in ("volcano", "sealed", "no_ash")

    for tick in range(ticks):
        # 1. Arrivals.
        for size in schedule[tick]:
            queue.push(tick, size)
            jobs_in += 1
            volume_in += size

        pressure = queue.volume / CHAMBER_CAPACITY
        max_pressure = max(max_pressure, pressure)

        # 2. Steady backpressure sheds (counted) past its upstream cap,
        #    shedding the newest work first.
        if policy == "steady" and queue.volume > UPSTREAM_CAP:
            shed = sum(v for _, v in
                       queue.pop_newest(queue.volume - UPSTREAM_CAP))
            volume_vented += shed

        # 3. Downstream drain at the (possibly degraded) finite rate.
        #    Steady admission is capped at the nominal downstream rate and
        #    never degrades; chamber policies drain through ash and lava
        #    clog.  Drained work completes this tick.
        if policy == "steady":
            effective_rate = DOWNSTREAM_RATE
        else:
            effective_rate = (DOWNSTREAM_RATE
                              * (1.0 - ash)
                              * (1.0 - lava_clog))
        drained = 0.0
        for arrival, volume in queue.pop_oldest(effective_rate):
            drained += volume
            volume_completed += volume
            latency_events.append((tick - arrival + 1, volume))
        downstream_this_tick = drained

        # 4. Lava channel: under pressure, a bounded slice of the drained
        #    work is committed as slow irreversible writes.  The writes
        #    partially clog downstream capacity while they cool.  Lava
        #    volume is a subset of drained volume, not extra volume.
        if has_lava and pressure >= LAVA_PRESSURE_THRESHOLD and drained > 0.0:
            lava_volume = min(drained * LAVA_FRACTION_OF_DRAIN,
                              LAVA_MAX_PER_TICK)
            if lava_volume > 0.0:
                lava_writes += 1
                lava_clog = min(LAVA_CLOG_MAX,
                                lava_clog + lava_volume * LAVA_CLOG_PER_VOLUME)

        # 5. Vents release pressure in a bounded, counted way, shedding
        #    the newest work first.
        if has_vents:
            pressure = queue.volume / CHAMBER_CAPACITY
            if pressure >= VENT_HIGH_THRESHOLD:
                vent_rate = VENT_HIGH_RATE
            elif pressure >= VENT_LOW_THRESHOLD:
                vent_rate = VENT_LOW_RATE
            else:
                vent_rate = 0.0
            if vent_rate > 0.0:
                vented = sum(v for _, v in queue.pop_newest(vent_rate))
                volume_vented += vented

        # 6. Eruption: if pressure still crosses the threshold, flush a
        #    large fraction downstream at once; a fraction is lost and
        #    ash degrades downstream afterwards.
        if policy != "steady":
            pressure = queue.volume / CHAMBER_CAPACITY
            if pressure >= ERUPTION_THRESHOLD:
                eruptions += 1
                flush = queue.volume * ERUPTION_FLUSH_FRACTION
                for arrival, volume in queue.pop_oldest(flush):
                    lost = volume * ERUPTION_LOSS_FRACTION
                    delivered = volume - lost
                    volume_lost += lost
                    volume_completed += delivered
                    downstream_this_tick += delivered
                    latency_events.append((tick - arrival + 1, delivered))
                if has_ash:
                    ash = min(ASH_MAX, ash + ASH_PER_ERUPTION)

        # 7. Cooling / settling, then record the tick.
        ash_integral += ash
        ash *= ASH_DECAY
        lava_clog *= LAVA_CLOG_DECAY
        series_pressure.append(queue.volume / CHAMBER_CAPACITY)
        series_downstream.append(downstream_this_tick)

    if volume_completed > 0.0:
        mean_latency = (sum(latency * volume
                            for latency, volume in latency_events)
                        / volume_completed)
    else:
        mean_latency = 0.0

    return {
        "policy": policy,
        "scenario": scenario,
        "seed": seed,
        "jobs_in": jobs_in,
        "volume_in": volume_in,
        "volume_completed": volume_completed,
        "volume_lost": volume_lost,
        "volume_vented": volume_vented,
        "eruptions": eruptions,
        "peak_downstream_rate": max(series_downstream) if series_downstream else 0.0,
        "mean_latency": mean_latency,
        "p95_latency": _weighted_p95(latency_events),
        "max_pressure": max_pressure,
        "ash_integral": ash_integral,
        "lava_writes": lava_writes,
        "stored_volume": queue.volume,
        "series_pressure": series_pressure,
        "series_downstream": series_downstream,
    }
