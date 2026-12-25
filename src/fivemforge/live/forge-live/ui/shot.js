// Takes one picture of the game and gives it to client.lua. The game draws itself into a WebGL texture through
// CfxGameViewRenderer, a class FiveM adds to every NUI page. A page may not send it to the server itself: the
// browser of the game (Chromium 144) blocks requests from pages to this PC, and FiveM denies the permission.
'use strict';

const frame = () => new Promise((done) => requestAnimationFrame(done));

// The picture, or nothing when the graphics context was lost on the way.
async function once({ width, png, quality }) {
  const w = Math.min(width, window.innerWidth);
  const h = Math.round((w * window.innerHeight) / window.innerWidth);
  const canvas = document.createElement('canvas');
  let lost = false;
  canvas.addEventListener('webglcontextlost', () => { lost = true; });
  canvas.style.cssText = 'position:fixed;left:-9999px;top:0';
  document.body.append(canvas);
  const view = new CfxGameViewRenderer(canvas);
  try {
    view.resize(w, h);
    for (let i = 0; i < 6; i += 1) await frame();
    // read in the same frame the view was drawn in: the buffer is empty after it was shown
    const image = canvas.toDataURL(png ? 'image/png' : 'image/jpeg', quality);
    return lost ? null : { image, width: w, height: h };
  } finally {
    canvas.remove(); // before destroy: some clients throw when the canvas is still on the page
    view.destroy();
  }
}

async function take(options) {
  if (typeof CfxGameViewRenderer === 'undefined') {
    throw new Error('this game client gives pages no view of the game; use the screencapture resource instead');
  }
  for (let i = 0; i < 5; i += 1) {
    const picture = await once(options);
    if (picture) return picture;
  }
  throw new Error('the browser of the game keeps losing its graphics context');
}

window.addEventListener('message', async ({ data }) => {
  if (!data || !data.shot) return;
  const answer = { id: data.shot };
  try {
    Object.assign(answer, await take(data));
  } catch (error) {
    answer.error = String(error && error.message ? error.message : error);
  }
  fetch(`https://${data.page}/shot`, { method: 'POST', body: JSON.stringify(answer) }).catch(() => {});
});
