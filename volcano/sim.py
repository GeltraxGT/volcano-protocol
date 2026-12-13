"""Simulation driver helpers built on :mod:`volcano.core`.

Everything here is a simulation; numbers come only from real
:func:`volcano.core.run_scenario` runs.
"""

from __future__ import annotations

from volcano.core import POLICIES, SCENARIOS, run_scenario

__all__ = ["POLICIES", "SCENARIOS", "run_scenario", "run_all"]


def run_all(seed=42, ticks=300):
    """Run every policy x scenario pair on the same seed.

    Returns a list of result dicts from :func:`run_scenario`, ordered by
    scenario then policy (both in contract order), so every policy faces
    identical inflow within a scenario.
    """
    return [
        run_scenario(policy, scenario, seed=seed, ticks=ticks)
        for scenario in SCENARIOS
        for policy in POLICIES
    ]
