/* CornFeed - animation preset registry.
 *
 * Presets are NOT defined here. They come from pack manifests (see CORN_FEED_PACK_FORMAT.md) and are
 * registered at runtime through fromManifest()/register(). This module only knows the engine vocabulary:
 * slots, easings, control types and how applied controls are named on a layer.
 *
 * Formula strings are plain JS evaluated in BOTH the After Effects expression engine and the panel
 * (live previews). Variables: a, dir, t, k, s, h, c, cw, ch, nz(x), Math.*  (see ADDING_ANIMATION_PRESETS.md)
 */
(function (root, factory) {
  var m = factory();
  root.CF = root.CF || {};
  root.CF.presets = m;
  if (typeof module === 'object' && module.exports) module.exports = m;
})(typeof window !== 'undefined' ? window : this, function () {
  'use strict';

  var EASE_KEYS = ['linear', 'sine', 'cubic', 'quint', 'expo', 'back', 'elastic', 'bounce'];
  var EASINGS = ['Linear', 'Ease Out Sine', 'Ease Out Cubic', 'Ease Out Quint', 'Ease Out Expo', 'Back (overshoot)', 'Elastic', 'Bounce'];

  // Internal slots. Text animations use their own slots so a text layer can carry In + Text In together.
  var SLOTS = {
    in: { label: 'In', kind: 'layer', marker: 'CF IN' },
    out: { label: 'Out', kind: 'layer', marker: 'CF OUT' },
    loop: { label: 'Loop', kind: 'layer' },
    textIn: { label: 'Text In', kind: 'text', marker: 'CF IN' },
    textOut: { label: 'Text Out', kind: 'text', marker: 'CF OUT' },
    transition: { label: 'Transition', kind: 'transition' }
  };
  var MARKER_IN = 'CF IN', MARKER_OUT = 'CF OUT';

  var FORMULA_KEYS = ['position', 'scale', 'rotation', 'opacity', 'blur', 'wipe', 'wipeAngle', 'wipeFeather', 'dblur', 'dblurAngle',
    'chroma', 'chromaAngle', 'chromaMode', 'twirl', 'twirlRadius', 'leak', 'brightness'];
  var BASED_ON = { characters: 1, 'characters-no-spaces': 2, words: 3, lines: 4 };
  var CONTROL_TYPES = { slider: 1, checkbox: 1, dropdown: 1, angle: 1 };

  var ALL = [];
  var BY_ID = {};

  function easeIndex(e, fallback) {
    if (typeof e === 'number') return Math.max(1, Math.min(8, Math.round(e)));
    var i = EASE_KEYS.indexOf(String(e || '').toLowerCase());
    return i >= 0 ? i + 1 : (fallback || 3);
  }

  function internalControl(c) {
    var o = { key: c.key, name: c.name || c.key, type: c.type || 'slider' };
    if (o.type === 'checkbox') o.def = c.default ? 1 : 0;
    else if (o.type === 'dropdown') {
      o.items = (c.options || []).map(String);
      var d = c.default;
      o.def = typeof d === 'number' ? d : Math.max(1, o.items.indexOf(String(d)) + 1);
    } else {
      o.def = typeof c.default === 'number' ? c.default : 0;
      o.min = typeof c.min === 'number' ? c.min : -100000;
      o.max = typeof c.max === 'number' ? c.max : 100000;
      o.step = typeof c.step === 'number' ? c.step : 1;
    }
    return o;
  }

  /** Manifest item -> internal preset (animation / text-animation / transition). */
  function fromManifest(item, pack) {
    var p = {
      id: pack.id + '/' + item.id, itemId: item.id, packId: pack.id, packName: pack.name,
      name: item.name, group: item.categoryName || item.category || 'Other', tags: item.tags || [],
      dur: typeof item.duration === 'number' ? item.duration : 0.6,
      ease: easeIndex(item.easing, 3),
      controls: (item.controls || []).map(internalControl),
      previewFile: item.previewPath || null
    };
    if (item.type === 'animation') {
      p.type = 'layer';
      p.slots = (item.slots || ['in', 'out']).filter(function (s) { return s === 'in' || s === 'out' || s === 'loop'; });
      FORMULA_KEYS.forEach(function (k) { if (item.formulas && item.formulas[k] !== undefined) p[k] = String(item.formulas[k]); });
      if (item.leak) p.leakStyle = item.leak;
    } else if (item.type === 'text-animation') {
      p.type = 'text';
      p.slots = (item.slots || ['in', 'out']).map(function (s) { return s === 'in' ? 'textIn' : (s === 'out' ? 'textOut' : null); }).filter(Boolean);
      p.mode = item.mode || 'offset';
      p.basedOn = BASED_ON[item.basedOn] || 1;
      p.props = (item.props || []).map(function (x) { var o = { m: x.property }; if (x.formula !== undefined) o.f = String(x.formula); else o.v = x.value; return o; });
    } else if (item.type === 'transition') {
      p.type = 'transition';
      p.slots = ['transition'];
      p.tile = !!item.motionTile;
      p.solid = item.solid || null;
      FORMULA_KEYS.forEach(function (k) { if (item.formulas && item.formulas[k] !== undefined) p[k] = String(item.formulas[k]); });
      if (item.leak) p.leakStyle = item.leak;
    } else {
      return null;
    }
    return p;
  }

  function clear() { ALL.length = 0; BY_ID = {}; }
  function register(preset) {
    if (!preset || BY_ID[preset.id]) return false;
    ALL.push(preset);
    BY_ID[preset.id] = preset;
    return true;
  }

  function byId(id) {
    if (BY_ID[id]) return BY_ID[id];
    // tolerate bare item ids (first match) for convenience in tests and legacy data
    for (var i = 0; i < ALL.length; i++) if (ALL[i].itemId === id) return ALL[i];
    return null;
  }
  // Applied controls are named "<Slot label> | <Preset name> | <Control name>"; look presets up by slot + name.
  function bySlotName(slot, name) {
    for (var i = 0; i < ALL.length; i++) if (ALL[i].name === name && ALL[i].slots.indexOf(slot) >= 0) return ALL[i];
    return null;
  }
  function slotFromLabel(label) {
    for (var k in SLOTS) if (SLOTS[k].label === label) return k;
    return null;
  }
  function forSlot(slot) { return ALL.filter(function (p) { return p.slots.indexOf(slot) >= 0; }); }

  // Controls that live on the layer. Timing is NOT a control: it comes from the CF IN / CF OUT markers.
  function controlsFor(preset, slot) {
    var list = [];
    if (slot !== 'loop') list.push({ key: 'easing', name: 'Easing', type: 'dropdown', items: EASINGS, def: preset.ease || 3 });
    return list.concat(preset.controls || []);
  }

  function effectName(slot, preset, control) {
    return SLOTS[slot].label + ' | ' + preset.name + ' | ' + control.name;
  }

  return {
    EASINGS: EASINGS, EASE_KEYS: EASE_KEYS, SLOTS: SLOTS, MARKER_IN: MARKER_IN, MARKER_OUT: MARKER_OUT,
    FORMULA_KEYS: FORMULA_KEYS, CONTROL_TYPES: CONTROL_TYPES,
    get all() { return ALL; },
    fromManifest: fromManifest, register: register, clear: clear, easeIndex: easeIndex,
    byId: byId, bySlotName: bySlotName, slotFromLabel: slotFromLabel, forSlot: forSlot,
    controlsFor: controlsFor, effectName: effectName
  };
});
