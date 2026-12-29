import { useEffect, useState } from "react";
import { post, t } from "../kit/nui.js";
import { sound } from "../kit/sound.js";
import { Empty, Icon, Keys, Search, Tabs, Window, useMessages, useSettings, useStage, useStep } from "./page";
import { Settings, type Language } from "./settings";

type Player = { id: number; name: string; ping: number };
type Roster = { players: Player[]; slots: number };

// A new section is one entry here and one component in <App>.
const SECTIONS = [{ id: "players", icon: "users" }, { id: "settings", icon: "settings" }] as const;
type Section = (typeof SECTIONS)[number]["id"];

export function App({ languages }: { languages: Language[] }) {
  useSettings();
  const [me, setMe] = useState<number | null>(null); // the server id of this player, null while the page is closed
  const [roster, setRoster] = useState<Roster | null>(null); // null until the server has answered
  const [section, setSection] = useState<Section>("players");
  const open = me !== null;

  useStage(open);
  useMessages({
    open(data: { me: number }) {
      setMe(data.me);
      setRoster(null);
      setSection("players");
      sound("open");
    },
    players: setRoster,
    close: () => setMe(null),
  });
  useEffect(() => {
    if (open) document.querySelector<HTMLElement>("input[type=search]")?.focus();
  }, [open]);

  const show = (id: string) => {
    setSection(id as Section);
    document.querySelector<HTMLElement>(`[data-tab="${id}"]`)?.focus();
  };
  useStep((by) => {
    const at = SECTIONS.findIndex((s) => s.id === section);
    show(SECTIONS[(at + by + SECTIONS.length) % SECTIONS.length].id);
  });

  if (!open) return null;
  return (
    <Window title={t("title")} icon="users-group" width="62rem" height="44rem" foot={<Keys />} side={<span className="k-chip online">{roster ? `${roster.players.length} / ${roster.slots}` : "–"}</span>}>
      <div className="k-split">
        <Tabs list={SECTIONS.map((s) => ({ ...s, label: t(s.id) }))} current={section} pick={show} column />
        <div className="k-pane view">{section === "players" ? <Players me={me} players={roster?.players ?? null} /> : <Settings languages={languages} />}</div>
      </div>
    </Window>
  );
}

const COLUMNS = ["id", "name", "ping"] as const;

function Players({ me, players }: { me: number; players: Player[] | null }) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ by: (typeof COLUMNS)[number]; up: boolean }>({ by: "id", up: true });

  const wanted = query.trim().toLowerCase();
  const list = (players ?? []).filter((p) => p.name.toLowerCase().includes(wanted) || String(p.id) === wanted);
  list.sort((a, b) => (sort.by === "name" ? a.name.localeCompare(b.name) : a[sort.by] - b[sort.by]) * (sort.up ? 1 : -1));

  return (
    <div className="k-stack players">
      <div className="k-line">
        <Search value={query} typed={setQuery} />
        <button className="k-btn" type="button" onClick={() => post("refresh")}>
          <Icon name="refresh" />
          {t("refresh")}
        </button>
      </div>
      <div className="k-scroll roster">
        {list.length > 0 ? (
          <table className="k-table">
            <thead>
              <tr>
                {COLUMNS.map((by) => (
                  <th key={by} className={by === "ping" ? "is-right" : undefined} scope="col" data-by={by} aria-sort={by !== sort.by ? undefined : sort.up ? "ascending" : "descending"}>
                    <button type="button" onClick={() => setSort({ by, up: sort.by === by ? !sort.up : true })}>
                      <span>{t(`column_${by}`)}</span>
                      <Icon name="arrow-down" />
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {list.map((p) => (
                <tr key={p.id} className={p.id === me ? "is-on" : undefined}>
                  <td>{p.id}</td>
                  <td>
                    <span className="who">
                      {p.name}
                      {p.id === me && <span className="k-chip">{t("you")}</span>}
                    </span>
                  </td>
                  <td className="is-right k-num">
                    <span className={p.ping > 150 ? "is-bad" : p.ping > 90 ? "is-warn" : undefined}>{p.ping} ms</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : players ? (
          <Empty icon="user-search" title={t("nobody")} hint={t("nobody_hint")} />
        ) : (
          <Empty icon="refresh" title={t("loading")} />
        )}
      </div>
    </div>
  );
}
