"""Slice B tests: SPEC, benchmark refusal/aggregation, CLI exit codes.

These tests must pass both without the simulator core (Slice B's clone,
where volcano/core.py does not exist yet) and with it present after
integration. Nothing here deletes or hides core files: the bench
refusal path is exercised through bench.main's injectable ``core``
parameter, and aggregation through a fake core writing to a temp file.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(ROOT, "bin", "volcano")
BENCH = os.path.join(ROOT, "bench", "bench.py")
SPEC = os.path.join(ROOT, "SPEC.md")


def load_bench():
    spec = importlib.util.spec_from_file_location("volcano_bench", BENCH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def core_present():
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    try:
        from volcano import core
    except Exception:
        return False
    return all(
        hasattr(core, attr)
        for attr in ("run_scenario", "POLICIES", "SCENARIOS")
    )


def run_cli(*args):
    return subprocess.run(
        [sys.executable, CLI, *args],
        capture_output=True, text=True, timeout=120,
    )


class FakeCore:
    """Minimal contract-shaped core for aggregation tests only."""

    POLICIES = ("steady", "volcano", "sealed", "no_ash")
    SCENARIOS = ("steady", "accumulating", "surge", "pulsing", "chronic")

    def __init__(self):
        self.calls = []

    def run_scenario(self, policy, scenario, seed=42, ticks=300):
        self.calls.append((policy, scenario, seed, ticks))
        return {
            "policy": policy,
            "scenario": scenario,
            "seed": seed,
            "jobs_in": 10,
            "volume_in": 100.0,
            "volume_completed": float(seed),  # mean over seeds is checkable
            "volume_lost": 1.0,
            "volume_vented": 2.0,
            "eruptions": 0,
            "peak_downstream_rate": 5.0,
            "mean_latency": 3.0,
            "p95_latency": 4.0,
            "max_pressure": 0.5,
            "ash_integral": 0.0,
            "lava_writes": 1,
            "stored_volume": 0.0,
            "series_pressure": [0.0] * ticks,
            "series_downstream": [0.0] * ticks,
        }


class TestSpec(unittest.TestCase):
    def test_spec_exists_with_key_sections(self):
        self.assertTrue(os.path.exists(SPEC), "SPEC.md missing")
        with open(SPEC) as fh:
            text = fh.read()
        lowered = text.lower()
        for token in (
            "not an ietf",
            "simulation",
            "research toy",
            "chamber",
            "pressure",
            "vent threshold",
            "eruption",
            "lava",
            "irreversible",
            "ash",
            "steady backpressure",
            "pressure spoofing",
            "vent gaming",
            "eruption forcing",
            "ash denial",
            "measurement",
            "honest limits",
            "conservation",
        ):
            self.assertIn(token, lowered, token)


class TestBench(unittest.TestCase):
    def test_bench_refuses_without_core_and_writes_nothing(self):
        bench = load_bench()
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "results.json")
            code = bench.main([], core=None, out_path=out)
            self.assertEqual(code, 2)
            self.assertFalse(os.path.exists(out))

    def test_bench_usage_errors_exit_2(self):
        bench = load_bench()
        self.assertEqual(bench.main(["--seeds", "2"], core=FakeCore()), 2)
        self.assertEqual(bench.main(["--ticks", "0"], core=FakeCore()), 2)
        self.assertEqual(bench.main(["--nonsense"], core=FakeCore()), 2)

    def test_bench_aggregates_full_matrix_over_five_seeds(self):
        bench = load_bench()
        fake = FakeCore()
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "results.json")
            code = bench.main([], core=fake, out_path=out)
            self.assertEqual(code, 0)
            with open(out) as fh:
                payload = json.load(fh)
        # Every policy x scenario, at least five seeds each.
        self.assertEqual(
            len(fake.calls),
            len(FakeCore.POLICIES) * len(FakeCore.SCENARIOS) * 5,
        )
        self.assertGreaterEqual(len(payload["seeds"]), 5)
        self.assertEqual(payload["policies"], list(FakeCore.POLICIES))
        self.assertEqual(payload["scenarios"], list(FakeCore.SCENARIOS))
        cell = payload["results"]["volcano"]["chronic"]
        self.assertEqual(cell["runs"], 5)
        # volume_completed was float(seed); seeds 42..46 mean to 44.
        self.assertAlmostEqual(cell["mean"]["volume_completed"], 44.0)
        self.assertAlmostEqual(cell["mean"]["volume_lost"], 1.0)

    def test_bench_failed_run_writes_nothing(self):
        bench = load_bench()

        class BrokenCore(FakeCore):
            def run_scenario(self, *args, **kwargs):
                raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "results.json")
            code = bench.main([], core=BrokenCore(), out_path=out)
            self.assertEqual(code, 1)
            self.assertFalse(os.path.exists(out))

    def test_no_committed_results_in_slice_b(self):
        # results.json is produced only by integration against merged
        # core; if it exists locally it must at least be a real bench
        # payload, never a hand-written placeholder.
        path = os.path.join(ROOT, "bench", "results.json")
        if os.path.exists(path):
            with open(path) as fh:
                payload = json.load(fh)
            self.assertEqual(payload.get("generated_by"), "bench/bench.py")
            self.assertGreaterEqual(len(payload.get("seeds", [])), 5)


class TestCli(unittest.TestCase):
    def test_bin_volcano_exists(self):
        self.assertTrue(os.path.isfile(CLI), "bin/volcano missing")

    def test_usage_errors_exit_2(self):
        for args in (
            (),
            ("bogus",),
            ("demo", "--bogus"),
            ("sim", "--seed", "not-a-number"),
            ("sim", "--policy"),
            ("sim", "--policy", "bogus"),
            ("sim", "--scenario", "bogus"),
            ("bench", "--policy", "volcano"),
        ):
            proc = run_cli(*args)
            self.assertEqual(
                proc.returncode, 2, "args=%r stderr=%r" % (args, proc.stderr)
            )

    def test_help_exits_0(self):
        self.assertEqual(run_cli("--help").returncode, 0)

    def test_demo_and_sim_refuse_without_core_else_run(self):
        for args in (("demo",), ("sim",),
                     ("sim", "--policy", "steady",
                      "--scenario", "surge", "--seed", "7")):
            proc = run_cli(*args)
            if core_present():
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(proc.stdout.strip())
            else:
                self.assertEqual(proc.returncode, 2, proc.stdout)
                self.assertIn("refusing", proc.stderr.lower())

    def test_bench_command_refuses_without_core(self):
        if core_present():
            # Do not run the full matrix (or write results.json) from
            # the test suite; aggregation is covered via FakeCore.
            self.skipTest("core present; bench matrix not run in tests")
        proc = run_cli("bench")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("refusing", proc.stderr.lower())


if __name__ == "__main__":
    unittest.main()
