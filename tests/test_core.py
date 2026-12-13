"""Tests for the Volcano Protocol core simulation (Slice A).

Simulation only: these tests check the model's invariants and the
contract's behavioural claims, not any real system.
"""

import unittest

from volcano.core import DOWNSTREAM_RATE, POLICIES, SCENARIOS, run_scenario
from volcano.sim import run_all

EXPECTED_KEYS = {
    "policy", "scenario", "seed", "jobs_in", "volume_in",
    "volume_completed", "volume_lost", "volume_vented", "eruptions",
    "peak_downstream_rate", "mean_latency", "p95_latency", "max_pressure",
    "ash_integral", "lava_writes", "stored_volume",
    "series_pressure", "series_downstream",
}


class TestContractShape(unittest.TestCase):
    def test_policies_and_scenarios(self):
        self.assertEqual(POLICIES, ("steady", "volcano", "sealed", "no_ash"))
        self.assertEqual(
            SCENARIOS,
            ("steady", "accumulating", "surge", "pulsing", "chronic"))

    def test_result_keys_and_series_lengths(self):
        for policy in POLICIES:
            for scenario in SCENARIOS:
                with self.subTest(policy=policy, scenario=scenario):
                    result = run_scenario(policy, scenario, ticks=120)
                    self.assertEqual(set(result), EXPECTED_KEYS)
                    self.assertEqual(result["policy"], policy)
                    self.assertEqual(result["scenario"], scenario)
                    self.assertEqual(result["seed"], 42)
                    self.assertEqual(len(result["series_pressure"]), 120)
                    self.assertEqual(len(result["series_downstream"]), 120)
                    self.assertGreater(result["jobs_in"], 0)
                    self.assertGreater(result["volume_in"], 0.0)
                    self.assertGreaterEqual(result["stored_volume"], 0.0)
                    self.assertAlmostEqual(
                        result["peak_downstream_rate"],
                        max(result["series_downstream"]))

    def test_invalid_inputs_raise_value_error(self):
        with self.assertRaises(ValueError):
            run_scenario("erupt-often", "steady")
        with self.assertRaises(ValueError):
            run_scenario("volcano", "tsunami")
        with self.assertRaises(ValueError):
            run_scenario("", "")
        with self.assertRaises(ValueError):
            run_scenario("volcano", "steady", ticks=0)


class TestInvariants(unittest.TestCase):
    def test_conservation_all_policies_and_scenarios(self):
        # volume_in = completed + lost + vented + stored; nothing is
        # dropped silently, in any policy or scenario.
        for policy in POLICIES:
            for scenario in SCENARIOS:
                for seed in (42, 7):
                    with self.subTest(policy=policy, scenario=scenario,
                                      seed=seed):
                        r = run_scenario(policy, scenario, seed=seed)
                        accounted = (r["volume_completed"] + r["volume_lost"]
                                     + r["volume_vented"]
                                     + r["stored_volume"])
                        self.assertAlmostEqual(r["volume_in"], accounted,
                                               places=6)

    def test_same_inflow_for_every_policy(self):
        # Fair comparison: arrivals depend only on scenario + seed.
        for scenario in SCENARIOS:
            volumes = {run_scenario(p, scenario)["volume_in"]
                       for p in POLICIES}
            jobs = {run_scenario(p, scenario)["jobs_in"] for p in POLICIES}
            self.assertEqual(len(volumes), 1, scenario)
            self.assertEqual(len(jobs), 1, scenario)

    def test_determinism_same_seed_same_dict(self):
        for policy in POLICIES:
            for scenario in SCENARIOS:
                with self.subTest(policy=policy, scenario=scenario):
                    self.assertEqual(run_scenario(policy, scenario, seed=123),
                                     run_scenario(policy, scenario, seed=123))

    def test_different_seed_different_inflow(self):
        self.assertNotEqual(
            run_scenario("volcano", "chronic", seed=1)["volume_in"],
            run_scenario("volcano", "chronic", seed=2)["volume_in"])

    def test_vented_is_counted_not_silent(self):
        # Vents shed real, counted volume under overload; the sealed
        # ablation has no vents and must vent exactly nothing.
        for scenario in ("accumulating", "chronic"):
            self.assertGreater(
                run_scenario("volcano", scenario)["volume_vented"], 0.0)
            self.assertGreater(
                run_scenario("no_ash", scenario)["volume_vented"], 0.0)
            self.assertEqual(
                run_scenario("sealed", scenario)["volume_vented"], 0.0)

    def test_ash_integral_zero_for_no_ash_and_steady(self):
        for scenario in SCENARIOS:
            self.assertEqual(
                run_scenario("no_ash", scenario)["ash_integral"], 0.0)
            self.assertEqual(
                run_scenario("steady", scenario)["ash_integral"], 0.0)
        # ...while ash really accumulates where eruptions happen.
        self.assertGreater(
            run_scenario("volcano", "chronic")["ash_integral"], 0.0)
        self.assertGreater(
            run_scenario("sealed", "chronic")["ash_integral"], 0.0)

    def test_steady_never_erupts_or_loses(self):
        for scenario in SCENARIOS:
            r = run_scenario("steady", scenario)
            self.assertEqual(r["eruptions"], 0)
            self.assertEqual(r["volume_lost"], 0.0)
            self.assertEqual(r["lava_writes"], 0)

    def test_lava_writes_under_pressure(self):
        self.assertGreater(
            run_scenario("volcano", "chronic")["lava_writes"], 0)
        self.assertGreater(
            run_scenario("sealed", "accumulating")["lava_writes"], 0)


class TestBehaviour(unittest.TestCase):
    def test_sealed_erupts_at_least_as_often_as_volcano(self):
        # Vents must actually buy fewer eruptions where work accumulates.
        for scenario in ("accumulating", "chronic"):
            for seed in (42, 1, 7, 99):
                with self.subTest(scenario=scenario, seed=seed):
                    sealed = run_scenario("sealed", scenario, seed=seed)
                    volcano = run_scenario("volcano", scenario, seed=seed)
                    self.assertGreaterEqual(sealed["eruptions"],
                                            volcano["eruptions"])

    def test_steady_peak_downstream_bounded_and_below_volcano(self):
        # Steady backpressure legitimately wins peak downstream: its
        # admission cap bounds it at the nominal drain rate, while
        # eruption flushes spike far above it.
        for scenario in SCENARIOS:
            steady = run_scenario("steady", scenario)
            self.assertLessEqual(steady["peak_downstream_rate"],
                                 DOWNSTREAM_RATE + 1e-9)
        for scenario in ("surge", "chronic"):
            steady = run_scenario("steady", scenario)
            volcano = run_scenario("volcano", scenario)
            self.assertLessEqual(steady["peak_downstream_rate"],
                                 volcano["peak_downstream_rate"])
            self.assertGreater(volcano["eruptions"], 0)

    def test_steady_wins_loss_volcano_wins_latency_under_chronic(self):
        # Honest trade-off, not a rigged win: steady loses nothing,
        # volcano pays in loss/peak but completed work waits less.
        steady = run_scenario("steady", "chronic")
        volcano = run_scenario("volcano", "chronic")
        self.assertLess(steady["volume_lost"], volcano["volume_lost"])
        self.assertLess(volcano["mean_latency"], steady["mean_latency"])

    def test_chronic_degrades_everything(self):
        # Under chronic overload every policy sheds/loses/stores a large
        # share of inflow; none completes nearly everything.
        for policy in POLICIES:
            with self.subTest(policy=policy):
                r = run_scenario(policy, "chronic")
                self.assertLess(r["volume_completed"] / r["volume_in"], 0.85)
                self.assertGreater(
                    r["volume_lost"] + r["volume_vented"], 0.0)

    def test_steady_scenario_is_calm(self):
        for policy in POLICIES:
            r = run_scenario(policy, "steady")
            self.assertEqual(r["eruptions"], 0)
            self.assertEqual(r["volume_lost"], 0.0)
            self.assertGreater(r["volume_completed"] / r["volume_in"], 0.95)

    def test_no_ash_erupts_no_more_than_volcano_under_chronic(self):
        # Removing ash degradation cannot make eruptions worse here.
        self.assertLessEqual(
            run_scenario("no_ash", "chronic")["eruptions"],
            run_scenario("volcano", "chronic")["eruptions"])

    def test_run_all_covers_every_pair(self):
        results = run_all(ticks=60)
        self.assertEqual(len(results), len(POLICIES) * len(SCENARIOS))
        self.assertEqual({(r["policy"], r["scenario"]) for r in results},
                         {(p, s) for p in POLICIES for s in SCENARIOS})


if __name__ == "__main__":
    unittest.main()
