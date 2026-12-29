import { useEffect, useRef, useState } from "react";
import { change, t } from "../kit/nui.js";
import { useSettings, vars } from "./page";

export type Language = { id: string; label: string };

/** Size, sound, movement and language, the same in every page. */
export function Settings({ languages }: { languages: Language[] }) {
  const { scale, calm, sound, language } = useSettings();
  const [draft, setDraft] = useState(scale);
  const range = useRef<HTMLInputElement>(null);

  // React's onChange is the browser's `input`. The page grows on `change`, when the player lets go: not under the mouse.
  useEffect(() => {
    const input = range.current!;
    const commit = () => change({ scale: input.valueAsNumber });
    input.addEventListener("change", commit);
    return () => input.removeEventListener("change", commit);
  }, []);
  useEffect(() => setDraft(scale), [scale]); // Ctrl + and Ctrl - change it too

  return (
    <div className="k-stack k-settings" style={{ ...vars({ "--gap": "1.5rem" }), maxWidth: "30rem" }}>
      <label className="k-field">
        <span>
          {t("scale")}
          <output className="k-num">{Math.round(draft * 100)} %</output>
        </span>
        <input ref={range} className="k-range" type="range" min={0.8} max={1.3} step={0.05} value={draft} aria-label={t("scale")} data-first=""
          onChange={(e) => setDraft(e.target.valueAsNumber)} />
      </label>
      <Switch name="sound" on={sound !== false} set={(on) => change({ sound: on })} />
      <Switch name="calm" on={calm} set={(on) => change({ calm: on })} />
      <label className="k-field">
        <span>{t("language")}</span>
        <select className="k-input" value={language} onChange={(e) => change({ language: e.target.value })}>
          {languages.map((l) => (
            <option key={l.id} value={l.id}>
              {l.label}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

function Switch({ name, on, set }: { name: string; on: boolean; set: (on: boolean) => void }) {
  return (
    <label className="k-switch">
      <span>
        {t(name)}
        <span className="k-hint" style={{ display: "block" }}>
          {t(`${name}_hint`)}
        </span>
      </span>
      <input type="checkbox" role="switch" checked={on} onChange={(e) => set(e.target.checked)} />
    </label>
  );
}
