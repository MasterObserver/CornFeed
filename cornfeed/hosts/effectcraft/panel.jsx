// ---------------------------------------------------------------------------------------------
// CornFeed panel for EffectCraft (ScriptUI). Appended after the shared After Effects engine
// (presets.js, exprgen.js, ae.jsx, ae_keys.jsx) and the packs (CF_PACKS) by `cornfeed`.
//
// Animations are live expressions driven by CF IN / CF OUT layer markers, exactly as in the After
// Effects edition: drag a marker to retime, change settings in Effect Controls
// ("In | Slide Up | Distance"), bake to plain keyframes when you're done.
// ---------------------------------------------------------------------------------------------

// ------------------------------------------------------------------ HTTP client & service discovery
var cf_svcInfo = null;
var cf_svcCheck = 0;

function cf_serviceFilePath() {
    var home = Folder('~').fsName;
    if ($.os.indexOf('Windows') >= 0) {
        var la = '';
        try { la = $.getenv('LOCALAPPDATA'); } catch (e) { }
        if (!la) { la = home + '\\AppData\\Local'; }
        return la + '\\CornFeed\\service.json';
    }
    if ($.os.indexOf('Mac') >= 0) {
        return home + '/Library/Application Support/Corn Feed/service.json';
    }
    var xdg = '';
    try { xdg = $.getenv('XDG_DATA_HOME'); } catch (e) { }
    if (!xdg) { xdg = home + '/.local/share'; }
    return xdg + '/cornfeed/service.json';
}

function cf_readServiceFile() {
    try {
        var f = new File(cf_serviceFilePath());
        if (!f.exists) { return null; }
        f.open('r');
        var txt = f.read();
        f.close();
        if (!txt) { return null; }
        var d = eval('(' + txt + ')');
        if (d && d.port && d.token) { return d; }
    } catch (e) { }
    return null;
}

function cf_connectService() {
    var now = new Date().getTime();
    if (cf_svcInfo && now - cf_svcCheck < 30000) { return cf_svcInfo; }
    cf_svcCheck = now;
    var d = cf_readServiceFile();
    if (!d) { cf_svcInfo = null; return null; }
    var ping = cf_httpRaw('GET', 'connection', null, d);
    if (ping && ping.ok) { cf_svcInfo = d; return d; }
    cf_svcInfo = null;
    return null;
}

function cf_toJSON(obj) {
    if (obj === null || obj === undefined) { return 'null'; }
    if (typeof obj === 'boolean') { return obj ? 'true' : 'false'; }
    if (typeof obj === 'number') { return String(obj); }
    if (typeof obj === 'string') {
        return '"' + obj.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n').replace(/\r/g, '\\r').replace(/\t/g, '\\t') + '"';
    }
    if (obj instanceof Array) {
        var a = [];
        for (var i = 0; i < obj.length; i++) { a.push(cf_toJSON(obj[i])); }
        return '[' + a.join(',') + ']';
    }
    var parts = [];
    for (var k in obj) {
        if (obj.hasOwnProperty(k)) { parts.push(cf_toJSON(k) + ':' + cf_toJSON(obj[k])); }
    }
    return '{' + parts.join(',') + '}';
}

function cf_httpRaw(method, endpoint, body, svc) {
    if (!svc) { svc = cf_svcInfo; }
    if (!svc) { return null; }
    try {
        var s = new Socket();
        s.timeout = 8;
        if (!s.open('127.0.0.1:' + svc.port)) { return null; }
        var path = '/api/' + endpoint + '?t=' + svc.token;
        var req = method + ' ' + path + ' HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n';
        if (body !== null && body !== undefined) {
            var json = cf_toJSON(body);
            req += 'Content-Type: application/json\r\nContent-Length: ' + json.length + '\r\n\r\n' + json;
        } else {
            req += '\r\n';
        }
        s.write(req);
        var resp = '';
        while (!s.eof) { resp += s.read(65536); }
        s.close();
        var idx = resp.indexOf('\r\n\r\n');
        if (idx < 0) { return null; }
        return eval('(' + resp.substring(idx + 4) + ')');
    } catch (e) { return null; }
}

function cf_httpGet(endpoint) { return cf_httpRaw('GET', endpoint, null); }
function cf_httpPost(endpoint, body) { return cf_httpRaw('POST', endpoint, body); }

// ------------------------------------------------------------------ catalog & pack data
var CF_FILTERS = ['All', 'In', 'Out', 'Loop', 'Text', 'Transitions'];
var cf_state = { query: '', filter: 0, cat: 0, list: [], sel: null, t0: 0, tick: 0, task: null, cats: [], scrub: null };
var cf_ui = {};

function cf_loadCatalog() {
    var P = CF.presets;
    P.clear();
    var cats = [];
    for (var i = 0; i < CF_PACKS.length; i++) {
        var pack = CF_PACKS[i];
        var names = {};
        for (var c = 0; c < (pack.categories || []).length; c++) { names[pack.categories[c].id] = pack.categories[c].name; }
        for (var j = 0; j < (pack.items || []).length; j++) {
            var it = pack.items[j];
            if (it.type !== 'animation' && it.type !== 'text-animation' && it.type !== 'transition') { continue; }
            it.categoryName = names[it.category] || it.category;
            var p = P.fromManifest(it, pack);
            if (p && P.register(p)) {
                p.catKey = pack.id + '/' + it.category;
                p.catLabel = pack.name + ' › ' + it.categoryName;
                var seen = false;
                for (var k = 0; k < cats.length; k++) { if (cats[k].key === p.catKey) { seen = true; } }
                if (!seen) { cats.push({ key: p.catKey, label: p.catLabel }); }
            }
        }
    }
    cf_state.cats = cats;
    return P.all.length;
}

// ------------------------------------------------------------------ previews (same math as the expressions)
var CF_E = new Function(CF.exprgen.EASE_SRC + '\nreturn E;')();
var cf_fnCache = {};
function cf_fn(src) {
    if (!cf_fnCache[src]) {
        try { cf_fnCache[src] = new Function('a', 'dir', 't', 'k', 's', 'h', 'c', 'cw', 'ch', 'nz', 'return (' + src + ');'); }
        catch (e) { cf_fnCache[src] = function () { return 0; }; }
    }
    return cf_fnCache[src];
}
function cf_nz(x) {
    var i = Math.floor(x), f = x - i;
    function r(n) { var s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return (s - Math.floor(s)) * 2 - 1; }
    var u = f * f * (3 - 2 * f);
    return r(i) * (1 - u) + r(i + 1) * u;
}
function cf_defaults(p, slot) {
    var c = {}, list = CF.presets.controlsFor(p, slot);
    for (var i = 0; i < list.length; i++) { c[list[i].key] = list[i].def; }
    return c;
}
function cf_slotsOf(p) {
    if (p.type === 'transition') { return ['transition']; }
    return p.slots;
}
function cf_previewSlot(p) {
    var f = CF_FILTERS[cf_state.filter];
    if (p.type === 'transition') { return 'transition'; }
    if (f === 'Out' && p.slots.indexOf('out') >= 0) { return 'out'; }
    if (f === 'Out' && p.slots.indexOf('textOut') >= 0) { return 'textOut'; }
    if (f === 'Loop' && p.slots.indexOf('loop') >= 0) { return 'loop'; }
    return p.slots[0];
}
// state of the preview card at time `time` (seconds into the loop)
function cf_sample(p, slot, time) {
    var c = cf_defaults(p, slot), d = p.dur || 0.6, k = c.easing || 3;
    var st = { px: 0, py: 0, sx: 1, sy: 1, rot: 0, op: 1, which: 0, reveal: 1, wipe: 0, wipeAngle: 90, overlay: 0, total: 2 };
    function ev(key, fb, a, dir, t, kk, s, h) {
        if (!p[key]) { return fb; }
        try { return cf_fn(p[key])(a, dir, t, kk, s, h, c, 1920, 1080, cf_nz); } catch (e) { return fb; }
    }
    function vec(v, fb) { return (v instanceof Array) ? [Number(v[0]) || 0, Number(v[1]) || 0] : [Number(v), Number(v)]; }
    var a = 0, dir = 1, t = time, kk = 0, s = 0, h = 0;
    if (slot === 'in' || slot === 'textIn') {
        st.total = 0.25 + d + 1.0;
        var pi = (time - 0.25) / d; pi = Math.max(0, Math.min(1, pi));
        a = 1 - CF_E(k, pi);
        if (time < 0.25) { st.op = 0; return st; }
    } else if (slot === 'out' || slot === 'textOut') {
        st.total = 0.9 + d + 0.35;
        var po = (time - 0.9) / d; po = Math.max(0, Math.min(1, po));
        a = 1 - CF_E(k, 1 - po); dir = -1;
        if (time > 0.9 + d) { st.op = 0; return st; }
    } else if (slot === 'loop') {
        st.total = 4;
    } else {
        st.total = 0.6 + d + 0.6;
        var D = d, pp = Math.max(0, Math.min(1, (time - 0.6) / D));
        h = pp < 0.5 ? 0 : 1;
        kk = (time < 0.6 || time > 0.6 + D) ? 0 : (h === 0 ? 1 - CF_E(k, 1 - 2 * pp) : 1 - CF_E(k, 2 * pp - 1));
        s = h === 0 ? kk : -kk;
        st.which = (time < 0.6 + D / 2) ? 0 : 1;
    }
    if (p.type === 'text') {
        st.reveal = 1 - a;
        return st;
    }
    var pos = vec(ev('position', [0, 0], a, dir, t, kk, s, h));
    st.px = pos[0]; st.py = pos[1];
    var sc = ev('scale', 1, a, dir, t, kk, s, h);
    sc = vec(sc); st.sx = sc[0]; st.sy = sc[1];
    st.rot = Number(ev('rotation', 0, a, dir, t, kk, s, h)) || 0;
    var op = Number(ev('opacity', 1, a, dir, t, kk, s, h));
    if (p.type === 'transition' && p.opacity) { st.overlay = Math.max(0, Math.min(1, op)); } else { st.op = Math.max(0, Math.min(1, op)); }
    if (p.wipe) { st.wipe = Number(ev('wipe', 0, a, dir, t, kk, s, h)) || 0; st.wipeAngle = Number(ev('wipeAngle', 90, a, dir, t, kk, s, h)) || 90; }
    return st;
}
function cf_stillTime(p, slot) {
    var d = p.dur || 0.6;
    if (slot === 'in' || slot === 'textIn') { return 0.25 + d * 0.45; }
    if (slot === 'out' || slot === 'textOut') { return 0.9 + d * 0.5; }
    if (slot === 'transition') { return 0.6 + d * 0.4; }
    return 0.7;
}
function cf_draw() {
    var g = this.graphics, W = this.size.width, H = this.size.height;
    g.newPath(); g.rectPath(0, 0, W, H); g.fillPath(g.newBrush(g.BrushType.SOLID_COLOR, [0.08, 0.085, 0.1, 1]));
    var pen = g.newPen(g.PenType.SOLID_COLOR, [1, 1, 1, 0.05], 1);
    for (var gx = 1; gx < 12; gx++) { g.newPath(); g.moveTo(W * gx / 12, 0); g.lineTo(W * gx / 12, H); g.strokePath(pen); }
    var p = cf_state.sel;
    if (!p) {
        g.drawString('Pick an animation', g.newPen(g.PenType.SOLID_COLOR, [0.6, 0.6, 0.65, 1], 1), W / 2 - 52, H / 2 - 8);
        return;
    }
    var slot = cf_previewSlot(p);
    var tl = cf_sample(p, slot, 0).total;
    var time;
    if (cf_state.scrub !== null && cf_state.scrub !== undefined) {
        time = cf_state.scrub * tl;
    } else if (cf_state.tick > 0) {
        time = (cf_state.tick * 0.05) % (tl + 0.4);
    } else {
        time = cf_stillTime(p, slot);
    }
    var st = cf_sample(p, slot, Math.min(time, tl));
    var S = W / 1920;
    var cw = 860 * S * st.sx, ch = 250 * S * st.sy;
    if (cw < 0) { cw = -cw; }
    if (ch < 0) { ch = -ch; }
    var cx = W / 2 + st.px * S, cy = H / 2 + st.py * S;
    var col = st.which ? [0.24, 0.84, 0.82] : [0.96, 0.77, 0.19];
    if (st.op > 0.01 && cw > 0.5 && ch > 0.5) {
        var left = -cw / 2, right = cw / 2;
        if (st.wipe > 0) {
            var cut = cw * Math.min(1, st.wipe / 100);
            if (st.wipeAngle > 180) { right -= cut; } else { left += cut; }
        }
        var r = st.rot * Math.PI / 180, cs = Math.cos(r), sn = Math.sin(r);
        var pts = [[left, -ch / 2], [right, -ch / 2], [right, ch / 2], [left, ch / 2]];
        g.newPath();
        for (var i = 0; i < 4; i++) {
            var x = cx + pts[i][0] * cs - pts[i][1] * sn, y = cy + pts[i][0] * sn + pts[i][1] * cs;
            if (i === 0) { g.moveTo(x, y); } else { g.lineTo(x, y); }
        }
        g.lineTo(cx + pts[0][0] * cs - pts[0][1] * sn, cy + pts[0][0] * sn + pts[0][1] * cs);
        g.fillPath(g.newBrush(g.BrushType.SOLID_COLOR, [col[0], col[1], col[2], st.op]));
        if (Math.abs(st.rot) < 2 && st.sx > 0.5 && st.sx < 1.6 && right - left > cw * 0.6) {
            var label = p.type === 'text' ? 'CORNFEED'.substring(0, Math.round(8 * st.reveal)) : 'CORNFEED';
            var fs = Math.max(6, Math.round(60 * S * st.sx));
            try { g.drawString(label, g.newPen(g.PenType.SOLID_COLOR, [0.16, 0.1, 0.02, st.op], 1), cx - fs * 2.6, cy - fs * 0.6, ScriptUI.newFont('dialog', 'BOLD', fs)); } catch (e) { }
        }
    }
    if (st.overlay > 0.01) {
        var solid = p.solid || [0, 0, 0];
        g.newPath(); g.rectPath(0, 0, W, H);
        g.fillPath(g.newBrush(g.BrushType.SOLID_COLOR, [solid[0], solid[1], solid[2], st.overlay]));
    }
    // ---- transition center point marker ----
    if (p.type === 'transition') {
        var centerTime = 0.6 + (p.dur || 0.6) / 2;
        var progress = (time <= 0) ? 0 : Math.min(1, time / tl);
        var centerProgress = (tl <= 0) ? 0.5 : centerTime / tl;
        var markerX = W * centerProgress;
        // vertical dashed line at center point
        var cPen = g.newPen(g.PenType.SOLID_COLOR, [1, 0.4, 0.2, 0.9], 2);
        for (var dy = 0; dy < H; dy += 8) {
            g.newPath();
            g.moveTo(markerX, dy);
            g.lineTo(markerX, Math.min(dy + 4, H));
            g.strokePath(cPen);
        }
        // small diamond at center
        var dSize = 5;
        g.newPath();
        g.moveTo(markerX, H - 14 - dSize);
        g.lineTo(markerX + dSize, H - 14);
        g.lineTo(markerX, H - 14 + dSize);
        g.lineTo(markerX - dSize, H - 14);
        g.lineTo(markerX, H - 14 - dSize);
        g.fillPath(g.newBrush(g.BrushType.SOLID_COLOR, [1, 0.4, 0.2, 1]));
        // label
        try {
            g.drawString('CENTER', g.newPen(g.PenType.SOLID_COLOR, [1, 0.4, 0.2, 0.8], 1), markerX - 16, H - 8, ScriptUI.newFont('dialog', 'BOLD', 8));
        } catch (e) { }
    }
}

// ------------------------------------------------------------------ catalog filtering
function cf_matches(p) {
    var f = CF_FILTERS[cf_state.filter];
    if (f === 'In' && p.slots.indexOf('in') < 0 && p.slots.indexOf('textIn') < 0) { return false; }
    if (f === 'Out' && p.slots.indexOf('out') < 0 && p.slots.indexOf('textOut') < 0) { return false; }
    if (f === 'Loop' && p.slots.indexOf('loop') < 0) { return false; }
    if (f === 'Text' && p.type !== 'text') { return false; }
    if (f === 'Transitions' && p.type !== 'transition') { return false; }
    if (cf_state.cat > 0 && p.catKey !== cf_state.cats[cf_state.cat - 1].key) { return false; }
    var q = cf_state.query.toLowerCase();
    if (q) {
        var hay = (p.name + ' ' + p.group + ' ' + (p.tags || []).join(' ') + ' ' + p.packName).toLowerCase();
        var words = q.split(/\s+/);
        for (var i = 0; i < words.length; i++) { if (words[i] && hay.indexOf(words[i]) < 0) { return false; } }
    }
    return true;
}
function cf_slotLabel(p) {
    if (p.type === 'transition') { return 'Transition'; }
    var out = [];
    for (var i = 0; i < p.slots.length; i++) { out.push(CF.presets.SLOTS[p.slots[i]].label); }
    return out.join(' · ');
}
function cf_refreshList() {
    var lb = cf_ui.list;
    lb.removeAll();
    cf_state.list = [];
    var all = CF.presets.all;
    for (var i = 0; i < all.length; i++) {
        if (!cf_matches(all[i])) { continue; }
        cf_state.list.push(all[i]);
        lb.add('item', all[i].name + '   —   ' + cf_slotLabel(all[i]));
    }
    cf_ui.count.text = cf_state.list.length + ' of ' + all.length;
    if (cf_state.list.length) { lb.selection = 0; } else { cf_state.sel = null; cf_updateButtons(); }
}
function cf_updateButtons() {
    var p = cf_state.sel, b = cf_ui.btn;
    var has = function (s) { return !!p && p.slots.indexOf(s) >= 0; };
    b.inn.enabled = has('in') || has('textIn');
    b.out.enabled = has('out') || has('textOut');
    b.loop.enabled = has('loop');
    b.cut.enabled = !!p && p.type === 'transition';
    cf_ui.detail.text = p ? (p.packName + ' › ' + p.group + (p.type === 'transition' ? '' : '   ·   ' + (p.dur || 0.6) + ' s')) : '';
}

// ------------------------------------------------------------------ applying
function cf_status(msg) { cf_ui.status.text = msg; }
function cf_apply(which) {
    var p = cf_state.sel;
    if (!p) { return; }
    try {
        if (which === 'transition') {
            var plan = CF.exprgen.buildTransitionPlan(p.id, {});
            var r = CF.api.transition({ plan: plan });
            cf_status(p.name + ' added at the current time.' + cf_warn(r));
            return;
        }
        var slot = which;
        if (p.type === 'text') { slot = which === 'in' ? 'textIn' : 'textOut'; }
        var sel = CF.api.selection();
        if (!sel.comp) { cf_status('Open a composition first.'); return; }
        if (!sel.layers.length) { cf_status('Select one or more layers first.'); return; }
        var plans = [], skipped = [];
        for (var i = 0; i < sel.layers.length; i++) {
            var li = sel.layers[i];
            var pl = CF.exprgen.buildLayerPlan(li, { slot: slot, presetId: p.id });
            if (pl.skipped) { skipped = skipped.concat(pl.warnings); continue; }
            plans.push({ index: li.index, ops: pl.ops });
        }
        var res = plans.length ? CF.api.applyPlans({ label: p.name + ' ' + CF.presets.SLOTS[slot].label, plans: plans }) : { warnings: [] };
        res.warnings = skipped.concat(res.warnings || []);
        cf_status(p.name + ' (' + CF.presets.SLOTS[slot].label + ') on ' + plans.length + ' layer' + (plans.length === 1 ? '' : 's') + '.' + cf_warn(res));
        cf_refreshEdit();
    } catch (e) {
        cf_status('Could not apply: ' + (e && e.message ? e.message : e));
    }
}
function cf_warn(r) {
    return r && r.warnings && r.warnings.length ? '  ' + r.warnings.join('  ') : '';
}

// ------------------------------------------------------------------ the Edit tab (was Layer)
var cf_editRows = [];
function cf_refreshEdit() {
    if (!cf_ui.editList) { return; }
    var sel;
    try { sel = CF.api.selection(); } catch (e) { return; }
    var rows = [];
    for (var i = 0; i < sel.layers.length; i++) {
        var li = sel.layers[i];
        var st = CF.exprgen.parseState(li.effects, li.textAnimators);
        for (var slot in st) {
            if (!st.hasOwnProperty(slot)) { continue; }
            var timing = '';
            if (slot === 'in' || slot === 'textIn') { timing = li.markers['in'] !== null ? (Math.round((li.markers['in'] - li.inPoint) * 100) / 100) + ' s' : 'default'; }
            if (slot === 'out' || slot === 'textOut') { timing = li.markers.out !== null ? (Math.round((li.outPoint - li.markers.out) * 100) / 100) + ' s' : 'default'; }
            rows.push({ layer: li, slot: slot, preset: st[slot].preset, text: li.name + '   ·   ' + CF.presets.SLOTS[slot].label + ': ' + st[slot].preset.name + (timing ? '   (' + timing + ')' : '') });
        }
    }
    var sig = '';
    for (var r = 0; r < rows.length; r++) { sig += rows[r].text + '|'; }
    if (sig === cf_state.editSig) { return; }
    cf_state.editSig = sig;
    cf_editRows = rows;
    cf_ui.editList.removeAll();
    for (var j = 0; j < rows.length; j++) { cf_ui.editList.add('item', rows[j].text); }
    cf_ui.editNote.text = sel.layers.length ? (rows.length ? 'Settings live in Effect Controls. Drag the CF IN / CF OUT markers to retime.' : 'No CornFeed animations on the selected layers.') : 'Select layers in the Timeline.';
}
function cf_removeSlot() {
    var i = cf_ui.editList.selection ? cf_ui.editList.selection.index : -1;
    if (i < 0 || !cf_editRows[i]) { cf_status('Pick a row in the list first.'); return; }
    var row = cf_editRows[i];
    try {
        var pl = CF.exprgen.buildLayerPlan(row.layer, { slot: row.slot, remove: true });
        CF.api.applyPlans({ label: 'Remove ' + CF.presets.SLOTS[row.slot].label, plans: [{ index: row.layer.index, ops: pl.ops }] });
        cf_state.editSig = null;
        cf_refreshEdit();
        cf_status('Removed.');
    } catch (e) { cf_status('Could not remove: ' + e.message); }
}
function cf_copyAnimation() {
    var i = cf_ui.editList.selection ? cf_ui.editList.selection.index : -1;
    if (i < 0 || !cf_editRows[i]) { cf_status('Pick a row to copy from first.'); return; }
    var row = cf_editRows[i];
    try {
        var sel = CF.api.selection();
        if (sel.layers.length < 2) { cf_status('Select the source layer and one or more target layers.'); return; }
        var srcIdx = row.layer.index;
        var plans = [], skipped = [];
        for (var j = 0; j < sel.layers.length; j++) {
            var li = sel.layers[j];
            if (li.index === srcIdx) { continue; }
            var pl = CF.exprgen.buildLayerPlan(li, { slot: row.slot, presetId: row.preset.id });
            if (pl.skipped) { skipped = skipped.concat(pl.warnings); continue; }
            plans.push({ index: li.index, ops: pl.ops });
        }
        if (!plans.length) { cf_status('No other layers to copy to.' + (skipped.length ? ' ' + skipped.join(' ') : '')); return; }
        var res = CF.api.applyPlans({ label: 'Copy ' + row.preset.name + ' ' + CF.presets.SLOTS[row.slot].label, plans: plans });
        res.warnings = skipped.concat(res.warnings || []);
        cf_status('Copied ' + row.preset.name + ' to ' + plans.length + ' layer(s).' + cf_warn(res));
        cf_state.editSig = null;
        cf_refreshEdit();
    } catch (e) { cf_status('Could not copy: ' + e.message); }
}
function cf_resetAnimation() {
    var i = cf_ui.editList.selection ? cf_ui.editList.selection.index : -1;
    if (i < 0 || !cf_editRows[i]) { cf_status('Pick a row to reset first.'); return; }
    var row = cf_editRows[i];
    try {
        var defaults = cf_defaults(row.preset, row.slot);
        var changes = {};
        for (var key in defaults) {
            if (defaults.hasOwnProperty(key)) { changes[key] = defaults[key]; }
        }
        CF.api.editSlot({ index: row.layer.index, slot: row.slot, controls: changes });
        cf_status('Reset ' + row.preset.name + ' to defaults.');
    } catch (e) { cf_status('Could not reset: ' + e.message); }
}
function cf_revealLayer() {
    var i = cf_ui.editList.selection ? cf_ui.editList.selection.index : -1;
    if (i < 0 || !cf_editRows[i]) { cf_status('Pick a row first.'); return; }
    var row = cf_editRows[i];
    try {
        var src = row.layer.source;
        if (src && src.file) {
            src.file.parent.execute();
            cf_status('Revealed in file browser.');
        } else {
            cf_status('This layer has no source file to reveal.');
        }
    } catch (e) { cf_status('Could not reveal: ' + e.message); }
}
function cf_setDuration(side) {
    var v = parseFloat(side === 'in' ? cf_ui.durIn.text : cf_ui.durOut.text);
    if (!(v > 0)) { cf_status('Type a duration in seconds.'); return; }
    try {
        var sel = CF.api.selection(), items = [];
        for (var i = 0; i < sel.layers.length; i++) {
            var li = sel.layers[i], it = { index: li.index };
            if (side === 'in') { it.cfIn = li.inPoint + v; } else { it.cfOut = li.outPoint - v; }
            items.push(it);
        }
        CF.api.setTiming({ label: side === 'in' ? 'In duration' : 'Out duration', items: items });
        cf_state.editSig = null;
        cf_refreshEdit();
        cf_status((side === 'in' ? 'In' : 'Out') + ' set to ' + v + ' s on ' + items.length + ' layer(s).');
    } catch (e) { cf_status('Could not retime: ' + e.message); }
}

// ------------------------------------------------------------------ the Library tab
var cf_lib = { items: [], folders: [], cats: [], filter: '', kind: 'all', catIdx: 0, sel: null, loaded: false };
var CF_LIB_KINDS = ['All', 'Video', 'Image', 'Audio', 'AE Project', 'AE Template', 'Mogrt', 'Lottie'];
var CF_LIB_KIND_MAP = { 'Video': 'video', 'Image': 'image', 'Audio': 'audio', 'AE Project': 'ae-project', 'AE Template': 'ae-template', 'Mogrt': 'mogrt', 'Lottie': 'lottie' };

function cf_refreshLibrary() {
    if (!cf_connectService()) {
        if (cf_ui.libNote) { cf_ui.libNote.text = 'Start the CornFeed service to browse your library.\n(Run: cornfeed panel)'; }
        return;
    }
    var res = cf_httpGet('library');
    if (!res || !res.ok) {
        if (cf_ui.libNote) { cf_ui.libNote.text = 'Could not load library.'; }
        return;
    }
    var data = res.result;
    cf_lib.items = data.items || [];
    cf_lib.folders = data.folders || [];
    cf_lib.loaded = true;
    // build categories
    var catSet = {};
    for (var i = 0; i < cf_lib.items.length; i++) {
        var cat = cf_lib.items[i].category || '';
        if (!catSet[cat]) { catSet[cat] = 0; }
        catSet[cat]++;
    }
    cf_lib.cats = [];
    for (var c in catSet) { if (catSet.hasOwnProperty(c)) { cf_lib.cats.push(c); } }
    cf_lib.cats.sort();
    // update dropdown
    if (cf_ui.libCat) {
        cf_ui.libCat.removeAll();
        cf_ui.libCat.add('item', 'All folders (' + cf_lib.items.length + ')');
        for (var j = 0; j < cf_lib.cats.length; j++) {
            cf_ui.libCat.add('item', cf_lib.cats[j] + ' (' + catSet[cf_lib.cats[j]] + ')');
        }
        cf_ui.libCat.selection = 0;
    }
    cf_filterLibrary();
}
function cf_filterLibrary() {
    if (!cf_ui.libList) { return; }
    cf_ui.libList.removeAll();
    var query = (cf_lib.filter || '').toLowerCase();
    var kindLabel = CF_LIB_KINDS[cf_lib.kind === 'all' ? 0 : cf_lib.kind] || 'All';
    var kindVal = CF_LIB_KIND_MAP[kindLabel] || '';
    var catName = cf_lib.catIdx > 0 ? cf_lib.cats[cf_lib.catIdx - 1] : '';
    var shown = [];
    for (var i = 0; i < cf_lib.items.length; i++) {
        var it = cf_lib.items[i];
        if (kindVal && it.kind !== kindVal) { continue; }
        if (catName && it.category !== catName) { continue; }
        // exclude template types from Library tab (those go in Templates tab)
        if (it.kind === 'ae-project' || it.kind === 'ae-template' || it.kind === 'ectemplate' || it.kind === 'ecproj') { continue; }
        if (query) {
            var hay = (it.name + ' ' + (it.tags || []).join(' ') + ' ' + it.category).toLowerCase();
            var words = query.split(/\s+/);
            var miss = false;
            for (var w = 0; w < words.length; w++) { if (words[w] && hay.indexOf(words[w]) < 0) { miss = true; break; } }
            if (miss) { continue; }
        }
        shown.push(it);
    }
    for (var s = 0; s < shown.length; s++) {
        var label = shown[s].name + '  —  ' + shown[s].kind;
        if (shown[s].tags && shown[s].tags.length) { label += '  [' + shown[s].tags.join(', ') + ']'; }
        cf_ui.libList.add('item', label);
    }
    cf_lib.shown = shown;
    cf_lib.sel = null;
    if (cf_ui.libNote) {
        cf_ui.libNote.text = shown.length ? (shown.length + ' items. Select one to see details.') :
            (cf_lib.loaded ? 'No matching items. Add folders in CornFeed settings.' : 'Loading...');
    }
    if (cf_ui.libInfo) { cf_ui.libInfo.text = ''; }
}
function cf_libSelect() {
    var idx = cf_ui.libList.selection ? cf_ui.libList.selection.index : -1;
    if (idx < 0 || !cf_lib.shown || !cf_lib.shown[idx]) { cf_lib.sel = null; return; }
    cf_lib.sel = cf_lib.shown[idx];
    var it = cf_lib.sel;
    var info = it.name + '\nType: ' + it.kind + '\nFolder: ' + it.category;
    if (it.tags && it.tags.length) { info += '\nTags: ' + it.tags.join(', '); }
    if (it.size) { info += '\nSize: ' + cf_formatSize(it.size); }
    if (cf_ui.libInfo) { cf_ui.libInfo.text = info; }
}
function cf_formatSize(bytes) {
    if (bytes < 1024) { return bytes + ' B'; }
    if (bytes < 1024 * 1024) { return Math.round(bytes / 1024) + ' KB'; }
    return (Math.round(bytes / 1024 / 1024 * 10) / 10) + ' MB';
}
function cf_libInsert() {
    if (!cf_lib.sel) { cf_status('Select an item first.'); return; }
    var uid = cf_lib.sel.uid;
    var res = cf_httpPost('library/insert', { uid: uid });
    if (res && res.ok) {
        cf_status('Inserted ' + cf_lib.sel.name + '.');
    } else {
        cf_status('Could not insert: ' + ((res && res.error) || 'service unavailable'));
    }
}
function cf_libReveal() {
    if (!cf_lib.sel) { cf_status('Select an item first.'); return; }
    var res = cf_httpPost('reveal', { lib: cf_lib.sel.uid });
    if (res && res.ok) { cf_status('Revealed in file browser.'); }
    else { cf_status('Could not reveal.'); }
}
function cf_libAddFolder() {
    var folder = Folder.selectDialog('Add a folder to your CornFeed library');
    if (!folder) { return; }
    var res = cf_httpPost('library/add', { folder: folder.fsName });
    if (res && res.ok) {
        cf_status('Added folder: ' + folder.name);
        cf_refreshLibrary();
    } else {
        cf_status('Could not add folder: ' + ((res && res.error) || 'service unavailable'));
    }
}
function cf_libEditTags() {
    if (!cf_lib.sel) { cf_status('Select an item first.'); return; }
    var current = (cf_lib.sel.tags || []).join(', ');
    var dlg = new Window('dialog', 'Edit Tags - ' + cf_lib.sel.name);
    dlg.add('statictext', undefined, 'Enter tags separated by commas:');
    var inp = dlg.add('edittext', undefined, current);
    inp.preferredSize = [300, -1];
    var btns = dlg.add('group');
    btns.add('button', undefined, 'Save', { name: 'ok' });
    btns.add('button', undefined, 'Cancel', { name: 'cancel' });
    if (dlg.show() === 1) {
        var raw = inp.text.split(',');
        var tags = [];
        for (var i = 0; i < raw.length; i++) {
            var t = raw[i].replace(/^\s+|\s+$/g, '');
            if (t) { tags.push(t); }
        }
        var res = cf_httpPost('library/set-tags', { uid: cf_lib.sel.uid, tags: tags });
        if (res && res.ok) {
            cf_lib.sel.tags = res.result.tags || tags;
            cf_status('Tags updated.');
            cf_filterLibrary();
        } else {
            cf_status('Could not save tags.');
        }
    }
}

// ------------------------------------------------------------------ the Templates tab
var cf_tpl = { items: [], cats: [], filter: '', catIdx: 0, sel: null, loaded: false };

function cf_refreshTemplates() {
    if (!cf_connectService()) {
        if (cf_ui.tplNote) { cf_ui.tplNote.text = 'Start the CornFeed service to browse templates.\n(Run: cornfeed panel)'; }
        return;
    }
    if (!cf_lib.loaded) {
        var res = cf_httpGet('library');
        if (!res || !res.ok) {
            if (cf_ui.tplNote) { cf_ui.tplNote.text = 'Could not load library.'; }
            return;
        }
        cf_lib.items = (res.result || {}).items || [];
        cf_lib.folders = (res.result || {}).folders || [];
        cf_lib.loaded = true;
    }
    // filter to template types only
    var tplKinds = { 'ae-project': true, 'ae-template': true, 'ectemplate': true, 'ecproj': true };
    cf_tpl.items = [];
    for (var i = 0; i < cf_lib.items.length; i++) {
        if (tplKinds[cf_lib.items[i].kind]) {
            cf_tpl.items.push(cf_lib.items[i]);
        }
    }
    // build categories
    var catSet = {};
    for (var j = 0; j < cf_tpl.items.length; j++) {
        var cat = cf_tpl.items[j].category || '';
        if (!catSet[cat]) { catSet[cat] = 0; }
        catSet[cat]++;
    }
    cf_tpl.cats = [];
    for (var c in catSet) { if (catSet.hasOwnProperty(c)) { cf_tpl.cats.push(c); } }
    cf_tpl.cats.sort();
    if (cf_ui.tplCat) {
        cf_ui.tplCat.removeAll();
        cf_ui.tplCat.add('item', 'All templates (' + cf_tpl.items.length + ')');
        for (var k = 0; k < cf_tpl.cats.length; k++) {
            cf_ui.tplCat.add('item', cf_tpl.cats[k] + ' (' + catSet[cf_tpl.cats[k]] + ')');
        }
        cf_ui.tplCat.selection = 0;
    }
    cf_tpl.loaded = true;
    cf_filterTemplates();
}
function cf_filterTemplates() {
    if (!cf_ui.tplList) { return; }
    cf_ui.tplList.removeAll();
    var query = (cf_tpl.filter || '').toLowerCase();
    var catName = cf_tpl.catIdx > 0 ? cf_tpl.cats[cf_tpl.catIdx - 1] : '';
    var shown = [];
    for (var i = 0; i < cf_tpl.items.length; i++) {
        var it = cf_tpl.items[i];
        if (catName && it.category !== catName) { continue; }
        if (query) {
            var hay = (it.name + ' ' + (it.tags || []).join(' ') + ' ' + it.category + ' ' + it.kind).toLowerCase();
            var words = query.split(/\s+/);
            var miss = false;
            for (var w = 0; w < words.length; w++) { if (words[w] && hay.indexOf(words[w]) < 0) { miss = true; break; } }
            if (miss) { continue; }
        }
        shown.push(it);
    }
    for (var s = 0; s < shown.length; s++) {
        var kindLabel = shown[s].kind === 'ae-project' ? 'AE Project' : shown[s].kind === 'ae-template' ? 'Template' : shown[s].kind;
        var label = shown[s].name + '  —  ' + kindLabel;
        if (shown[s].tags && shown[s].tags.length) { label += '  [' + shown[s].tags.join(', ') + ']'; }
        cf_ui.tplList.add('item', label);
    }
    cf_tpl.shown = shown;
    cf_tpl.sel = null;
    if (cf_ui.tplNote) {
        cf_ui.tplNote.text = shown.length ? (shown.length + ' template(s). Select one to see details.') :
            (cf_tpl.loaded ? 'No templates found. Add folders with AE projects to your library.' : 'Loading...');
    }
    if (cf_ui.tplInfo) { cf_ui.tplInfo.text = ''; }
}
function cf_tplSelect() {
    var idx = cf_ui.tplList.selection ? cf_ui.tplList.selection.index : -1;
    if (idx < 0 || !cf_tpl.shown || !cf_tpl.shown[idx]) { cf_tpl.sel = null; return; }
    cf_tpl.sel = cf_tpl.shown[idx];
    var it = cf_tpl.sel;
    // fetch detailed info from service
    var info = it.name + '\nType: ' + it.kind + '\nFolder: ' + it.category;
    if (it.tags && it.tags.length) { info += '\nTags: ' + it.tags.join(', '); }
    if (it.size) { info += '\nSize: ' + cf_formatSize(it.size); }
    // try to get more details
    var details = cf_httpGet('library/item?uid=' + it.uid);
    if (details && details.ok && details.result) {
        var d = details.result;
        if (d.template) {
            if (d.template.name) { info += '\nTemplate: ' + d.template.name; }
            if (d.template.description) { info += '\nDescription: ' + d.template.description; }
            if (d.template.author) { info += '\nAuthor: ' + d.template.author; }
            if (d.template.comps) { info += '\nCompositions: ' + d.template.comps; }
        }
        if (d.contents && d.contents.length) {
            info += '\nContents: ' + d.contents.length + ' files';
        }
    }
    if (cf_ui.tplInfo) { cf_ui.tplInfo.text = info; }
}
function cf_tplImport() {
    if (!cf_tpl.sel) { cf_status('Select a template first.'); return; }
    var uid = cf_tpl.sel.uid;
    // first check if it needs preparation
    var check = cf_httpPost('library/check', { uid: uid });
    if (check && check.ok) {
        var action = (check.result || {}).action;
        if (action === 'ready' || action === 'import') {
            var res = cf_httpPost('library/insert', { uid: uid });
            if (res && res.ok) { cf_status('Imported ' + cf_tpl.sel.name + '.'); }
            else { cf_status('Could not import: ' + ((res && res.error) || 'unknown error')); }
        } else if (action === 'prepare') {
            cf_status('Preparing ' + cf_tpl.sel.name + '... This may take a moment.');
            var prep = cf_httpPost('library/insert', { uid: uid });
            if (prep && prep.ok) { cf_status('Imported ' + cf_tpl.sel.name + '.'); }
            else { cf_status('Could not prepare: ' + ((prep && prep.error) || 'unknown error')); }
        } else {
            cf_status('Cannot import this template type directly. Action: ' + action);
        }
    } else {
        // try direct insert anyway
        var res2 = cf_httpPost('library/insert', { uid: uid });
        if (res2 && res2.ok) { cf_status('Imported ' + cf_tpl.sel.name + '.'); }
        else { cf_status('Could not import: ' + ((res2 && res2.error) || 'service unavailable')); }
    }
}
function cf_tplReveal() {
    if (!cf_tpl.sel) { cf_status('Select a template first.'); return; }
    var res = cf_httpPost('reveal', { lib: cf_tpl.sel.uid });
    if (res && res.ok) { cf_status('Revealed in file browser.'); }
    else { cf_status('Could not reveal.'); }
}
function cf_tplEditTags() {
    if (!cf_tpl.sel) { cf_status('Select a template first.'); return; }
    var current = (cf_tpl.sel.tags || []).join(', ');
    var dlg = new Window('dialog', 'Edit Tags - ' + cf_tpl.sel.name);
    dlg.add('statictext', undefined, 'Enter tags separated by commas:');
    var inp = dlg.add('edittext', undefined, current);
    inp.preferredSize = [300, -1];
    var btns = dlg.add('group');
    btns.add('button', undefined, 'Save', { name: 'ok' });
    btns.add('button', undefined, 'Cancel', { name: 'cancel' });
    if (dlg.show() === 1) {
        var raw = inp.text.split(',');
        var tags = [];
        for (var i = 0; i < raw.length; i++) {
            var t = raw[i].replace(/^\s+|\s+$/g, '');
            if (t) { tags.push(t); }
        }
        var res = cf_httpPost('library/set-tags', { uid: cf_tpl.sel.uid, tags: tags });
        if (res && res.ok) {
            cf_tpl.sel.tags = res.result.tags || tags;
            cf_status('Tags updated.');
            cf_filterTemplates();
        } else {
            cf_status('Could not save tags.');
        }
    }
}

// ------------------------------------------------------------------ the Tools tab
function cf_ease(mode, influence) {
    try {
        if (mode === 'linear' || mode === 'hold') { CF.api.kfInterp({ mode: mode }); cf_status('Selected keyframes: ' + mode + '.'); return; }
        var props = CF.api.kfCollect(), items = [];
        var e = [{ speed: 0, influence: influence }];
        for (var i = 0; i < props.length; i++) {
            for (var k = 0; k < props[i].keys.length; k++) {
                var key = props[i].keys[k];
                if (!key.sel) { continue; }
                var it = { layer: props[i].layer, path: props[i].path, key: key.i };
                if (mode === 'ease' || mode === 'in') { it.inEase = e; }
                if (mode === 'ease' || mode === 'out') { it.outEase = e; }
                items.push(it);
            }
        }
        if (!items.length) { cf_status('Select keyframes first.'); return; }
        CF.api.kfSetEases({ items: items });
        cf_status('Eased ' + items.length + ' keyframe(s).');
    } catch (err) { cf_status(err.message); }
}
function cf_tool(fn, args, done) {
    try { var r = CF.api[fn](args || {}); cf_status(done(r)); } catch (e) { cf_status(e.message); }
}

// ------------------------------------------------------------------ building the panel
function cf_build(container) {
    var win = (container instanceof Panel) ? container : new Window('palette', 'CornFeed', undefined, { resizeable: true });
    win.orientation = 'column';
    win.alignChildren = ['fill', 'top'];
    win.spacing = 6;
    win.margins = 8;

    var head = win.add('group');
    head.alignChildren = ['left', 'center'];
    var title = head.add('statictext', undefined, 'CornFeed');
    try { title.graphics.font = ScriptUI.newFont('dialog', 'BOLD', 14); } catch (e) { }
    head.add('statictext', undefined, 'v' + CF.version).helpTip = 'Updates install with the CornFeed app (it checks GitHub when it starts, or run: cornfeed update).';
    cf_ui.count = head.add('statictext', undefined, '');
    cf_ui.count.preferredSize = [90, -1];

    var tabs = win.add('tabbedpanel');
    tabs.alignChildren = ['fill', 'top'];
    var tB = tabs.add('tab', undefined, 'Browse');
    var tE = tabs.add('tab', undefined, 'Edit');
    var tLib = tabs.add('tab', undefined, 'Library');
    var tTpl = tabs.add('tab', undefined, 'Templates');
    var tT = tabs.add('tab', undefined, 'Tools');
    tB.alignChildren = tE.alignChildren = tLib.alignChildren = tTpl.alignChildren = tT.alignChildren = ['fill', 'top'];
    tB.margins = tE.margins = tLib.margins = tTpl.margins = tT.margins = [8, 30, 8, 8];

    // ---- Browse tab ----
    var row = tB.add('group');
    row.alignChildren = ['fill', 'center'];
    var search = row.add('edittext', undefined, '');
    search.preferredSize = [160, -1];
    search.helpTip = 'Search animations';
    var filt = row.add('dropdownlist', undefined, CF_FILTERS);
    filt.selection = 0;
    var catItems = ['All categories'];
    for (var c = 0; c < cf_state.cats.length; c++) { catItems.push(cf_state.cats[c].label); }
    var cat = tB.add('dropdownlist', undefined, catItems);
    cat.selection = 0;
    cf_ui.list = tB.add('listbox', undefined, []);
    cf_ui.list.preferredSize = [280, 190];
    cf_ui.preview = tB.add('group');
    cf_ui.preview.preferredSize = [280, 158];
    cf_ui.preview.onDraw = cf_draw;
    cf_ui.preview.helpTip = 'Move the pointer across the preview to scrub through the animation';
    try {
        cf_ui.preview.addEventListener('mousemove', function (e) {
            var w = cf_ui.preview.size ? cf_ui.preview.size.width : 280;
            cf_state.scrub = Math.max(0, Math.min(1, e.clientX / Math.max(1, w)));
        });
        cf_ui.preview.addEventListener('mouseout', function () { cf_state.scrub = null; });
    } catch (e) { }
    cf_ui.detail = tB.add('statictext', undefined, '');
    var btns = tB.add('group');
    btns.alignChildren = ['fill', 'center'];
    cf_ui.btn = {
        inn: btns.add('button', undefined, 'In'),
        out: btns.add('button', undefined, 'Out'),
        loop: btns.add('button', undefined, 'Loop'),
        cut: btns.add('button', undefined, 'Add Transition')
    };
    cf_ui.btn.inn.onClick = function () { cf_apply('in'); };
    cf_ui.btn.out.onClick = function () { cf_apply('out'); };
    cf_ui.btn.loop.onClick = function () { cf_apply('loop'); };
    cf_ui.btn.cut.onClick = function () { cf_apply('transition'); };
    search.onChanging = function () { cf_state.query = search.text; cf_refreshList(); };
    filt.onChange = function () { cf_state.filter = filt.selection ? filt.selection.index : 0; cf_refreshList(); };
    cat.onChange = function () { cf_state.cat = cat.selection ? cat.selection.index : 0; cf_refreshList(); };
    cf_ui.list.onChange = function () {
        var s = cf_ui.list.selection;
        cf_state.sel = s ? cf_state.list[s.index] : null;
        cf_state.tick = cf_state.tick > 0 ? 1 : 0;
        cf_updateButtons();
    };
    cf_ui.list.onDoubleClick = function () {
        var p = cf_state.sel;
        if (!p) { return; }
        var slot = cf_previewSlot(p);
        cf_apply(slot === 'transition' ? 'transition' : (slot === 'textIn' ? 'in' : (slot === 'textOut' ? 'out' : slot)));
    };

    // ---- Edit tab (was Layer) ----
    cf_ui.editNote = tE.add('statictext', undefined, 'Select layers in the Timeline.', { multiline: true });
    cf_ui.editList = tE.add('listbox', undefined, []);
    cf_ui.editList.preferredSize = [280, 130];
    var eb = tE.add('group');
    eb.alignChildren = ['fill', 'center'];
    eb.add('button', undefined, 'Reveal').onClick = cf_revealLayer;
    eb.add('button', undefined, 'Copy').onClick = cf_copyAnimation;
    var eb2 = tE.add('group');
    eb2.alignChildren = ['fill', 'center'];
    eb2.add('button', undefined, 'Remove').onClick = cf_removeSlot;
    eb2.add('button', undefined, 'Reset').onClick = cf_resetAnimation;
    tE.add('button', undefined, 'Refresh').onClick = function () { cf_state.editSig = null; cf_refreshEdit(); };
    var dIn = tE.add('group');
    dIn.add('statictext', undefined, 'In duration (s)').preferredSize = [110, -1];
    cf_ui.durIn = dIn.add('edittext', undefined, '0.6');
    cf_ui.durIn.preferredSize = [60, -1];
    dIn.add('button', undefined, 'Set').onClick = function () { cf_setDuration('in'); };
    var dOut = tE.add('group');
    dOut.add('statictext', undefined, 'Out duration (s)').preferredSize = [110, -1];
    cf_ui.durOut = dOut.add('edittext', undefined, '0.6');
    cf_ui.durOut.preferredSize = [60, -1];
    dOut.add('button', undefined, 'Set').onClick = function () { cf_setDuration('out'); };
    tE.add('button', undefined, 'Bake to keyframes').onClick = function () {
        cf_tool('bake', { removeControls: true }, function (r) { return 'Baked ' + r.properties + ' properties to keyframes.'; });
        cf_state.editSig = null;
        cf_refreshEdit();
    };

    // ---- Library tab ----
    cf_ui.libNote = tLib.add('statictext', undefined, 'Connecting to CornFeed service...', { multiline: true });
    cf_ui.libNote.preferredSize = [280, 30];
    var libRow = tLib.add('group');
    libRow.alignChildren = ['fill', 'center'];
    var libSearch = libRow.add('edittext', undefined, '');
    libSearch.preferredSize = [160, -1];
    libSearch.helpTip = 'Search library by name or tags';
    var libKind = libRow.add('dropdownlist', undefined, CF_LIB_KINDS);
    libKind.selection = 0;
    cf_ui.libCat = tLib.add('dropdownlist', undefined, ['All folders']);
    cf_ui.libCat.selection = 0;
    cf_ui.libList = tLib.add('listbox', undefined, []);
    cf_ui.libList.preferredSize = [280, 140];
    cf_ui.libInfo = tLib.add('statictext', undefined, '', { multiline: true });
    cf_ui.libInfo.preferredSize = [280, 55];
    var libBtns = tLib.add('group');
    libBtns.alignChildren = ['fill', 'center'];
    libBtns.add('button', undefined, 'Insert').onClick = cf_libInsert;
    libBtns.add('button', undefined, 'Reveal').onClick = cf_libReveal;
    var libBtns2 = tLib.add('group');
    libBtns2.alignChildren = ['fill', 'center'];
    libBtns2.add('button', undefined, 'Edit Tags').onClick = cf_libEditTags;
    libBtns2.add('button', undefined, 'Add Folder').onClick = cf_libAddFolder;
    libSearch.onChanging = function () { cf_lib.filter = libSearch.text; cf_filterLibrary(); };
    libKind.onChange = function () { cf_lib.kind = libKind.selection ? libKind.selection.index : 0; cf_filterLibrary(); };
    cf_ui.libCat.onChange = function () { cf_lib.catIdx = cf_ui.libCat.selection ? cf_ui.libCat.selection.index : 0; cf_filterLibrary(); };
    cf_ui.libList.onChange = cf_libSelect;

    // ---- Templates tab ----
    cf_ui.tplNote = tTpl.add('statictext', undefined, 'Connecting to CornFeed service...', { multiline: true });
    cf_ui.tplNote.preferredSize = [280, 30];
    var tplRow = tTpl.add('group');
    tplRow.alignChildren = ['fill', 'center'];
    var tplSearch = tplRow.add('edittext', undefined, '');
    tplSearch.preferredSize = [200, -1];
    tplSearch.helpTip = 'Search templates by name or tags';
    cf_ui.tplCat = tTpl.add('dropdownlist', undefined, ['All templates']);
    cf_ui.tplCat.selection = 0;
    cf_ui.tplList = tTpl.add('listbox', undefined, []);
    cf_ui.tplList.preferredSize = [280, 140];
    cf_ui.tplInfo = tTpl.add('statictext', undefined, '', { multiline: true });
    cf_ui.tplInfo.preferredSize = [280, 70];
    var tplBtns = tTpl.add('group');
    tplBtns.alignChildren = ['fill', 'center'];
    tplBtns.add('button', undefined, 'Import').onClick = cf_tplImport;
    tplBtns.add('button', undefined, 'Reveal').onClick = cf_tplReveal;
    tplBtns.add('button', undefined, 'Edit Tags').onClick = cf_tplEditTags;
    tplSearch.onChanging = function () { cf_tpl.filter = tplSearch.text; cf_filterTemplates(); };
    cf_ui.tplCat.onChange = function () { cf_tpl.catIdx = cf_ui.tplCat.selection ? cf_ui.tplCat.selection.index : 0; cf_filterTemplates(); };
    cf_ui.tplList.onChange = cf_tplSelect;

    // ---- Tools tab ----
    tT.add('statictext', undefined, 'Keyframe Wingman (selected keyframes)');
    var inf = tT.add('group');
    inf.add('statictext', undefined, 'Influence %');
    var infV = inf.add('edittext', undefined, '66');
    infV.preferredSize = [50, -1];
    var eg = tT.add('group');
    var infl = function () { var v = parseFloat(infV.text); return v > 0 ? Math.min(100, v) : 66; };
    eg.add('button', undefined, 'Easy Ease').onClick = function () { cf_ease('ease', infl()); };
    eg.add('button', undefined, 'Ease In').onClick = function () { cf_ease('in', infl()); };
    eg.add('button', undefined, 'Ease Out').onClick = function () { cf_ease('out', infl()); };
    var eg2 = tT.add('group');
    eg2.add('button', undefined, 'Linear').onClick = function () { cf_ease('linear'); };
    eg2.add('button', undefined, 'Hold').onClick = function () { cf_ease('hold'); };
    eg2.add('button', undefined, 'Reverse').onClick = function () { cf_tool('kfReverse', {}, function () { return 'Reversed.'; }); };

    tT.add('statictext', undefined, 'Anchor point (selected layers)');
    var grid = tT.add('group');
    grid.orientation = 'column';
    grid.spacing = 2;
    var marks = [['↖', '↑', '↗'], ['←', '•', '→'], ['↙', '↓', '↘']];
    for (var gy = 0; gy < 3; gy++) {
        var gr = grid.add('group');
        gr.spacing = 2;
        for (var gx = 0; gx < 3; gx++) {
            var ab = gr.add('button', undefined, marks[gy][gx]);
            ab.preferredSize = [34, 24];
            ab.cfx = gx / 2;
            ab.cfy = gy / 2;
            ab.onClick = function () { var me = this; cf_tool('anchor', { x: me.cfx, y: me.cfy }, function () { return 'Anchor moved.'; }); };
        }
    }
    tT.add('statictext', undefined, 'Sequence selected layers');
    var sq = tT.add('group');
    sq.add('statictext', undefined, 'Frames apart');
    var sqf = sq.add('edittext', undefined, '3');
    sqf.preferredSize = [50, -1];
    sq.add('button', undefined, 'Sequence').onClick = function () {
        cf_tool('sequenceLayers', { frames: parseFloat(sqf.text) || 0 }, function (r) { return 'Sequenced ' + r.count + ' layers.'; });
    };

    cf_ui.status = win.add('statictext', undefined, 'Select layers, pick an animation, click In / Out / Loop.', { multiline: true });
    cf_ui.status.preferredSize = [280, 34];

    tabs.onChange = function () {
        if (tabs.selection === tE) { cf_state.editSig = null; cf_refreshEdit(); }
        if (tabs.selection === tLib && !cf_lib.loaded) { cf_refreshLibrary(); }
        if (tabs.selection === tTpl && !cf_tpl.loaded) { cf_refreshTemplates(); }
    };
    cf_ui.tabs = tabs;
    cf_ui.tabEdit = tE;
    cf_ui.tabLib = tLib;
    cf_ui.tabTpl = tTpl;
    win.onResizing = win.onResize = function () { this.layout.resize(); };
    win.onClose = function () { try { if (cf_state.task !== null) { app.cancelTask(cf_state.task); } } catch (e) { } };
    return win;
}

// called every 50 ms while the panel is open: animates the preview, follows the selection
function cf_tick() {
    cf_state.tick++;
    if (cf_state.tick % 20 === 0 && cf_ui.tabs && cf_ui.tabs.selection === cf_ui.tabEdit) { cf_refreshEdit(); }
}

cf_loadCatalog();
var cf_win = cf_build(cf_panelObj);
cf_refreshList();
cf_updateButtons();
try { cf_state.task = app.scheduleTask('cf_tick()', 50, true); } catch (e) { }
if (cf_win instanceof Window) { cf_win.center(); cf_win.show(); } else { cf_win.layout.layout(true); }
