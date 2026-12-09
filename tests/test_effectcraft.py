"""After Effects files through a real EffectCraft. Skipped unless EFFECTCRAFT_CLI is set:

    EFFECTCRAFT_CLI=/path/to/effectcraft-cli python3 -m unittest tests.test_effectcraft

EffectCraft writes the test's .aep itself (file.exportAep), so no third-party file is involved.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from cornfeed import library  # noqa: E402

EC = os.environ.get("EFFECTCRAFT_CLI")
STEPS = [
    {"command": "comp.new", "params": {"name": "Lower Third", "width": 1280, "height": 720, "frameRate": 30, "duration": 1}},
    {"command": "layer.newShape", "params": {"kind": "rect", "name": "Bar"}},
    {"command": "prop.addKey", "params": {"layer": "Bar", "path": "transform/position", "time": 0, "value": [-300, 600]}},
    {"command": "prop.addKey", "params": {"layer": "Bar", "path": "transform/position", "time": 0.5, "value": [400, 600]}},
]


@unittest.skipUnless(EC and os.path.isfile(EC) and shutil.which("ffprobe"), "needs EFFECTCRAFT_CLI and ffprobe")
class RealEffectCraft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        os.environ["CORNFEED_EFFECTCRAFT_CLI"] = EC
        os.environ["EFFECTCRAFT_DATA_DIR"] = os.path.join(cls.d, "ecdata")
        steps = os.path.join(cls.d, "steps.json")
        with open(steps, "w") as f:
            json.dump(STEPS, f)
        proj = os.path.join(cls.d, "lt.ecproj")
        subprocess.run([EC, "run", "--commands", steps, "--empty", "--save-as", proj, "--json"], check=True, capture_output=True)
        aep = os.path.join(cls.d, "lt.aep")
        subprocess.run([EC, "exec", "file.exportAep", "--params", json.dumps({"path": aep, "allowLosses": True}), proj, "--json"],
                       check=True, capture_output=True)
        lib = os.path.join(cls.d, "lib")
        os.makedirs(lib)
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            z.write(aep, "Lower Third.aep")
        with zipfile.ZipFile(os.path.join(lib, "Lower Third.mogrt"), "w") as z:
            z.writestr("definition.json", json.dumps({"capsuleName": "Lower Third"}))
            z.writestr("project.aegraphic", inner.getvalue())
        cls.lib = library.Library([lib], cache_root=os.path.join(cls.d, "cache"))
        cls.uid = cls.lib.scan()[0]["uid"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_template_project_checks_exact(self):
        r = self.lib.prepare(self.uid, check_only=True)
        self.assertEqual(r["compat"]["level"], "exact")
        self.assertEqual(r["compat"]["report"]["imported"]["compositions"], 1)

    def test_template_renders_with_alpha_and_is_cached(self):
        r = self.lib.prepare(self.uid)
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,pix_fmt", "-of", "json", r["path"]],
                             check=True, capture_output=True).stdout
        st = json.loads(out)["streams"][0]
        self.assertEqual(st["codec_name"], "prores")
        self.assertIn("yuva", st["pix_fmt"])
        self.assertTrue(self.lib.prepare(self.uid).get("cached"))

    def test_window_menu_panel_animates_layers(self):
        from cornfeed import ecpanel, packs
        from cornfeed.service import builtin_packs_dir
        ps, _ = packs.discover([(builtin_packs_dir(), "builtin")])
        harness = ecpanel.build(ps) + PANEL_HARNESS
        script = os.path.join(self.d, "panel_test.jsx")
        with open(script, "w") as f:
            f.write(harness)
        out = subprocess.run([EC, "script", script, "--empty"], capture_output=True, text=True, timeout=300)
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = dict(l.split("=", 1) for l in out.stdout.splitlines() if "=" in l)
        self.assertGreater(int(lines["presets"]), 40)
        self.assertIn("on 1 layer", lines["apply"])
        self.assertIn("1.2 s", lines["rows"])
        y0, y1 = float(lines["y0"]), float(lines["y1"])
        self.assertGreater(abs(y0 - y1), 100)          # starts offset, then lands
        self.assertEqual(lines["drawErrors"], "0")
        self.assertIn("CornFeed | Twirl", lines["chromaFx"])
        self.assertIn("CornFeed | Chroma", lines["chromaFx"])
        self.assertIn("CornFeed | Light Leak", lines["leakFx"])
        self.assertGreater(float(lines["leakOpacity"]), 50)      # full leak at the cut


PANEL_HARNESS = r"""
var comp = app.project.items.addComp("P", 1280, 720, 1, 4, 30);
comp.openInViewer && comp.openInViewer();
var card = comp.layers.addSolid([0.95, 0.77, 0.19], "Card", 500, 150, 1, 4);
card.selected = true;
writeLn("presets=" + CF.presets.all.length);
function pick(id) { for (var i = 0; i < cf_state.list.length; i++) if (cf_state.list[i].itemId === id) { cf_ui.list.selection = i; } cf_ui.list.onChange(); }
pick("slide-up"); cf_apply("in"); writeLn("apply=" + cf_ui.status.text);
cf_ui.tabs.selection = cf_ui.tabLayer; cf_ui.durIn.text = "1.2"; cf_setDuration("in");
cf_state.layerSig = null; cf_refreshLayer();
writeLn("rows=" + cf_layerRows.map(function (r) { return r.text; }).join(" | "));
writeLn("y0=" + card.transform.position.valueAtTime(0, false)[1]);
writeLn("y1=" + card.transform.position.valueAtTime(2, false)[1]);
var errs = 0, ids = ["pop", "spin", "whip-left", "typewriter", "wiggle"];
for (var q = 0; q < ids.length; q++) { pick(ids[q]); for (var k = 0; k < 8; k++) cf_tick(); try { __uiSnapshot(); } catch (e) { errs++; } if (!cf_ui.preview.__draw || !cf_ui.preview.__draw.length) errs++; }
writeLn("drawErrors=" + errs);
function fxNames(l) { var o = []; var fx = l.property("ADBE Effect Parade"); for (var i = 1; i <= fx.numProperties; i++) o.push(fx.property(i).name); return o.join(","); }
comp.time = 2; pick("zoom-twirl-chroma-in"); cf_apply("transition"); writeLn("chromaFx=" + fxNames(comp.layer(1)));
comp.time = 3; pick("light-leak-warm"); cf_apply("transition"); writeLn("leakFx=" + fxNames(comp.layer(1)));
writeLn("leakOpacity=" + comp.layer(1).property("ADBE Effect Parade").property("CornFeed | Light Leak").property(4).valueAtTime(3, false));
"""


if __name__ == "__main__":
    unittest.main()
