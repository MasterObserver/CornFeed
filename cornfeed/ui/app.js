/* CornFeed for FilmCraft - panel.
 * Talks only to the local CornFeed service (same origin, token in the URL fragment). Previews are
 * the exact keyframe curves CornFeed writes into FilmCraft, sampled by the service, so what you see
 * on a card is what lands on the clip. No pack content is ever run as code here.
 */
(function () {
  'use strict';

  var TOKEN = (location.hash.match(/t=([0-9a-f]+)/) || [])[1] || '';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  function el(tag, attrs, kids) {
    var e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? '' : v);
    });
    (kids || []).forEach(function (c) { if (c !== null && c !== undefined) e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return e;
  }

  function api(path, body) {
    var opt = { method: body === undefined ? 'GET' : 'POST', headers: { 'X-CornFeed-Token': TOKEN } };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    return fetch('/api/' + path, opt).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: 'bad reply' }; }).then(function (j) {
        if (!r.ok || j.ok === false) throw new Error(j.error || ('HTTP ' + r.status));
        return j.result !== undefined ? j.result : j;
      });
    });
  }
  function q(o) { return Object.keys(o).filter(function (k) { return o[k] !== undefined && o[k] !== null; }).map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(typeof o[k] === 'object' ? JSON.stringify(o[k]) : o[k]); }).join('&'); }

  var toastTimer;
  function toast(msg, err) {
    var t = $('#toast'); t.textContent = msg; t.className = 'toast' + (err ? ' err' : ''); t.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, err ? 6000 : 2600);
  }
  function status(msg) { $('#status').textContent = msg || ''; }
  function fail(e) { toast(e && e.message ? e.message : String(e), true); status(''); }

  var S = {
    catalog: null, filter: 'all', cat: '*', search: '', favorites: [], recent: [], conn: null,
    selection: null, config: {}, tab: 'browse', lib: null, libSel: null, update: null
  };

  // ------------------------------------------------------------------ tabs
  $$('.tabs button').forEach(function (b) {
    b.addEventListener('click', function () { showTab(b.getAttribute('data-tab')); });
    b.addEventListener('keydown', function (e) {
      var tabs = $$('.tabs button'), i = tabs.indexOf(b);
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
        var n = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
        n.focus(); showTab(n.getAttribute('data-tab'));
      }
    });
  });
  function showTab(name) {
    S.tab = name;
    $$('.tabs button').forEach(function (b) { var on = b.getAttribute('data-tab') === name; b.classList.toggle('on', on); b.setAttribute('aria-selected', on); });
    $$('.tab').forEach(function (t) { t.classList.toggle('on', t.id === 'tab-' + name); });
    if (name === 'edit') refreshSelection(true);
    if (name === 'library' && !S.lib) loadLibrary(false);
    if (name === 'tools') renderTools();
    if (name === 'settings') renderSettings();
  }

  // ------------------------------------------------------------------ connection
  function renderConn() {
    var c = S.conn || {}, p = $('#conn');
    p.className = 'pill ' + (c.connected ? (c.live ? 'ok' : 'headless') : 'bad');
    var txt = c.connected ? ((c.live ? 'FilmCraft' : 'Headless') + (c.sequence ? ' · ' + c.sequence : '') + (c.app ? ' (' + c.app + ')' : '')) : 'FilmCraft not connected';
    $('.txt', p).textContent = txt;
    p.title = c.connected ? 'Connected through ' + c.kind : (c.error || 'Open FilmCraft and turn on Settings › AI Integrations › Let AI agents use this window');
  }
  $('#conn').addEventListener('click', function () {
    status('Connecting to FilmCraft…');
    api('connect', {}).then(function (c) { S.conn = c; renderConn(); status(c.connected ? 'Connected.' : (c.error || '')); if (!c.connected) toast(c.error || 'Not connected', true); }).catch(fail);
  });

  // ------------------------------------------------------------------ previews
  var CW = 1920, CH = 1080, previews = {}, playing = null;
  function previewKey(uid, slot, extra) { return uid + '|' + slot + '|' + (extra || ''); }
  function getPreview(uid, slot, opts) {
    opts = opts || {};
    var key = previewKey(uid, slot, JSON.stringify(opts));
    if (!previews[key]) previews[key] = api('preview?' + q({ uid: uid, slot: slot, controls: opts.controls, duration: opts.duration, ease: opts.ease }));
    return previews[key];
  }
  function rr(g, x, y, w, h, r) {
    g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
    g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
  }
  function bg(g, W, H) {
    g.fillStyle = '#141518'; g.fillRect(0, 0, W, H);
    g.strokeStyle = 'rgba(255,255,255,0.045)'; g.lineWidth = 1;
    for (var x = 0; x <= W; x += W / 12) { g.beginPath(); g.moveTo(x + .5, 0); g.lineTo(x + .5, H); g.stroke(); }
    for (var y = 0; y <= H; y += H / 6.75) { g.beginPath(); g.moveTo(0, y + .5); g.lineTo(W, y + .5); g.stroke(); }
  }
  function card(g, s, b) {
    var w = 860 * s, h = 250 * s, gr = g.createLinearGradient(-w / 2, 0, w / 2, 0);
    if (b) { gr.addColorStop(0, '#3dd6d0'); gr.addColorStop(1, '#3d7bd6'); } else { gr.addColorStop(0, '#f4c430'); gr.addColorStop(1, '#ff8a3d'); }
    g.fillStyle = gr; rr(g, -w / 2, -h / 2, w, h, 28 * s); g.fill();
    g.fillStyle = b ? '#06222a' : '#2a1b05';
    g.font = '800 ' + Math.max(6, Math.round(100 * s)) + 'px Inter, "Segoe UI", system-ui, sans-serif';
    g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(b ? 'CLIP B' : 'CORNFEED', 0, 5 * s);
  }
  function rgb(c, a) { return 'rgba(' + Math.round(c[0] * 255) + ',' + Math.round(c[1] * 255) + ',' + Math.round(c[2] * 255) + ',' + a + ')'; }
  // Chroma split: red and blue copies of the card on either side (radial = scaled from the centre)
  function chromaGhosts(g, s, f) {
    var amt = f.chroma || 0;
    if (amt < 0.5) return;
    var w = 860 * s, h = 250 * s, o = amt * s * 2.5;   // exaggerated: small thumbnails hide a few pixels
    g.save();
    g.globalCompositeOperation = 'lighter';
    [[1, 'rgba(255,40,60,0.55)'], [-1, 'rgba(40,140,255,0.55)']].forEach(function (p) {
      g.save();
      if (f.chromaMode >= 0.5) { var k = 1 + p[0] * amt / 450; g.scale(k, k); }
      else { var a = (f.chromaAngle || 0) * Math.PI / 180; g.translate(Math.cos(a) * o * p[0], Math.sin(a) * o * p[0]); }
      g.fillStyle = p[1]; rr(g, -w / 2, -h / 2, w, h, 28 * s); g.fill();
      g.restore();
    });
    g.restore();
  }
  function leakGlow(g, W, H, f, style) {
    var k = (f.leak || 0) / 100;
    if (k > 0.01) {
      var st = style || { color1: [1, 0.45, 0.1], color2: [1, 0.15, 0.35], direction: 30 };
      var a = (st.direction || 0) * Math.PI / 180, R = Math.max(W, H) * 0.9;
      var x = W / 2 - Math.cos(a) * W * 0.5, y = H / 2 - Math.sin(a) * H * 0.5;
      var gr = g.createRadialGradient(x, y, 0, x, y, R);
      gr.addColorStop(0, rgb(st.color1, Math.min(1, k * 0.95)));
      gr.addColorStop(0.45, rgb(st.color2, k * 0.55));
      gr.addColorStop(1, rgb(st.color2, 0));
      g.save(); g.globalCompositeOperation = 'screen'; g.fillStyle = gr; g.fillRect(0, 0, W, H); g.restore();
    }
    if (f.bright > 0.5) {
      g.save(); g.globalCompositeOperation = 'lighter'; g.fillStyle = 'rgba(255,255,255,' + Math.min(0.8, f.bright / 125) + ')'; g.fillRect(0, 0, W, H); g.restore();
    }
  }
  function drawFrame(cv, f, which, style) {
    var W = cv.width, H = cv.height, g = cv.getContext('2d'), s = W / CW;
    bg(g, W, H);
    if (!f) return;
    var op = f.op === undefined ? 1 : f.op;
    if (op <= 0.001) return;
    g.save();
    g.globalAlpha = Math.max(0, Math.min(1, op));
    var blur = (f.blur || 0) + (f.dblur || 0) * 0.35;
    if (blur > 0.3 && 'filter' in g) g.filter = 'blur(' + (blur * s).toFixed(2) + 'px)';
    var copies = (f.ox !== undefined || f.oy !== undefined) ? [-1, 0, 1] : [0];
    copies.forEach(function (cx) {
      g.save();
      g.translate(W / 2 + ((f.px || 0) + (f.ox || 0) + cx * CW) * s, H / 2 + ((f.py || 0) + (f.oy || 0)) * s);
      g.rotate(((f.rot || 0) + (f.twirl || 0) * 0.3) * Math.PI / 180);
      g.scale(f.sx === undefined ? 1 : f.sx, f.sy === undefined ? 1 : f.sy);
      if (f.wipe > 0) {
        var R = 2400 * s, a = ((f.wipeAngle === undefined ? 90 : f.wipeAngle) - 90) * Math.PI / 180;
        g.rotate(a); g.beginPath(); g.rect(-R / 2 + (f.wipe / 100) * R, -R, R * 2, R * 2); g.clip(); g.rotate(-a);
      }
      chromaGhosts(g, s, f);
      card(g, s, which === 'b');
      g.restore();
    });
    g.restore();
    leakGlow(g, W, H, f, style);
  }
  function stillFrame(p) {
    if (!p || !p.frames || !p.frames.length) return null;
    var i = Math.min(p.frames.length - 1, Math.round((p.still || 0.5) * p.fps));
    return { f: p.frames[i], which: p.which ? p.which[i] : 'a' };
  }
  function play(cv, p) {
    stop();
    var start = performance.now(), n = p.frames.length;
    var token = { on: true };
    playing = token;
    (function tick(now) {
      if (!token.on) return;
      var i = Math.floor(((now - start) / 1000) * p.fps) % (n + Math.round(p.fps * 0.35));
      if (i >= n) i = n - 1;
      drawFrame(cv, p.frames[i], p.which ? p.which[i] : 'a', p.leak);
      requestAnimationFrame(tick);
    })(start);
  }
  function stop() { if (playing) playing.on = false; playing = null; }

  // ------------------------------------------------------------------ browse
  function loadCatalog() {
    return api('catalog').then(function (c) {
      S.catalog = c; S.favorites = c.favorites || []; S.recent = c.recent || [];
      renderSide(); renderGrid();
    });
  }
  var MEDIA_TYPES = { audio: 1, video: 1, image: 1, sequence: 1, mogrt: 1, aegraphic: 1, 'ae-comp': 1, ectemplate: 1, ecproj: 1, lottie: 1, fcgt: 1, prfpset: 1 };
  function itemSlots(it) {
    if (it.type === 'transition') return ['cut'];
    if (MEDIA_TYPES[it.type]) return ['add'];
    return it.slots || [];
  }
  function matches(it) {
    var f = S.filter;
    if (f === 'transition' && it.type !== 'transition') return false;
    if ((f === 'in' || f === 'out' || f === 'loop') && (it.slots || []).indexOf(f) < 0) return false;
    if (S.cat === '*fav' && S.favorites.indexOf(it.uid) < 0) return false;
    if (S.cat === '*recent' && S.recent.indexOf(it.uid) < 0) return false;
    if (S.cat.indexOf('pack:') === 0 && it.pack !== S.cat.slice(5)) return false;
    if (S.cat.indexOf('cat:') === 0 && (it.pack + '/' + it.category) !== S.cat.slice(4)) return false;
    if (S.search) {
      var hay = (it.name + ' ' + it.category + ' ' + (it.tags || []).join(' ') + ' ' + it.pack).toLowerCase();
      if (!S.search.split(/\s+/).every(function (w) { return hay.indexOf(w) >= 0; })) return false;
    }
    return true;
  }
  function renderSide() {
    var side = $('#side'); side.innerHTML = '';
    var items = S.catalog.items;
    function btn(id, label, n) {
      return el('button', { class: S.cat === id ? 'on' : '', type: 'button', onclick: function () { S.cat = id; renderSide(); renderGrid(); } },
        [el('span', { text: label }), el('span', { class: 'n', text: String(n) })]);
    }
    side.appendChild(btn('*', 'All', items.length));
    side.appendChild(btn('*fav', '★ Favorites', S.favorites.length));
    side.appendChild(btn('*recent', 'Recent', S.recent.length));
    S.catalog.packs.forEach(function (p) {
      side.appendChild(el('h3', { text: p.name }));
      p.categories.forEach(function (c) {
        var n = items.filter(function (i) { return i.pack === p.id && i.category === c.id; }).length;
        if (n) side.appendChild(btn('cat:' + p.id + '/' + c.id, c.name, n));
      });
    });
    side.appendChild(el('h3', { text: 'Yours' }));
    side.appendChild(el('button', { type: 'button', onclick: function () { showTab('library'); } }, [el('span', { text: 'My Library →' }), el('span', { class: 'n', text: '' })]));
  }
  var io = 'IntersectionObserver' in window ? new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { io.unobserve(e.target); e.target._paint && e.target._paint(); } });
  }, { rootMargin: '200px' }) : null;

  function renderGrid() {
    var grid = $('#grid'); grid.innerHTML = '';
    var list = S.catalog.items.filter(matches);
    $('#empty').hidden = list.length > 0;
    $('#empty').textContent = S.cat === '*fav' ? 'No favorites yet. Hover a card and press ☆.' : 'Nothing matches.';
    list.forEach(function (it) { grid.appendChild(cardFor(it)); });
  }
  function defaultSlot(it) {
    if (it.type === 'transition') return 'cut';
    if (MEDIA_TYPES[it.type]) return 'add';
    var sl = it.slots || [];
    if (S.filter === 'in' || S.filter === 'out' || S.filter === 'loop') return S.filter;
    return sl[0];
  }
  function cardFor(it) {
    var cv = el('canvas', { width: 320, height: 180, 'aria-hidden': 'true' });
    var thumb = el('div', { class: 'thumb' }, [cv]);
    var fav = S.favorites.indexOf(it.uid) >= 0;
    var c = el('div', { class: 'card' + (it.supported ? '' : ' disabled'), role: 'listitem' });
    var slotBtns = el('div', { class: 'slots' });
    itemSlots(it).forEach(function (sl) {
      var label = sl === 'cut' ? 'Apply to cut' : sl === 'add' ? 'Add to timeline' : sl.charAt(0).toUpperCase() + sl.slice(1);
      slotBtns.appendChild(el('button', {
        type: 'button', text: label, 'aria-label': label + ': ' + it.name, disabled: !it.supported,
        onclick: function (e) { e.stopPropagation(); applyItem(it, sl); },
        onmouseenter: function () { hoverPlay(it, sl, cv); }, onfocus: function () { hoverPlay(it, sl, cv); }
      }));
    });
    var favBtn = el('button', { class: 'fav' + (fav ? ' on' : ''), type: 'button', text: fav ? '★' : '☆', 'aria-label': (fav ? 'Remove from' : 'Add to') + ' favorites', 'aria-pressed': fav ? 'true' : 'false',
      onclick: function (e) { e.stopPropagation(); toggleFav(it, favBtn); } });
    thumb.appendChild(slotBtns); thumb.appendChild(favBtn);
    if (!it.supported) thumb.appendChild(el('div', { class: 'corner' }, [el('span', { class: 'tag ae', text: 'AE / EffectCraft', title: it.reason || '' })]));
    var sub = it.type === 'transition' ? 'Transition · ' + (it.duration || 0).toFixed(2) + 's' : MEDIA_TYPES[it.type] ? it.type[0].toUpperCase() + it.type.slice(1) : (it.slots || []).map(function (s) { return s[0].toUpperCase() + s.slice(1); }).join(' · ') + (it.xmlSafe ? ' · XML ✓' : '');
    c.appendChild(thumb);
    c.appendChild(el('div', { class: 'meta' }, [el('div', { class: 'name', text: it.name }), el('div', { class: 'sub', text: sub + ' — ' + it.categoryName })]));
    c.tabIndex = 0;
    c.setAttribute('aria-label', it.name + (it.supported ? '. Enter applies ' + defaultSlot(it) : '. ' + it.reason));
    c.addEventListener('mouseenter', function () { hoverPlay(it, defaultSlot(it), cv); });
    c.addEventListener('mouseleave', function () { stop(); paintStill(it, defaultSlot(it), cv); });
    c.addEventListener('dblclick', function () { if (it.supported) applyItem(it, defaultSlot(it)); });
    c.addEventListener('keydown', function (e) { if (e.key === 'Enter' && e.target === c && it.supported) applyItem(it, defaultSlot(it)); });
    c.addEventListener('focus', function () { hoverPlay(it, defaultSlot(it), cv); });
    c.addEventListener('blur', function () { stop(); });
    if (MEDIA_TYPES[it.type] && it.hasPreview) {
      var img = el('img', { alt: '', loading: 'lazy', src: '/api/thumb?' + q({ uid: it.uid, t: TOKEN }) });
      img.onerror = function () { img.remove(); };
      thumb.insertBefore(img, cv.nextSibling);
      drawFrame(cv, null);
      return c;
    }
    if (MEDIA_TYPES[it.type]) { drawFrame(cv, null); return c; }
    cv._paint = function () { paintStill(it, defaultSlot(it), cv); };
    if (io) io.observe(cv); else cv._paint();
    return c;
  }
  function paintStill(it, slot, cv) {
    if (!it.supported || !slot || slot === 'add') { drawFrame(cv, null); return; }
    getPreview(it.uid, slot).then(function (p) { var s = stillFrame(p); drawFrame(cv, s && s.f, s && s.which, p.leak); }).catch(function () { drawFrame(cv, null); });
  }
  function hoverPlay(it, slot, cv) {
    if (!it.supported || !slot || slot === 'add') return;
    getPreview(it.uid, slot).then(function (p) { play(cv, p); }).catch(function () { });
  }
  function toggleFav(it, b) {
    api('favorite', { uid: it.uid }).then(function (r) {
      S.favorites = r.favorites; var on = S.favorites.indexOf(it.uid) >= 0;
      b.classList.toggle('on', on); b.textContent = on ? '★' : '☆'; b.setAttribute('aria-pressed', on ? 'true' : 'false');
      renderSide();
    }).catch(fail);
  }
  function applyItem(it, slot) {
    if (slot === 'add') {
      status('Adding ' + it.name + '…');
      return api('place', { uid: it.uid }).then(function (j) { return pollJob(j.job); }).then(function (r) { toast(r.message || 'Added'); status(''); }).catch(fail);
    }
    if (slot === 'cut') {
      status('Applying ' + it.name + ' to the cut…');
      return api('transition', { uid: it.uid }).then(function (r) {
        toast(it.name + ' on the cut between ' + r.a.name + ' and ' + r.b.name);
        status(''); S.recent = r.recent || S.recent; refreshSelection(false);
      }).catch(fail);
    }
    status('Applying ' + it.name + ' (' + slot + ')…');
    api('apply', { uid: it.uid, slot: slot }).then(function (r) {
      toast(it.name + ' ' + slot + ' → ' + r.clips.length + ' clip' + (r.clips.length === 1 ? '' : 's'));
      status(''); S.recent = r.recent || S.recent; refreshSelection(false);
    }).catch(fail);
  }

  $('#search').addEventListener('input', function (e) { S.search = e.target.value.trim().toLowerCase(); renderGrid(); });
  $$('.seg button[data-filter]').forEach(function (b) {
    b.addEventListener('click', function () {
      S.filter = b.getAttribute('data-filter');
      $$('.seg button[data-filter]').forEach(function (x) { x.classList.toggle('on', x === b); });
      renderGrid();
    });
  });
  $('#cardsize').addEventListener('input', function (e) { document.documentElement.style.setProperty('--card', e.target.value + 'px'); });

  // ------------------------------------------------------------------ edit
  var selTimer = null;
  function refreshSelection(force) {
    return api('selection').then(function (s) {
      var sig = JSON.stringify(s);
      if (!force && sig === S._selSig) return;
      S._selSig = sig; S.selection = s;
      var n = (s.clips || []).filter(function (c) { return c.tracked; }).length;
      $('#edit-count').hidden = !n; $('#edit-count').textContent = n;
      if (S.tab === 'edit' && !S._editing) renderEdit();
    }).catch(function () { });
  }
  function renderEdit() {
    var root = $('#edit'); root.innerHTML = '';
    var s = S.selection;
    if (!s || !s.connected) {
      root.appendChild(el('h2', { text: 'Connect to FilmCraft' }));
      root.appendChild(el('ol', {}, [
        el('li', { text: 'Open FilmCraft.' }),
        el('li', { text: 'Settings › AI Integrations › turn on “Let AI agents use this window”.' }),
        el('li', { text: 'Click the status pill at the top of this panel.' })
      ]));
      root.appendChild(el('p', { class: 'note', text: 'CornFeed signs in with FilmCraft’s challenge handshake; the token never leaves FilmCraft’s data folder. Without the panel, the CF presets in FilmCraft’s Effects panel still work.' }));
      return;
    }
    if (!s.clips.length) {
      root.appendChild(el('h2', { text: 'Select a clip in FilmCraft' }));
      root.appendChild(el('p', { text: 'CornFeed edits the clips selected on the timeline. Pick an In, Out or Loop animation in Browse and it will appear here with its timing and settings.' }));
      return;
    }
    s.clips.forEach(function (clip) {
      root.appendChild(el('h2', {}, [clip.name + ' ', el('span', { class: 'tag', text: clip.track + ' · ' + clip.duration.toFixed(2) + 's' })]));
      var slots = clip.slots || {};
      var any = false;
      ['in', 'out', 'loop'].forEach(function (sl) {
        if (!slots[sl]) return; any = true;
        root.appendChild(slotBox(clip, sl, slots[sl]));
      });
      ['tout', 'tin'].forEach(function (sl) {
        if (!slots[sl]) return; any = true;
        root.appendChild(el('div', { class: 'box slot loop' }, [el('div', { class: 'head' }, [
          el('span', { class: 'tag', text: sl === 'tout' ? 'Cut · out' : 'Cut · in' }), el('span', { class: 'title', text: slots[sl].name + ' (' + slots[sl].duration.toFixed(2) + 's transition)' }),
          el('button', { class: 'btn danger', type: 'button', text: 'Remove', onclick: function () { api('remove', { clip: clip.clip, slot: sl }).then(function () { refreshSelection(true); }).catch(fail); } })
        ])]));
      });
      if (!any) root.appendChild(el('p', { text: 'No CornFeed animation on this clip yet.' }));
      if (any) root.appendChild(el('div', { class: 'row' }, [
        el('button', { class: 'btn', type: 'button', text: 'Re-sync timing', onclick: function () { api('resync', { clip: clip.clip }).then(function () { toast('Re-synced'); refreshSelection(true); }).catch(fail); } }),
        el('button', { class: 'btn', type: 'button', text: 'Detach (keep keyframes)', title: 'Stop CornFeed from managing this clip. The keyframes stay.', onclick: function () { api('detach', { clip: clip.clip }).then(function () { toast('Detached'); refreshSelection(true); }).catch(fail); } }),
        el('button', { class: 'btn danger', type: 'button', text: 'Remove all', onclick: function () { api('remove', { clip: clip.clip }).then(function () { toast('Removed'); refreshSelection(true); }).catch(fail); } })
      ]));
    });
  }
  function slotBox(clip, sl, st) {
    var box = el('div', { class: 'box slot ' + sl });
    var label = { in: 'In', out: 'Out', loop: 'Loop' }[sl];
    box.appendChild(el('div', { class: 'head' }, [
      el('span', { class: 'tag', text: label }), el('span', { class: 'title', text: st.name }),
      el('button', { class: 'btn danger', type: 'button', text: 'Remove', onclick: function () { api('remove', { clip: clip.clip, slot: sl }).then(function () { refreshSelection(true); }).catch(fail); } })
    ]));
    var pending = {};
    var push = debounce(function () {
      S._editing = true;
      api('edit', { clip: clip.clip, slot: sl, changes: pending }).then(function () { pending = {}; status('Updated ' + st.name); })
        .catch(fail).then(function () { S._editing = false; refreshSelection(false); });
    }, 160);
    if (sl !== 'loop') {
      var maxD = Math.max(0.1, clip.duration - 0.05);
      box.appendChild(numRow('Duration (s)', st.duration, 0.03, Math.min(10, maxD), 0.01, function (v) { pending.duration = v; push(); }));
      var sel = el('select', { 'aria-label': 'Easing', onchange: function () { pending.ease = +sel.value; push(); } });
      (S.catalog.easings || []).forEach(function (n, i) { sel.appendChild(el('option', { value: i + 1, text: n, selected: (i + 1) === st.ease })); });
      box.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Easing' }), sel]));
    }
    (st.controls || []).forEach(function (c) {
      var v = st.values[c.key];
      if (c.type === 'checkbox') {
        var cb = el('input', { type: 'checkbox', checked: !!v, 'aria-label': c.name, onchange: function () { pending.controls = pending.controls || {}; pending.controls[c.key] = cb.checked; push(); } });
        box.appendChild(el('div', { class: 'row' }, [el('label', { text: c.name }), cb]));
      } else if (c.type === 'dropdown') {
        var s2 = el('select', { 'aria-label': c.name, onchange: function () { pending.controls = pending.controls || {}; pending.controls[c.key] = +s2.value; push(); } });
        (c.options || []).forEach(function (o, i) { s2.appendChild(el('option', { value: i + 1, text: o, selected: (i + 1) === v })); });
        box.appendChild(el('div', { class: 'row' }, [el('label', { text: c.name }), s2]));
      } else {
        var lo = c.min !== undefined ? c.min : (c.type === 'angle' ? -360 : 0), hi = c.max !== undefined ? c.max : (c.type === 'angle' ? 360 : Math.max(100, (c.default || 0) * 4));
        box.appendChild(numRow(c.name, v, lo, hi, c.step || (hi - lo > 50 ? 1 : 0.01), function (x) { pending.controls = pending.controls || {}; pending.controls[c.key] = x; push(); }));
      }
    });
    return box;
  }
  function numRow(label, value, lo, hi, step, on) {
    var r = el('input', { type: 'range', min: lo, max: hi, step: step, value: value, 'aria-label': label });
    var n = el('input', { type: 'number', class: 'val', min: lo, max: hi, step: step, value: round(value), 'aria-label': label + ' value' });
    r.addEventListener('input', function () { n.value = round(+r.value); on(+r.value); });
    n.addEventListener('change', function () { r.value = n.value; on(+n.value); });
    return el('div', { class: 'row' }, [el('label', { text: label }), r, n]);
  }
  function round(v) { return Math.round(v * 1000) / 1000; }
  function debounce(fn, ms) { var t; return function () { clearTimeout(t); t = setTimeout(fn, ms); }; }

  // ------------------------------------------------------------------ library
  function loadLibrary(rescan) {
    $('#lib-note').textContent = 'Scanning…';
    return api(rescan ? 'library/scan' : 'library', rescan ? {} : undefined).then(function (r) {
      S.lib = r; renderLibrary();
    }).catch(fail);
  }
  function kindTag(k) {
    var map = { 'ae-template': ['Template (.mogrt/.aegraphic)', 'ae'], 'ae-project': ['After Effects', 'ae'], ectemplate: ['EffectCraft template', 'ae'], ecproj: ['EffectCraft', 'ae'],
      lottie: ['Lottie', 'ae'], fcgt: ['FilmCraft template', 'ok'], prfpset: ['Effect presets', ''], fcpresets: ['Effect presets', ''], video: ['Video', ''], image: ['Image', ''], audio: ['Audio', ''] };
    var m = map[k] || [k, ''];
    return el('span', { class: 'tag ' + m[1], text: m[0] });
  }
  function renderLibrary() {
    var r = S.lib, grid = $('#lib-grid'); grid.innerHTML = '';
    var qy = ($('#lib-search').value || '').toLowerCase();
    $('#lib-note').innerHTML = '';
    $('#lib-note').appendChild(document.createTextNode('Folders: ' + r.folders.join(' · ') + (r.effectcraft ? '' : ' — EffectCraft not found: After Effects files and templates need it.')));
    var list = r.items.filter(function (i) { return !qy || (i.name + ' ' + i.category).toLowerCase().indexOf(qy) >= 0; });
    if (!list.length) grid.appendChild(el('div', { class: 'empty', text: r.items.length ? 'Nothing matches.' : 'Your library is empty. Drop .aep, .mogrt, .aegraphic, .ectemplate, Lottie, .fcgt or media files into a library folder and press Rescan.' }));
    list.forEach(function (it) {
      var img = el('img', { alt: '', loading: 'lazy', src: '/api/thumb?' + q({ lib: it.uid, t: TOKEN }) });
      img.onerror = function () { img.remove(); };
      var c = el('div', { class: 'card', role: 'listitem', tabindex: 0, 'aria-label': it.name + ', ' + it.kind,
        onclick: function () { openLib(it.uid); }, onkeydown: function (e) { if (e.key === 'Enter') openLib(it.uid); } }, [
        el('div', { class: 'thumb' }, [img, el('div', { class: 'corner' }, [kindTag(it.kind)])]),
        el('div', { class: 'meta' }, [el('div', { class: 'name', text: it.name }), el('div', { class: 'sub', text: it.category })])
      ]);
      grid.appendChild(c);
    });
  }
  function openLib(uid) {
    var d = $('#lib-detail'); d.hidden = false; d.innerHTML = ''; d.appendChild(el('div', { class: 'progress' }, [el('i')]));
    api('library/item?' + q({ uid: uid })).then(function (it) {
      S.libSel = it; d.innerHTML = '';
      d.appendChild(el('button', { class: 'btn', type: 'button', text: 'Close', onclick: function () { d.hidden = true; } }));
      var media = it.previewVideo ? el('video', { class: 'preview', src: '/api/file?' + q({ lib: uid, what: 'preview', t: TOKEN }), autoplay: true, loop: true, muted: true, playsinline: true })
        : el('img', { class: 'preview', alt: '', src: '/api/thumb?' + q({ lib: uid, t: TOKEN }) });
      d.appendChild(el('h2', { text: it.title || it.name }));
      d.appendChild(media);
      d.appendChild(el('div', { class: 'row' }, [kindTag(it.kind), el('span', { class: 'note', text: it.size > 1048576 ? (it.size / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(it.size / 1024)) + ' KB' })]));
      if (it.error) d.appendChild(el('p', { class: 'note', text: it.error }));
      if (it.template && it.template.fields && it.template.fields.length) {
        d.appendChild(el('h4', { text: 'Editable fields in the template' }));
        d.appendChild(el('ul', {}, it.template.fields.slice(0, 20).map(function (f) { return el('li', { text: f.label + (f.value !== null && f.value !== undefined && f.value !== '' ? ': ' + f.value : '') }); })));
      }
      var compat = el('div', { class: 'row' });
      d.appendChild(compat);
      var acts = el('div', { class: 'row' });
      if (it.needsEffectCraft) {
        acts.appendChild(el('button', { class: 'btn', type: 'button', text: 'Check compatibility', disabled: !it.effectcraft, onclick: function () { runJob('library/check', { uid: uid }, compat, showCompat); } }));
      }
      acts.appendChild(el('button', { class: 'btn primary', type: 'button', text: insertLabel(it.kind), disabled: it.needsEffectCraft && !it.effectcraft, onclick: function () { runJob('library/insert', { uid: uid }, compat, function (r) { toast(r.message || 'Done'); }); } }));
      acts.appendChild(el('button', { class: 'btn', type: 'button', text: 'Show in folder', onclick: function () { api('reveal', { lib: uid }).catch(fail); } }));
      d.appendChild(acts);
      if (it.needsEffectCraft && !it.effectcraft) d.appendChild(el('p', { class: 'note', text: 'Install EffectCraft (or set effectcraft-cli in Settings) to use After Effects files.' }));
      if (it.kind === 'ae-template') d.appendChild(el('p', { class: 'note', text: 'Templates are rendered through EffectCraft to a ProRes 4444 movie with alpha and placed above the playhead. Only open files you own or have a licence for.' }));
    }).catch(function (e) { d.innerHTML = ''; d.appendChild(el('p', { text: e.message })); });
  }
  function insertLabel(k) {
    return { fcgt: 'Install & add to timeline', prfpset: 'Add to FilmCraft presets', fcpresets: 'Add to FilmCraft presets' }[k] || 'Add to timeline';
  }
  function showCompat(r) {
    var c = r.compat || {}, box = $('#lib-detail');
    var lvl = c.level === 'exact' ? ['Imports exactly', 'ok'] : ['Imports with losses', 'warn'];
    var lines = Object.keys(c.losses || {}).map(function (k) {
      return el('li', { text: k + ': ' + c.losses[k] + ((c.details || {})[k] && c.details[k].length ? ' (' + c.details[k].slice(0, 2).join('; ') + ')' : '') });
    });
    (c.missingFonts || []).forEach(function (f) { lines.push(el('li', { text: 'Missing font: ' + f })); });
    (c.missingFootage || []).forEach(function (f) { lines.push(el('li', { text: 'Missing footage: ' + f })); });
    var ver = c.aeVersion && c.aeVersion.fileVersion ? el('span', { class: 'note', text: ' After Effects ' + c.aeVersion.fileVersion + (c.aeVersion.tested ? '' : ' (untested version)') }) : null;
    box.appendChild(el('div', {}, [el('span', { class: 'tag ' + lvl[1], text: lvl[0] }), ver, el('ul', {}, lines)]));
  }
  function runJob(path, body, where, done) {
    where.innerHTML = ''; var bar = el('div', { class: 'progress', style: 'flex:1' }, [el('i')]); var msg = el('span', { class: 'note', text: 'Working…' });
    where.appendChild(bar); where.appendChild(msg);
    api(path, body).then(function (j) { return pollJob(j.job, msg); }).then(function (r) { where.innerHTML = ''; done(r); }).catch(function (e) { where.innerHTML = ''; fail(e); });
  }
  function pollJob(id, msg) {
    return new Promise(function (res, rej) {
      (function tick() {
        api('job?' + q({ id: id })).then(function (j) {
          if (msg && j.message) msg.textContent = j.message;
          if (j.state === 'done') res(j.result); else if (j.state === 'error') rej(new Error(j.error)); else setTimeout(tick, 600);
        }).catch(rej);
      })();
    });
  }
  $('#lib-scan').addEventListener('click', function () { loadLibrary(true); });
  $('#lib-search').addEventListener('input', function () { if (S.lib) renderLibrary(); });
  $('#lib-add').addEventListener('click', function () {
    var p = prompt('Folder to add to your library (full path):');
    if (p) api('library/add', { folder: p }).then(function (r) { S.lib = r; renderLibrary(); }).catch(fail);
  });

  // ------------------------------------------------------------------ tools
  function renderTools() {
    var root = $('#tools'); root.innerHTML = '';
    root.appendChild(el('h2', { text: 'FilmCraft preset library' }));
    root.appendChild(el('p', { text: 'Every CornFeed animation also lives in FilmCraft’s own Effects panel (Presets › CornFeed) as “CF In / CF Out / CF Loop / CF Cut” presets, so it works even when this panel is closed.' }));
    root.appendChild(el('div', { class: 'row' }, [
      el('button', { class: 'btn primary', type: 'button', text: 'Install / refresh in FilmCraft and EffectCraft', onclick: function () { api('install-presets', {}).then(function (r) { toast(r.presets + ' presets in ' + r.files + ' file(s)' + (r.rescanned ? ', FilmCraft rescanned' : '')); }).catch(fail); } })
    ]));
    root.appendChild(el('h2', { text: 'Transition Shifter' }));
    root.appendChild(el('p', { text: 'Works on the clips selected in FilmCraft. Moves are regular FilmCraft edits (undo with Ctrl+Z there).' }));
    var frames = el('input', { type: 'number', value: 2, min: -999, max: 999, class: 'val', 'aria-label': 'Frames' });
    root.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Frames' }), frames]));
    root.appendChild(el('div', { class: 'row' }, [
      el('button', { class: 'btn', type: 'button', text: 'Shift', onclick: function () { shift('shift', +frames.value); } }),
      el('button', { class: 'btn', type: 'button', text: 'Stagger (top → bottom)', onclick: function () { shift('stagger', +frames.value); } }),
      el('button', { class: 'btn', type: 'button', text: 'Stagger (bottom → top)', onclick: function () { shift('stagger-rev', +frames.value); } }),
      el('button', { class: 'btn', type: 'button', text: 'Align starts to playhead', onclick: function () { shift('align', 0); } }),
      el('button', { class: 'btn', type: 'button', text: 'Sequence one after another', onclick: function () { shift('sequence', +frames.value); } })
    ]));
    root.appendChild(el('h2', { text: 'Keyframe Wingman' }));
    root.appendChild(el('p', { text: 'Eases your own keyframes on the selected clips (CornFeed’s baked keys are left alone). One undo step for the interpolation.' }));
    var infl = el('input', { type: 'range', min: 5, max: 100, value: 66, 'aria-label': 'Influence' });
    var inflV = el('span', { class: 'note', text: '66%' });
    infl.addEventListener('input', function () { inflV.textContent = infl.value + '%'; });
    root.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Influence' }), infl, inflV]));
    var wm = el('div', { class: 'row' });
    [['ease', 'Easy Ease'], ['easeIn', 'Ease In'], ['easeOut', 'Ease Out'], ['auto', 'Auto Bezier'], ['linear', 'Linear'], ['hold', 'Hold']].forEach(function (m) {
      wm.appendChild(el('button', { class: 'btn', type: 'button', text: m[1], onclick: function () {
        api('wingman', { mode: m[0], influence: +infl.value / 100 }).then(function (r) { toast(m[1] + ' → ' + r.keyframes + ' keyframes'); }).catch(fail);
      } }));
    });
    root.appendChild(wm);
    root.appendChild(el('h2', { text: 'Live timing' }));
    var live = el('input', { type: 'checkbox', checked: S.config.liveRetime !== false, 'aria-label': 'Live retime', onchange: function () { api('config', { liveRetime: live.checked }).then(function (c) { S.config = c; }).catch(fail); } });
    root.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Follow trims' }), live, el('span', { class: 'note', text: 'Re-bakes In/Out keyframes when you trim a CornFeed clip, so animations stay glued to the edges.' })]));
  }
  function shift(mode, frames) {
    api('shift', { mode: mode, frames: frames }).then(function (r) { toast('Moved ' + r.moved + ' clip(s)'); }).catch(fail);
  }

  // ------------------------------------------------------------------ settings
  function renderSettings() {
    var root = $('#settings'); root.innerHTML = '';
    api('state').then(function (st) {
      S.config = st.config;
      root.appendChild(el('h2', { text: 'CornFeed ' + st.version + ' “' + st.codename + '”' }));
      var kv = el('div', { class: 'kv' });
      function add(k, v) { kv.appendChild(el('span', { text: k })); kv.appendChild(el('b', { text: v })); }
      add('FilmCraft data folder', st.filmcraftData);
      add('FilmCraft connection', st.connection.connected ? st.connection.kind : 'not connected');
      add('EffectCraft', st.effectcraft || 'not found');
      add('Packs', st.packs.map(function (p) { return p.name + ' ' + p.version; }).join(', '));
      root.appendChild(el('div', { class: 'box' }, [kv]));

      // updates
      var ub = el('div', { class: 'box' });
      ub.appendChild(el('div', { class: 'head' }, [el('span', { class: 'title', text: 'Updates' }), el('span', { class: 'tag ' + (st.signed ? 'ok' : 'warn'), text: st.signed ? 'Signed builds' : 'Development build (no update key)' })]));
      if (st.releaseRepo) ub.appendChild(el('p', { class: 'note', text: 'Updates come from github.com/' + st.releaseRepo + ' and must be signed with its key.' }));
      var url = el('input', { type: 'url', class: 'wide', placeholder: st.channelUrl || 'https://github.com/OWNER/REPO/releases/latest/download/channel-stable.json', value: st.config.updateUrl || '', 'aria-label': 'Update channel URL override' });
      ub.appendChild(el('div', { class: 'row' }, [el('label', { text: st.releaseRepo ? 'Override URL' : 'Channel URL' }), url, el('button', { class: 'btn', type: 'button', text: 'Save', onclick: function () { api('config', { updateUrl: url.value.trim() }).then(function () { toast('Saved'); }).catch(fail); } })]));
      var chan = el('select', { 'aria-label': 'Update channel', onchange: function () { api('config', { channel: chan.value }).catch(fail); } },
        ['stable', 'beta'].map(function (c) { return el('option', { value: c, text: c[0].toUpperCase() + c.slice(1), selected: (st.config.channel || 'stable') === c }); }));
      ub.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Channel' }), chan, el('span', { class: 'note', text: 'Used when the URL is a folder rather than a channel-….json file' })]));
      var auto = el('input', { type: 'checkbox', checked: st.config.autoCheck, 'aria-label': 'Check automatically', onchange: function () { api('config', { autoCheck: auto.checked }).catch(fail); } });
      ub.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Check at start-up' }), auto]));
      var out = el('div');
      ub.appendChild(el('div', { class: 'row' }, [
        el('button', { class: 'btn primary', type: 'button', text: 'Check now', onclick: function () { checkUpdates(out); } }),
        el('button', { class: 'btn', type: 'button', text: 'Roll back', title: 'Go back to the previous installed version', onclick: function () { api('update/rollback', {}).then(function (r) { toast('Back on ' + r.active + '. Restart CornFeed.'); }).catch(fail); } })
      ]));
      ub.appendChild(out);
      root.appendChild(ub);
      if (S.update) showUpdate(out, S.update);

      // packs
      var pb = el('div', { class: 'box' });
      pb.appendChild(el('div', { class: 'head' }, [el('span', { class: 'title', text: 'Packs' })]));
      st.packs.forEach(function (p) {
        pb.appendChild(el('div', { class: 'row' }, [el('b', { text: p.name }), el('span', { class: 'note', text: p.version + ' · ' + p.count + ' items · ' + p.source }),
          p.source === 'user' ? el('button', { class: 'btn danger', type: 'button', text: 'Remove', onclick: function () { api('packs/remove', { id: p.id }).then(function () { toast('Removed ' + p.name); renderSettings(); loadCatalog(); }).catch(fail); } }) : null]));
      });
      var zp = el('input', { type: 'text', class: 'wide', placeholder: '/path/to/pack.zip', 'aria-label': 'Pack zip path' });
      pb.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Install a pack (.zip)' }), zp, el('button', { class: 'btn', type: 'button', text: 'Install', onclick: function () { api('packs/install', { path: zp.value.trim() }).then(function (r) { toast('Installed ' + r.id + ' ' + r.version); renderSettings(); loadCatalog(); }).catch(fail); } })]));
      root.appendChild(pb);

      // tools paths + prefs
      var tb = el('div', { class: 'box' });
      tb.appendChild(el('div', { class: 'head' }, [el('span', { class: 'title', text: 'Preferences' })]));
      var ec = el('input', { type: 'text', class: 'wide', value: st.config.effectcraftCli || '', placeholder: 'effectcraft-cli (found automatically)', 'aria-label': 'effectcraft-cli path' });
      tb.appendChild(el('div', { class: 'row' }, [el('label', { text: 'effectcraft-cli' }), ec, el('button', { class: 'btn', type: 'button', text: 'Save', onclick: function () { api('config', { effectcraftCli: ec.value.trim() }).then(function () { toast('Saved'); }).catch(fail); } })]));
      var mb = el('input', { type: 'checkbox', checked: st.config.motionBlur, 'aria-label': 'Motion blur in preset library', onchange: function () { api('config', { motionBlur: mb.checked }).catch(fail); } });
      tb.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Motion blur (presets)' }), mb]));
      var th = el('select', { 'aria-label': 'Theme', onchange: function () { document.body.classList.toggle('light', th.value === 'light'); api('config', { theme: th.value }).catch(fail); } },
        [el('option', { value: 'dark', text: 'Dark', selected: st.config.theme !== 'light' }), el('option', { value: 'light', text: 'Light', selected: st.config.theme === 'light' })]);
      tb.appendChild(el('div', { class: 'row' }, [el('label', { text: 'Theme' }), th]));
      root.appendChild(tb);
    }).catch(fail);
  }
  function checkUpdates(out) {
    out.innerHTML = ''; out.appendChild(el('div', { class: 'progress' }, [el('i')]));
    api('update/check', {}).then(function (r) { S.update = r; $('#upd-dot').hidden = !(r.app || (r.packs || []).length); showUpdate(out, r); }).catch(function (e) { out.innerHTML = ''; fail(e); });
  }
  function showUpdate(out, r) {
    out.innerHTML = '';
    if (!r.configured) { out.appendChild(el('p', { class: 'note', text: r.message })); return; }
    if (!r.app && !(r.packs || []).length) { out.appendChild(el('p', { class: 'note', text: 'You’re up to date (' + r.current + ').' })); return; }
    if (r.app) out.appendChild(el('div', { class: 'box' }, [el('b', { text: 'CornFeed ' + r.app.version }), el('p', { text: r.app.notes || '' })]));
    (r.packs || []).forEach(function (p) { out.appendChild(el('div', { class: 'box' }, [el('b', { text: (p.name || p.id) + ' ' + p.version }), el('span', { class: 'note', text: p.installed ? ' (you have ' + p.installed + ')' : ' (new)' }), el('p', { text: p.notes || '' })])); });
    out.appendChild(el('button', { class: 'btn primary', type: 'button', text: 'Install updates', onclick: function () {
      out.appendChild(el('div', { class: 'progress' }, [el('i')]));
      api('update/apply', {}).then(function (d) {
        S.update = null; $('#upd-dot').hidden = true; hideBanner();
        if (d.restart) { restartNow(d.app.installed); return; }
        toast('Packs updated.'); renderSettings(); loadCatalog();
      }).catch(fail);
    } }));
  }

  // ------------------------------------------------------------------ update banner
  function hideBanner() { var b = $('#banner'); if (b) b.remove(); }
  function restartNow(v) {
    status('Restarting CornFeed ' + v + '…');
    api('restart', {}).then(function () {
      document.body.innerHTML = '<div class="empty">CornFeed ' + v + ' is starting in a new window. You can close this one.</div>';
    }).catch(fail);
  }
  function showBanner(r) {
    hideBanner();
    var what = r.app ? 'CornFeed ' + r.app.version + ' is available' : (r.packs.length + ' pack update' + (r.packs.length === 1 ? '' : 's') + ' available');
    var b = el('div', { id: 'banner', class: 'banner', role: 'status' }, [
      el('span', { text: what + (r.app && r.app.notes ? ': ' + r.app.notes : '') }),
      el('button', { class: 'btn primary', type: 'button', text: 'Install', onclick: function () {
        b.querySelector('button').disabled = true; status('Downloading and checking the update…');
        api('update/apply', {}).then(function (d) {
          hideBanner(); $('#upd-dot').hidden = true;
          if (d.restart) restartNow(d.app.installed); else { toast('Packs updated.'); loadCatalog(); status(''); }
        }).catch(function (e) { fail(e); b.querySelector('button').disabled = false; });
      } }),
      el('button', { class: 'btn', type: 'button', text: 'Later', onclick: hideBanner })
    ]);
    var top = $('.top'); top.parentNode.insertBefore(b, top.nextSibling);
  }
  function autoCheck() {
    if (S.config.autoCheck === false) return;
    api('update/check', {}).then(function (r) {
      S.update = r;
      if (r.configured && (r.app || (r.packs || []).length)) { $('#upd-dot').hidden = false; showBanner(r); }
    }).catch(function () { });
  }

  // ------------------------------------------------------------------ boot
  function boot() {
    api('state').then(function (st) {
      S.config = st.config; S.conn = st.connection; renderConn();
      if (st.config.theme === 'light') document.body.classList.add('light');
      if (st.updateAvailable) $('#upd-dot').hidden = false;
      return loadCatalog();
    }).then(function () {
      refreshSelection(true);
      setTimeout(autoCheck, 1500);
      setInterval(function () { refreshSelection(false); }, 1200);
      setInterval(function () { api('connection').then(function (c) { S.conn = c; renderConn(); }).catch(function () { S.conn = { connected: false, error: 'CornFeed service stopped' }; renderConn(); }); }, 4000);
    }).catch(function (e) { fail(e); $('#empty').hidden = false; $('#empty').textContent = 'CornFeed could not start: ' + e.message; });
  }
  document.addEventListener('keydown', function (e) {
    if (e.key === '/' && document.activeElement.tagName !== 'INPUT') { e.preventDefault(); $('#search').focus(); }
  });
  boot();
})();
