"""Integration tests against a real FilmCraft (headless ``filmcraft-cli mcp``).

Skipped unless FILMCRAFT_CLI points at filmcraft-cli and ffmpeg is installed:

    FILMCRAFT_CLI=/path/to/filmcraft-cli python3 -m unittest tests.test_filmcraft
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from cornfeed import fc as FCM  # noqa: E402
from cornfeed import link, packs, state  # noqa: E402
from cornfeed.service import builtin_packs_dir  # noqa: E402

CLI = os.environ.get("FILMCRAFT_CLI")
TPS = 254016000000


@unittest.skipUnless(CLI and os.path.isfile(CLI) and shutil.which("ffmpeg"), "needs FILMCRAFT_CLI and ffmpeg")
class RealFilmCraft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        os.environ["FILMCRAFT_DATA_DIR"] = os.path.join(cls.d, "data")
        os.environ["XDG_CACHE_HOME"] = os.path.join(cls.d, "cache")
        for name, size in (("hd.mp4", "1920x1080"), ("uhd.mp4", "3840x2160")):
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30" % size, "-t", "6",
                            "-pix_fmt", "yuv420p", "-c:v", "libx264", os.path.join(cls.d, name)], check=True)
        ps, _ = packs.discover([(builtin_packs_dir(), "builtin")])
        cls.items = packs.Catalog(ps).items

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def setUp(self):
        self.b = link.McpBackend(CLI)
        self.f = FCM.FilmCraft(self.b, state.Store(os.path.join(self.d, "clips-%s.json" % self.id())))
        self.f.x("file.newSequence", {"name": "T", "fps": 30})
        r = self.f.x("file.import", {"paths": [os.path.join(self.d, "hd.mp4"), os.path.join(self.d, "uhd.mp4")]})
        hd, uhd = r["items"]
        self.hd = self.f.x("timeline.place", {"item": hd, "track": "V1", "time": 0, "audio": False})["clips"][0]
        self.uhd = self.f.x("timeline.place", {"item": uhd, "track": "V2", "time": 0, "audio": False})["clips"][0]

    def tearDown(self):
        self.b.close()

    def effects(self, clip):
        return [e["effect"] for e in self.f.find(self.f.sequence(), clip)["effects"]]

    def test_light_leak_and_chroma_transitions_land_on_both_clips(self):
        b = self.f.x("timeline.place", {"item": self.f.x("file.import", {"paths": [os.path.join(self.d, "hd.mp4")]})["items"][0],
                                         "track": "V1", "time": 6 * TPS, "audio": False})["clips"][0]
        self.f.x("timeline.select", {"clips": [self.hd, b]})
        self.f.apply_transition("cornfeed.starter/light-leak-cool", self.items)
        for clip in (self.hd, b):
            self.assertIn("light_leaks", self.effects(clip))
        leak = [e for e in self.f.snapshot(b)["effects"] if e["effect"] == "light_leaks"][0]
        self.assertLess(leak["params"]["c1"]["value"]["Color"][0], 0.5)      # the cool look, not the default orange
        self.f.apply_transition("cornfeed.starter/zoom-twirl-chroma-shake-in", self.items)
        for clip in (self.hd, b):
            names = self.effects(clip)
            self.assertIn("rgb_split", names)
            self.assertIn("twirl", names)
            self.assertNotIn("light_leaks", names)                            # replaced, not stacked

    def test_reapplying_never_stacks_effects(self):
        for d in (1.0, 0.5, 0.8):
            self.f.apply([self.hd], {"in": {"uid": "cornfeed.starter/rise-blur", "duration": d}}, self.items)
        self.assertEqual(self.effects(self.hd).count("gaussian_blur"), 1)
        self.f.remove([self.hd], "in", self.items)
        self.assertNotIn("gaussian_blur", self.effects(self.hd))

    def test_placement_of_a_scaled_clip_survives(self):
        self.f.x("effects.setParam", {"clip": self.uhd, "effect": "motion", "param": "scale", "value": 40})
        self.f.x("effects.setParam", {"clip": self.uhd, "effect": "motion", "param": "position", "value": [1400, 700]})
        self.f.apply([self.uhd], {"in": {"uid": "cornfeed.starter/slide-left"}, "out": {"uid": "cornfeed.starter/fade"}}, self.items)
        snap = self.f.snapshot(self.uhd)
        mid = snap["source_duration"] // 2
        base = self.f.base_from_effects(snap["effects"], mid)
        self.assertAlmostEqual(base["scale"], 40.0, places=3)
        self.assertLess(abs(base["position"][0] - 1400) + abs(base["position"][1] - 700), 0.5)

    def test_trims_are_followed(self):
        self.f.apply([self.hd], {"out": {"uid": "cornfeed.starter/slide-up", "duration": 0.5}}, self.items)
        before = self.f.snapshot(self.hd)["source_duration"]
        self.f.x("timeline.trim", {"clip": self.hd, "edge": "out", "mode": "regular", "deltaFrames": -30})
        self.assertEqual(self.f.retime_changed(self.items), [self.hd])
        snap = self.f.snapshot(self.hd)
        self.assertLess(snap["source_duration"], before)
        pos = [e for e in snap["effects"] if e["effect"] == "motion"][0]["params"]["position"]["keyframes"]
        # the out animation ends at the new end of the clip
        self.assertLessEqual(pos[-1]["time"], snap["source_duration"])
        self.assertGreater(abs(pos[-1]["value"]["Vec2"]["y"] - 540), 100)
        self.assertEqual(self.f.retime_changed(self.items), [])

    def test_fcp7_xml_round_trip_keeps_the_animation(self):
        self.f.apply([self.hd], {"in": {"uid": "cornfeed.starter/spin"}, "out": {"uid": "cornfeed.starter/fade"}}, self.items)
        self.f.apply([self.uhd], {"in": {"uid": "cornfeed.starter/rise-blur"}}, self.items)
        xml = os.path.join(self.d, "rt.xml")
        rep = self.f.x("file.exportFcp7Xml", {"path": xml})
        self.assertFalse([r for r in rep.get("report", []) if "not exported" in r])
        b2 = link.McpBackend(CLI)
        try:
            r = b2.execute("file.import", {"paths": [xml]})
            seq = b2.execute("sequence.inspect", {"item": r["sequences"][0]})
            clip = [i for t in seq["video"] for i in t["items"] if i["name"] == "hd.mp4"][0]
            keyed = {(e["effect"], k) for e in clip["effects"] for k, v in e["params"].items() if v["keyframes"]}
            self.assertTrue({("motion", "rotation"), ("motion", "scale"), ("opacity", "opacity")} <= keyed)
            clip2 = [i for t in seq["video"] for i in t["items"] if i["name"] == "uhd.mp4"][0]
            keyed2 = {(e["effect"], k) for e in clip2["effects"] for k, v in e["params"].items() if v["keyframes"]}
            self.assertTrue({("motion", "position"), ("gaussian_blur", "blurriness")} <= keyed2)
        finally:
            b2.close()

    def test_cut_transition_lands_on_both_sides(self):
        hd2 = self.f.x("timeline.place", {"item": self.f.find(self.f.sequence(), self.hd)["item"], "track": "V1",
                                          "time": 6 * TPS, "audio": False})["clips"][0]
        self.f.x("timeline.select", {"clips": [self.hd, hd2]})
        a, b = self.f.apply_transition("cornfeed.starter/whip-left", self.items)
        self.assertEqual((a["clip"], b["clip"]), (self.hd, hd2))
        self.assertIn("offset", self.effects(self.hd))
        self.assertIn("offset", self.effects(hd2))

    def test_wingman_eases_the_users_keys_only(self):
        for t in (0, TPS, 2 * TPS):
            self.f.x("effects.setParam", {"clip": self.hd, "effect": "motion", "param": "rotation", "value": t / TPS * 30,
                                          "time": t, "keyframe": True})
        self.f.apply([self.hd], {"in": {"uid": "cornfeed.starter/fade"}}, self.items)
        self.f.x("timeline.select", {"clips": [self.hd]})
        r = self.f.wingman("ease", 0.8)
        self.assertEqual(r["keyframes"], 3)
        motion = [e for e in self.f.snapshot(self.hd)["effects"] if e["effect"] == "motion"][0]
        ks = motion["params"]["rotation"]["keyframes"]
        self.assertTrue(all(k["interp"] == "Bezier" for k in ks))
        self.assertTrue(all(k["out_influence"] > 0.5 for k in ks))
        op = [e for e in self.f.snapshot(self.hd)["effects"] if e["effect"] == "opacity"][0]["params"]["opacity"]["keyframes"]
        self.assertTrue(all(k["interp"] == "Linear" for k in op))


if __name__ == "__main__":
    unittest.main()
