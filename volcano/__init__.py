"""Volcano Protocol — pressure-system simulation (see CONTRACT.md).

Simulation only.  Public API: ``POLICIES``, ``SCENARIOS`` and
``run_scenario`` (also available from ``volcano.core`` / ``volcano.sim``).
"""

from volcano.core import POLICIES, SCENARIOS, run_scenario

__all__ = ["POLICIES", "SCENARIOS", "run_scenario"]
