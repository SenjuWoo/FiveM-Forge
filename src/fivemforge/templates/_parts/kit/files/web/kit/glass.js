// Real frosted glass: the live picture of the game, small and blurred, behind the plates you name.
//
//   const end = glass(document.querySelectorAll(".k-win"));   // end() when the page closes
//
// `backdrop-filter` cannot do this: the page is a layer of its own and does not see the game. FiveM gives a page the picture through
// CfxGameViewRenderer (GTA V Legacy). Where that is missing, the plate becomes nearly solid, so the text stays readable.
// The other way, without this file: Page.blur(true) in the client script blurs the whole game.
// @ts-check

/**
 * @param {Iterable<HTMLElement>} plates
 * @param {{ blur?: number, dim?: number, rate?: number }} [options] blur in pixels at 1080p; dim: 0 to 1, how dark the glass is; rate: pictures a second
 * @returns {() => void}
 */
export function glass(plates, { blur = 26, dim = 0.45, rate = 30 } = {}) {
  const Renderer = /** @type {any} */ (window).CfxGameViewRenderer;
  const list = [...plates];
  if (!Renderer) {
    list.forEach((plate) => plate.style.setProperty("--bg", "rgb(20 23 31 / 0.94)"));
    return () => list.forEach((plate) => plate.style.removeProperty("--bg"));
  }

  const source = Object.assign(document.createElement("canvas"), { width: 240, height: 135 });
  source.style.cssText = "position:fixed;left:0;top:0;width:1px;height:1px;opacity:0.01;pointer-events:none"; // it has to be in the page to be drawn
  document.body.append(source);
  const game = new Renderer(source);
  game.resize(240, 135);

  const panes = list.map((plate) => {
    const pane = document.createElement("canvas");
    pane.setAttribute("aria-hidden", "true");
    pane.width = 160;
    pane.height = 90;
    pane.style.cssText = `position:absolute;inset:0;width:100%;height:100%;border-radius:inherit;pointer-events:none;filter:blur(${blur / 16}rem) brightness(${1 - dim}) saturate(1.3);transform:scale(1.06)`;
    const box = document.createElement("div");
    box.setAttribute("aria-hidden", "true");
    box.style.cssText = "position:absolute;inset:0;overflow:hidden;border-radius:inherit;pointer-events:none;z-index:0";
    box.append(pane);
    plate.prepend(box);
    plate.style.setProperty("--bg", "transparent");
    return { plate, box, pane };
  });

  let last = 0;
  let next = 0;
  function draw(/** @type {number} */ now) {
    next = requestAnimationFrame(draw);
    if (now - last < 1000 / rate - 1) return;
    last = now;
    for (const { plate, pane } of panes) {
      const r = plate.getBoundingClientRect();
      const kx = source.width / innerWidth;
      const ky = source.height / innerHeight;
      pane.getContext("2d")?.drawImage(source, r.left * kx, r.top * ky, Math.max(1, r.width * kx), Math.max(1, r.height * ky), 0, 0, pane.width, pane.height);
    }
  }
  next = requestAnimationFrame(draw);

  return () => {
    cancelAnimationFrame(next);
    source.remove(); // first out of the page, then destroy: the other way round the game keeps drawing into it
    game.destroy();
    for (const { plate, box } of panes) {
      box.remove();
      plate.style.removeProperty("--bg");
    }
  };
}
