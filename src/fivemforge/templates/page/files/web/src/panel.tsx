import { useEffect, useRef, useState } from "react";
import { focusFirst, post, t } from "../nui.js";
import { Icon, Keys, Sign, useMessages, useSettings, useStage, useStep } from "./page";
import { Settings, type Language } from "./settings";

type Player = { id: number; name: string; ping: number };
type Roster = { players: Player[]; slots: number };

const SECTIONS = ["players", "settings"] as const;
const COLUMNS = ["id", "name", "ping"] as const;

export function App({ languages }: { languages: Language[] }) {
  useSettings();
  const [me, setMe] = useState<number | null>(null); // the server id of this player, null while the page is closed
  const [roster, setRoster] = useState<Roster | null>(null); // null until the server has answered
  const [section, setSection] = useState<(typeof SECTIONS)[number]>("players");
  const nav = useRef<HTMLElement>(null);
  const open = me !== null;

  useStage(open);
  useMessages({
    open(data: { me: number }) {
      setMe(data.me);
      setRoster(null);
      setSection("players");
    },
    players: setRoster,
    close: () => setMe(null),
  });
  useEffect(() => {
    if (open) focusFirst();
  }, [open]);

  const show = (index: number) => {
    setSection(SECTIONS[index]);
    (nav.current?.children[index] as HTMLElement | undefined)?.focus();
  };
  useStep((by) => show((SECTIONS.indexOf(section) + by + SECTIONS.length) % SECTIONS.length));

  if (!open) return null;
  return (
    <main className="window" role="dialog" aria-modal="true" aria-labelledby="title">
      <Sign title={t("title")}>
        <div className="tab-sign">{roster ? `${roster.players.length} / ${roster.slots}` : "–"}</div>
      </Sign>
      <div className="body">
        <nav ref={nav}>
          {SECTIONS.map((id, index) => (
            <button key={id} type="button" aria-current={id === section ? "page" : undefined} onClick={() => show(index)}>
              {t(id)}
              <Icon name="arrow" />
            </button>
          ))}
        </nav>
        <div className="view">{section === "players" ? <Players me={me} players={roster?.players ?? null} /> : <Settings languages={languages} />}</div>
      </div>
      <Keys />
    </main>
  );
}

function Players({ me, players }: { me: number; players: Player[] | null }) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ by: (typeof COLUMNS)[number]; up: boolean }>({ by: "id", up: true });

  const wanted = query.trim().toLowerCase();
  const list = (players ?? []).filter((p) => p.name.toLowerCase().includes(wanted) || String(p.id) === wanted);
  list.sort((a, b) => (sort.by === "name" ? a.name.localeCompare(b.name) : a[sort.by] - b[sort.by]) * (sort.up ? 1 : -1));

  return (
    <>
      <div className="tools">
        <input className="input" type="search" value={query} placeholder={t("search")} aria-label={t("search")} data-first="" onChange={(e) => setQuery(e.target.value)} />
        <button className="btn" type="button" onClick={() => post("refresh")}>
          <Icon name="refresh" />
          {t("refresh")}
        </button>
      </div>
      <div className="roster scroll">
        {list.length > 0 ? (
          <table>
            <thead>
              <tr>
                {COLUMNS.map((by) => (
                  <th key={by} scope="col" data-by={by} aria-sort={by !== sort.by ? undefined : sort.up ? "ascending" : "descending"}>
                    <button type="button" onClick={() => setSort({ by, up: sort.by === by ? !sort.up : true })}>
                      {t(`column_${by}`)}
                      <Icon name="arrow" />
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {list.map((p) => (
                <tr key={p.id} className={p.id === me ? "me" : undefined}>
                  <td>{p.id}</td>
                  <td className="who" data-you={t("you")}>
                    {p.name}
                  </td>
                  <td className={p.ping > 150 ? "slow" : undefined}>{p.ping} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : players ? (
          <div className="empty">
            <strong>{t("nobody")}</strong>
            {t("nobody_hint")}
          </div>
        ) : (
          <div className="empty">{t("loading")}</div>
        )}
      </div>
    </>
  );
}
