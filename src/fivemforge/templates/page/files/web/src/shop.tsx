import { useEffect, useRef, useState } from "react";
import { focusFirst, number, post, t } from "../kit/nui.js";
import { sound } from "../kit/sound.js";
import { Art, Empty, Icon, Keys, Search, Tabs, Window, useMessages, useSettings, useStage, useStep } from "./page";

type Good = { item: string; label: string; price: number; category: string; image?: string; icon?: string };
type Balance = { cash: number; bank: number };
type Shop = { label: string; categories: { id: string; label: string }[]; goods: Good[]; maxPerItem: number; balance: Balance };
type Result = { ok: boolean; text: string; total?: number; balance?: Balance };

const WAYS = [["cash", "cash"], ["bank", "credit-card"]] as const; // where the money comes from, and its icon
const money = (amount: number) => `$${number(amount)}`;

export function App() {
  useSettings();
  const [shop, setShop] = useState<Shop | null>(null); // null while the page is closed
  const [section, setSection] = useState(""); // a category id, "" for everything
  const [query, setQuery] = useState("");
  const [basket, setBasket] = useState<ReadonlyMap<string, number>>(new Map());
  const [paying, setPaying] = useState(false);
  const [said, setSaid] = useState<{ text: string; ok: boolean } | null>(null);
  const aside = useRef<HTMLElement>(null);

  useStage(shop !== null);
  useMessages({
    open(data: Shop) {
      setShop(data);
      setSection("");
      setQuery("");
      setBasket(new Map());
      setPaying(false);
      setSaid(null);
      sound("open");
    },
    result({ ok, text, total, balance }: Result) {
      setPaying(false);
      setSaid({ text: t(text, number(total ?? 0)), ok });
      sound(ok ? "coin" : "error");
      if (ok) setBasket(new Map());
      if (balance) setShop((s) => s && { ...s, balance });
    },
    close: () => setShop(null),
  });

  const open = shop !== null;
  useEffect(() => {
    if (!open) return;
    const good = document.querySelector<HTMLElement>(".k-ware");
    if (good) good.focus();
    else focusFirst();
  }, [open]);
  useEffect(() => {
    // The button that had the focus is gone or cannot be used any more.
    if (open && (document.activeElement === document.body || document.activeElement?.matches(":disabled"))) aside.current?.querySelector<HTMLElement>("button:not(:disabled)")?.focus();
  });

  const sections = [{ id: "", label: t("all") }, ...(shop?.categories ?? [])];
  const show = (id: string) => {
    setSection(id);
    document.querySelector<HTMLElement>(`[data-tab="${id}"]`)?.focus();
  };
  useStep((by) => show(sections[(sections.findIndex((s) => s.id === section) + by + sections.length) % sections.length].id));

  if (!shop) return null;

  const put = (item: string, count: number) => {
    if (paying) return;
    const next = new Map(basket);
    if (count > 0) next.set(item, Math.min(count, shop.maxPerItem));
    else next.delete(item);
    setBasket(next);
    setSaid(null);
  };
  const pay = async (account: keyof Balance) => {
    setPaying(true);
    const answer = await post("buy", { account, lines: [...basket].map(([item, count]) => ({ item, count })) });
    if (answer?.ok) return; // the server's result comes as a message
    setPaying(false);
    setSaid({ text: t("refused"), ok: false });
  };

  const wanted = query.trim().toLowerCase();
  const goods = shop.goods.filter((g) => (!section || g.category === section) && g.label.toLowerCase().includes(wanted));
  const lines = [...basket].map(([item, count]) => ({ ...shop.goods.find((g) => g.item === item)!, count }));
  const total = lines.reduce((sum, line) => sum + line.price * line.count, 0);

  return (
    <Window title={shop.label} icon="shopping-bag" width="80rem" height="50rem" foot={<Keys />}>
      <div className="k-split shop">
        <div className="k-pane shelves">
          <div className="k-line">
            <div className="sections">
              <Tabs list={sections} current={section} pick={show} />
            </div>
            <Search value={query} typed={setQuery} />
          </div>
          <div className="k-wares k-scroll">
            {goods.map((g) => (
              <button key={g.item} className="k-card k-ware" type="button" aria-label={`${t("add", g.label)}, ${money(g.price)}`} data-item={g.item} onClick={() => put(g.item, (basket.get(g.item) ?? 0) + 1)}>
                <Art name={g.label} image={g.image} icon={g.icon} />
                <footer>
                  <strong>{g.label}</strong>
                  <span className="k-num">{money(g.price)}</span>
                </footer>
                {basket.has(g.item) && <span className="k-count">{basket.get(g.item)}</span>}
              </button>
            ))}
            {goods.length === 0 && <Empty icon="search" title={t("nothing")} hint={t("nothing_hint")} />}
          </div>
        </div>
        <aside ref={aside} className="k-side k-pane basket">
          <h2 className="k-h2">{t("basket")}</h2>
          {lines.length > 0 ? (
            <ul className="k-scroll lines">
              {lines.map((line) => (
                <li key={line.item}>
                  <Art name={line.label} image={line.image} icon={line.icon} />
                  <div>
                    <strong>{line.label}</strong>
                    <span className="k-num">{money(line.price * line.count)}</span>
                  </div>
                  <div className="k-stepper">
                    <button className="k-btn is-icon" type="button" disabled={paying} aria-label={t("less", line.label)} data-key={`${line.item}-1`} onClick={() => put(line.item, line.count - 1)}>
                      <Icon name="minus" />
                    </button>
                    <output>{line.count}</output>
                    <button className="k-btn is-icon" type="button" disabled={paying || line.count >= shop.maxPerItem} title={line.count >= shop.maxPerItem ? t("most") : undefined} aria-label={t("more", line.label)} data-key={`${line.item}1`} onClick={() => put(line.item, line.count + 1)}>
                      <Icon name="plus" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <Empty icon="basket" title={t("basket_empty")} hint={t("basket_hint")} />
          )}
          <div className="total">
            <p>
              <span>{t("total")}</span>
              <output className="k-num">{money(total)}</output>
            </p>
            <div className="ways">
              {WAYS.map(([account, icon]) => {
                const short = total > shop.balance[account];
                return (
                  <div key={account} className="way">
                    <button className="k-btn is-go is-wide" type="button" disabled={paying || !total || short} aria-describedby={`have-${account}`} data-key={account} onClick={() => pay(account)}>
                      <Icon name={icon} />
                      {t(`pay_${account}`)}
                    </button>
                    <small id={`have-${account}`} className={total && short ? "is-bad" : "k-muted"}>
                      {total ? t("you_have", money(shop.balance[account])) : t("basket_first")}
                    </small>
                  </div>
                );
              })}
            </div>
            <p className={`k-said ${said?.ok === false ? "is-bad" : "is-good"}`} role="status">
              {said?.text}
            </p>
          </div>
        </aside>
      </div>
    </Window>
  );
}
