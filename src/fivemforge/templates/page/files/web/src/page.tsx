import { useEffect, useEffectEvent, useLayoutEffect, useSyncExternalStore, type ReactNode } from "react";
import { ICONS } from "../icons.js";
import { listen, onBack, onStep, post, settings, t } from "../nui.js";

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

export function Icon({ name }: { name: keyof typeof ICONS }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d={ICONS[name]} />
    </svg>
  );
}

export function CloseButton({ className = "icon-btn" }: { className?: string }) {
  return (
    <button className={className} type="button" aria-label={t("close")} onClick={() => post("close")}>
      <Icon name="close" />
    </button>
  );
}

/** The plate at the top of a window. `children` stand in front of the title. */
export function Sign({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="sign">
      {children}
      <h1 id="title">{title}</h1>
      <CloseButton className="icon-btn close" />
    </header>
  );
}
//@if kind=panel,shop

/** The line of key hints at the bottom of a window. */
export function Keys() {
  const pairs = [["Tab", t("move")], ["Enter", t("select")], ["PgDn", t("section")], ["Esc", t("close")]];
  return (
    <footer>
      <p className="keys" aria-hidden="true">
        {pairs.map(([key, text]) => (
          <span key={key}>
            <kbd>{key}</kbd> {text}
          </span>
        ))}
      </p>
    </footer>
  );
}
//@end
