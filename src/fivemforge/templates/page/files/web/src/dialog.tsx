import { useEffect, useState, type FormEvent } from "react";
import { focusFirst, number, post, t } from "../nui.js";
import { Icon, Sign, useMessages, useSettings, useStage } from "./page";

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
type Choice = { value: Value; label: string; text?: string; disabled?: boolean };
type Data = { kind: "confirm" | "input" | "choose"; title: string; text?: string; yes?: string; no?: string; tone?: "danger"; fields?: Field[]; options?: Choice[] };

const answer = (value: unknown) => post("answer", { value });

export function App() {
  useSettings();
  const [data, setData] = useState<Data | null>(null); // null while the page is closed
  useStage(data !== null);
  useMessages({ open: setData, close: () => setData(null) });
  useEffect(() => {
    if (!data) return;
    const main = document.querySelector<HTMLElement>("[data-first]") ?? document.querySelector<HTMLElement>(".choices button:not(:disabled)");
    if (main) main.focus();
    else focusFirst();
  }, [data]);

  if (!data) return null;
  return (
    <main className="window" role={data.kind === "confirm" ? "alertdialog" : "dialog"} aria-modal="true" aria-labelledby="title" aria-describedby={data.text ? "text" : undefined} data-tone={data.tone ?? ""}>
      <Sign title={data.title} />
      {data.kind === "choose" ? <Choices data={data} /> : <Form data={data} />}
    </main>
  );
}

function Choices({ data }: { data: Data }) {
  return (
    <div className="choices">
      {data.text && (
        <p className="text" id="text">
          {data.text}
        </p>
      )}
      <ul className="scroll">
        {(data.options ?? []).map((o, index) => (
          <li key={index}>
            <button type="button" disabled={o.disabled} onClick={() => answer(o.value)}>
              <strong>{o.label}</strong>
              {o.text && <small>{o.text}</small>}
              <Icon name="arrow" />
            </button>
          </li>
        ))}
      </ul>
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
    <form noValidate onSubmit={submit}>
      {data.text && (
        <p className="text" id="text">
          {data.text}
        </p>
      )}
      {fields.length > 0 && (
        <div className="fields scroll">
          {fields.map((field, i) => (
            <Control key={field.name} field={field} index={i} value={values[i]} error={errors[i]} set={(value) => set(i, value)} />
          ))}
        </div>
      )}
      <div className="actions">
        {/* The safe answer has the focus. */}
        <button className="btn" type="button" data-first={danger ? "" : undefined} onClick={() => post("close")}>
          {data.no ?? t("no")}
        </button>
        <button className={danger ? "btn stop" : "btn go"} type="submit" data-first={danger || fields.length ? undefined : ""}>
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
    <span className="hint" id={`${id}-hint`}>
      {field.hint}
    </span>
  );

  if (field.type === "switch") {
    return (
      <label className="switch">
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
      <label className="field">
        <span>
          {field.label}
          <output>{number(Number(value))}</output>
        </span>
        <input {...common} className="range" type="range" min={field.min ?? 0} max={field.max ?? 100} step={field.step ?? 1} value={Number(value)} onChange={(e) => set(e.target.valueAsNumber)} />
        {hint}
      </label>
    );
  }

  const box = { ...common, className: "input", value: String(value), "aria-invalid": !!error };
  return (
    <label className="field">
      {field.label}
      {field.type === "select" ? (
        <select {...box} onChange={(e) => set(e.target.value)}>
          {field.options?.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      ) : field.type === "area" ? (
        <textarea {...box} className="input scroll" rows={4} maxLength={field.max} onChange={(e) => set(e.target.value)} />
      ) : (
        <input {...box} type="text" inputMode={field.type === "number" ? "decimal" : undefined} maxLength={field.type === "number" ? 16 : field.max} autoComplete="off" spellCheck={false}
          onChange={(e) => set(e.target.value)} />
      )}
      {hint}
      <span className="error" id={`${id}-error`} role="alert" hidden={!error}>
        {error}
      </span>
    </label>
  );
}
