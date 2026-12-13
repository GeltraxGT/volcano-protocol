import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class TestDemo(unittest.TestCase):
    def test_files_exist(self):
        for name in ("index.html", "volcano.js", "style.css"):
            self.assertTrue(os.path.exists(os.path.join(WEB, name)), name)

    def test_no_external_resources(self):
        for name in ("index.html", "volcano.js", "style.css"):
            text = read("web", name)
            self.assertNotRegex(text, r"https?://", name)
            self.assertNotRegex(text, r"""(?:src|href)\s*=\s*["']//""", name)
            self.assertNotIn("@import", text, name)

    def test_key_ids_and_labels(self):
        html = read("web", "index.html")
        for element_id in (
            "loading", "app", "simulation-label", "policy-volcano",
            "policy-steady", "scenario", "seed", "play-pause", "step",
            "reset", "volcano-canvas", "status", "pressure-gauge",
            "pressure-fill", "counter-pressure", "counter-capacity",
            "counter-tick", "counter-completed", "counter-lost",
            "counter-vented", "counter-eruptions", "counter-peak",
            "counter-stored", "counter-lava", "event-log",
        ):
            self.assertIn(f'id="{element_id}"', html, element_id)
        for label in ("Completed", "Lost", "Vented", "Eruptions",
                      "Peak downstream rate", "Current pressure",
                      "Steady backpressure", "Volcano"):
            self.assertIn(label, html, label)
        for scenario in ("steady", "accumulating", "surge", "pulsing", "chronic"):
            self.assertIn(f'value="{scenario}"', html, scenario)

    def test_simulation_label_and_honesty(self):
        html = read("web", "index.html")
        self.assertIn("In-browser simulation", html)
        self.assertIn("not byte-identical to the Python core", html)
        js = read("web", "volcano.js")
        self.assertIn("in-browser simulation", js.lower())

    def test_reduced_motion_and_keyboard(self):
        css = read("web", "style.css")
        self.assertIn("prefers-reduced-motion", css)
        js = read("web", "volcano.js")
        self.assertIn("prefers-reduced-motion", js)
        self.assertIn("keydown", js)
        html = read("web", "index.html")
        self.assertIn("Keyboard", html)

    def test_status_words_not_colour_alone(self):
        js = read("web", "volcano.js")
        for word in ("ERUPTING", "venting", "calm"):
            self.assertIn(word, js, word)
        self.assertIn("Status:", js)

    def test_local_assets_referenced(self):
        html = read("web", "index.html")
        self.assertIn('href="style.css"', html)
        self.assertIn('src="volcano.js"', html)
        self.assertIsNone(re.search(r"""(?:src|href)\s*=\s*["']/""", html))


if __name__ == "__main__":
    unittest.main()
