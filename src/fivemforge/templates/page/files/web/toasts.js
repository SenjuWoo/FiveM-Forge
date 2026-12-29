import { h, icon } from "./kit/dom.js";
import { listen, start, t } from "./kit/nui.js";
import { toast } from "./kit/parts.js";
import { sound } from "./kit/sound.js";

const app = document.getElementById("app");
await start();

const top = h("div.top", { "aria-live": "assertive" });
const low = h("div.low");
const hint = h("div.hint", { "aria-live": "polite" });
const progress = h("div.progress");
low.append(hint, progress);
app.append(top, low);
app.hidden = false;

let leaving = 0;

listen({
  toast,
  announce({ title, text, time }) {
    clearTimeout(leaving);
    top.replaceChildren(h("div.k-plate.announce", null, h("strong", null, title), text && h("p", null, text)));
    sound("notify");
    leaving = setTimeout(() => top.replaceChildren(), time);
  },
  prompt({ key, text }) {
    hint.replaceChildren(...(key ? [h("div.k-plate.key", null, h("kbd.k-kbd", null, key), h("span", null, text))] : []));
  },
  progress({ label, icon: name, time, cancel, stop, done }) {
    if (stop) {
      if (!done) sound("error");
      return progress.replaceChildren();
    }
    progress.replaceChildren(h("div.k-plate.work", { role: "status" },
      h("div.k-line", null, icon(name ?? "hourglass"), h("strong.is-grow", null, label), cancel && h("span.k-small", null, h("kbd.k-kbd", null, "X"), t("stop"))),
      h("span.k-bar", null, h("i", { style: { "--time": `${time}ms` } }))));
  },
});
