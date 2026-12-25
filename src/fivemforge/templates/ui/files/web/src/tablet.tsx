import { useEffect, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import type { ICONS } from "../icons.js";
import { focusFirst, number, post, t } from "../nui.js";
import { CloseButton, Icon, useBack, useMessages, useSettings, useStage } from "./page";
import { Settings, type Language } from "./settings";

type Place = { id: number; label: string; area: string; metres: number };
type Note = { title: string; text: string };
type Data = { clock: string; metric: boolean; places: Place[]; notes: Note[]; maxNotes: number };

// A new app is one entry here and one component in <Tablet>.
const APPS: { id: "places" | "notes" | "settings"; look: string; icon: keyof typeof ICONS }[] = [
  { id: "places", look: "places", icon: "pin" },
  { id: "notes", look: "notes", icon: "note" },
  { id: "settings", look: "settings-app", icon: "gear" },
];

export function App({ languages }: { languages: Language[] }) {
  useSettings();
  const [data, setData] = useState<Data | null>(null); // null while the page is closed
  const [app, setApp] = useState<(typeof APPS)[number] | null>(null); // null on the home screen
  const last = useRef("places"); // where the focus goes on the home screen

  useStage(data !== null);
  useMessages({
    open(sent: Data) {
      last.current = "places";
      setApp(null);
      setData(sent);
    },
    clock: (clock: string) => setData((d) => d && { ...d, clock }),
    close: () => setData(null),
  });
  const home = () => setApp(null);
  useBack(() => {
    if (!app) return false;
    home();
    return true;
  });
  const shown = data ? app?.id ?? "home" : null;
  useEffect(() => {
    if (shown === "home") document.querySelector<HTMLElement>(`.${last.current}`)?.focus();
    else if (shown) focusFirst();
  }, [shown]);

  if (!data) return null;
  return (
    <main className="window device" role="dialog" aria-modal="true" aria-label={t(app?.id ?? "home")}>
      <div className="screen">
        <div className="status">
          {app ? <time>{data.clock}</time> : <span />}
          <CloseButton />
        </div>
        {!app && (
          <div className="home">
            <time>{data.clock}</time>
            <div className="apps">
              {APPS.map((a) => (
                <button key={a.id} className={a.look} type="button" onClick={() => { last.current = a.look; setApp(a); }}>
                  <span className="app-sign">
                    <Icon name={a.icon} />
                  </span>
                  {t(a.id)}
                </button>
              ))}
            </div>
          </div>
        )}
        {app?.id === "places" && <Places places={data.places} metric={data.metric} home={home} />}
        {app?.id === "notes" && <Notes notes={data.notes} max={data.maxNotes} home={home} save={(notes) => setData({ ...data, notes })} />}
        {app?.id === "settings" && (
          <section className="app">
            <AppHeader title={t("settings")} home={home} />
            <Settings languages={languages} />
          </section>
        )}
      </div>
    </main>
  );
}

function AppHeader({ title, home, children }: { title: string; home: () => void; children?: ReactNode }) {
  return (
    <header>
      <button className="icon-btn back" type="button" aria-label={t("home")} onClick={home}>
        <Icon name="arrow" />
      </button>
      <h1>{title}</h1>
      {children}
    </header>
  );
}

// ---- places ------------------------------------------------------------------------------------------------------------

function distance(metres: number, metric: boolean) {
  if (metric) return metres < 1000 ? `${Math.round(metres / 10) * 10} m` : `${number(Math.round(metres / 100) / 10)} km`;
  const miles = metres / 1609.34;
  return miles < 0.2 ? `${Math.round((metres * 3.28084) / 50) * 50} ft` : `${number(Math.round(miles * 10) / 10)} mi`;
}

function Places({ places, metric, home }: { places: Place[]; metric: boolean; home: () => void }) {
  const [target, setTarget] = useState("");
  const go = async (place: Place) => {
    const answer = await post("waypoint", { id: place.id });
    if (answer?.ok) setTarget(place.label);
  };
  return (
    <section className="app">
      <AppHeader title={t("places")} home={home} />
      <div className="sign guide">
        <ul className="scroll">
          {places.map((place) => (
            <li key={place.id}>
              <button type="button" onClick={() => go(place)}>
                <span>{place.label}</span>
                <small>{place.area}</small>
                <span>{distance(place.metres, metric)}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <p className="said" role="status">
        {target ? t("waypoint_set", target) : t("places_hint")}
      </p>
    </section>
  );
}

// ---- notes -------------------------------------------------------------------------------------------------------------

function Notes({ notes, max, home, save }: { notes: Note[]; max: number; home: () => void; save: (notes: Note[]) => void }) {
  const [selected, setSelected] = useState(0);
  const timer = useRef(0);
  const title = useRef<HTMLInputElement>(null);
  const note: Note | undefined = notes[selected];

  const store = (next: Note[]) => {
    save(next);
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => post("notes", next), 400);
  };
  const edit = (change: Partial<Note>) => store(notes.map((n, i) => (i === selected ? { ...n, ...change } : n)));
  const add = () => {
    flushSync(() => {
      store([{ title: "", text: "" }, ...notes]);
      setSelected(0);
    });
    title.current?.focus();
  };
  const remove = () => {
    flushSync(() => {
      store(notes.filter((_, i) => i !== selected));
      setSelected(0);
    });
    focusFirst();
  };

  return (
    <section className="app">
      <AppHeader title={t("notes")} home={home}>
        <button className="btn go" type="button" data-first="" disabled={notes.length >= max} onClick={add}>
          <Icon name="plus" />
          {t("new_note")}
        </button>
      </AppHeader>
      <div className="notebook">
        <ul className="scroll">
          {notes.map((n, i) => (
            <li key={i}>
              <button type="button" aria-current={i === selected ? "true" : undefined} onClick={() => setSelected(i)}>
                {n.title.trim() || t("untitled")}
              </button>
            </li>
          ))}
        </ul>
        {note ? (
          <div className="editor">
            <input ref={title} className="input" value={note.title} maxLength={60} placeholder={t("note_title")} aria-label={t("note_title")} onChange={(e) => edit({ title: e.target.value })} />
            <textarea className="input scroll" value={note.text} maxLength={4000} placeholder={t("note_text")} aria-label={t("note_text")} onChange={(e) => edit({ text: e.target.value })} />
            <button className="btn stop" type="button" onClick={remove}>
              {t("delete")}
            </button>
          </div>
        ) : (
          <div className="empty">
            <strong>{t("no_notes")}</strong>
            {t("no_notes_hint")}
          </div>
        )}
      </div>
      {notes.length >= max && (
        <p className="said" role="status">
          {t("notes_full", max)}
        </p>
      )}
    </section>
  );
}
