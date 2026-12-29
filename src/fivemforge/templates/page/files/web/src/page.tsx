//@if kind=panel,shop
import { useEffect, useEffectEvent, useLayoutEffect, useState, useSyncExternalStore, type CSSProperties, type ReactNode } from "react";
//@else
import { useEffect, useEffectEvent, useLayoutEffect, useSyncExternalStore, type CSSProperties, type ReactNode } from "react";
//@end
import { ICONS } from "../kit/icons.js";
import { listen, onBack, onStep, post, settings, t } from "../kit/nui.js";

function subscribe(changed: () => void) {
  window.addEventListener("settings", changed);
  return () => window.removeEventListener("settings", changed);
}

/** Draws the component again when the scale, the motion or the language changes; t() then returns the new texts. */
export const useSettings = () => useSyncExternalStore(subscribe, () => settings);

/** Handles SendNUIMessage({ action = name, data = ... }). */
export function useMessages(actions: Record<string, (data: any) => void>) {
  const run = useEffectEvent((name: string, data: unknown) => actions[name](data));
  useEffect(() => listen(Object.fromEntries(Object.keys(actions).map((name) => [name, (data: unknown) => run(name, data)]))), []);
}

/** `back` returns true when it handled Escape or B; without that the page closes. */
export function useBack(back: () => boolean) {
  const run = useEffectEvent(back);
  useEffect(() => onBack(() => run()), []);
}

/** Page Down and Page Up, RB and LB. */
export function useStep(step: (by: 1 | -1) => void) {
  const run = useEffectEvent(step);
  useEffect(() => onStep((by) => run(by)), []);
}

/** Nothing is on screen, and nothing is painted, while the page is closed. */
export function useStage(open: boolean) {
  useLayoutEffect(() => {
    document.getElementById("app")!.hidden = !open;
  }, [open]);
}

/** CSS variables in a style. */
export const vars = (values: Record<`--${string}`, string | number | undefined>) => values as CSSProperties;

/** A line icon: `fivemforge ui icons <word>` finds more, `fivemforge ui icons add <name> --into <resource>` adds them. */
export function Icon({ name }: { name: string }) {
  return (
    <svg className="k-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={ICONS[name]} />
    </svg>
  );
}

export function CloseButton() {
  return (
    <button className="k-x" type="button" aria-label={t("close")} onClick={() => post("close")}>
      <Icon name="x" />
    </button>
  );
}

type WindowProps = { title: string; icon?: string; side?: ReactNode; width?: string; height?: string; role?: string; about?: string; foot?: ReactNode; children: ReactNode };

/** A window with a title, a way out, a body and a line at the bottom. */
export function Window({ title, icon, side, width, height, role = "dialog", about, foot, children }: WindowProps) {
  return (
    <main className="k-win" role={role} aria-modal="true" aria-labelledby="title" aria-describedby={about} style={vars({ "--w": width, "--h": height })}>
      <header className="k-head">
        {icon && <Icon name={icon} />}
        <div className="k-title">
          <h1 id="title">{title}</h1>
        </div>
        {side}
        <CloseButton />
      </header>
      {children}
      {foot && <footer className="k-foot">{foot}</footer>}
    </main>
  );
}

export function Empty({ icon, title, hint }: { icon: string; title: string; hint?: string }) {
  return (
    <div className="k-empty">
      <Icon name={icon} />
      <strong>{title}</strong>
      {hint && <span>{hint}</span>}
    </div>
  );
}
//@if kind=panel,shop

export type Tab = { id: string; label: string; icon?: string };

/** The sections of a window. */
export function Tabs({ list, current, pick, column }: { list: Tab[]; current: string; pick: (id: string) => void; column?: boolean }) {
  return (
    <nav className={column ? "k-tabs is-col" : "k-tabs"}>
      {list.map((tab) => (
        <button key={tab.id} className="k-tab" type="button" data-tab={tab.id} aria-current={tab.id === current ? "page" : undefined} onClick={() => pick(tab.id)}>
          {tab.icon && <Icon name={tab.icon} />}
          <span>{tab.label}</span>
        </button>
      ))}
    </nav>
  );
}

export function Search({ value, typed }: { value: string; typed: (value: string) => void }) {
  return (
    <div className="k-search">
      <Icon name="search" />
      <input className="k-input" type="search" value={value} placeholder={t("search")} aria-label={t("search")} spellCheck={false} onChange={(e) => typed(e.target.value)} />
    </div>
  );
}

/** The line of key hints at the bottom of a window. */
export function Keys() {
  const pairs = [["Tab", t("move")], ["Enter", t("select")], ["PgDn", t("section")], ["Esc", t("close")]];
  return (
    <div className="k-keys" aria-hidden="true">
      {pairs.map(([key, text]) => (
        <span key={key}>
          <kbd className="k-kbd">{key}</kbd>
          {text}
        </span>
      ))}
    </div>
  );
}
//@end
//@if kind=shop

const HUES = ["#c0563f", "#c98a2e", "#8a9a3c", "#3f9367", "#2f8f9d", "#4a78c4", "#7a62c9", "#b0559a", "#7d8791", "#a8794f"];

/** The same colour for the same word, every time. */
const hue = (word: string) => HUES[[...word].reduce((sum, letter) => (sum * 31 + letter.charCodeAt(0)) >>> 0, 7) % HUES.length];

/** The picture of a thing on a lit plate; without a picture an icon, so a list never has holes. */
export function Art({ name, image, icon = "package" }: { name: string; image?: string; icon?: string }) {
  const [broken, setBroken] = useState("");
  return (
    <div className="k-art" aria-hidden="true" style={vars({ "--hue": hue(name) })}>
      {/* nui:// is an address only the game knows; a browser on your PC does not. */}
      {image && image !== broken ? <img src={image.replace(/^nui:\/\/([^/]+)/, "https://cfx-nui-$1")} alt="" loading="lazy" onError={() => setBroken(image)} /> : <Icon name={icon} />}
    </div>
  );
}
//@end
