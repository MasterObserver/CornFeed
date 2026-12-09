"""EffectCraft as Corn Feed's After Effects engine.

FilmCraft (like any editor) can't open After Effects projects or motion graphics templates. EffectCraft
can import ``.aep`` / ``.aepx`` (``file.importAep``, with an exact report of anything it can't bring
over), open its own ``.ectemplate`` / ``.ecproj`` and Lottie, and render with alpha. Corn Feed uses
its command-line tool:

    check   file.importAep {dryRun: true}       -> compatibility report (nothing written)
    convert file.importAep {allowLosses}        -> a cached .ecproj
    render  effectcraft-cli render --prores 4444 --channels rgba -> a movie FilmCraft plays

Every call is a separate ``effectcraft-cli`` process with a timeout; its JSON output is parsed and
anything unexpected becomes a readable error, never a crash.
"""

import json
import os
import subprocess

from . import paths

TIMEOUT = 600


class EffectCraftError(Exception):
    pass


def cli_cmd():
    return paths.tool_cmd("effectcraft-cli", os.environ.get("CORNFEED_EFFECTCRAFT_CLI"))


def cli():
    """A printable description of the EffectCraft CLI in use (or None)."""
    c = cli_cmd()
    return " ".join(c) if c else None


def sandboxed():
    """EffectCraft is a Flatpak: it can only read and write ~/Documents, ~/Videos and ~/Pictures."""
    return paths.is_flatpak_cmd(cli_cmd())


def available():
    return cli() is not None


def _run(args, timeout=TIMEOUT, cwd=None):
    exe = cli_cmd()
    if not exe:
        raise EffectCraftError("EffectCraft's command-line tool (effectcraft-cli) was not found. Install EffectCraft "
                               "or set its folder in Corn Feed's settings.")
    try:
        p = subprocess.run(exe + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired:
        raise EffectCraftError("EffectCraft took longer than %d s" % timeout)
    except OSError as e:
        raise EffectCraftError(str(e))
    out = p.stdout.decode("utf-8", "replace").strip()
    err = p.stderr.decode("utf-8", "replace").strip()
    doc = None
    if out:
        try:
            doc = json.loads(out.splitlines()[-1] if not out.startswith("{") else out)
        except ValueError:
            doc = None
    if p.returncode != 0:
        msg = (doc or {}).get("error") if isinstance(doc, dict) else None
        raise EffectCraftError(msg or err.splitlines()[-1] if (msg or err) else "effectcraft-cli failed (%d)" % p.returncode)
    return doc if doc is not None else {"stdout": out, "stderr": err}


def version():
    try:
        d = _run(["info", "--json", "--empty"], timeout=60)
    except EffectCraftError:
        return None
    if isinstance(d, dict):
        return d.get("version") or (d.get("app") or {}).get("version") if isinstance(d.get("app"), dict) else d.get("version")
    return None


def check_aep(aep):
    """Dry-run import: {ok, losses: {category: n}, report} without writing anything."""
    d = _run(["exec", "file.importAep", "--params", json.dumps({"path": os.path.abspath(aep), "dryRun": True}), "--empty", "--json"])
    report = d.get("report", d) if isinstance(d, dict) else {}
    return summarize(report)


def summarize(report):
    """EffectCraft's import report -> {level, losses: {category: count}, details, missing…}."""
    losses, details = {}, {}
    if isinstance(report, dict):
        lost = report.get("losses") or report.get("lost") or []
        if isinstance(lost, dict):
            lost = [{"category": k, "count": v if isinstance(v, int) else len(v)} for k, v in lost.items()]
        for l in lost if isinstance(lost, list) else []:
            if not isinstance(l, dict):
                continue
            cat = str(l.get("category") or "other")
            n = int(l.get("count") or 1)
            losses[cat] = losses.get(cat, 0) + n
            details[cat] = [str(x) for x in (l.get("details") or [])][:8]
    fonts = list((report or {}).get("missingFonts") or []) if isinstance(report, dict) else []
    footage = list((report or {}).get("missingFootage") or []) if isinstance(report, dict) else []
    level = "exact" if not losses and not fonts and not footage else "partial"
    ae = (report or {}).get("aeVersion") if isinstance(report, dict) else None
    return {"level": level, "losses": losses, "details": details, "missingFonts": fonts, "missingFootage": footage,
            "aeVersion": ae, "report": report}


def convert_aep(aep, out_ecproj):
    os.makedirs(os.path.dirname(out_ecproj), exist_ok=True)
    d = _run(["exec", "file.importAep", "--params", json.dumps({"path": os.path.abspath(aep), "allowLosses": True}),
              "--empty", "--save-as", os.path.abspath(out_ecproj), "--json"])
    if not os.path.isfile(out_ecproj):
        raise EffectCraftError("EffectCraft did not write the converted project")
    return d


def import_lottie(src, out_ecproj):
    os.makedirs(os.path.dirname(out_ecproj), exist_ok=True)
    return _run(["exec", "file.importLottie", "--params", json.dumps({"path": os.path.abspath(src)}),
                 "--empty", "--save-as", os.path.abspath(out_ecproj), "--json"])


def comps(ecproj):
    """Compositions of a project as [{id, name, width, height, duration, fps}] (best effort)."""
    try:
        d = _run(["info", os.path.abspath(ecproj), "--json"], timeout=120)
    except EffectCraftError:
        return []
    found = []

    def walk(x):
        if isinstance(x, dict):
            if ("width" in x and "height" in x and "name" in x) and ("duration" in x or "fps" in x or "frameRate" in x):
                found.append({k: x.get(k) for k in ("id", "name", "width", "height", "duration", "fps", "frameRate")})
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(d)
    return found


def text_layers(ecproj, comp):
    """Text layers of a comp with their property path for the source text (for editable fields)."""
    try:
        d = _run(["props", comp, "-", "--project", os.path.abspath(ecproj), "--json"], timeout=120)
    except EffectCraftError:
        d = None
    return d


def render(ecproj, comp, out, alpha=True, start=None, end=None, progress=None):
    args = ["render", os.path.abspath(ecproj), "--out", os.path.abspath(out)]
    if comp:
        args += ["--comp", str(comp)]
    if out.lower().endswith(".mov"):
        args += ["--format", "prores", "--prores", "4444" if alpha else "hq"]
    if alpha:
        args += ["--channels", "rgba"]
    if start is not None:
        args += ["--start", str(start)]
    if end is not None:
        args += ["--end", str(end)]
    return _run(args + ["--json"], timeout=max(TIMEOUT, 3600))


def render_template(template, values, out, alpha=True):
    args = ["render", "--template", os.path.abspath(template), "--out", os.path.abspath(out)]
    if values:
        vpath = out + ".values.json"
        with open(vpath, "w", encoding="utf-8") as f:
            json.dump(values, f)
        args += ["--values", vpath]
    if out.lower().endswith(".mov"):
        args += ["--format", "prores", "--prores", "4444" if alpha else "hq", "--channels", "rgba" if alpha else "rgb"]
    return _run(args + ["--json"], timeout=3600)


def thumbnail(ecproj, comp, out_png, time=None, max_side=480):
    args = ["render-frame", os.path.abspath(ecproj), "--max-side", str(max_side), "--out", os.path.abspath(out_png), "--transparent"]
    if comp:
        args += ["--comp", str(comp)]
    if time is not None:
        args += ["--time", str(time)]
    return _run(args + ["--json"], timeout=300)
