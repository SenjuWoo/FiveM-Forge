import { useEffect, useRef, useState } from "react";
import { change, t } from "../nui.js";
import { useSettings } from "./page";

export type Language = { id: string; label: string };

export function Settings({ languages }: { languages: Language[] }) {
  const { scale, calm, language } = useSettings();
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
    <div className="settings">
      <label className="field">
        <span>
          {t("scale")}
          <output>{Math.round(draft * 100)} %</output>
        </span>
        <input ref={range} className="range" type="range" min={0.8} max={1.3} step={0.05} value={draft} aria-label={t("scale")} data-first=""
          onChange={(e) => setDraft(e.target.valueAsNumber)} />
      </label>
      <label className="switch">
        <span>
          {t("calm")}
          <br />
          <span className="hint">{t("calm_hint")}</span>
        </span>
        <input type="checkbox" role="switch" checked={calm} onChange={(e) => change({ calm: e.target.checked })} />
      </label>
      <label className="field">
        {t("language")}
        <select className="input" value={language} onChange={(e) => change({ language: e.target.value })}>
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
