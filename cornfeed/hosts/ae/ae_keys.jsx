// Corn Feed - keyframe tools (Keyframe Wingman easing + Keyframe Actions). ExtendScript / ES3.
// Easing edits only change temporal ease/interpolation; they never change key values or times.

var KF_NUMERIC = null;
function kf_isNumeric(prop) {
    if (!KF_NUMERIC) {
        KF_NUMERIC = [PropertyValueType.OneD, PropertyValueType.TwoD, PropertyValueType.ThreeD,
            PropertyValueType.TwoD_SPATIAL, PropertyValueType.ThreeD_SPATIAL, PropertyValueType.COLOR];
    }
    for (var i = 0; i < KF_NUMERIC.length; i++) { if (prop.propertyValueType === KF_NUMERIC[i]) { return true; } }
    return false;
}

function kf_isSpatial(prop) {
    return prop.propertyValueType === PropertyValueType.TwoD_SPATIAL || prop.propertyValueType === PropertyValueType.ThreeD_SPATIAL;
}

function kf_path(prop) {
    var path = [];
    var p = prop;
    while (p && p.propertyDepth > 0) {
        path.unshift(p.propertyIndex);
        p = p.parentProperty;
    }
    return path;
}

function kf_resolve(layer, path) {
    var p = layer;
    for (var i = 0; i < path.length; i++) { p = p.property(path[i]); }
    return p;
}

// All selected, keyframed, numeric properties on selected layers: [{layer, prop}]
function kf_selectedProps(requireKeys) {
    var comp = ae_activeComp(true);
    var layers = ae_selectedLayers(comp, true);
    var out = [];
    for (var i = 0; i < layers.length; i++) {
        var props = layers[i].selectedProperties;
        for (var j = 0; j < props.length; j++) {
            var p = props[j];
            if (p.propertyType !== PropertyType.PROPERTY || !p.numKeys) { continue; }
            if (requireKeys && !p.selectedKeys.length) { continue; }
            out.push({ layer: layers[i], prop: p });
        }
    }
    if (!out.length) { throw new Error('Select some keyframes first.'); }
    return out;
}

function kf_val(v) {
    if (v instanceof Array) { var a = []; for (var i = 0; i < v.length; i++) { a.push(v[i]); } return a; }
    return v;
}

function kf_easeOut(arr) {
    var o = [];
    for (var i = 0; i < arr.length; i++) { o.push({ speed: arr[i].speed, influence: arr[i].influence }); }
    return o;
}

// ---- Wingman: read keys so the panel can compute eases ----
CF.api.kfCollect = function () {
    var list = kf_selectedProps(true);
    var out = [];
    for (var i = 0; i < list.length; i++) {
        var prop = list[i].prop;
        if (!kf_isNumeric(prop)) { continue; }
        var keys = [];
        for (var k = 1; k <= prop.numKeys; k++) {
            var key = { i: k, t: prop.keyTime(k), v: kf_val(prop.keyValue(k)), sel: prop.keySelected(k) };
            try { key.inE = kf_easeOut(prop.keyInTemporalEase(k)); key.outE = kf_easeOut(prop.keyOutTemporalEase(k)); } catch (e) { }
            keys.push(key);
        }
        out.push({ layer: list[i].layer.index, path: kf_path(prop), name: prop.name, spatial: kf_isSpatial(prop), keys: keys });
    }
    if (!out.length) { throw new Error('Selected keyframes are not on numeric properties.'); }
    return out;
};

function kf_makeEase(src, n) {
    var arr = [];
    for (var i = 0; i < n; i++) {
        var s = src[Math.min(i, src.length - 1)];
        arr.push(new KeyframeEase(s.speed, Math.max(0.1, Math.min(100, s.influence))));
    }
    return arr;
}

// args: {items:[{layer, path, key, inEase?, outEase?}]}
CF.api.kfSetEases = function (args) {
    var comp = ae_activeComp(true);
    app.beginUndoGroup('Corn Feed: Keyframe easing');
    try {
        for (var i = 0; i < args.items.length; i++) {
            var it = args.items[i];
            var prop = kf_resolve(comp.layer(it.layer), it.path);
            var k = it.key;
            var curIn = prop.keyInTemporalEase(k), curOut = prop.keyOutTemporalEase(k);
            var inE = it.inEase ? kf_makeEase(it.inEase, curIn.length) : curIn;
            var outE = it.outEase ? kf_makeEase(it.outEase, curOut.length) : curOut;
            var inT = it.inEase ? KeyframeInterpolationType.BEZIER : prop.keyInInterpolationType(k);
            var outT = it.outEase ? KeyframeInterpolationType.BEZIER : prop.keyOutInterpolationType(k);
            prop.setInterpolationTypeAtKey(k, inT, outT);
            prop.setTemporalEaseAtKey(k, inE, outE);
        }
    } finally { app.endUndoGroup(); }
    return { count: args.items.length };
};

// args: {mode: 'linear'|'hold'|'bezier'}
CF.api.kfInterp = function (args) {
    var list = kf_selectedProps(true);
    var type = args.mode === 'hold' ? KeyframeInterpolationType.HOLD : (args.mode === 'linear' ? KeyframeInterpolationType.LINEAR : KeyframeInterpolationType.BEZIER);
    app.beginUndoGroup('Corn Feed: Keyframe interpolation');
    try {
        for (var i = 0; i < list.length; i++) {
            var p = list[i].prop, sel = p.selectedKeys;
            for (var j = 0; j < sel.length; j++) { p.setInterpolationTypeAtKey(sel[j], type, type); }
        }
    } finally { app.endUndoGroup(); }
    return true;
};

// ---- key snapshot / restore (used by reverse, mirror, move, clone, shift) ----
function kf_snapshot(prop, k) {
    var d = { t: prop.keyTime(k), v: prop.keyValue(k), inI: prop.keyInInterpolationType(k), outI: prop.keyOutInterpolationType(k) };
    try { d.inE = prop.keyInTemporalEase(k); d.outE = prop.keyOutTemporalEase(k); } catch (e) { }
    try { d.tc = prop.keyTemporalContinuous(k); d.ta = prop.keyTemporalAutoBezier(k); } catch (e2) { }
    if (prop.isSpatial) {
        try {
            d.inT = prop.keyInSpatialTangent(k); d.outT = prop.keyOutSpatialTangent(k);
            d.sc = prop.keySpatialContinuous(k); d.sa = prop.keySpatialAutoBezier(k); d.rov = prop.keyRoving(k);
        } catch (e3) { }
    }
    return d;
}

function kf_restore(prop, d, t, swap) {
    var k = prop.addKey(t);
    prop.setValueAtKey(k, d.v);
    if (prop.isSpatial && d.inT) {
        try { prop.setSpatialTangentsAtKey(k, swap ? d.outT : d.inT, swap ? d.inT : d.outT); } catch (e) { }
        try { prop.setSpatialContinuousAtKey(k, d.sc); prop.setSpatialAutoBezierAtKey(k, d.sa); } catch (e2) { }
    }
    if (d.inE) { try { prop.setTemporalEaseAtKey(k, swap ? d.outE : d.inE, swap ? d.inE : d.outE); } catch (e3) { } }
    try { prop.setInterpolationTypeAtKey(k, swap ? d.outI : d.inI, swap ? d.inI : d.outI); } catch (e4) { }
    try { prop.setTemporalContinuousAtKey(k, d.tc); prop.setTemporalAutoBezierAtKey(k, d.ta); } catch (e5) { }
    return k;
}

function kf_selectOnly(prop, times) {
    for (var k = 1; k <= prop.numKeys; k++) { prop.setSelectedAtKey(k, false); }
    for (var i = 0; i < times.length; i++) {
        var idx = prop.nearestKeyIndex(times[i]);
        if (idx) { prop.setSelectedAtKey(idx, true); }
    }
}

function kf_removeKeys(prop, idxs) {
    var sorted = idxs.slice(0).sort(function (a, b) { return b - a; });
    for (var i = 0; i < sorted.length; i++) { prop.removeKey(sorted[i]); }
}

function kf_forEachSelected(label, fn) {
    var list = kf_selectedProps(true);
    var n = 0;
    app.beginUndoGroup('Corn Feed: ' + label);
    try {
        for (var i = 0; i < list.length; i++) {
            var prop = list[i].prop;
            var sel = prop.selectedKeys;
            var snaps = [];
            for (var j = 0; j < sel.length; j++) { snaps.push(kf_snapshot(prop, sel[j])); }
            fn(prop, sel, snaps, list[i].layer);
            n++;
        }
    } finally { app.endUndoGroup(); }
    return { properties: n };
}

CF.api.kfReverse = function () {
    return kf_forEachSelected('Reverse keyframes', function (prop, sel, snaps) {
        if (snaps.length < 2) { return; }
        var t0 = snaps[0].t, t1 = snaps[snaps.length - 1].t;
        kf_removeKeys(prop, sel);
        var times = [];
        for (var i = 0; i < snaps.length; i++) {
            var nt = t0 + t1 - snaps[i].t;
            kf_restore(prop, snaps[i], nt, true);
            times.push(nt);
        }
        kf_selectOnly(prop, times);
    });
};

// Boomerang: append a reversed copy after the last selected key
CF.api.kfMirror = function () {
    return kf_forEachSelected('Mirror keyframes', function (prop, sel, snaps) {
        if (snaps.length < 2) { return; }
        var tEnd = snaps[snaps.length - 1].t;
        var times = [];
        for (var i = snaps.length - 2; i >= 0; i--) {
            var nt = 2 * tEnd - snaps[i].t;
            kf_restore(prop, snaps[i], nt, true);
            times.push(nt);
        }
        // make the pivot symmetric: incoming ease mirrors onto the outgoing side
        var pivot = prop.nearestKeyIndex(tEnd);
        try {
            var inE = prop.keyInTemporalEase(pivot);
            prop.setInterpolationTypeAtKey(pivot, prop.keyInInterpolationType(pivot), prop.keyInInterpolationType(pivot));
            prop.setTemporalEaseAtKey(pivot, inE, inE);
        } catch (e) { }
    });
};

function kf_moveBy(prop, sel, snaps, delta, keepOriginals) {
    if (!keepOriginals) { kf_removeKeys(prop, sel); }
    var times = [];
    for (var i = 0; i < snaps.length; i++) {
        var nt = snaps[i].t + delta;
        kf_restore(prop, snaps[i], nt, false);
        times.push(nt);
    }
    kf_selectOnly(prop, times);
}

// key times are composition times in AE scripting
CF.api.kfMoveToPlayhead = function () {
    var comp = ae_activeComp(true);
    return kf_forEachSelected('Move keyframes to playhead', function (prop, sel, snaps) {
        kf_moveBy(prop, sel, snaps, comp.time - snaps[0].t, false);
    });
};

CF.api.kfCloneToPlayhead = function () {
    var comp = ae_activeComp(true);
    return kf_forEachSelected('Clone keyframes to playhead', function (prop, sel, snaps) {
        kf_moveBy(prop, sel, snaps, comp.time - snaps[0].t, true);
    });
};

// args: {frames}
CF.api.kfShift = function (args) {
    var comp = ae_activeComp(true);
    var delta = (args.frames || 0) * comp.frameDuration;
    return kf_forEachSelected('Shift keyframes', function (prop, sel, snaps) {
        kf_moveBy(prop, sel, snaps, delta, false);
    });
};

// Stagger selected keys: each selected layer's keys shifted by i * frames (layer order)
CF.api.kfStagger = function (args) {
    var comp = ae_activeComp(true);
    var step = (args.frames || 0) * comp.frameDuration;
    var list = kf_selectedProps(true);
    var order = [];
    var i;
    for (i = 0; i < list.length; i++) { if (!ae_inArray(order, list[i].layer.index)) { order.push(list[i].layer.index); } }
    order.sort(function (a, b) { return a - b; });
    app.beginUndoGroup('Corn Feed: Stagger keyframes');
    try {
        for (i = 0; i < list.length; i++) {
            var n = 0;
            for (var j = 0; j < order.length; j++) { if (order[j] === list[i].layer.index) { n = j; } }
            if (!n) { continue; }
            var prop = list[i].prop, sel = prop.selectedKeys, snaps = [];
            for (var k = 0; k < sel.length; k++) { snaps.push(kf_snapshot(prop, sel[k])); }
            kf_moveBy(prop, sel, snaps, n * step, false);
        }
    } finally { app.endUndoGroup(); }
    return { layers: order.length };
};

// Stretch/compress the timing of selected keys around the first key. args: {factor}
CF.api.kfScaleTime = function (args) {
    var f = args.factor || 1;
    return kf_forEachSelected('Scale keyframe timing', function (prop, sel, snaps) {
        if (snaps.length < 2) { return; }
        var t0 = snaps[0].t;
        kf_removeKeys(prop, sel);
        var times = [];
        for (var i = 0; i < snaps.length; i++) {
            var nt = t0 + (snaps[i].t - t0) * f;
            kf_restore(prop, snaps[i], nt, false);
            times.push(nt);
        }
        kf_selectOnly(prop, times);
    });
};

// ---- Keyframe Actions (v0.2) ----
// Copy the value of the first selected key of the first selected property.
CF.api.kfCopyValue = function () {
    var list = kf_selectedProps(true);
    var p = list[0].prop;
    var k = p.selectedKeys[0];
    return { value: kf_val(p.keyValue(k)), name: p.name, dims: (p.keyValue(k) instanceof Array) ? p.keyValue(k).length : 1 };
};

// Paste a value onto every selected key with the same dimensions. args: {value}
CF.api.kfPasteValue = function (args) {
    var list = kf_selectedProps(true);
    var dims = (args.value instanceof Array) ? args.value.length : 1;
    var n = 0, skipped = 0;
    app.beginUndoGroup('Corn Feed: Paste value');
    try {
        for (var i = 0; i < list.length; i++) {
            var p = list[i].prop, sel = p.selectedKeys;
            for (var j = 0; j < sel.length; j++) {
                var cur = p.keyValue(sel[j]);
                var cd = (cur instanceof Array) ? cur.length : 1;
                if (cd !== dims) { skipped++; continue; }
                p.setValueAtKey(sel[j], args.value);
                n++;
            }
        }
    } finally { app.endUndoGroup(); }
    return { keys: n, skipped: skipped };
};

// Align selected keys to the playhead. args: {mode: 'first'|'last'|'center'}
CF.api.kfAlign = function (args) {
    var comp = ae_activeComp(true);
    return kf_forEachSelected('Align keys to playhead', function (prop, sel, snaps) {
        var t0 = snaps[0].t, t1 = snaps[snaps.length - 1].t;
        var anchor = args.mode === 'last' ? t1 : (args.mode === 'center' ? (t0 + t1) / 2 : t0);
        var delta = Math.round((comp.time - anchor) / comp.frameDuration) * comp.frameDuration;
        if (Math.abs(delta) > 1e-6) { kf_moveBy(prop, sel, snaps, delta, false); }
    });
};

// Shift each selected property's keys by a random whole number of frames in [-frames, +frames]. args: {frames}
CF.api.kfRandomShift = function (args) {
    var comp = ae_activeComp(true);
    var range = Math.abs(args.frames || 0);
    return kf_forEachSelected('Random shift keys', function (prop, sel, snaps) {
        var f = Math.round((Math.random() * 2 - 1) * range);
        if (f) { kf_moveBy(prop, sel, snaps, f * comp.frameDuration, false); }
    });
};

// Select keys by their order on each selected property. args: {which: 'first'|'last'|'odd'|'even'|'all'}
CF.api.kfSelectByOrder = function (args) {
    var comp = ae_activeComp(true);
    var layers = ae_selectedLayers(comp, true);
    var n = 0;
    for (var i = 0; i < layers.length; i++) {
        var props = layers[i].selectedProperties;
        for (var j = 0; j < props.length; j++) {
            var p = props[j];
            if (p.propertyType !== PropertyType.PROPERTY || !p.numKeys) { continue; }
            for (var k = 1; k <= p.numKeys; k++) {
                var on = args.which === 'all' || (args.which === 'first' && k === 1) || (args.which === 'last' && k === p.numKeys) ||
                    (args.which === 'odd' && k % 2 === 1) || (args.which === 'even' && k % 2 === 0);
                p.setSelectedAtKey(k, on);
                if (on) { n++; }
            }
        }
    }
    if (!n) { throw new Error('Select the keyframed properties first (click the property names in the timeline).'); }
    return { keys: n };
};
