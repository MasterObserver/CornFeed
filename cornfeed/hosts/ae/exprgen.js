/* CornFeed - expression generator + apply-plan builder.
 * Turns "this layer should have In: Slide Up and Loop: Float" into a list of host-neutral
 * operations the host adapter executes (add controls, set expressions, place CF IN / CF OUT markers...).
 *
 * Timing model (live, marker driven):
 *   In  : layer.inPoint  -> first "CF IN" layer marker
 *   Out : last "CF OUT" layer marker -> layer.outPoint
 * The expressions read the markers every frame, so dragging a marker retimes the animation instantly.
 * Missing marker -> the preset's default duration. Zero/negative interval -> that side is skipped.
 */
(function (root, factory) {
  var P = (root.CF && root.CF.presets) ? root.CF.presets : require('./presets.js');
  var m = factory(P);
  root.CF = root.CF || {};
  root.CF.exprgen = m;
  if (typeof module === 'object' && module.exports) module.exports = m;
})(typeof window !== 'undefined' ? window : this, function (P) {
  'use strict';

  var HEADER = '// CornFeed live animation (generated: edits here are overwritten)';
  var LEGACY_HEADERS = ['// Corn Feed', '// Atomation Composer'];

  // Easing curves (ease-out shape, 0..1 -> 0..1). Shared by AE expressions and panel previews.
  var EASE_SRC = [
    'function E(k,t){',
    ' if(t<=0)return 0; if(t>=1)return 1;',
    ' switch(Math.round(k)){',
    '  case 1: return t;',
    '  case 2: return Math.sin(t*Math.PI/2);',
    '  case 3: return 1-Math.pow(1-t,3);',
    '  case 4: return 1-Math.pow(1-t,5);',
    '  case 5: return 1-Math.pow(2,-10*t);',
    '  case 6: var c1=1.70158,c3=c1+1; return 1+c3*Math.pow(t-1,3)+c1*Math.pow(t-1,2);',
    '  case 7: return Math.pow(2,-10*t)*Math.sin((t*10-0.75)*(2*Math.PI/3))+1;',
    '  case 8: var n=7.5625,d=2.75; if(t<1/d)return n*t*t; if(t<2/d){t-=1.5/d;return n*t*t+0.75;} if(t<2.5/d){t-=2.25/d;return n*t*t+0.9375;} t-=2.625/d;return n*t*t+0.984375;',
    '  default: return 1-Math.pow(1-t,3);',
    ' }',
    '}'
  ].join('\n');

  // AE-only helpers (need time/inPoint/outPoint/effect/noise from the expression scope)
  var AE_SRC = [
    'function C(n){return effect(n)(1).value;}',
    'function nz(x){return noise(x);}',
    'function MK(n,last){ var m=thisLayer.marker, r=null; for(var i=1;i<=m.numKeys;i++){ if(m.key(i).comment==n){ r=m.key(i).time; if(!last) break; } } return r; }',
    'var CFI=MK("CF IN",false), CFO=MK("CF OUT",true);',
    'function AIN(dd,k){ var d=(CFI===null)?dd:(CFI-inPoint); if(!(d>0)) return 0; var p=(time-inPoint)/d; p=p<0?0:(p>1?1:p); return 1-E(k,p); }',
    'function AOUT(dd,k){ var d=(CFO===null)?dd:(outPoint-CFO); if(!(d>0)) return 0; var p=(time-(outPoint-d))/d; p=p<0?0:(p>1?1:p); return 1-E(k,1-p); }',
    'function TR(k){ var D=outPoint-inPoint; var p=D>0?(time-inPoint)/D:0; p=p<0?0:(p>1?1:p); var h=p<0.5?0:1;',
    ' var kk=h==0?1-E(k,1-2*p):1-E(k,2*p-1); return {h:h,k:kk,s:h==0?kk:-kk}; }',
    'var cw=thisComp.width, ch=thisComp.height, t=time-inPoint;'
  ].join('\n');

  var HEAD = HEADER + '\n' + EASE_SRC + '\n' + AE_SRC + '\n';

  // ---------- helpers ----------
  function q(s) { return JSON.stringify(String(s)); }
  var TIMED = { in: 1, out: 1, textIn: 1, textOut: 1 };

  function controlsObjSrc(slot, preset) {
    var parts = (preset.controls || []).map(function (c) {
      return c.key + ':C(' + q(P.effectName(slot, preset, c)) + ')';
    });
    return '{' + parts.join(',') + '}';
  }

  function amountSrc(slot, preset) {
    var ctl = P.controlsFor(preset, slot);
    function n(key) {
      for (var i = 0; i < ctl.length; i++) if (ctl[i].key === key) return 'C(' + q(P.effectName(slot, preset, ctl[i])) + ')';
      return '0';
    }
    var dd = String(Math.round((preset.dur || 0.6) * 1000) / 1000);
    if (slot === 'in' || slot === 'textIn') return 'AIN(' + dd + ',' + n('easing') + ')';
    if (slot === 'out' || slot === 'textOut') return 'AOUT(' + dd + ',' + n('easing') + ')';
    if (slot === 'transition') return 'TR(' + n('easing') + ')';
    return '0';
  }

  // One contribution block. Declares c, a/dir or k/s/h, evaluates `formula` into `d`.
  function contribPrelude(slot, preset) {
    var src = 'var c=' + controlsObjSrc(slot, preset) + ';';
    if (slot === 'transition') src += ' var T=' + amountSrc(slot, preset) + ', k=T.k, s=T.s, h=T.h;';
    else if (TIMED[slot]) src += ' var a=' + amountSrc(slot, preset) + ', dir=' + ((slot === 'in' || slot === 'textIn') ? 1 : -1) + ';';
    return src;
  }

  var COMBINE = {
    position: 'add2', positionX: 'addX', positionY: 'addY', scale: 'mul2', scale1: 'mul1', rotation: 'add1',
    opacity: 'mul1', blur: 'add1pos', dblur: 'add1pos', chroma: 'add1pos', twirl: 'add1', leak: 'add1', brightness: 'add1'
  };
  var FORMULA_KEY = { position: 'position', positionX: 'position', positionY: 'position', scale: 'scale', scale1: 'scale', rotation: 'rotation', opacity: 'opacity', blur: 'blur', dblur: 'dblur',
    chroma: 'chroma', twirl: 'twirl', leak: 'leak', brightness: 'brightness' };

  /** anims: [{slot, preset}] in stacking order. Returns expression string or '' if nothing contributes. */
  function genExpr(target, anims) {
    var key = FORMULA_KEY[target];
    var mode = COMBINE[target];
    var used = anims.filter(function (x) { return x.preset[key]; });
    if (!used.length) return '';
    var lines = [HEAD];
    if (mode === 'addX') lines.push('var r=[value,0];');
    else if (mode === 'addY') lines.push('var r=[0,value];');
    else lines.push('var r=value;');
    used.forEach(function (x) {
      var f = x.preset[key];
      var body = contribPrelude(x.slot, x.preset) + ' var d=(' + f + ');';
      if (mode === 'add2' || mode === 'addX' || mode === 'addY') {
        body += ' r=r.slice(0); r[0]+=d[0]; r[1]+=d[1];';
      } else if (mode === 'mul2') {
        body += ' var mx=(d instanceof Array)?d[0]:d, my=(d instanceof Array)?d[1]:d; r=r.slice(0); r[0]*=mx; r[1]*=my;';
      } else if (mode === 'mul1') {
        body += ' r*=d;';
      } else { // add1 / add1pos
        body += ' r+=d;';
      }
      lines.push('// ' + P.SLOTS[x.slot].label + ' | ' + x.preset.name);
      lines.push('(function(){ ' + body + ' })();');
    });
    if (mode === 'addX') lines.push('r[0]');
    else if (mode === 'addY') lines.push('r[1]');
    else if (mode === 'add1pos') lines.push('Math.max(0, r)');
    else lines.push('r');
    return lines.join('\n');
  }

  // Linear Wipe: completion = max of contributors; angle/feather follow the strongest contributor.
  function genWipe(anims, which) {
    var used = anims.filter(function (x) { return x.preset.wipe; });
    if (!used.length) return '';
    var lines = [HEAD, 'var best=-1, bc=0, ba=value, bf=0;'];
    used.forEach(function (x) {
      lines.push('(function(){ ' + contribPrelude(x.slot, x.preset) +
        ' var w=(' + x.preset.wipe + '); if(w>best){best=w; bc=w; ba=(' + (x.preset.wipeAngle || 'value') + '); bf=(' + (x.preset.wipeFeather || '0') + ');} })();');
    });
    if (which === 'completion') lines.push('Math.max(0, Math.min(100, bc))');
    else if (which === 'angle') lines.push('ba');
    else lines.push('Math.max(0, bf)');
    return lines.join('\n');
  }

  // One value from several contributors, as a statement block that ends with `var <name>=...;`
  // (no header): add-combined for main channels, last contributor wins for companions.
  function genVar(key, anims, name, neutral) {
    var used = anims.filter(function (x) { return x.preset[key] !== undefined; });
    var lines = ['var ' + name + '=' + neutral + ';'];
    var mode = COMBINE[key] ? 'add' : 'last';
    used.forEach(function (x) {
      lines.push(name + '=(function(){ ' + contribPrelude(x.slot, x.preset) + ' var d=(' + x.preset[key] + '); return ' +
        (mode === 'add' ? name + '+d' : 'd') + '; })();');
    });
    return lines.join('\n');
  }
  function anyKey(anims, key) { return anims.some(function (x) { return x.preset[key] !== undefined; }); }

  // EffectCraft popups are 1-based, like After Effects'. Screen / Add in 4-Color Gradient's list.
  var LEAK_BLEND = { 0: 5, 1: 3, 2: 6, screen: 5, add: 3, overlay: 6 };
  var FX_TWIRL = 'CornFeed | Twirl', FX_CHROMA = 'CornFeed | Chroma', FX_LEAK = 'CornFeed | Light Leak', FX_BRIGHT = 'CornFeed | Brightness';

  /** Twirl, chroma split, light leak and brightness effects (shared by layers and transition layers). */
  function extraFxOps(anims, ops, layer) {
    var has = function (n) { return layer ? hasEffect(layer, n) : false; };
    if (anyKey(anims, 'twirl')) {
      ops.push({ op: 'ensureEffect', name: FX_TWIRL, matchName: 'ADBE Twirl', params: [] });
      ops.push({ op: 'setExpr', fx: FX_TWIRL, m: 'ADBE Twirl-0001', i: 1, expr: HEAD + genVar('twirl', anims, 'tw', 0) + '\ntw' });
      ops.push({ op: 'setExpr', fx: FX_TWIRL, m: 'ADBE Twirl-0002', i: 2, expr: HEAD + genVar('twirlRadius', anims, 'tr', 50) + '\nMath.max(0, Math.min(100, tr))' });
    } else if (has(FX_TWIRL)) ops.push({ op: 'removeEffect', name: FX_TWIRL });
    if (anyKey(anims, 'chroma')) {
      // 3D Glasses on its own layer, Balanced Colored Red Blue: red one way, green+blue the other
      var pre = HEAD + genVar('chroma', anims, 'cr', 0) + '\n' + genVar('chromaAngle', anims, 'ca', 0) + '\n' + genVar('chromaMode', anims, 'cm', 0) + '\ncr=Math.max(0,cr);\n';
      ops.push({ op: 'ensureEffect', name: FX_CHROMA, matchName: 'ADBE 3D Glasses2', params: [
        { m: 'ADBE 3D Glasses2-0007', i: 7, v: 1 }, { m: 'ADBE 3D Glasses2-0009', i: 9, v: 6 }, { m: 'ADBE 3D Glasses2-0010', i: 10, v: 0 }] });
      ops.push({ op: 'setExpr', fx: FX_CHROMA, m: 'ADBE 3D Glasses2-0005', i: 5, expr: pre + 'cm>=0.5 ? cr*1.4 : 2*cr*Math.cos(ca*Math.PI/180)' });
      ops.push({ op: 'setExpr', fx: FX_CHROMA, m: 'ADBE 3D Glasses2-0006', i: 6, expr: pre + 'cm>=0.5 ? 0 : -2*cr*Math.sin(ca*Math.PI/180)' });
    } else if (has(FX_CHROMA)) ops.push({ op: 'removeEffect', name: FX_CHROMA });
    var leakers = anims.filter(function (x) { return x.preset.leak !== undefined; });
    if (leakers.length) {
      var x = leakers[0], st = x.preset.leakStyle || {};
      var col = function (c, d) { c = c || d; return [Number(c[0]), Number(c[1]), Number(c[2]), 1]; };
      var num = function (v, d) { return (v === undefined || v === null) ? String(d) : (typeof v === 'number' ? String(v) : '(function(){ ' + contribPrelude(x.slot, x.preset) + ' return (' + v + '); })()'); };
      var geo = HEAD + 'var d=(' + num(st.direction, 30) + ')*Math.PI/180, w=thisLayer.width, hh=thisLayer.height, sp=' + num(st.speed, 1) + ', sd=' + num(st.seed, 0) + ';\n' +
        'var ex=w/2-Math.cos(d)*w*0.55, ey=hh/2-Math.sin(d)*hh*0.55, qx=-Math.sin(d), qy=Math.cos(d), fx2=w/2+Math.cos(d)*w*0.6, fy2=hh/2+Math.sin(d)*hh*0.6;\n' +
        'var dr=Math.sin(time*sp*0.35+sd)*0.18;\n';
      var pts = ['[ex+qx*w*(0.22+dr), ey+qy*hh*(0.22+dr)]', '[ex-qx*w*(0.25-dr), ey-qy*hh*(0.25-dr)]', '[fx2+qx*w*0.45, fy2+qy*hh*0.45]', '[fx2-qx*w*0.45, fy2-qy*hh*0.45]'];
      var params = [{ m: 'ADBE 4ColorGradient-0002', i: 2, v: 600 }, { m: 'ADBE 4ColorGradient-0005', i: 5, v: LEAK_BLEND[st.mode === undefined ? 0 : st.mode] || 5 },
        { m: 'color1', g: [1, 2], v: col(st.color1, [1, 0.45, 0.1]) }, { m: 'color2', g: [1, 4], v: col(st.color2, [1, 0.15, 0.35]) },
        { m: 'color3', g: [1, 6], v: [0, 0, 0, 1] }, { m: 'color4', g: [1, 8], v: [0, 0, 0, 1] }];
      ops.push({ op: 'ensureEffect', name: FX_LEAK, matchName: 'ADBE 4ColorGradient', params: params });
      for (var pi = 0; pi < 4; pi++) ops.push({ op: 'setExpr', fx: FX_LEAK, m: 'point' + (pi + 1), g: [1, pi * 2 + 1], expr: geo + pts[pi] });
      ops.push({ op: 'setExpr', fx: FX_LEAK, m: 'ADBE 4ColorGradient-0004', i: 4, expr: HEAD + genVar('leak', anims, 'lk', 0) + '\nMath.max(0, Math.min(100, lk))' });
    } else if (has(FX_LEAK)) ops.push({ op: 'removeEffect', name: FX_LEAK });
    if (anyKey(anims, 'brightness')) {
      ops.push({ op: 'ensureEffect', name: FX_BRIGHT, matchName: 'ADBE Brightness & Contrast 2', params: [{ m: 'ADBE Brightness & Contrast 2-0003', i: 3, v: 1 }] });
      ops.push({ op: 'setExpr', fx: FX_BRIGHT, m: 'ADBE Brightness & Contrast 2-0001', i: 1, expr: HEAD + genVar('brightness', anims, 'br', 0) + '\nMath.max(-150, Math.min(150, br*0.6))' });
    } else if (has(FX_BRIGHT)) ops.push({ op: 'removeEffect', name: FX_BRIGHT });
  }

  // ---------- layer state ----------
  /** effects: [{name, matchName, value}] -> { slot: {preset, values:{key:val}, effectNames:[...]} } */
  function parseState(effects, textAnimators) {
    var state = {};
    (effects || []).forEach(function (fx) {
      var parts = String(fx.name).split(' | ');
      if (parts.length !== 3) return;
      var slot = P.slotFromLabel(parts[0]);
      if (!slot) return;
      var preset = P.bySlotName(slot, parts[1]);
      if (!preset) return;
      var st = state[slot] = state[slot] || { preset: preset, values: {}, effectNames: [], legacy: null };
      if (st.preset !== preset) return; // stale duplicate, ignored
      st.effectNames.push(fx.name);
      if (TIMED[slot] && (parts[2] === 'Duration' || parts[2] === 'Delay')) {
        // v0.1 (Atomation Composer) stored timing in controls; remember it so we can upgrade to markers
        st.legacy = st.legacy || { names: [] };
        st.legacy[parts[2] === 'Duration' ? 'duration' : 'delay'] = fx.value;
        st.legacy.names.push(fx.name);
        return;
      }
      var ctl = P.controlsFor(preset, slot);
      for (var i = 0; i < ctl.length; i++) if (ctl[i].name === parts[2]) st.values[ctl[i].key] = fx.value;
    });
    (textAnimators || []).forEach(function (name) {
      var parts = String(name).split(' | ');
      if (parts.length !== 2) return;
      var slot = P.slotFromLabel(parts[0]);
      if (slot && state[slot]) state[slot].animator = name;
      else if (slot) {
        var preset = P.bySlotName(slot, parts[1]);
        if (preset) state[slot] = { preset: preset, values: {}, effectNames: [], animator: name, legacy: null };
      }
    });
    return state;
  }

  var SLOT_ORDER = ['in', 'out', 'loop', 'textIn', 'textOut'];

  function stateToAnims(state) {
    var out = [];
    SLOT_ORDER.forEach(function (s) { if (state[s]) out.push({ slot: s, preset: state[s].preset }); });
    return out;
  }

  function controlOps(slot, preset, keep) {
    return P.controlsFor(preset, slot).map(function (c) {
      var v = (keep && keep[c.key] !== undefined) ? keep[c.key] : c.def;
      return { op: 'addControl', name: P.effectName(slot, preset, c), type: c.type, value: v, items: c.items || null };
    });
  }

  var FX_BLUR = 'CornFeed | Blur';
  var FX_WIPE = 'CornFeed | Wipe';
  var LEGACY_FX = ['Corn Feed | Blur', 'Corn Feed | Wipe', 'Atomation | Blur', 'Atomation | Wipe'];
  var MARKER = { in: P.MARKER_IN, textIn: P.MARKER_IN, out: P.MARKER_OUT, textOut: P.MARKER_OUT };
  var SIDE = { in: 'in', textIn: 'in', out: 'out', textOut: 'out' };

  function hasEffect(layer, name) {
    return (layer.effects || []).some(function (e) { return e.name === name; });
  }
  function markerTime(layer, side) {
    var m = layer.markers || {};
    return (m[side] === undefined) ? null : m[side];
  }

  function textAnimatorOp(slot, preset) {
    var name = P.SLOTS[slot].label + ' | ' + preset.name;
    var isIn = slot === 'textIn';
    var pre = HEAD + contribPrelude(slot, preset) + '\n';
    var sel = [{ m: 'ADBE Text Range Type2', v: preset.basedOn || 1 }];
    if (preset.mode === 'start') {
      sel.push({ m: 'ADBE Text Range Shape', v: 1 });
      if (isIn) { sel.push({ m: 'ADBE Text Percent Start', e: pre + '100*(1-a)' }); sel.push({ m: 'ADBE Text Percent End', v: 100 }); }
      else { sel.push({ m: 'ADBE Text Percent Start', v: 0 }); sel.push({ m: 'ADBE Text Percent End', e: pre + '100*a' }); }
    } else if (preset.mode === 'amount') {
      sel.push({ m: 'ADBE Text Range Shape', v: 1 });
      sel.push({ m: 'ADBE Text Selector Max Amount', e: pre + 'a*100' });
    } else { // offset sweep
      sel.push({ m: 'ADBE Text Range Shape', v: isIn ? 2 : 3 });
      sel.push({ m: 'ADBE Text Percent Offset', e: pre + (isIn ? '-100 + 200*(1-a)' : '-100 + 200*a') });
    }
    var props = preset.props.map(function (p) {
      var o = { m: p.m };
      if (p.f) o.e = pre + '(' + p.f + ')';
      else o.v = p.v;
      return o;
    });
    return { op: 'addTextAnimator', name: name, props: props, selector: sel };
  }

  /**
   * Build the operations needed to apply `change` to a layer.
   * layer: {isText, positionSeparated, effects:[{name,value}], textAnimators:[names]}
   * change: {slot, presetId} | {slot, remove:true} | {refresh:true}
   */
  function buildLayerPlan(layer, change) {
    var state = parseState(layer.effects, layer.textAnimators);
    var ops = [];
    var warnings = [];
    var markerOps = {};   // side -> op, so a side is only touched once

    // v0.1 layers kept timing in Duration/Delay controls: move that timing into markers once.
    Object.keys(state).forEach(function (slot) {
      var st = state[slot];
      if (!st.legacy || slot === change.slot) return;
      st.legacy.names.forEach(function (n) { ops.push({ op: 'removeEffect', name: n }); });
      var side = SIDE[slot];
      if (side && markerTime(layer, side) === null && !markerOps[side] && typeof st.legacy.duration === 'number') {
        markerOps[side] = { op: 'ensureMarker', name: MARKER[slot], side: side, duration: st.legacy.duration };
      }
    });

    if (change.slot) {
      var old = state[change.slot];
      var keep = null;
      var legacyDuration = null;
      if (old) {
        if (change.presetId && P.byId(change.presetId) === old.preset && !change.reset) keep = old.values;
        if (old.legacy && typeof old.legacy.duration === 'number') legacyDuration = old.legacy.duration;
        old.effectNames.forEach(function (n) { ops.push({ op: 'removeEffect', name: n }); });
        if (old.animator) ops.push({ op: 'removeTextAnimator', name: old.animator });
        delete state[change.slot];
      }
      var side0 = SIDE[change.slot];
      if (change.remove) {
        // drop the marker only when nothing else on this side still uses it
        var partner = change.slot === 'in' ? 'textIn' : change.slot === 'textIn' ? 'in' : change.slot === 'out' ? 'textOut' : change.slot === 'textOut' ? 'out' : null;
        if (side0 && !(partner && state[partner]) && markerTime(layer, side0) !== null && !change.keepMarker) {
          markerOps[side0] = { op: 'removeMarker', name: MARKER[change.slot], side: side0 };
        }
      } else {
        var preset = P.byId(change.presetId);
        if (!preset) throw new Error('Unknown preset ' + change.presetId);
        if (preset.slots.indexOf(change.slot) < 0) throw new Error('"' + preset.name + '" cannot be used as ' + P.SLOTS[change.slot].label + '.');
        if (preset.type === 'text' && !layer.isText) {
          warnings.push(layer.name ? layer.name + ': "' + preset.name + '" only works on text layers.' : '"' + preset.name + '" only works on text layers.');
          return { ops: [], warnings: warnings, skipped: true };
        }
        state[change.slot] = { preset: preset, values: keep || {}, effectNames: [] };
        controlOps(change.slot, preset, keep).forEach(function (o) { ops.push(o); });
        if (preset.type === 'text') ops.push(textAnimatorOp(change.slot, preset));
        // Replacing keeps an existing marker (and therefore the user's timing). Otherwise place one.
        if (side0 && markerTime(layer, side0) === null) {
          markerOps[side0] = { op: 'ensureMarker', name: MARKER[change.slot], side: side0, duration: legacyDuration !== null ? legacyDuration : (preset.dur || 0.6) };
        }
      }
    }
    Object.keys(markerOps).forEach(function (k) { ops.push(markerOps[k]); });
    var anims = stateToAnims(state).filter(function (x) { return x.preset.type === 'layer'; });

    // transform expressions (empty string = clear ours; the host never touches expressions it didn't write)
    if (layer.positionSeparated) {
      ops.push({ op: 'setExpr', target: 'positionX', expr: genExpr('positionX', anims) });
      ops.push({ op: 'setExpr', target: 'positionY', expr: genExpr('positionY', anims) });
    } else {
      ops.push({ op: 'setExpr', target: 'position', expr: genExpr('position', anims) });
    }
    ['scale', 'rotation', 'opacity'].forEach(function (t) {
      ops.push({ op: 'setExpr', target: t, expr: genExpr(t, anims) });
    });

    LEGACY_FX.forEach(function (n) { if (hasEffect(layer, n)) ops.push({ op: 'removeEffect', name: n }); });
    var blur = genExpr('blur', anims);
    if (blur) {
      ops.push({ op: 'ensureEffect', name: FX_BLUR, matchName: 'ADBE Gaussian Blur 2', params: [{ m: 'ADBE Gaussian Blur 2-0003', i: 3, v: 0 }] });
      ops.push({ op: 'setExpr', fx: FX_BLUR, m: 'ADBE Gaussian Blur 2-0001', i: 1, expr: blur });
    } else if (hasEffect(layer, FX_BLUR)) {
      ops.push({ op: 'removeEffect', name: FX_BLUR });
    }
    var wipe = genWipe(anims, 'completion');
    if (wipe) {
      ops.push({ op: 'ensureEffect', name: FX_WIPE, matchName: 'ADBE Linear Wipe', params: [] });
      ops.push({ op: 'setExpr', fx: FX_WIPE, m: 'ADBE Linear Wipe-0001', i: 1, expr: wipe });
      ops.push({ op: 'setExpr', fx: FX_WIPE, m: 'ADBE Linear Wipe-0002', i: 2, expr: genWipe(anims, 'angle') });
      ops.push({ op: 'setExpr', fx: FX_WIPE, m: 'ADBE Linear Wipe-0003', i: 3, expr: genWipe(anims, 'feather') });
    } else if (hasEffect(layer, FX_WIPE)) {
      ops.push({ op: 'removeEffect', name: FX_WIPE });
    }
    extraFxOps(anims, ops, layer);
    return { ops: ops, warnings: warnings, state: state };
  }

  /** Durations derived from markers (null = marker missing). */
  function timing(layer) {
    var mi = markerTime(layer, 'in'), mo = markerTime(layer, 'out');
    return {
      inDuration: mi === null ? null : mi - layer.inPoint,
      outDuration: mo === null ? null : layer.outPoint - mo,
      overlap: mi !== null && mo !== null && mi > mo
    };
  }

  /** New transition layer at the playhead. */
  function buildTransitionPlan(presetId, opts) {
    var preset = P.byId(presetId);
    if (!preset || preset.type !== 'transition') throw new Error('Unknown transition ' + presetId);
    opts = opts || {};
    var slot = 'transition';
    var anims = [{ slot: slot, preset: preset }];
    var ops = controlOps(slot, preset, null);
    var TF = 'CornFeed | Transform';
    if (preset.tile) {
      ops.push({ op: 'ensureEffect', name: 'CornFeed | Tile', matchName: 'ADBE Tile', params: [
        { m: 'ADBE Tile-0004', i: 4, v: 300 }, { m: 'ADBE Tile-0005', i: 5, v: 300 }, { m: 'ADBE Tile-0006', i: 6, v: 1 }] });
    }
    if (preset.position || preset.scale || preset.rotation) {
      ops.push({ op: 'ensureEffect', name: TF, matchName: 'ADBE Geometry2', params: [
        { m: 'ADBE Geometry2-0009', i: 10, v: 0 }, { m: 'ADBE Geometry2-0010', i: 11, v: opts.shutter || 180 }] });
      if (preset.position) ops.push({ op: 'setExpr', fx: TF, m: 'ADBE Geometry2-0002', i: 2, expr: genExpr('position', anims) });
      if (preset.scale) {
        var sc = genExpr('scale1', anims);
        ops.push({ op: 'setExpr', fx: TF, m: 'ADBE Geometry2-0003', i: 4, expr: sc });
        ops.push({ op: 'setExpr', fx: TF, m: 'ADBE Geometry2-0004', i: 5, expr: sc });
      }
      if (preset.rotation) ops.push({ op: 'setExpr', fx: TF, m: 'ADBE Geometry2-0007', i: 8, expr: genExpr('rotation', anims) });
    }
    if (preset.dblur) {
      ops.push({ op: 'ensureEffect', name: 'CornFeed | Motion Blur', matchName: 'ADBE Motion Blur', params: [{ m: 'ADBE Motion Blur-0001', i: 1, v: Number(preset.dblurAngle) || 0 }] });
      ops.push({ op: 'setExpr', fx: 'CornFeed | Motion Blur', m: 'ADBE Motion Blur-0002', i: 2, expr: genExpr('dblur', anims) });
    }
    if (preset.blur) {
      ops.push({ op: 'ensureEffect', name: FX_BLUR, matchName: 'ADBE Gaussian Blur 2', params: [{ m: 'ADBE Gaussian Blur 2-0003', i: 3, v: 1 }] });
      ops.push({ op: 'setExpr', fx: FX_BLUR, m: 'ADBE Gaussian Blur 2-0001', i: 1, expr: genExpr('blur', anims) });
    }
    extraFxOps(anims, ops, null);
    if (preset.opacity) {
      // solid-based (flash / dip): layer opacity is 0..100
      ops.push({ op: 'setExpr', target: 'opacity', expr: genExpr('opacity', anims) });
    }
    return {
      name: 'Transition | ' + preset.name,
      duration: opts.duration || preset.dur || 0.6,
      solid: preset.solid || null,
      adjustment: !preset.solid,
      ops: ops
    };
  }

  return {
    HEADER: HEADER, LEGACY_HEADERS: LEGACY_HEADERS, EASE_SRC: EASE_SRC, AE_SRC: AE_SRC, timing: timing,
    genExpr: genExpr, genWipe: genWipe, parseState: parseState, stateToAnims: stateToAnims,
    buildLayerPlan: buildLayerPlan, buildTransitionPlan: buildTransitionPlan, textAnimatorOp: textAnimatorOp,
    FX_BLUR: FX_BLUR, FX_WIPE: FX_WIPE
  };
});
