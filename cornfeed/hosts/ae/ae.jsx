// CornFeed - After Effects host adapter (ExtendScript / ES3)
// Everything is exposed through CF.api.<name>(args) and called by the panel via cf_call().

var AE_HEADERS = ['// CornFeed', '// Corn Feed', '// Atomation Composer']; // older names, still recognized
var LIB_FOLDER = 'CornFeed Library';
var CF_IN = 'CF IN', CF_OUT = 'CF OUT';

function ae_isOurExpr(e) {
    if (!e) { return false; }
    for (var i = 0; i < AE_HEADERS.length; i++) { if (e.indexOf(AE_HEADERS[i]) === 0) { return true; } }
    return false;
}

// ------------------------------------------------------------------ CF IN / CF OUT markers
// CF IN = first layer marker named "CF IN"; CF OUT = last layer marker named "CF OUT". Other markers are never touched.
function ae_markerIndex(layer, name, last) {
    var m = layer.property('ADBE Marker');
    var r = 0;
    for (var k = 1; k <= m.numKeys; k++) {
        if (m.keyValue(k).comment === name) { r = k; if (!last) { break; } }
    }
    return r;
}
function ae_markerTime(layer, name, last) {
    var k = ae_markerIndex(layer, name, last);
    return k ? layer.property('ADBE Marker').keyTime(k) : null;
}
function ae_setMarker(layer, name, last, t) {
    var m = layer.property('ADBE Marker');
    var k = ae_markerIndex(layer, name, last);
    var mv;
    if (k) {
        if (Math.abs(m.keyTime(k) - t) < 0.0001) { return; }
        mv = m.keyValue(k);
        m.removeKey(k);
    } else {
        mv = new MarkerValue(name);
    }
    m.setValueAtTime(t, mv);
}
function ae_removeMarkers(layer, name) {
    var m = layer.property('ADBE Marker');
    for (var k = m.numKeys; k >= 1; k--) { if (m.keyValue(k).comment === name) { m.removeKey(k); } }
}
function ae_ensureMarker(layer, op) {
    var isOut = op.side === 'out';
    if (ae_markerTime(layer, op.name, isOut) !== null) { return; }
    var fd = layer.containingComp.frameDuration;
    var t;
    if (!isOut) {
        var limit = ae_markerTime(layer, CF_OUT, true);
        if (limit === null) { limit = layer.outPoint; }
        t = layer.inPoint + op.duration;
        if (t > limit) { t = layer.inPoint + (limit - layer.inPoint) / 2; }
    } else {
        var lo = ae_markerTime(layer, CF_IN, false);
        if (lo === null) { lo = layer.inPoint; }
        t = layer.outPoint - op.duration;
        if (t < lo) { t = layer.outPoint - (layer.outPoint - lo) / 2; }
    }
    ae_setMarker(layer, op.name, isOut, Math.round(t / fd) * fd);
}

// How far a layer can be trimmed open: footage/precomps stop at their media, text/shapes/stills don't.
function ae_trimLimits(layer) {
    var res = { minIn: null, maxOut: null };
    if (!(layer instanceof AVLayer) || (layer instanceof TextLayer) || (layer instanceof ShapeLayer)) { return res; }
    var src = layer.source;
    if (!src || layer.timeRemapEnabled) { return res; }
    if (src instanceof FootageItem && src.mainSource && src.mainSource.isStill) { return res; }
    var dur = src.duration * Math.abs(layer.stretch) / 100;
    if (!(dur > 0)) { return res; }
    if (layer.stretch >= 0) { res.minIn = layer.startTime; res.maxOut = layer.startTime + dur; }
    else { res.minIn = layer.startTime - dur; res.maxOut = layer.startTime; }
    return res;
}

// ------------------------------------------------------------------ helpers
function ae_activeComp(required) {
    var c = app.project ? app.project.activeItem : null;
    if (c && c instanceof CompItem) { return c; }
    if (required) { throw new Error('Open a composition first.'); }
    return null;
}

function ae_selectedLayers(comp, required) {
    var sel = comp.selectedLayers;
    var out = [];
    for (var i = 0; i < sel.length; i++) { out.push(sel[i]); }
    if (required && !out.length) { throw new Error('Select one or more layers first.'); }
    return out;
}

function ae_inArray(arr, v) {
    for (var i = 0; i < arr.length; i++) { if (arr[i] === v) { return true; } }
    return false;
}

function ae_isAnimatable(layer) {
    return (layer instanceof AVLayer) || (layer instanceof TextLayer) || (layer instanceof ShapeLayer);
}

function ae_effects(layer) {
    return layer.property('ADBE Effect Parade');
}

function ae_findEffect(layer, name) {
    var fx = ae_effects(layer);
    if (!fx) { return null; }
    for (var i = 1; i <= fx.numProperties; i++) {
        if (fx.property(i).name === name) { return fx.property(i); }
    }
    return null;
}

function ae_textAnimators(layer) {
    if (!(layer instanceof TextLayer)) { return null; }
    return layer.property('ADBE Text Properties').property('ADBE Text Animators');
}

function ae_findChild(group, name) {
    if (!group) { return null; }
    for (var i = 1; i <= group.numProperties; i++) {
        if (group.property(i).name === name) { return group.property(i); }
    }
    return null;
}

// depth-first search for a property by matchName
function ae_findProp(group, matchName) {
    if (!group) { return null; }
    for (var i = 1; i <= group.numProperties; i++) {
        var p = group.property(i);
        if (p.matchName === matchName) { return p; }
        if (p.propertyType !== PropertyType.PROPERTY) {
            var r = ae_findProp(p, matchName);
            if (r) { return r; }
        }
    }
    return null;
}

function ae_serializeValue(v) {
    if (v === null || v === undefined) { return null; }
    if (typeof v === 'number' || typeof v === 'boolean' || typeof v === 'string') { return v; }
    if (v instanceof Array) {
        var a = [];
        for (var i = 0; i < v.length; i++) { a.push(v[i]); }
        return a;
    }
    return null;
}

function ae_transformProp(layer, target) {
    var tr = layer.property('ADBE Transform Group');
    if (target === 'position') { return tr.property('ADBE Position'); }
    if (target === 'positionX') { return tr.property('ADBE Position_0'); }
    if (target === 'positionY') { return tr.property('ADBE Position_1'); }
    if (target === 'scale') { return tr.property('ADBE Scale'); }
    if (target === 'rotation') { return tr.property('ADBE Rotate Z'); }
    if (target === 'opacity') { return tr.property('ADBE Opacity'); }
    return null;
}

function ae_exprState(prop) {
    if (!prop || !prop.canSetExpression) { return 'na'; }
    var e = prop.expression;
    if (!e) { return ''; }
    return ae_isOurExpr(e) ? 'atom' : 'user';
}

var SolidSource, FileSource, PlaceholderSource;
if (typeof SolidSource !== 'function') { SolidSource = function () { }; }
if (typeof FileSource !== 'function') { FileSource = function () { }; }
if (typeof PlaceholderSource !== 'function') { PlaceholderSource = function () { }; }

function ae_layerType(layer) {
    if (layer instanceof TextLayer) { return 'text'; }
    if (layer instanceof ShapeLayer) { return 'shape'; }
    if (layer instanceof CameraLayer) { return 'camera'; }
    if (layer instanceof LightLayer) { return 'light'; }
    if (layer instanceof AVLayer) {
        if (layer.adjustmentLayer) { return 'adjustment'; }
        if (layer.source instanceof CompItem) { return 'precomp'; }
        if (layer.source && layer.source.mainSource instanceof SolidSource) { return 'solid'; }
        if (layer.hasVideo) { return 'footage'; }
        return 'audio';
    }
    return 'other';
}

function ae_layerInfo(layer) {
    var info = {
        index: layer.index, name: layer.name, type: ae_layerType(layer), isText: layer instanceof TextLayer,
        inPoint: layer.inPoint, outPoint: layer.outPoint, startTime: layer.startTime,
        effects: [], textAnimators: [], exprs: {}, locked: layer.locked
    };
    info.markers = { 'in': ae_markerTime(layer, CF_IN, false), 'out': ae_markerTime(layer, CF_OUT, true) };
    var lim = ae_trimLimits(layer);
    info.minIn = lim.minIn;
    info.maxOut = lim.maxOut;
    info.stretch = layer.stretch;
    if (!ae_isAnimatable(layer)) { return info; }
    info.threeD = layer.threeDLayer;
    var pos = layer.property('ADBE Transform Group').property('ADBE Position');
    info.positionSeparated = pos.dimensionsSeparated;
    var fx = ae_effects(layer);
    for (var i = 1; i <= fx.numProperties; i++) {
        var e = fx.property(i);
        var item = { name: e.name, matchName: e.matchName };
        if (e.name.indexOf(' | ') > 0) {
            try { item.value = ae_serializeValue(e.property(1).value); } catch (err) { }
        }
        info.effects.push(item);
    }
    var ta = ae_textAnimators(layer);
    if (ta) {
        for (var j = 1; j <= ta.numProperties; j++) { info.textAnimators.push(ta.property(j).name); }
    }
    var targets = info.positionSeparated ? ['positionX', 'positionY', 'scale', 'rotation', 'opacity'] : ['position', 'scale', 'rotation', 'opacity'];
    for (var k = 0; k < targets.length; k++) { info.exprs[targets[k]] = ae_exprState(ae_transformProp(layer, targets[k])); }
    return info;
}

function ae_compInfo(comp) {
    return {
        name: comp.name, id: comp.id, time: comp.time, duration: comp.duration, frameRate: comp.frameRate,
        frameDuration: comp.frameDuration, width: comp.width, height: comp.height, workStart: comp.workAreaStart,
        workDuration: comp.workAreaDuration
    };
}

function ae_getOrCreateFolder(name, parent) {
    parent = parent || app.project.rootFolder;
    for (var i = 1; i <= parent.numItems; i++) {
        var it = parent.item(i);
        if (it instanceof FolderItem && it.name === name) { return it; }
    }
    var f = app.project.items.addFolder(name);
    f.parentFolder = parent;
    return f;
}

function ae_isInside(item, folder) {
    var p = item.parentFolder;
    while (p) {
        if (p === folder || p.id === folder.id) { return true; }
        if (p === app.project.rootFolder) { return false; }
        p = p.parentFolder;
    }
    return false;
}

function ae_itemsInFolder(folder, out) {
    out = out || [];
    for (var i = 1; i <= folder.numItems; i++) {
        var it = folder.item(i);
        out.push(it);
        if (it instanceof FolderItem) { ae_itemsInFolder(it, out); }
    }
    return out;
}

function ae_relPath(item, rootFolder) {
    var parts = [item.name];
    var p = item.parentFolder;
    while (p && p.id !== rootFolder.id && p !== app.project.rootFolder) {
        parts.unshift(p.name);
        p = p.parentFolder;
    }
    return parts.join('/');
}

// ------------------------------------------------------------------ env / selection
CF.api.env = function () {
    var comp = ae_activeComp(false);
    var aerender = null;
    try {
        var appFolder = Folder.appPackage;
        if ($.os.indexOf('Mac') >= 0) {
            var f = new File(appFolder.parent.fsName + '/aerender');
            if (f.exists) { aerender = f.fsName; }
        } else {
            var w = new File(appFolder.fsName + '/aerender.exe');
            if (w.exists) { aerender = w.fsName; }
        }
    } catch (e) { }
    return {
        app: 'AEFT', version: app.version, projectFile: app.project.file ? app.project.file.fsName : null,
        exprEngine: app.project.expressionEngine, comp: comp ? ae_compInfo(comp) : null, aerender: aerender, os: $.os
    };
};

CF.api.selection = function () {
    var comp = ae_activeComp(false);
    if (!comp) { return { comp: null, layers: [] }; }
    var layers = ae_selectedLayers(comp, false);
    var out = [];
    for (var i = 0; i < layers.length; i++) {
        var li = ae_layerInfo(layers[i]);
        li.selOrder = i; // AE reports selectedLayers in the order they were selected
        out.push(li);
    }
    return { comp: ae_compInfo(comp), layers: out };
};

// ------------------------------------------------------------------ plan execution
var CONTROL_MATCH = {
    slider: 'ADBE Slider Control', checkbox: 'ADBE Checkbox Control', dropdown: 'ADBE Dropdown Control',
    point: 'ADBE Point Control', angle: 'ADBE Angle Control', color: 'ADBE Color Control'
};

function ae_addControl(layer, op) {
    var fxs = ae_effects(layer);
    var old = ae_findEffect(layer, op.name);
    if (old) { old.remove(); }
    var fx = null;
    var type = op.type;
    try { fx = fxs.addProperty(CONTROL_MATCH[type]); } catch (e) {
        if (type === 'dropdown') { type = 'slider'; fx = fxs.addProperty(CONTROL_MATCH.slider); } else { throw e; }
    }
    fx.name = op.name;
    var idx = fx.propertyIndex;
    if (type === 'dropdown' && op.items) {
        try { fx.property(1).setPropertyParameters(op.items); } catch (e2) { }
        fx = fxs.property(idx); // setPropertyParameters invalidates the reference
    }
    try {
        var v = op.value;
        if (type === 'checkbox') { v = v ? 1 : 0; }
        fx.property(1).setValue(v);
    } catch (e3) { }
    return fx;
}

function ae_setParam(prop, p) {
    if (!prop) { return; }
    if (p.e !== undefined && p.e !== null) {
        if (prop.canSetExpression) { prop.expression = p.e; }
    } else if (p.v !== undefined && p.v !== null) {
        try { prop.setValue(p.v); } catch (e) { }
    }
}

function ae_effectParam(fx, m, i, g) {
    var p = null;
    // a parameter inside a group (EffectCraft nests 4-Color Gradient's points and colours)
    if (g && CF.app === 'EC') { try { p = fx.property(g[0]).property(g[1]); } catch (eg) { p = null; } if (p) { return p; } }
    // EffectCraft numbers some match names by position (Transform's "-0003" is its 3rd parameter,
    // not Scale Height), so there the index (which matches After Effects' order) goes first.
    if (CF.app === 'EC' && i) { try { p = fx.property(i); } catch (e0) { } if (p) { return p; } }
    try { p = fx.property(m); } catch (e) { }
    if (!p && i) { try { p = fx.property(i); } catch (e2) { } }
    return p;
}

// Popups of a text range selector are 1-based in After Effects' scripting; a host that reports a
// fresh selector's Shape (Square) as 0 counts from 0, so values are shifted to mean the same thing.
var AE_SELECTOR_POPUPS = { 'ADBE Text Range Shape': 1, 'ADBE Text Range Type2': 1, 'ADBE Text Range Units': 1 };
function ae_popupBase(sel) {
    try { var sh = ae_findProp(sel, 'ADBE Text Range Shape'); if (sh && sh.value === 0) { return 0; } } catch (e) { }
    return 1;
}

function ae_setExpr(layer, op, warnings) {
    var prop = null;
    if (op.fx) {
        var fx = ae_findEffect(layer, op.fx);
        if (!fx) { return; }
        prop = ae_effectParam(fx, op.m, op.i, op.g);
    } else {
        prop = ae_transformProp(layer, op.target);
    }
    if (!prop || !prop.canSetExpression) { return; }
    var state = ae_exprState(prop);
    if (state === 'user') {
        if (op.expr) { warnings.push(layer.name + ': ' + prop.name + ' already has your own expression, so it was left alone.'); }
        return;
    }
    if (!op.expr && state === '') { return; }
    prop.expression = op.expr || '';
}

function ae_addTextAnimator(layer, op) {
    var anims = ae_textAnimators(layer);
    if (!anims) { return; }
    var old = ae_findChild(anims, op.name);
    if (old) { old.remove(); }
    var an = anims.addProperty('ADBE Text Animator');
    an.name = op.name;
    var idx = an.propertyIndex;
    anims.property(idx).property('ADBE Text Selectors').addProperty('ADBE Text Selector');
    var i;
    for (i = 0; i < op.props.length; i++) {
        var group = anims.property(idx).property('ADBE Text Animator Properties');
        var p = null;
        try { p = group.addProperty(op.props[i].m); } catch (e) { p = null; }
        if (p) { ae_setParam(p, op.props[i]); }
    }
    var sel = anims.property(idx).property('ADBE Text Selectors').property(1);
    var base = ae_popupBase(sel);
    for (i = 0; i < op.selector.length; i++) {
        var sp = op.selector[i];
        if (base === 0 && AE_SELECTOR_POPUPS[sp.m] && typeof sp.v === 'number') { sp = { m: sp.m, v: sp.v - 1 }; }
        ae_setParam(ae_findProp(sel, sp.m), sp);
    }
}

function ae_runOps(layer, ops, warnings) {
    for (var i = 0; i < ops.length; i++) {
        var op = ops[i];
        try {
            if (op.op === 'addControl') { ae_addControl(layer, op); }
            else if (op.op === 'removeEffect') { var fx = ae_findEffect(layer, op.name); if (fx) { fx.remove(); } }
            else if (op.op === 'ensureEffect') {
                if (!ae_findEffect(layer, op.name)) {
                    var e = ae_effects(layer).addProperty(op.matchName);
                    e.name = op.name;
                    var eidx = e.propertyIndex;
                    for (var j = 0; op.params && j < op.params.length; j++) {
                        ae_setParam(ae_effectParam(ae_effects(layer).property(eidx), op.params[j].m, op.params[j].i, op.params[j].g), op.params[j]);
                    }
                }
            }
            else if (op.op === 'setExpr') { ae_setExpr(layer, op, warnings); }
            else if (op.op === 'addTextAnimator') { ae_addTextAnimator(layer, op); }
            else if (op.op === 'removeTextAnimator') {
                var an = ae_findChild(ae_textAnimators(layer), op.name);
                if (an) { an.remove(); }
            }
            else if (op.op === 'ensureMarker') { ae_ensureMarker(layer, op); }
            else if (op.op === 'removeMarker') { ae_removeMarkers(layer, op.name); }
        } catch (err) {
            warnings.push(layer.name + ': ' + op.op + ' failed (' + err.message + ')');
        }
    }
}

// args: {label, plans: [{index, ops:[...]}]}
CF.api.applyPlans = function (args) {
    var comp = ae_activeComp(true);
    var warnings = [];
    app.beginUndoGroup('CornFeed: ' + (args.label || 'Apply'));
    try {
        for (var i = 0; i < args.plans.length; i++) {
            var layer = comp.layer(args.plans[i].index);
            if (!ae_isAnimatable(layer)) { warnings.push(layer.name + ': this layer type cannot be animated (camera, light or audio).'); continue; }
            if (layer.locked) { warnings.push(layer.name + ' is locked, so it was skipped.'); continue; }
            ae_runOps(layer, args.plans[i].ops, warnings);
        }
    } finally {
        app.endUndoGroup();
    }
    return { warnings: warnings };
};

CF.api.setControl = function (args) {
    var comp = ae_activeComp(true);
    var layer = comp.layer(args.index);
    var fx = ae_findEffect(layer, args.name);
    if (!fx) { throw new Error('Control not found: ' + args.name); }
    app.beginUndoGroup('CornFeed: Edit');
    try { fx.property(1).setValue(args.value); } finally { app.endUndoGroup(); }
    return true;
};

// Set several controls across several layers at once (Edit tab with multi-select)
CF.api.setControls = function (args) {
    var comp = ae_activeComp(true);
    app.beginUndoGroup('CornFeed: Edit');
    try {
        for (var i = 0; i < args.items.length; i++) {
            var it = args.items[i];
            var fx = ae_findEffect(comp.layer(it.index), it.name);
            if (fx) { fx.property(1).setValue(it.value); }
        }
    } finally { app.endUndoGroup(); }
    return true;
};

// Transition: new adjustment/solid layer centered on the playhead. args: {plan}
CF.api.transition = function (args) {
    var comp = ae_activeComp(true);
    var plan = args.plan;
    var warnings = [];
    var t = comp.time;
    app.beginUndoGroup('CornFeed: ' + plan.name);
    try {
        var color = plan.solid || [1, 1, 1];
        var layer = comp.layers.addSolid(color, plan.name, comp.width, comp.height, comp.pixelAspect, Math.max(plan.duration, comp.frameDuration));
        if (plan.adjustment) { layer.adjustmentLayer = true; }
        layer.name = plan.name;
        layer.label = 11;
        layer.startTime = t - plan.duration / 2;
        layer.inPoint = t - plan.duration / 2;
        layer.outPoint = t + plan.duration / 2;
        ae_runOps(layer, plan.ops, warnings);
        // select only the new layer
        var sel = comp.selectedLayers;
        for (var i = 0; i < sel.length; i++) { sel[i].selected = false; }
        layer.selected = true;
    } finally {
        app.endUndoGroup();
    }
    return { warnings: warnings };
};

// ------------------------------------------------------------------ library: import
function ae_findLibraryItemByTag(tag) {
    var legacy = tag.replace(/^cornfeed:/, 'atomation:'); // comps imported by the v0.1 prototype
    for (var i = 1; i <= app.project.numItems; i++) {
        var it = app.project.item(i);
        if (it instanceof CompItem && (it.comment === tag || it.comment === legacy)) { return it; }
    }
    return null;
}

function ae_collectExprCompRefs(group, names) {
    for (var i = 1; i <= group.numProperties; i++) {
        var p = group.property(i);
        if (p.propertyType === PropertyType.PROPERTY) {
            if (p.canSetExpression && p.expression) {
                var re = /comp\(\s*["']([^"']+)["']\s*\)/g;
                var m;
                while ((m = re.exec(p.expression)) !== null) { names.push(m[1]); }
            }
        } else {
            ae_collectExprCompRefs(p, names);
        }
    }
}

function ae_collectDeps(comp, keep, byName) {
    if (keep[comp.id]) { return; }
    keep[comp.id] = true;
    for (var i = 1; i <= comp.numLayers; i++) {
        var l = comp.layer(i);
        var src = null;
        try { src = l.source; } catch (e) { src = null; }
        if (src) {
            if (src instanceof CompItem) { ae_collectDeps(src, keep, byName); }
            else { keep[src.id] = true; }
        }
        var names = [];
        try { ae_collectExprCompRefs(l, names); } catch (e2) { }
        for (var j = 0; j < names.length; j++) {
            var c = byName[names[j]];
            if (c) { ae_collectDeps(c, keep, byName); }
        }
    }
}

function ae_pruneFolder(folder, keep) {
    var all = ae_itemsInFolder(folder, []);
    var i;
    for (i = all.length - 1; i >= 0; i--) {
        if (!(all[i] instanceof FolderItem) && !keep[all[i].id]) { all[i].remove(); }
    }
    // remove now-empty folders, deepest first
    var changed = true;
    while (changed) {
        changed = false;
        all = ae_itemsInFolder(folder, []);
        for (i = all.length - 1; i >= 0; i--) {
            if (all[i] instanceof FolderItem && all[i].numItems === 0) { all[i].remove(); changed = true; }
        }
    }
}

function ae_importProject(path) {
    var f = new File(path);
    if (!f.exists) { throw new Error('File not found: ' + path); }
    var io = new ImportOptions(f);
    if (io.canImportAs(ImportAsType.PROJECT)) { io.importAs = ImportAsType.PROJECT; }
    app.beginSuppressDialogs();
    var folder;
    try { folder = app.project.importFile(io); } finally { app.endSuppressDialogs(false); }
    if (!(folder instanceof FolderItem)) { throw new Error('Import did not return a project folder.'); }
    return folder;
}

function ae_pickComp(folder, compPath, compName) {
    var items = ae_itemsInFolder(folder, []);
    var byPath = null, byName = null, best = null, bestScore = -1;
    for (var i = 0; i < items.length; i++) {
        var it = items[i];
        if (!(it instanceof CompItem)) { continue; }
        if (compPath && ae_relPath(it, folder) === compPath) { byPath = it; }
        if (compName && it.name === compName && !byName) { byName = it; }
        var score = (it.usedIn.length === 0 ? 1000000 : 0) + it.numLayers * 100 + it.duration;
        if (score > bestScore) { bestScore = score; best = it; }
    }
    return byPath || byName || best;
}

function ae_fitLayer(layer, comp, mode) {
    var src = layer.source;
    if (!src || !src.width || !mode || mode === 'none') { return; }
    var sx = comp.width / src.width, sy = comp.height / src.height;
    var s = (mode === 'fill') ? Math.max(sx, sy) : Math.min(sx, sy);
    if (Math.abs(s - 1) < 0.0001) { return; }
    var sc = layer.property('ADBE Transform Group').property('ADBE Scale');
    if (sc.numKeys === 0) {
        var v = sc.value;
        sc.setValue(v.length === 3 ? [v[0] * s, v[1] * s, v[2]] : [v[0] * s, v[1] * s]);
    }
}

function ae_placeInComp(item, opts) {
    var comp = ae_activeComp(false);
    if (!comp || comp === item || !opts.addToComp) { return null; }
    var layer = comp.layers.add(item);
    layer.startTime = comp.time;
    if (opts.fit && item.width) { ae_fitLayer(layer, comp, opts.fit); }
    if (opts.stretch && opts.stretch !== 100) { layer.stretch = opts.stretch; }
    var sel = comp.selectedLayers;
    for (var i = 0; i < sel.length; i++) { sel[i].selected = false; }
    layer.selected = true;
    return layer;
}

// args: {aep, compPath, compName, label, reuse, addToComp, fit, tag}
CF.api.importComp = function (args) {
    app.beginUndoGroup('CornFeed: Import ' + (args.label || args.compName || 'comp'));
    var result = {};
    try {
        var tag = 'cornfeed:' + (args.tag || (args.aep + '::' + (args.compPath || args.compName || '')));
        var comp = args.reuse ? ae_findLibraryItemByTag(tag) : null;
        result.reused = !!comp;
        if (!comp) {
            var folder = ae_importProject(args.aep);
            comp = ae_pickComp(folder, args.compPath, args.compName);
            if (!comp) { folder.remove(); throw new Error('No composition found in ' + args.aep); }
            var byName = {};
            var all = ae_itemsInFolder(folder, []);
            for (var i = 0; i < all.length; i++) { if (all[i] instanceof CompItem && !byName[all[i].name]) { byName[all[i].name] = all[i]; } }
            var keep = {};
            ae_collectDeps(comp, keep, byName);
            ae_pruneFolder(folder, keep);
            comp.comment = tag;
            var lib = ae_getOrCreateFolder(LIB_FOLDER);
            folder.parentFolder = lib;
            folder.name = args.label || comp.name;
        }
        var layer = ae_placeInComp(comp, args);
        if (!layer) { comp.openInViewer(); }
        result.comp = comp.name;
        result.placed = !!layer;
    } finally {
        app.endUndoGroup();
    }
    return result;
};

function ae_findFootageByPath(path) {
    var target = new File(path).fsName;
    for (var i = 1; i <= app.project.numItems; i++) {
        var it = app.project.item(i);
        if (it instanceof FootageItem && it.mainSource && it.mainSource.file) {
            if (it.mainSource.file.fsName === target) { return it; }
        }
    }
    return null;
}

// args: {path, sequence, addToComp, fit, pitch (semitones), reuse}
CF.api.importFile = function (args) {
    app.beginUndoGroup('CornFeed: Import ' + File(args.path).displayName);
    var result = {};
    try {
        var item = args.reuse !== false ? ae_findFootageByPath(args.path) : null;
        if (!item) {
            var io = new ImportOptions(new File(args.path));
            if (args.sequence) { io.sequence = true; }
            if (io.canImportAs(ImportAsType.FOOTAGE)) { io.importAs = ImportAsType.FOOTAGE; }
            app.beginSuppressDialogs();
            try { item = app.project.importFile(io); } finally { app.endSuppressDialogs(false); }
            var lib = ae_getOrCreateFolder(LIB_FOLDER);
            item.parentFolder = ae_getOrCreateFolder('Footage', lib);
        }
        var stretch = 100;
        if (args.pitch) { stretch = 100 / Math.pow(2, args.pitch / 12); }
        var layer = ae_placeInComp(item, { addToComp: args.addToComp !== false, fit: args.fit, stretch: stretch });
        result.placed = !!layer;
        if (!layer) {
            for (var i = 1; i <= app.project.numItems; i++) { app.project.item(i).selected = false; }
            item.selected = true;
        }
    } finally {
        app.endUndoGroup();
    }
    return result;
};

CF.api.applyFFX = function (args) {
    var comp = ae_activeComp(true);
    var layers = ae_selectedLayers(comp, true);
    var f = new File(args.path);
    if (!f.exists) { throw new Error('Preset not found: ' + args.path); }
    app.beginUndoGroup('CornFeed: ' + f.displayName);
    try {
        for (var i = 0; i < layers.length; i++) { layers[i].applyPreset(f); }
    } finally { app.endUndoGroup(); }
    return { count: layers.length };
};

// ------------------------------------------------------------------ library: indexing & thumbnails
function ae_waitForFiles(files, timeoutMs) {
    var waited = 0;
    while (waited < timeoutMs) {
        var all = true;
        for (var i = 0; i < files.length; i++) {
            var f = new File(files[i]);
            if (!f.exists || f.length <= 0) { all = false; break; }
        }
        if (all) { return true; }
        $.sleep(50);
        waited += 50;
    }
    return false;
}

// args: {aep, outDir, frames, maxWidth, listMode: 'top'|'all', onlyFolder}
CF.api.indexAEP = function (args) {
    var out = { comps: [], thumbs: true };
    app.beginUndoGroup('CornFeed: Preview ' + File(args.aep).displayName);
    var folder;
    try { folder = ae_importProject(args.aep); } catch (eI) { app.endUndoGroup(); throw eI; }
    try {
        var items = ae_itemsInFolder(folder, []);
        var comps = [];
        var i;
        // optional convention: if the project has a folder named like args.onlyFolder, list only comps inside it
        var only = null;
        if (args.onlyFolder) {
            // comma separated list of folder names, e.g. "CornFeed, Atomation"
            var names = String(args.onlyFolder).toLowerCase().split(',');
            for (var q = 0; q < names.length; q++) { names[q] = names[q].replace(/^\s+|\s+$/g, ''); }
            for (i = 0; i < items.length && !only; i++) {
                if (items[i] instanceof FolderItem) {
                    for (var w = 0; w < names.length; w++) { if (names[w] && items[i].name.toLowerCase() === names[w]) { only = items[i]; break; } }
                }
            }
        }
        for (i = 0; i < items.length; i++) {
            var it = items[i];
            if (!(it instanceof CompItem)) { continue; }
            if (only) {
                if (!ae_isInside(it, only)) { continue; }
            } else if (args.listMode !== 'all' && it.usedIn.length > 0) { continue; }
            comps.push(it);
        }
        var outDir = new Folder(args.outDir);
        if (!outDir.exists) { outDir.create(); }
        var frames = args.frames || 8;
        for (i = 0; i < comps.length; i++) {
            var c = comps[i];
            var rel = ae_relPath(c, folder);
            var entry = {
                name: c.name, path: rel, width: c.width, height: c.height, duration: c.duration,
                frameRate: c.frameRate, layers: c.numLayers, topLevel: c.usedIn.length === 0, frames: []
            };
            var key = 'c' + i;
            var saved = [];
            var oldRes = c.resolutionFactor;
            try {
                var factor = Math.max(1, Math.ceil(c.width / (args.maxWidth || 480)));
                c.resolutionFactor = [factor, factor];
            } catch (eR) { }
            for (var k = 0; k < frames; k++) {
                // avoid the very first frame (often empty in animated titles)
                var t = c.duration * ((k + 0.5) / frames);
                if (frames === 1) { t = Math.min(c.duration * 0.5, c.duration); }
                var file = new File(outDir.fsName + '/' + key + '_' + k + '.png');
                try {
                    if (file.exists) { file.remove(); }
                    c.saveFrameToPng(t, file);
                    saved.push(file.fsName);
                    entry.frames.push(file.name);
                } catch (eS) { out.thumbs = false; break; }
            }
            try { c.resolutionFactor = oldRes; } catch (eR2) { }
            if (saved.length) { ae_waitForFiles(saved, 15000); }
            out.comps.push(entry);
        }
    } finally {
        try { folder.remove(); } catch (eF) { }
        app.endUndoGroup();
    }
    return out;
};

// ------------------------------------------------------------------ bake / anchor
function ae_isAtomExpr(prop) {
    return prop.propertyType === PropertyType.PROPERTY && prop.canSetExpression && ae_isOurExpr(prop.expression);
}

function ae_collectAtomProps(group, out) {
    for (var i = 1; i <= group.numProperties; i++) {
        var p = group.property(i);
        if (p.propertyType === PropertyType.PROPERTY) {
            if (ae_isAtomExpr(p) && p.expressionEnabled) { out.push(p); }
        } else {
            ae_collectAtomProps(p, out);
        }
    }
    return out;
}

function ae_sameVal(a, b, tol) {
    if (a instanceof Array) {
        for (var i = 0; i < a.length; i++) { if (Math.abs(a[i] - b[i]) > tol) { return false; } }
        return true;
    }
    return Math.abs(a - b) <= tol;
}

function ae_lerpVal(a, b, t) {
    if (a instanceof Array) {
        var r = [];
        for (var i = 0; i < a.length; i++) { r.push(a[i] + (b[i] - a[i]) * t); }
        return r;
    }
    return a + (b - a) * t;
}

function ae_bakeProp(prop, layer, comp) {
    var fd = comp.frameDuration;
    var start = Math.max(0, layer.inPoint);
    var end = Math.min(comp.duration, layer.outPoint);
    var times = [], vals = [];
    for (var t = start; t <= end + fd * 0.5; t += fd) {
        times.push(t);
        vals.push(prop.valueAtTime(t, false));
    }
    if (!times.length) { return 0; }
    // drop samples that sit on a straight line between their neighbours
    var kt = [times[0]], kv = [vals[0]];
    for (var i = 1; i < times.length - 1; i++) {
        var prevT = kt[kt.length - 1], prevV = kv[kv.length - 1];
        var f = (times[i] - prevT) / (times[i + 1] - prevT);
        var guess = ae_lerpVal(prevV, vals[i + 1], f);
        if (!ae_sameVal(guess, vals[i], 0.01)) { kt.push(times[i]); kv.push(vals[i]); }
    }
    if (times.length > 1) { kt.push(times[times.length - 1]); kv.push(vals[vals.length - 1]); }
    prop.expression = '';
    while (prop.numKeys > 0) { prop.removeKey(1); }
    if (kt.length === 1 || (kt.length === 2 && ae_sameVal(kv[0], kv[1], 0.0001))) {
        prop.setValue(kv[0]);
    } else {
        prop.setValuesAtTimes(kt, kv);
        for (var k = 1; k <= prop.numKeys; k++) {
            try { prop.setInterpolationTypeAtKey(k, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR); } catch (e) { }
        }
    }
    return kt.length;
}

// Convert every CornFeed expression on the selected layers into keyframes and drop the controls
CF.api.bake = function (args) {
    var comp = ae_activeComp(true);
    var layers = ae_selectedLayers(comp, true);
    var count = 0;
    app.beginUndoGroup('CornFeed: Bake to keyframes');
    try {
        for (var i = 0; i < layers.length; i++) {
            var layer = layers[i];
            if (!ae_isAnimatable(layer)) { continue; }
            var props = ae_collectAtomProps(layer, []);
            for (var j = 0; j < props.length; j++) { ae_bakeProp(props[j], layer, comp); count++; }
            if (args && args.removeControls !== false) {
                var fx = ae_effects(layer);
                for (var k = fx.numProperties; k >= 1; k--) {
                    var n = fx.property(k).name;
                    var parts = n.split(' | ');
                    if (parts.length === 3 && parts[0] !== 'Atomation' && parts[0] !== 'Corn Feed' && parts[0] !== 'CornFeed') { fx.property(k).remove(); }
                }
                // the markers only drove the live expressions
                ae_removeMarkers(layer, CF_IN);
                ae_removeMarkers(layer, CF_OUT);
            }
        }
    } finally { app.endUndoGroup(); }
    return { properties: count };
};

// Anchor Point Mover. args: {x: 0|0.5|1, y: 0|0.5|1}
CF.api.anchor = function (args) {
    var comp = ae_activeComp(true);
    var layers = ae_selectedLayers(comp, true);
    app.beginUndoGroup('CornFeed: Move anchor point');
    try {
        for (var i = 0; i < layers.length; i++) {
            var layer = layers[i];
            if (!ae_isAnimatable(layer)) { continue; }
            var t = comp.time;
            var r = layer.sourceRectAtTime(t, false);
            var tr = layer.property('ADBE Transform Group');
            var ap = tr.property('ADBE Anchor Point');
            var cur = ap.valueAtTime(t, true);
            var target = [r.left + r.width * args.x, r.top + r.height * args.y];
            var d = [target[0] - cur[0], target[1] - cur[1]];
            if (Math.abs(d[0]) < 1e-6 && Math.abs(d[1]) < 1e-6) { continue; }
            var sc = tr.property('ADBE Scale').valueAtTime(t, true);
            var rot = tr.property('ADBE Rotate Z').valueAtTime(t, true) * Math.PI / 180;
            var sx = d[0] * sc[0] / 100, sy = d[1] * sc[1] / 100;
            var comp2 = [sx * Math.cos(rot) - sy * Math.sin(rot), sx * Math.sin(rot) + sy * Math.cos(rot)];
            // anchor
            ae_offsetProp(ap, d);
            // position (may be separated)
            var pos = tr.property('ADBE Position');
            if (pos.dimensionsSeparated) {
                ae_offsetProp(tr.property('ADBE Position_0'), comp2[0]);
                ae_offsetProp(tr.property('ADBE Position_1'), comp2[1]);
            } else {
                ae_offsetProp(pos, comp2);
            }
        }
    } finally { app.endUndoGroup(); }
    return true;
};

function ae_addOffset(v, d) {
    if (v instanceof Array) {
        var r = [];
        for (var i = 0; i < v.length; i++) { r.push(v[i] + ((d instanceof Array) ? (i < d.length ? d[i] : 0) : (i === 0 ? d : 0))); }
        return r;
    }
    return v + ((d instanceof Array) ? d[0] : d);
}

function ae_offsetProp(prop, d) {
    if (prop.numKeys > 0) {
        for (var k = 1; k <= prop.numKeys; k++) { prop.setValueAtKey(k, ae_addOffset(prop.keyValue(k), d)); }
    } else {
        prop.setValue(ae_addOffset(prop.value, d));
    }
}

// Sequence selected layers (MH "Transition Shifter"-style stagger). args: {frames, byKeys}
CF.api.sequenceLayers = function (args) {
    var comp = ae_activeComp(true);
    var layers = ae_selectedLayers(comp, true);
    layers.sort(function (a, b) { return a.index - b.index; });
    var step = (args.frames || 0) * comp.frameDuration;
    app.beginUndoGroup('CornFeed: Sequence layers');
    try {
        var base = layers[0].inPoint;
        for (var i = 0; i < layers.length; i++) {
            var delta = (base + i * step) - layers[i].inPoint;
            layers[i].startTime += delta;
        }
    } finally { app.endUndoGroup(); }
    return { count: layers.length };
};

// ------------------------------------------------------------------ Transition Shifter / marker timing
// args: {label, items:[{index, moveBy?, inPoint?, outPoint?, cfIn?, cfOut?}]}  (times in comp seconds)
// moveBy moves the whole layer (markers and keys ride along). inPoint/outPoint trim. cfIn/cfOut move markers.
CF.api.setTiming = function (args) {
    var comp = ae_activeComp(true);
    var warnings = [];
    var tol = comp.frameDuration * 0.5;
    app.beginUndoGroup('CornFeed: ' + (args.label || 'Timing'));
    try {
        for (var i = 0; i < args.items.length; i++) {
            var it = args.items[i];
            var layer = comp.layer(it.index);
            if (layer.locked) { warnings.push(layer.name + ' is locked, so it was skipped.'); continue; }
            if (it.moveBy !== undefined && it.moveBy !== null) {
                layer.startTime = layer.startTime + it.moveBy;
            } else {
                var hasIn = it.inPoint !== undefined && it.inPoint !== null;
                var hasOut = it.outPoint !== undefined && it.outPoint !== null;
                if (hasIn && hasOut && it.inPoint >= layer.outPoint) { layer.outPoint = it.outPoint; layer.inPoint = it.inPoint; }
                else {
                    if (hasIn) { layer.inPoint = it.inPoint; }
                    if (hasOut) { layer.outPoint = it.outPoint; }
                }
                if (hasIn && Math.abs(layer.inPoint - it.inPoint) > tol) { warnings.push(layer.name + ': After Effects limited the In point (media starts there).'); }
                if (hasOut && Math.abs(layer.outPoint - it.outPoint) > tol) { warnings.push(layer.name + ': After Effects limited the Out point (media ends there).'); }
            }
            if (it.cfIn !== undefined && it.cfIn !== null) { ae_setMarker(layer, CF_IN, false, it.cfIn); }
            if (it.cfOut !== undefined && it.cfOut !== null) { ae_setMarker(layer, CF_OUT, true, it.cfOut); }
        }
    } finally {
        app.endUndoGroup();
    }
    return { warnings: warnings };
};
