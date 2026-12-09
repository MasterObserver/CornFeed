"""Unit tests for CornFeed's core (no FilmCraft needed). Run: python3 -m unittest discover tests"""

import io
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from cornfeed import bake as B  # noqa: E402
from cornfeed import containers, easing, ed25519, fcpreset as F, formulas, link, packs, semver, updater  # noqa: E402
from cornfeed import compile as C  # noqa: E402
from cornfeed.service import builtin_packs_dir  # noqa: E402


def catalog():
    ps, rep = packs.discover([(builtin_packs_dir(), "builtin")])
    return packs.Catalog(ps), rep


class Formulas(unittest.TestCase):
    def test_pack_formulas_evaluate_like_javascript(self):
        env = {"a": 0.5, "dir": -1.0, "c": {"distance": 100.0, "fade": False}, "t": 0.0, "cw": 1920.0}
        self.assertEqual(formulas.evaluate("[0, c.distance*a*dir]", env), [0.0, -50.0])
        self.assertEqual(formulas.evaluate("c.fade ? 1-a : 1", env), 1.0)
        self.assertEqual(formulas.evaluate("a > 0.98 ? 0 : 1", env), 1.0)
        self.assertAlmostEqual(formulas.evaluate("Math.sin(Math.PI/2) + Math.max(1, 2, 3)", env), 4.0)
        self.assertEqual(formulas.evaluate("(Math.floor(3.7) % 2 == 0) ? 1 : 0", env), 0.0)

    def test_hostile_formulas_are_rejected_not_run(self):
        for src in ("__import__('os')", "a; b", "x = 1", "`hi`", "a => a", "[" * 5000, "[" * 300 + "]" * 300, "-" * 300 + "a"):
            with self.assertRaises(formulas.FormulaError):
                formulas.evaluate(src, {"a": 1.0, "c": {}})
        # object internals are just missing names
        self.assertIsNone(formulas.evaluate("c.constructor", {"c": {}}))

    def test_noise_is_smooth_and_bounded(self):
        vals = [formulas.noise(i / 50.0) for i in range(500)]
        self.assertTrue(all(-1.0 <= v <= 1.0 for v in vals))
        self.assertTrue(max(abs(a - b) for a, b in zip(vals, vals[1:])) < 0.2)


class Easing(unittest.TestCase):
    def test_every_curve_starts_at_rest_and_lands(self):
        for k in range(1, 9):
            self.assertAlmostEqual(easing.ease(k, 0.0), 0.0)
            self.assertAlmostEqual(easing.ease(k, 1.0), 1.0)

    def test_in_and_out_amounts_meet_at_rest(self):
        self.assertEqual(easing.amount_in(3, 0.0, 0.5), 1.0)
        self.assertEqual(easing.amount_in(3, 0.6, 0.5), 0.0)
        self.assertEqual(easing.amount_out(3, 1.0, 0.5, 5.0), 0.0)
        self.assertEqual(easing.amount_out(3, 5.0, 0.5, 5.0), 1.0)


class Baking(unittest.TestCase):
    def setUp(self):
        self.cat, _ = catalog()

    def test_slide_in_starts_offset_and_rests_after_its_duration(self):
        it = self.cat.get("cornfeed.starter/slide-up")
        baked = B.bake([B.Contribution(it, "in", duration=0.6)], 3.0, 30.0)
        py = baked["py"]
        self.assertGreater(abs(py[0][1]), 100)
        self.assertLess(abs(B.value_at(py, 1.0, 0.0)), B.TOLERANCE["py"])
        self.assertEqual(py[-1][0], 3.0)  # keyed to the clip's end so re-applying replaces old keys

    def test_simplified_keys_stay_within_tolerance_of_every_frame(self):
        it = self.cat.get("cornfeed.starter/zoom")
        c = B.Contribution(it, "in", duration=1.0)
        baked = B.bake([c], 2.0, 30.0)
        for t in B.frame_times(2.0, 30.0):
            exact = B.combine([c], t, 2.0, (1920, 1080)).get("sx", 1.0)
            self.assertLess(abs(B.value_at(baked["sx"], t, 1.0) - exact), B.TOLERANCE["sx"] * 1.01)
        self.assertLess(len(baked["sx"]), len(B.frame_times(2.0, 30.0)))

    def test_in_and_out_on_one_clip_both_contribute(self):
        a = self.cat.get("cornfeed.starter/fade")
        baked = B.bake([B.Contribution(a, "in", 0.5), B.Contribution(a, "out", 0.5)], 4.0, 30.0)
        op = baked["op"]
        self.assertLess(op[0][1], 0.05)
        self.assertGreater(B.value_at(op, 2.0, 1.0), 0.99)
        self.assertLess(op[-1][1], 0.05)

    def test_transition_halves_rest_away_from_the_cut(self):
        it = self.cat.get("cornfeed.starter/whip-left")
        tail = B.bake([B.Contribution(it, "tout", 0.6)], 3.0, 30.0)
        head = B.bake([B.Contribution(it, "tin", 0.6)], 3.0, 30.0)
        self.assertAlmostEqual(B.value_at(tail["ox"], 1.0, 0.0), 0.0)
        self.assertGreater(abs(B.value_at(tail["ox"], 2.99, 0.0)), 500)
        self.assertGreater(abs(head["ox"][0][1]), 500)
        self.assertAlmostEqual(B.value_at(head["ox"], 1.0, 0.0), 0.0)


class Presets(unittest.TestCase):
    def test_every_starter_item_compiles_to_known_effects(self):
        cat, rep = catalog()
        self.assertFalse([r for r in rep if r["level"] == "error"])
        for p in cat.packs:
            doc, problems = C.compile_pack(p)
            self.assertFalse(problems)
            for pr in doc["presets"]:
                self.assertIn(pr["keyframes"], ("AnchorToIn", "AnchorToOut", "Scale"))
                for e in pr["effects"]:
                    self.assertIn(e["effect"], F.EFFECTS)
                    for k in (prm for prm in e["params"].values() if prm.get("keyframes")):
                        ts = [x["time"] for x in k["keyframes"]]
                        self.assertEqual(ts, sorted(set(ts)))
                        self.assertLessEqual(ts[-1], pr["source_duration"])
        json.dumps(doc, allow_nan=False)

    def test_motion_profile_keeps_the_clips_own_placement(self):
        cat, _ = catalog()
        it = cat.get("cornfeed.starter/slide-left")
        baked = B.bake([B.Contribution(it, "in", 0.5)], 2.0, 30.0)
        fx = F.effects_for(baked, "motion", base={"position": [1400.0, 700.0], "scale": 40.0, "uniform_scale": True})
        motion = [e for e in fx if e["effect"] == "motion"][0]
        last = motion["params"]["position"]["keyframes"][-1]["value"]["Vec2"]
        self.assertEqual((last["x"], last["y"]), (1400.0, 700.0))
        self.assertEqual(motion["params"]["scale"]["value"], {"Float": 40.0})


    def test_light_leak_transitions_carry_their_own_look(self):
        cat, _ = catalog()
        looks = set()
        for uid in ("cornfeed.starter/light-leak-cool", "cornfeed.starter/light-leak-warm"):
            it = cat.get(uid)
            c = B.Contribution(it, "tin", it["duration"])
            baked = B.bake([c], it["duration"] / 2, 30.0)
            fx = F.effects_for(baked, "motion", base={}, leak=B.leak_style([c]))
            leak = [e for e in fx if e["effect"] == "light_leaks"][0]
            ks = leak["params"]["intensity"]["keyframes"]
            self.assertGreater(ks[0]["value"]["Float"], ks[-1]["value"]["Float"])   # strongest at the cut
            looks.add(json.dumps(leak["params"]["c1"]["value"]))
        self.assertEqual(len(looks), 2)

    def test_chroma_split_keeps_its_angle_and_mode_only_when_it_splits(self):
        cat, _ = catalog()
        it = cat.get("cornfeed.starter/zoom-twirl-chroma-in")
        baked = B.bake([B.Contribution(it, "tout", it["duration"])], 2.0, 30.0)
        names = [e["effect"] for e in F.effects_for(baked, "motion", base={})]
        self.assertIn("twirl", names)
        rgb = [e for e in F.effects_for(baked, "motion", base={}) if e["effect"] == "rgb_split"][0]
        self.assertEqual(rgb["params"]["mode"]["value"], {"Choice": 1})
        # zero chroma: no RGB split effect and no stray companions
        flat = B.bake([B.Contribution(it, "tout", it["duration"], controls={"chroma": 0})], 2.0, 30.0)
        self.assertNotIn("chroma", flat)
        self.assertNotIn("chromaMode", flat)


class Renaming(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.old = dict(os.environ)
        os.environ.update({"HOME": self.d, "XDG_DATA_HOME": os.path.join(self.d, "share"), "XDG_CONFIG_HOME": os.path.join(self.d, "cfg"),
                           "CORNFEED_HOME": os.path.join(self.d, "cf"), "FILMCRAFT_DATA_DIR": os.path.join(self.d, "fc")})
        os.makedirs(os.path.join(self.d, "Documents", "Corn Feed Library", "Titles"))
        with open(os.path.join(self.d, "Documents", "Corn Feed Library", "Titles", "mine.aep"), "w") as f:
            f.write("x")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old)
        shutil.rmtree(self.d, ignore_errors=True)

    def test_old_two_word_folders_move_and_the_setting_follows(self):
        from cornfeed import migrate, paths
        old = os.path.join(self.d, "Documents", "Corn Feed Library")
        cfg = {"libraryFolders": [old, "/elsewhere"]}
        migrate.folders(cfg)
        new = paths.user_library_dir()
        self.assertTrue(new.endswith("CornFeed Library"))
        self.assertTrue(os.path.isfile(os.path.join(new, "Titles", "mine.aep")))
        self.assertFalse(os.path.exists(old))
        self.assertEqual(cfg["libraryFolders"], [new, "/elsewhere"])
        self.assertEqual(migrate.folders(cfg), [])     # nothing left to do the second time

    def test_old_preset_folder_goes_only_when_it_holds_just_presets(self):
        from cornfeed import migrate, paths
        old = os.path.join(paths.filmcraft_presets_dir(), "Corn Feed")
        os.makedirs(old)
        with open(os.path.join(old, "notes.txt"), "w") as f:
            f.write("mine")
        migrate.installed()
        self.assertTrue(os.path.isdir(old))
        os.remove(os.path.join(old, "notes.txt"))
        with open(os.path.join(old, "cornfeed.starter.json"), "w") as f:
            f.write("{}")
        migrate.installed()
        self.assertFalse(os.path.exists(old))


class Versions(unittest.TestCase):
    def test_ordering(self):
        self.assertTrue(semver.newer("0.3.1", "0.3.0"))
        self.assertTrue(semver.newer("1.0.0", "1.0.0-rc.2"))
        self.assertFalse(semver.newer("0.3.0", "0.3.0"))
        self.assertFalse(semver.newer("garbage", "0.3.0"))


class Signatures(unittest.TestCase):
    def test_rfc8032_vector(self):
        sk = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        self.assertEqual(ed25519.public_key(sk).hex(), "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig = ed25519.sign(sk, b"")
        self.assertTrue(ed25519.verify(ed25519.public_key(sk), b"", sig))
        self.assertFalse(ed25519.verify(ed25519.public_key(sk), b"x", sig))
        bad = bytes([sig[0] ^ 1]) + sig[1:]
        self.assertFalse(ed25519.verify(ed25519.public_key(sk), b"", bad))


def _zip(entries, encrypt_flag=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries:
            z.writestr(zipfile.ZipInfo(name), data)
    raw = bytearray(buf.getvalue())
    if encrypt_flag:  # mark every entry as encrypted, as a protected archive would be
        i = raw.find(b"PK\x01\x02")
        while i >= 0:
            raw[i + 8] |= 1
            i = raw.find(b"PK\x01\x02", i + 4)
    return bytes(raw)


class Containers(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_nested_template_reaches_the_project(self):
        inner = _zip([("Graphic.aep", b"RIFX0000"), ("(Footage)/a.png", b"png")])
        outer = os.path.join(self.d, "t.mogrt")
        with open(outer, "wb") as f:
            f.write(_zip([("definition.json", json.dumps({"capsuleName": "Lower Third"})), ("project.aegraphic", inner), ("thumb.png", b"x")]))
        self.assertIn("project.aegraphic!Graphic.aep", containers.listing(outer))
        containers.extract(outer, os.path.join(self.d, "x"))
        self.assertTrue(containers.find_projects(os.path.join(self.d, "x"))[0].endswith("Graphic.aep"))
        self.assertEqual(containers.read_json_member(outer)["capsuleName"], "Lower Third")

    def test_escaping_paths_are_never_written(self):
        p = os.path.join(self.d, "evil.zip")
        with open(p, "wb") as f:
            f.write(_zip([("../../outside.txt", b"x"), ("/abs.txt", b"y"), ("ok.txt", b"z")]))
        containers.extract(p, os.path.join(self.d, "x"))
        self.assertFalse(os.path.exists(os.path.join(self.d, "outside.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.d, "x", "ok.txt")))

    def test_encrypted_archives_are_refused(self):
        p = os.path.join(self.d, "locked.aegraphic")
        with open(p, "wb") as f:
            f.write(_zip([("x.aep", b"data")], encrypt_flag=True))
        with self.assertRaises(containers.ContainerError):
            containers.listing(p)


class Updates(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.sk, self.pk = ed25519.generate()
        self.old = dict(os.environ)
        os.environ["CORNFEED_HOME"] = os.path.join(self.d, "home")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old)
        shutil.rmtree(self.d)

    def channel(self, man, sign=True, key=None):
        raw = json.dumps(man).encode()
        p = os.path.join(self.d, "channel-stable.json")
        with open(p, "wb") as f:
            f.write(raw)
        if sign:
            with open(p + ".sig", "w") as f:
                f.write(ed25519.sign(key or self.sk, raw).hex())
        return p

    def test_signed_channel_is_trusted_and_reports_newer(self):
        p = self.channel({"schema": "cornfeed.channel/1", "app": {"version": "99.0.0", "url": "x.pyz", "sha256": "0" * 64}})
        r = updater.check({"updateUrl": p}, public_key=self.pk.hex())
        self.assertTrue(r["signed"])
        self.assertEqual(r["app"]["version"], "99.0.0")

    def test_wrong_key_or_missing_signature_is_refused(self):
        other, _ = ed25519.generate()
        p = self.channel({"schema": "cornfeed.channel/1"}, key=other)
        with self.assertRaises(updater.UpdateError):
            updater.check({"updateUrl": p}, public_key=self.pk.hex())
        os.remove(p + ".sig")
        with self.assertRaises(updater.UpdateError):
            updater.check({"updateUrl": p}, public_key=self.pk.hex())

    def test_unsigned_channels_need_an_explicit_opt_in(self):
        p = self.channel({"schema": "cornfeed.channel/1"}, sign=False)
        with self.assertRaises(updater.UpdateError):
            updater.check({"updateUrl": p}, public_key="")
        self.assertTrue(updater.check({"updateUrl": p, "allowUnsigned": True}, public_key="")["configured"])

    def test_plain_http_downloads_are_refused(self):
        with self.assertRaises(updater.UpdateError):
            updater.fetch("http://example.com/channel.json")

    def test_pack_install_replaces_and_validates(self):
        z = os.path.join(self.d, "p.zip")
        man = {"schema": "cornfeed.pack/1", "id": "t.pack", "version": "1.2.0", "items": []}
        with open(z, "wb") as f:
            f.write(_zip([("t.pack/manifest.json", json.dumps(man))]))
        r = updater.install_pack_zip(z)
        self.assertEqual(r["version"], "1.2.0")
        self.assertEqual(updater.installed_packs()["t.pack"], "1.2.0")
        with open(z, "wb") as f:
            f.write(_zip([("manifest.json", json.dumps(dict(man, id="../evil")))]))
        with self.assertRaises(updater.UpdateError):
            updater.install_pack_zip(z)


class Handshake(unittest.TestCase):
    """The link signs in without sending the token and refuses a server that can't prove itself."""

    def serve(self, token, honest=True):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        seen = []

        def run():
            c, _ = srv.accept()
            f = c.makefile("rwb")
            for raw in f:
                req = json.loads(raw)
                seen.append(req)
                if req["method"] == "auth.challenge":
                    sn = "ab" * 32
                    sp = link.proof(token if honest else "0" * 64, link.LABEL_SERVER, req["params"]["clientNonce"], sn)
                    res = {"id": req["id"], "ok": True, "result": {"serverNonce": sn, "serverProof": sp}}
                    self.cn, self.sn = req["params"]["clientNonce"], sn
                elif req["method"] == "auth":
                    good = req["params"].get("proof") == link.proof(token, link.LABEL_CLIENT, self.cn, self.sn)
                    res = {"id": req["id"], "ok": good, "result": {}}
                else:
                    res = {"id": req["id"], "ok": True, "result": {"echo": req["params"]}}
                f.write((json.dumps(res) + "\n").encode())
                f.flush()
            c.close()

        threading.Thread(target=run, daemon=True).start()
        return srv.getsockname()[1], seen

    def test_token_never_crosses_the_wire(self):
        tok = "cd" * 32
        port, seen = self.serve(tok)
        b = link.SocketBackend(port, tok)
        self.assertEqual(b.execute("presets.list")["echo"]["command"], "presets.list")
        b.close()
        self.assertNotIn(tok, json.dumps(seen))

    def test_impostor_server_gets_nothing(self):
        tok = "cd" * 32
        port, seen = self.serve(tok, honest=False)
        with self.assertRaises(link.LinkError):
            link.SocketBackend(port, tok)
        self.assertEqual([r["method"] for r in seen], ["auth.challenge"])


class EffectCraftPanel(unittest.TestCase):
    def test_panel_embeds_the_engine_and_every_live_item(self):
        from cornfeed import ecpanel
        cat, _ = catalog()
        src = ecpanel.build(cat.packs)
        self.assertIn("CF.api.applyPlans", src)
        self.assertIn("function cf_build", src)
        live = [i for i in cat.items.values() if i["type"] in ("animation", "text-animation", "transition")]
        for it in live:
            self.assertIn('"id":"%s"' % it["id"], src)
        self.assertNotIn(builtin_packs_dir(), src)  # no local paths leak into the panel


class PanelServer(unittest.TestCase):
    """The panel's API answers only its own page: right token, loopback Host, loopback Origin."""

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.old = dict(os.environ)
        for k in ("CORNFEED_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "FILMCRAFT_DATA_DIR"):
            os.environ[k] = os.path.join(cls.d, k.lower())
        from cornfeed import server
        ready = threading.Event()
        box = {}

        def on_ready(url, httpd):
            box["httpd"] = httpd
            ready.set()

        threading.Thread(target=server.serve, kwargs={"open_window": False, "token": "f" * 48, "ready": on_ready}, daemon=True).start()
        ready.wait(10)
        cls.httpd = box["httpd"]
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        os.environ.clear()
        os.environ.update(cls.old)
        shutil.rmtree(cls.d, ignore_errors=True)

    def req(self, path, token=None, host=None, body=None, origin=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or "127.0.0.1:%d" % self.port}
        if token:
            h["X-CornFeed-Token"] = token
        if origin:
            h["Origin"] = origin
        if body is not None:
            h["Content-Type"] = "application/json"
            c.request("POST", path, json.dumps(body), h)
        else:
            c.request("GET", path, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_page_loads_but_api_needs_the_token(self):
        self.assertEqual(self.req("/")[0], 200)
        self.assertEqual(self.req("/api/state")[0], 401)
        self.assertEqual(self.req("/api/state", token="0" * 48)[0], 401)
        st, data = self.req("/api/catalog", token="f" * 48)
        self.assertEqual(st, 200)
        self.assertGreater(len(json.loads(data)["result"]["items"]), 40)

    def test_rebinding_and_cross_origin_requests_are_refused(self):
        self.assertEqual(self.req("/api/state", token="f" * 48, host="evil.example")[0], 403)
        self.assertEqual(self.req("/api/favorite", token="f" * 48, body={"uid": "x"}, origin="https://evil.example")[0], 403)

    def test_previews_are_the_baked_curves(self):
        st, data = self.req("/api/preview?uid=cornfeed.starter/slide-up&slot=in", token="f" * 48)
        frames = json.loads(data)["result"]["frames"]
        self.assertGreater(abs(frames[0]["py"]), 100)
        self.assertLess(abs(frames[-1]["py"]), 0.01)


if __name__ == "__main__":
    unittest.main()
