// `npm run dev` shows the page in a normal browser: tests/ui/{{kind}}.json answers the callbacks and opens the page.
import scenario from "../../tests/ui/{{kind}}.json";

type Message = { action: string; data?: unknown };
type Reply = { reply?: unknown; send?: Message[] };

const locales = import.meta.glob<Record<string, string>>("../../locales/*.json", { import: "default" });
const answers = scenario.callbacks as Record<string, Reply | Reply[]>;
const send = (message: Message) => window.postMessage(message, "*");

Object.assign(window, { GetParentResourceName: () => "dev" });
const browserFetch = window.fetch;
window.fetch = async (input, init) => {
  const url = String(input);
  const locale = locales[`../..${url}`];
  if (locale) return Response.json(await locale());
  if (!url.startsWith("https://dev/")) return browserFetch(input, init);

  const name = url.slice("https://dev/".length);
  const known = answers[name];
  const { reply = {}, send: messages = [] } = (Array.isArray(known) ? known[0] : known) ?? {};
  console.info(name, init?.body);
  messages.forEach(send);
  if (name === "ready") setTimeout(open, 100);
  return Response.json(reply);
};

/** Everything the scenario sends before its first picture. */
function open() {
  document.body.style.background = "#59636b"; // instead of the game
  for (const step of scenario.steps as { send?: Message; shot?: string }[]) {
    if (step.shot) break;
    if (step.send) send(step.send);
  }
}
