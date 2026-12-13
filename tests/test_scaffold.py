import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestScaffold(unittest.TestCase):
    def test_contract_and_license_exist(self):
        for name in ("CONTRACT.md", "LICENSE", "README.md", "index.html"):
            self.assertTrue(os.path.exists(os.path.join(ROOT, name)), name)

    def test_contract_names_policies_and_scenarios(self):
        with open(os.path.join(ROOT, "CONTRACT.md")) as fh:
            text = fh.read()
        for token in ("steady", "volcano", "sealed", "no_ash",
                      "accumulating", "chronic", "run_scenario"):
            self.assertIn(token, text)


if __name__ == "__main__":
    unittest.main()
