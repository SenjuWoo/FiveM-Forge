import { useEffect, useState, type FormEvent } from "react";
import { focusFirst, number, post, t } from "../kit/nui.js";
import { sound } from "../kit/sound.js";
import { Icon, Window, useMessages, useSettings, useStage } from "./page";

type Value = string | number | boolean | null;
type Field = {
  name: string;
  label: string;
  type?: "text" | "number" | "area" | "select" | "switch" | "range";
  value?: Value;
  hint?: string;
  required?: boolean;
  min?: number;
  max?: number;
  step?: number;
  options?: { value: string; label: string }[];
};
type Choice = { value: Value; label: string; text?: string; icon?: string; disabled?: boolean };
type Data = { kind: "confirm" | "input" | "choose"; title: string; text?: string; icon?: string; yes?: string; no?: string; tone?: "danger"; fields?: Field[]; options?: Choice[] };

const answer = (value: unknown) => post("answer", { value });

export function App() {
  useSettings();
  const [data, setData] = useState<Data | null>(null); // null while the page is closed
  useStage(data !== null);
  useMessages({ open: setData, close: () => setData(null) });
  useEffect(() => {
    if (!data) return;
    sound(data.tone === "danger" ? "notify" : "open");
    const main = document.querySelector<HTMLElement>("[data-first]") ?? document.querySelector<HTMLElement>(".choices .k-row:not(:disabled)");
    if (main) main.focus();
    else focusFirst();
  }, [data]);

  if (!data) return null;
  return (
    <Window title={data.title} icon={data.icon ?? (data.tone === "danger" ? "alert-triangle" : undefined)} width="32rem" role={data.kind === "confirm" ? "alertdialog" : "dialog"} about={data.text ? "text" : undefined}>
      {data.kind === "choose" ? <Choices data={data} /> : <Form data={data} />}
    </Window>
  );
}

function Choices({ data }: { data: Data }) {
  return (
    <div className="k-body k-stack choices">
      {data.text && <p id="text">{data.text}</p>}
      <div className="k-list k-scroll">
        {(data.options ?? []).map((o, index) => (
          <button key={index} className="k-row" type="button" disabled={o.disabled} title={o.disabled ? (o.text ?? o.label) : undefined} onClick={() => answer(o.value)}>
            {o.icon && (
              <span className="k-badge">
                <Icon name={o.icon} />
              </span>
            )}
            <span className="is-grow">
              <strong>{o.label}</strong>
              {o.text && <small>{o.text}</small>}
            </span>
            <Icon name="chevron-right" />
          </button>
        ))}
      </div>
    </div>
  );
}

// ---- forms ---------------------------------------------------------------------------------------------------------------

/** What is in the field when it appears. */
function initial(field: Field): string | number | boolean {
  if (field.type === "switch") return field.value === true;
  if (field.type === "range") return Number(field.value ?? field.min ?? 0);
  if (field.type === "select") return String(field.value ?? field.options?.[0]?.value ?? "");
  return String(field.value ?? "");
}

/** What the script gets. */
function read(field: Field, value: string | number | boolean): Value {
  if (typeof value !== "string") return value;
  const text = value.trim();
  if (field.type !== "number") return text;
  return text === "" ? null : Number(text.replace(",", "."));
}

/** What is wrong with a value, or "". */
function problem(field: Field, value: Value): string {
  if (value === "" || value === null) return field.required ? t("missing") : "";
  if (field.type === "number") {
    if (!Number.isFinite(value)) return t("not_a_number");
    if (field.min != null && Number(value) < field.min) return t("too_small", number(field.min));
    if (field.max != null && Number(value) > field.max) return t("too_big", number(field.max));
  } else if (typeof value === "string" && field.type !== "select") {
    if (field.min != null && value.length < field.min) return t("too_short", field.min);
    if (field.max != null && value.length > field.max) return t("too_long", field.max);
  }
  return "";
}

function Form({ data }: { data: Data }) {
  const fields = data.fields ?? [];
  const [values, setValues] = useState(() => fields.map(initial));
  const [errors, setErrors] = useState<string[]>(() => fields.map(() => ""));
  const danger = data.tone === "danger";

  const set = (index: number, value: string | number | boolean) => {
    setValues(values.map((old, i) => (i === index ? value : old)));
    if (errors[index]) setErrors(errors.map((old, i) => (i === index ? problem(fields[index], read(fields[index], value)) : old)));
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const found = fields.map((field, i) => problem(field, read(field, values[i])));
    setErrors(found);
    const wrong = found.findIndex(Boolean);
    if (wrong >= 0) document.getElementById(`field-${wrong}`)?.focus();
    else answer(data.kind === "confirm" ? true : Object.fromEntries(fields.map((field, i) => [field.name, read(field, values[i])])));
  };

  return (
    <form className="k-body k-stack" noValidate onSubmit={submit}>
      {data.text && <p id="text">{data.text}</p>}
      {fields.length > 0 && (
        <div className="k-stack k-scroll">
          {fields.map((field, i) => (
            <Control key={field.name} field={field} index={i} value={values[i]} error={errors[i]} set={(value) => set(i, value)} />
          ))}
        </div>
      )}
      <div className="k-line actions">
        {/* The safe answer has the focus. */}
        <button className="k-btn" type="button" data-first={danger ? "" : undefined} onClick={() => post("close")}>
          {data.no ?? t("no")}
        </button>
        <button className={danger ? "k-btn is-stop" : "k-btn is-go"} type="submit" data-first={danger || fields.length ? undefined : ""}>
          {data.yes ?? t("yes")}
        </button>
      </div>
    </form>
  );
}

function Control({ field, index, value, error, set }: { field: Field; index: number; value: string | number | boolean; error: string; set: (value: string | number | boolean) => void }) {
  const id = `field-${index}`;
  const common = { id, "data-first": index === 0 ? "" : undefined, "aria-describedby": `${id}-hint ${id}-error` };
  const hint = field.hint && (
    <span className="k-hint" id={`${id}-hint`}>
      {field.hint}
    </span>
  );

  if (field.type === "switch") {
    return (
      <label className="k-switch">
        <span>
          {field.label}
          {hint && <br />}
          {hint}
        </span>
        <input {...common} type="checkbox" role="switch" checked={value === true} onChange={(e) => set(e.target.checked)} />
      </label>
    );
  }
  if (field.type === "range") {
    return (
      <label className="k-field">
        <span>
          {field.label}
          <output className="k-num">{number(Number(value))}</output>
        </span>
        <input {...common} className="k-range" type="range" min={field.min ?? 0} max={field.max ?? 100} step={field.step ?? 1} value={Number(value)} onChange={(e) => set(e.target.valueAsNumber)} />
        {hint}
      </label>
    );
  }

  const box = { ...common, className: "k-input", value: String(value), "aria-invalid": !!error };
  return (
    <label className="k-field">
      <span>{field.label}</span>
      {field.type === "select" ? (
        <select {...box} onChange={(e) => set(e.target.value)}>
          {field.options?.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      ) : field.type === "area" ? (
        <textarea {...box} className="k-input k-scroll" rows={4} maxLength={field.max} onChange={(e) => set(e.target.value)} />
      ) : (
        <input {...box} type="text" inputMode={field.type === "number" ? "decimal" : undefined} maxLength={field.type === "number" ? 16 : field.max} autoComplete="off" spellCheck={false}
          onChange={(e) => set(e.target.value)} />
      )}
      {hint}
      <span className="k-error" id={`${id}-error`} role="alert" hidden={!error}>
        {error}
      </span>
    </label>
  );
}
