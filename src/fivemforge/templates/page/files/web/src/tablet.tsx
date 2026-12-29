import { useEffect, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { focusFirst, number, post, t } from "../kit/nui.js";
import { sound } from "../kit/sound.js";
import { CloseButton, Empty, Icon, useBack, useMessages, useSettings, useStage, vars } from "./page";
import { Settings, type Language } from "./settings";

type Place = { id: number; label: string; area: string; metres: number };
type Note = { title: string; text: string };
type Data = { clock: string; metric: boolean; places: Place[]; notes: Note[]; maxNotes: number };

// A new app is one entry here and one component in <Tablet>.
const APPS = [
  { id: "places", icon: "map-pin", colour: "#1f7a4d" },
  { id: "notes", icon: "note", colour: "#b5791a" },
  { id: "settings", icon: "settings", colour: "#4b5563" },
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
      sound("open");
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
    if (shown === "home") document.querySelector<HTMLElement>(`[data-app="${last.current}"]`)?.focus();
    else if (shown) focusFirst();
  }, [shown]);

  if (!data) return null;
  return (
    <main className="device" role="dialog" aria-modal="true" aria-label={t(app?.id ?? "home")}>
      <div className={app ? "screen" : "screen is-home"}>
        <div className="status">
          <time className="k-num">{data.clock}</time>
          <span className="k-line">
            <Icon name="wifi" />
            <Icon name="battery-3" />
            <CloseButton />
          </span>
        </div>
        {!app && (
          <div className="home">
            <div className="now">
              <time className="k-num">{data.clock}</time>
            </div>
            <div className="apps">
              {APPS.map((a) => (
                <button key={a.id} className="app" type="button" data-app={a.id} onClick={() => { last.current = a.id; setApp(a); }}>
                  <span className="tile" style={vars({ "--tile": a.colour })}>
                    <Icon name={a.icon} />
                  </span>
                  <span>{t(a.id)}</span>
                </button>
              ))}
            </div>
          </div>
        )}
        {app?.id === "places" && <Places places={data.places} metric={data.metric} home={home} />}
        {app?.id === "notes" && <Notes notes={data.notes} max={data.maxNotes} home={home} save={(notes) => setData({ ...data, notes })} />}
        {app?.id === "settings" && (
          <section className="app-view">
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
    <header className="k-line">
      <button className="k-btn is-icon back" type="button" aria-label={t("home")} onClick={home}>
        <Icon name="arrow-left" />
      </button>
      <h1 className="k-h2 is-grow">{title}</h1>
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
    if (!answer?.ok) return;
    setTarget(place.label);
    sound("success");
  };
  return (
    <section className="app-view">
      <AppHeader title={t("places")} home={home} />
      <div className="k-scroll k-list is-group">
        {places.map((place) => (
          <button key={place.id} className="k-row" type="button" onClick={() => go(place)}>
            <Icon name="map-pin" />
            <span className="is-grow">
              {place.label}
              <small>{place.area}</small>
            </span>
            <span className="k-num">{distance(place.metres, metric)}</span>
          </button>
        ))}
      </div>
      <p className={target ? "k-said is-good" : "k-said k-muted"} role="status">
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
    <section className="app-view">
      <AppHeader title={t("notes")} home={home}>
        <button className="k-btn is-go" type="button" data-first="" disabled={notes.length >= max} onClick={add}>
          <Icon name="plus" />
          {t("new_note")}
        </button>
      </AppHeader>
      <div className="notebook">
        <div className="k-list k-scroll">
          {notes.map((n, i) => (
            <button key={i} className="k-row" type="button" aria-current={i === selected ? "true" : undefined} onClick={() => setSelected(i)}>
              <span>
                {n.title.trim() || t("untitled")}
                <small>{n.text.split("\n")[0].slice(0, 40)}</small>
              </span>
            </button>
          ))}
        </div>
        {note ? (
          <div className="editor">
            <input ref={title} className="k-input" value={note.title} maxLength={60} placeholder={t("note_title")} aria-label={t("note_title")} onChange={(e) => edit({ title: e.target.value })} />
            <textarea className="k-input k-scroll" value={note.text} maxLength={4000} placeholder={t("note_text")} aria-label={t("note_text")} onChange={(e) => edit({ text: e.target.value })} />
            <button className="k-btn is-stop" type="button" onClick={remove}>
              <Icon name="trash" />
              {t("delete")}
            </button>
          </div>
        ) : (
          <Empty icon="note" title={t("no_notes")} hint={t("no_notes_hint")} />
        )}
      </div>
      {notes.length >= max && (
        <p className="k-said is-warn" role="status">
          {t("notes_full", max)}
        </p>
      )}
    </section>
  );
}
