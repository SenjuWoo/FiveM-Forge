// Runs in every frame before the page's own scripts. OPTIONS is replaced by { name, handover, languages, loading, hosted, game }.
// Only a direct child of the root page gets FiveM's functions, as in NUIApp::OnContextCreated. `hosted`: the page that is looked at is
// an app inside the page of a phone, one level deeper, and has to live without them.
(options => {
  const direct = window !== window.top && window.parent === window.top;
  if (window === window.top || (!direct && window.parent.parent !== window.top)) return;
  if (direct) fivem();
  if (direct === !!options.hosted) return;

  function fivem() {
    const fixed = (name, value) => Object.defineProperty(window, name, { value, writable: false, configurable: true });

    window.GetParentResourceName = () => options.name;
    if (options.loading) window.nuiHandoverData = { ...options.handover, serverAddress: '127.0.0.1:30120' };
    fixed('invokeNative', () => {});
    fixed('nuiTargetGame', 'gta5');
    fixed('nuiTargetGameBuild', 3889);
    fixed('nuiTargetGamePureLevel', 0);
    fixed('nuiSystemLanguages', options.languages);
    // The live picture of the game in a canvas. Here it is the picture behind the page, so a page that uses it shows something.
    if (options.game) window.CfxGameViewRenderer = class {
      constructor(canvas) {
        this.canvas = canvas;
        this.picture = Object.assign(new Image(), { src: 'https://nui-game-internal/ui/' + options.game, onload: () => this.draw() });
      }
      draw() {
        const { canvas: c, picture: p } = this, k = Math.max(c.width / p.naturalWidth, c.height / p.naturalHeight);
        if (p.naturalWidth) c.getContext('2d')?.drawImage(p, (c.width - p.naturalWidth * k) / 2, (c.height - p.naturalHeight * k) / 2, p.naturalWidth * k, p.naturalHeight * k);
      }
      resize(width, height) { Object.assign(this.canvas, { width, height }); this.draw(); }
      destroy() { this.picture.onload = null; }
    };
  }

  // ---- what the forge asks the page --------------------------------------------------------------------------------

  const CONTROL = 'button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=option], [role=checkbox], [role=radio], [role=switch], [role=slider], [role=menuitem], [contenteditable=true]';
  const SYSTEM = new Set(['segoe ui', 'segoe ui variable', 'segoe ui emoji', 'arial', 'arial black', 'tahoma', 'verdana', 'consolas', 'courier new', 'times new roman', 'georgia',
    'impact', 'trebuchet ms', 'calibri', 'cambria', 'candara', 'corbel', 'constantia', 'comic sans ms', 'bahnschrift', 'lucida console', 'franklin gothic medium', 'system-ui',
    'sans-serif', 'serif', 'monospace', 'cursive', 'fantasy', 'ui-sans-serif', 'ui-serif', 'ui-monospace', 'ui-rounded', 'math', 'emoji', '-apple-system', 'blinkmacsystemfont']);
  const round = v => Math.round(v * 10) / 10;
  const css = getComputedStyle;

  const describe = el => {
    const one = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : [...e.classList].slice(0, 2).map(c => '.' + c).join(''));
    const p = el.parentElement;
    return el.id || !p || p === document.body ? one(el) : one(p) + ' > ' + one(el);
  };

  // The part of a rectangle that survives the ancestors' overflow, and why something is missing.
  const clipped = (el, r) => {
    let { left, top, right, bottom } = r, cut = null, scrolls = false, aside = false;
    let pos = css(el).position;
    for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      const s = css(p), b = p.getBoundingClientRect();
      if (pos === 'fixed') break;
      if (pos === 'absolute' && s.position === 'static') continue;
      pos = s.position;
      for (const [axis, lo, hi] of [['overflowX', 'left', 'right'], ['overflowY', 'top', 'bottom']]) {
        if (s[axis] === 'visible' || p === document.body) continue;
        const over = Math.max(b[lo] - (lo === 'left' ? left : top), (hi === 'right' ? right : bottom) - b[hi]);
        if (over > 2) {
          if (s[axis] === 'auto' || s[axis] === 'scroll') {
            if (axis === 'overflowX' && !scrolls && s.overflowY === s.overflowX && p.scrollHeight > p.clientHeight + 1) aside = true; // a list to scroll down
            scrolls = true;
          }
          else if (!scrolls && !cut) cut = { by: over, axis, box: p };
        }
      }
      if (s.overflowX !== 'visible') { left = Math.max(left, b.left); right = Math.min(right, b.right); }
      if (s.overflowY !== 'visible') { top = Math.max(top, b.top); bottom = Math.min(bottom, b.bottom); }
    }
    return { x: left, y: top, w: Math.max(0, right - left), h: Math.max(0, bottom - top), cut, scrolls, aside };
  };
  const opacity = el => { let o = 1; for (let e = el; e; e = e.parentElement) o *= +css(e).opacity; return o; };
  const shown = el => el.getClientRects().length > 0 && css(el).visibility === 'visible' && opacity(el) > 0.05;
  const inView = b => b.w > 1 && b.h > 1 && b.x < innerWidth && b.y < innerHeight && b.x + b.w > 0 && b.y + b.h > 0;
  const colours = {}, rgba = text => colours[text] ??= (() => { const c = new OffscreenCanvas(1, 1).getContext('2d'); c.fillStyle = text; c.fillRect(0, 0, 1, 1); const d = c.getImageData(0, 0, 1, 1).data; return d[3] ? [d[0], d[1], d[2], d[3] / 255] : [0, 0, 0, 0]; })();

  // Every visible piece of text with its box.
  const runs = () => {
    const out = [], walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const add = (el, text, r, extra) => {
      if (r.width < 1 || r.height < 1) return;
      const s = css(el, extra?.pseudo), box = clipped(el, r), size = parseFloat(s.fontSize);
      if (!inView(box) && !(r.right <= 0 || r.left >= innerWidth || r.bottom <= 0 || r.top >= innerHeight)) return;
      const color = rgba(s.webkitTextFillColor || s.color), o = opacity(el);
      out.push({ el, text: text.trim().replace(/\s+/g, ' ').slice(0, 60), full: r, box, size, bold: +s.fontWeight >= 700, rgba: [color[0], color[1], color[2], color[3] * o],
        disabled: !!el.closest(':disabled, [aria-disabled=true], [inert]'), family: s.fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, '') });
    };
    while (walker.nextNode() && out.length < 600) {
      const n = walker.currentNode, el = n.parentElement;
      if (!n.data.trim() || !el || /^(SCRIPT|STYLE|NOSCRIPT|OPTION|TITLE)$/.test(el.tagName) || !shown(el)) continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      add(el, n.data, range.getBoundingClientRect());
    }
    for (const el of document.querySelectorAll('input, textarea')) {
      if (/^(checkbox|radio|range|color|hidden|file)$/.test(el.type) || !shown(el)) continue;
      const text = el.value || el.placeholder;
      if (text) add(el, text, el.getBoundingClientRect(), el.value ? null : { pseudo: '::placeholder' });
    }
    return out;
  };

  const ink = el => { const s = css(el); return rgba(s.backgroundColor)[3] > 0.1 || s.backgroundImage !== 'none' || parseFloat(s.borderTopWidth) + parseFloat(s.borderBottomWidth) + parseFloat(s.borderLeftWidth) > 0; };
  const paints = el => el.matches('img, svg, canvas, video, iframe') || ink(el);
  const at = b => [Math.round(b.x), Math.round(b.y), Math.round(b.w), Math.round(b.h)];

  // The elements at a point, the top one first, pointer-events ignored.
  const probe = fn => {
    const s = document.createElement('style');
    s.textContent = '*, ::before, ::after { pointer-events: auto !important }';
    document.head.append(s);
    try { return fn((x, y) => document.elementsFromPoint(x, y)); } finally { s.remove(); }
  };
  const middle = b => [Math.min(innerWidth - 1, Math.max(0, b.x + b.w / 2)), Math.min(innerHeight - 1, Math.max(0, b.y + b.h / 2))];
  const own = (el, e) => e === el || el.contains(e) || e.contains(el) || !!el.closest('label')?.contains(e);
  // Nothing painted lies over the middle of the element.
  const onTop = (hit, el, b) => { const e = hit(...middle(b)).find(e => own(el, e) || (paints(e) && opacity(e) > 0.05)); return !e || own(el, e); };
  const catches = (el, b) => { const e = document.elementFromPoint(...middle(b)); return !e || own(el, e) ? null : e; }; // what takes the click instead, visible or not

  const target = want => {
    let list;
    if (want.startsWith('text=')) {
      // Innermost first, seen or not: while a window fades in, its text must not count as text of the page around it.
      const t = want.slice(5).toLowerCase(), says = e => (e.innerText || e.value || '').trim().toLowerCase();
      const all = [...document.body.querySelectorAll('*')].filter(e => e.getClientRects().length && css(e).visibility === 'visible' && says(e).includes(t));
      list = all.filter((e, _, a) => !a.some(o => o !== e && e.contains(o))).filter(shown);
      const exact = list.filter(e => says(e) === t);
      if (exact.length) list = exact;
      list = list.map(e => e.closest(CONTROL) || e);
    } else list = [...document.querySelectorAll(want)];
    return list;
  };
  const visibleTarget = want => target(want).find(e => shown(e) && (r => r.width > 0 && r.height > 0)(e.getBoundingClientRect()));

  // How far the line around a focused control reaches, read from the rules of the page instead of moving the focus.
  const rings = () => {
    const out = [], visit = list => { for (const r of list) {
      if (r.cssRules && !r.selectorText) visit(r.cssRules);
      else if (/:focus(-visible)?/.test(r.selectorText || '')) {
        const s = r.style, probe = document.createElement('i');
        probe.style.cssText = `position:absolute;visibility:hidden;outline:${s.outline || `${s.outlineWidth} ${s.outlineStyle} red`};outline-offset:${s.outlineOffset || 0}`;
        document.body.append(probe);
        const c = css(probe), reach = c.outlineStyle === 'none' ? 0 : parseFloat(c.outlineWidth) + parseFloat(c.outlineOffset);
        probe.remove();
        if (reach > 0) out.push({ reach, match: r.selectorText.split(',').filter(x => /:focus/.test(x)).map(x => x.replace(/:focus(-visible|-within)?/g, '').trim() || '*').join(',') });
      }
    } };
    for (const sheet of document.styleSheets) try { visit(sheet.cssRules); } catch { /* a sheet of another site */ }
    return out;
  };
  const ringCut = (el, all) => {
    let reach = 0;
    for (const r of all) try { if (el.matches(r.match)) reach = Math.max(reach, r.reach); } catch { /* a selector newer than this browser */ }
    if (reach < 1) return null;
    const r = el.getBoundingClientRect();
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const s = css(p);
      if (s.overflowX === 'visible' && s.overflowY === 'visible') { if (css(el).position === 'fixed') return null; continue; }
      const b = p.getBoundingClientRect(), left = b.left + p.clientLeft, top = b.top + p.clientTop, right = left + p.clientWidth, bottom = top + p.clientHeight;
      const over = [
        ...(s.overflowX !== 'visible' && r.left >= left - 1 && r.right <= right + 1 ? [left - (r.left - reach), r.right + reach - right] : []),
        // up and down only where the end of the list is reached: in the middle it scrolls into view
        ...(s.overflowY !== 'visible' && r.top >= top - 1 && r.bottom <= bottom + 1 ? [p.scrollTop < 1 ? top - (r.top - reach) : 0, p.scrollTop + p.clientHeight >= p.scrollHeight - 1 ? r.bottom + reach - bottom : 0] : []),
      ];
      if (Math.max(0, ...over) > reach * 0.5) return p;
    }
    return null;
  };

  // The largest empty rectangle of a window, as a share of it.
  const hollow = win => {
    const b = win.getBoundingClientRect(), N = 24, M = 16, cw = b.width / N, ch = b.height / M, full = Array.from({ length: M }, () => new Uint8Array(N));
    const fill = q => { for (let y = Math.max(0, Math.floor((q.top - b.top) / ch)); y < Math.min(M, Math.ceil((q.bottom - b.top) / ch)); y++) for (let x = Math.max(0, Math.floor((q.left - b.left) / cw)); x < Math.min(N, Math.ceil((q.right - b.left) / cw)); x++) full[y][x] = 1; };
    for (const el of win.querySelectorAll('*')) {
      const q = el.getBoundingClientRect();
      if (q.width * q.height < 4 || !shown(el)) continue;
      if (el.matches('img, svg, canvas, video, iframe, input, textarea, button, [role=img]') || [...el.childNodes].some(n => n.nodeType === 3 && n.data.trim()) || (ink(el) && q.width * q.height < b.width * b.height * 0.2)) fill(q);
    }
    let best = 0;
    const high = new Uint8Array(N);
    for (let y = 0; y < M; y++) {
      for (let x = 0; x < N; x++) high[x] = full[y][x] ? 0 : high[x] + 1;
      for (let x = 0; x < N; x++) for (let k = x, low = M; k < N && high[k]; k++) best = Math.max(best, (low = Math.min(low, high[k])) * (k - x + 1));
    }
    return best / (N * M);
  };

  const api = {
    frame: () => window.__clock.frame(),
    run: ms => window.__clock.run(ms),
    play: ms => { const game = window.Arcade?.current; if (!game?.demo || !['play', 'pause'].includes(game.state)) return false; game.advance(ms / 1000, game.demo); return true; },
    frames: () => window.__clock.seen.frames,
    sounds: () => window.__clock.seen.sounds,
    // Milliseconds one picture of a drawing loop takes: the middle and what 95 of 100 stay below.
    took() { const t = [...window.__clock.seen.took].sort((a, b) => a - b); return t.length < 20 ? null : { middle: round(t[t.length >> 1]), p95: round(t[Math.floor(t.length * 0.95)]) }; },
    // Where to click. Scrolls the element into view; says what lies on top of it.
    locate(want) {
      const el = visibleTarget(want);
      if (!el) return { found: target(want).length, near: [...document.querySelectorAll(CONTROL)].filter(shown).slice(0, 12).map(e => (e.innerText || e.value || e.ariaLabel || describe(e)).trim().slice(0, 30)) };
      el.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'instant' });
      const b = clipped(el, el.getBoundingClientRect()), x = b.x + b.w / 2, y = b.y + b.h / 2, e = document.elementFromPoint(x, y);
      const ok = !e || e === el || el.contains(e) || e.contains(el) || getComputedStyle(el).pointerEvents === 'none'; // a label that lets the click through
      return { x, y, w: b.w, h: b.h, el: describe(el), covered: ok ? null : describe(e), disabled: el.matches(':disabled, [aria-disabled=true]') };
    },
    sees: want => !!visibleTarget(want),
    text: want => { const e = visibleTarget(want); return e ? (/^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName) ? e.value : e.innerText).trim() : null; },
    focused: want => { const e = document.activeElement; return !!e && target(want).some(t => t === e || t.contains(e)); },
    active: () => { const e = document.activeElement; return e && e !== document.body ? describe(e) : null; },
    dialogs: () => [...document.querySelectorAll('dialog[open], [role=dialog], [role=alertdialog], [aria-modal=true]')].filter(shown).length,
    // Anything a player would see. Used for "is it closed".
    content() {
      const list = [];
      for (const el of document.body.querySelectorAll('*')) {
        if (list.length > 4) break;
        if (/^(SCRIPT|STYLE|TEMPLATE)$/.test(el.tagName) || !shown(el)) continue;
        const b = clipped(el, el.getBoundingClientRect());
        if (b.w * b.h > 16 && inView(b) && (ink(el) || /^(IMG|VIDEO|CANVAS|SVG|INPUT)$/i.test(el.tagName) || [...el.childNodes].some(n => n.nodeType === 3 && n.data.trim()))) list.push(describe(el));
      }
      return list;
    },
    runs: () => probe(hit => runs().filter(r => onTop(hit, r.el, r.box) && !r.el.closest('svg[aria-hidden=true]')).map(r => ({ ...r.box, cut: undefined, text: r.text, el: describe(r.el), size: r.size, bold: r.bold, rgba: r.rgba, disabled: r.disabled }))),
    bare(on) {
      document.getElementById('forge-bare')?.remove();
      if (!on) return;
      const s = document.createElement('style');
      s.id = 'forge-bare';
      s.textContent = '*, ::before, ::after, ::placeholder { -webkit-text-fill-color: transparent !important; transition: none !important; caret-color: transparent !important }';
      document.head.append(s);
    },
    // Running animations that make the browser paint, and endless ones.
    animations: () => document.getAnimations().filter(a => a.playState === 'running').map(a => {
      const t = a.effect?.getComputedTiming?.() ?? {}, el = a.effect?.target;
      const props = [...new Set((a.effect?.getKeyframes?.() ?? []).flatMap(k => Object.keys(k)))].filter(k => !['offset', 'easing', 'composite', 'computedOffset'].includes(k));
      return { name: a.animationName || a.transitionProperty || 'script', el: el ? describe(el) : '', endless: t.iterations === Infinity, paints: props.filter(p => !['transform', 'opacity', 'translate', 'scale', 'rotate'].includes(p)) };
    }).slice(0, 12),

    audit({ radar, minimum }) {
      const found = [], W = innerWidth, H = innerHeight, add = (rule, el, message, box, text) => found.push({ rule, el: typeof el === 'string' ? el : describe(el), message, at: box && at(box), text });
      const controls = [...document.querySelectorAll(CONTROL)].filter(shown).map(el => ({ el, b: clipped(el, el.getBoundingClientRect()), r: el.getBoundingClientRect() })).filter(c => c.b.w > 1 && c.b.h > 1);
      for (const c of controls) c.blocked = css(c.el).pointerEvents !== 'none' && catches(c.el, c.b);
      return probe(hit => {
        const all = runs().filter(r => r.box.w < 1 || onTop(hit, r.el, r.box));
        const drawn = el => paints(el) && shown(el) && inView(clipped(el, el.getBoundingClientRect()));
        if (!all.some(r => inView(r.box)) && !ink(document.body) && ![...document.body.querySelectorAll('*')].some(drawn)) add('blank', document.body, 'the page shows nothing at all');
        for (const r of all) {
          const s = css(r.el), f = r.full, b = r.box;
          const dots = r.el.closest('[style*="line-clamp"]') || s.webkitLineClamp !== 'none' || (s.textOverflow === 'ellipsis' && s.overflowX !== 'visible');
          const lineCut = b.cut && (b.cut.axis === 'overflowX' ? b.cut.by > 2 : b.cut.by > r.size * 0.35);
          const inside = r.el.scrollWidth > r.el.clientWidth + 1 && /hidden|clip/.test(s.overflowX) && s.display !== 'inline';
          if ((lineCut || inside) && dots) add('ellipsis', r.el, 'shortened with an ellipsis', b, r.text);
          else if (r.el.closest('[aria-hidden=true]')) continue; // a moving strip, a drawing: not text to read
          else if (lineCut || inside) add('cut', r.el, 'text is cut off', b, r.text);
          else if (b.aside) add('sideways', r.el, 'text runs out of the side of a list that scrolls down', b, r.text);
          else if (!b.scrolls) {
            if (f.left < -2 || f.top < -2 || f.right > W + 2 || f.bottom > H + 2) add('offscreen', r.el, 'text runs off the screen', b, r.text);
            else {
              let box = r.el, free = false;
              while (box && box !== document.body && !ink(box)) { free ||= /absolute|fixed/.test(css(box).position); box = box.parentElement; }
              if (box && box !== document.body && !free) {
                const q = box.getBoundingClientRect(), over = Math.max(q.left - f.left, f.right - q.right, q.top - f.top - r.size * 0.3, f.bottom - q.bottom - r.size * 0.3);
                if (over > 2) add('spill', r.el, `text sticks ${Math.round(over)} px out of ${describe(box)}`, b, r.text);
              }
            }
          }
          if (r.size < minimum) add('tiny', r.el, `${round(r.size)} px text`, b, r.text);
          if (!SYSTEM.has(r.family.toLowerCase()) && ![...document.fonts].some(x => x.family.replace(/^["']|["']$/g, '').toLowerCase() === r.family.toLowerCase()))
            add('font', r.el, `font "${r.family}" is not bundled; players see a fallback`, null, r.text);
        }
        const letters = r => { // without the empty space above and below, and without what an ellipsis hides
          const h = Math.min(r.box.h, r.size * 0.75), own = r.el.getBoundingClientRect(), right = css(r.el).overflowX === 'visible' ? Infinity : own.right;
          return { ...r.box, y: r.box.y + (r.box.h - h) / 2, h, w: Math.min(r.box.w, right - r.box.x) };
        };
        for (let i = 0; i < all.length; i++) for (let k = i + 1; k < all.length; k++) {
          const p = all[i], q = all[k], a = letters(p), b = letters(q);
          if (p.el === q.el || p.el.contains(q.el) || q.el.contains(p.el)) continue;
          const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
          if (w > 3 && h > 3 && w * h > 0.3 * Math.min(a.w * a.h, b.w * b.h)) add('overlap', p.el, `overlaps "${q.text}"`, a, p.text);
        }
        const modal = [...document.querySelectorAll(CSS.supports('selector(:modal)') ? 'dialog:modal' : 'dialog[open]')].pop(), asleep = el => el.closest('[inert]') || (modal && !modal.contains(el));
        for (const { el, b, r, blocked } of controls) {
          if (/^(checkbox|radio|range|file)$/.test(el.type) && css(el).opacity === '0') continue;
          if (!b.scrolls && (r.left < -2 || r.top < -2 || r.right > W + 2 || r.bottom > H + 2)) add('offscreen', el, 'control runs off the screen', b);
          if (inView(b) && !b.scrolls && !asleep(el) && (blocked || !onTop(hit, el, b))) add('covered', el, `${blocked ? describe(blocked) : 'something'} lies on top of this control`, b);
          if (el.matches('button, a[href], [role=button], [role=tab]') && !(el.innerText || el.ariaLabel || el.title || el.getAttribute('aria-labelledby') || '').trim()) add('unnamed', el, 'control without a text or aria-label', b);
          if (el.matches('div, span, li') && el.tabIndex < 0 && !el.closest('[role=listbox], [role=menu], [role=tablist], [role=radiogroup], [role=grid]')) add('mouse-only', el, 'cannot be reached with the keyboard', b);
        }
        for (const el of document.body.querySelectorAll('div, span, li, img, td, p, section')) {
          if (css(el).cursor !== 'pointer' || !shown(el) || el.closest(CONTROL + ', label, [tabindex]')) continue;
          if (el.parentElement && css(el.parentElement).cursor === 'pointer') continue;
          const b = clipped(el, el.getBoundingClientRect());
          if (inView(b)) add('mouse-only', el, 'looks clickable but cannot be reached with the keyboard: use a <button>', b);
        }
        for (const el of document.images) if (el.src && el.complete && !el.naturalWidth && shown(el)) add('image', el, 'picture did not load: ' + el.getAttribute('src').slice(0, 90), clipped(el, el.getBoundingClientRect()));
        const lines = rings(), cutBy = new Map();
        for (const { el, b } of controls) {
          if (b.scrolls || !inView(b) || el.matches(':disabled') || asleep(el)) continue;
          const box = ringCut(el, lines);
          if (box && !cutBy.has(box)) { cutBy.set(box, el); add('ring', el, `the line around the focused control is cut off by ${describe(box)}`, b); }
        }
        for (const { el, b } of controls) {
          if (!el.matches('button:disabled, [role=button][aria-disabled=true]') || !inView(b) || el.getAttribute('aria-busy') === 'true') continue;
          if (!el.title && !el.getAttribute('aria-describedby') && !el.getAttribute('aria-label')) add('reason', el, 'cannot be pressed, and nothing says why', b, (el.innerText || '').trim().slice(0, 60));
        }
        for (const win of document.querySelectorAll('[role=dialog], dialog[open], .k-win, body > main')) {
          const b = win.getBoundingClientRect();
          if (!shown(win) || !ink(win) || b.width * b.height < W * H * 0.12 || win.querySelector('canvas, video, iframe, [role=dialog]')) continue;
          const share = hollow(win);
          if (share > 0.45) add('empty', win, `${Math.round(share * 100)} % of the window is one empty field`, clipped(win, b));
        }
        const rows = new Map();
        for (const r of all) if (/[$€£]\s?\d|\d\s?[$€£]/.test(r.text)) {
          let row = r.el;
          while (row.parentElement && row.parentElement !== document.body && [...row.parentElement.children].filter(c => c.className === row.className && c.tagName === row.tagName).length < 5) row = row.parentElement;
          if (row.parentElement && row.parentElement !== document.body) rows.set(row.parentElement, [...row.parentElement.children].filter(c => c.className === row.className));
        }
        for (const [list, items] of rows) if (items.length > 4 && !list.closest('table') && !items.some(i => i.querySelector('img, svg, canvas, picture') || [i, ...i.querySelectorAll('*')].some(e => css(e).backgroundImage.includes('url('))))
          add('picture', list, `${items.length} things for sale and no picture of any of them`, clipped(list, list.getBoundingClientRect()));
        const solid = [...all.map(r => ({ el: r.el, b: r.box, text: r.text })), ...controls];
        if (W / H > 1.8) {
          const side = (W - H * 16 / 9) / 2, out = solid.filter(c => inView(c.b) && (c.b.x + c.b.w < side - 2 || c.b.x > W - side + 2));
          if (out.length) add('wide', out[0].el, `${out.length} texts or controls lie outside the centred 16:9 area, where the game keeps its own HUD`, out[0].b, out[0].text);
        }
        if (radar) {
          const x = radar.x * W, y = radar.y * H, w = radar.w * W, h = radar.h * H, hits = solid.filter(({ b }) => b.x < x + w - 3 && b.x + b.w > x + 3 && b.y < y + h - 3 && b.y + b.h > y + 3);
          if (hits.length) add('radar', hits[0].el, `${hits.length} texts or controls lie on the minimap`, hits[0].b, hits[0].text);
        }
        for (const el of document.body.querySelectorAll('*')) {
          const s = css(el), blur = +(s.filter.match(/blur\(([\d.]+)px/) || [])[1] || 0;
          if (s.backdropFilter === 'none' && blur < 12) continue;
          const b = clipped(el, el.getBoundingClientRect());
          if (shown(el) && inView(b) && b.w * b.h > W * H * 0.02) add('blur', el, `${s.backdropFilter !== 'none' ? 'backdrop-filter' : 'filter: blur'} over ${Math.round(100 * b.w * b.h / W / H)} % of the screen: costly whenever anything under it changes, and it cannot blur the game, which is a separate layer`, b);
        }
        for (const [axis, need, have] of [['X', document.documentElement.scrollWidth, W], ['Y', document.documentElement.scrollHeight, H]])
          if (need > have + 1 && !/hidden|clip/.test(css(document.documentElement)['overflow' + axis] + css(document.body)['overflow' + axis])) add('scrollbar', document.body, `the page is ${need - have} px too ${axis === 'X' ? 'wide' : 'tall'}: a scrollbar lies over the game`);
        return { found, sizes: Object.fromEntries(all.filter(r => inView(r.box)).map(r => [describe(r.el), round(r.size)])) };
      });
    },
  };
  Object.defineProperty(window, '__forge', { value: api });
})(OPTIONS);
