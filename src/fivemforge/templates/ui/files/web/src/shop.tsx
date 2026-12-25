import { useEffect, useRef, useState } from "react";
import { focusFirst, number, post, t } from "../nui.js";
import { Icon, Keys, Sign, useMessages, useSettings, useStage, useStep } from "./page";

type Good = { item: string; label: string; price: number; category: string; image?: string };
type Balance = { cash: number; bank: number };
type Shop = { label: string; categories: { id: string; label: string }[]; goods: Good[]; maxPerItem: number; balance: Balance };
type Result = { ok: boolean; text: string; total?: number; balance?: Balance };

const money = (amount: number) => `$${number(amount)}`;
const picture = (path: string) => path.replace(/^nui:\/\/([^/]+)/, "https://cfx-nui-$1");

export function App() {
  useSettings();
  const [shop, setShop] = useState<Shop | null>(null); // null while the page is closed
  const [section, setSection] = useState(0); // 0 is everything, then the categories
  const [query, setQuery] = useState("");
  const [basket, setBasket] = useState<ReadonlyMap<string, number>>(new Map());
  const [paying, setPaying] = useState(false);
  const [said, setSaid] = useState<{ text: string; ok: boolean } | null>(null);
  const nav = useRef<HTMLElement>(null);
  const aside = useRef<HTMLElement>(null);

  useStage(shop !== null);
  useMessages({
    open(data: Shop) {
      setShop(data);
      setSection(0);
      setQuery("");
      setBasket(new Map());
      setPaying(false);
      setSaid(null);
    },
    result({ ok, text, total, balance }: Result) {
      setPaying(false);
      setSaid({ text: t(text, number(total ?? 0)), ok });
      if (ok) setBasket(new Map());
      if (balance) setShop((s) => s && { ...s, balance });
    },
    close: () => setShop(null),
  });

  const open = shop !== null;
  useEffect(() => {
    if (!open) return;
    const good = document.querySelector<HTMLElement>(".good");
    if (good) good.focus();
    else focusFirst();
  }, [open]);
  useEffect(() => {
    // The button that had the focus is gone or cannot be used any more.
    if (open && (document.activeElement === document.body || document.activeElement?.matches(":disabled"))) aside.current?.querySelector<HTMLElement>("button:not(:disabled)")?.focus();
  });

  const show = (index: number) => {
    setSection(index);
    (nav.current?.children[index] as HTMLElement | undefined)?.focus();
  };
  useStep((by) => {
    const all = (shop?.categories.length ?? 0) + 1;
    show((section + by + all) % all);
  });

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

  const category = shop.categories[section - 1]?.id;
  const wanted = query.trim().toLowerCase();
  const goods = shop.goods.filter((g) => (!category || g.category === category) && g.label.toLowerCase().includes(wanted));
  const lines = [...basket].map(([item, count]) => ({ ...shop.goods.find((g) => g.item === item)!, count }));
  const total = lines.reduce((sum, line) => sum + line.price * line.count, 0);

  return (
    <main className="window" role="dialog" aria-modal="true" aria-labelledby="title">
      <Sign title={shop.label} />
      <div className="body">
        <nav ref={nav}>
          {[t("all"), ...shop.categories.map((c) => c.label)].map((label, index) => (
            <button key={index} type="button" aria-current={index === section ? "page" : undefined} onClick={() => show(index)}>
              {label}
              <Icon name="arrow" />
            </button>
          ))}
        </nav>
        <div className="shelves">
          <input className="input" type="search" value={query} placeholder={t("search")} aria-label={t("search")} onChange={(e) => setQuery(e.target.value)} />
          <div className="goods scroll">
            {goods.map((g) => (
              <button key={g.item} className="good" type="button" aria-label={`${t("add", g.label)}, ${money(g.price)}`} data-item={g.item} onClick={() => put(g.item, (basket.get(g.item) ?? 0) + 1)}>
                <strong>{g.label}</strong>
                <span className="price">{money(g.price)}</span>
                {g.image && <img src={picture(g.image)} alt="" />}
                {basket.has(g.item) && <span className="count">{basket.get(g.item)}</span>}
              </button>
            ))}
            {goods.length === 0 && (
              <div className="empty">
                <strong>{t("nothing")}</strong>
                {t("nothing_hint")}
              </div>
            )}
          </div>
        </div>
        <aside ref={aside} className="basket">
          <h2>{t("basket")}</h2>
          {lines.length > 0 ? (
            <ul className="scroll">
              {lines.map((line) => (
                <li key={line.item}>
                  <strong>{line.label}</strong>
                  <div className="stepper">
                    <button className="icon-btn" type="button" disabled={paying} aria-label={t("less", line.label)} data-key={`${line.item}-1`} onClick={() => put(line.item, line.count - 1)}>
                      <Icon name="minus" />
                    </button>
                    <output>{line.count}</output>
                    <button className="icon-btn" type="button" disabled={paying || line.count >= shop.maxPerItem} aria-label={t("more", line.label)} data-key={`${line.item}1`} onClick={() => put(line.item, line.count + 1)}>
                      <Icon name="plus" />
                    </button>
                  </div>
                  <span>{money(line.price * line.count)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="empty">
              <strong>{t("basket_empty")}</strong>
              {t("basket_hint")}
            </div>
          )}
          <p className="total">
            {t("total")}
            <output>{money(total)}</output>
          </p>
          <div className="pay">
            {(["cash", "bank"] as const).map((account) => (
              <button key={account} className="btn go" type="button" disabled={paying || !total || total > shop.balance[account]} data-key={account} onClick={() => pay(account)}>
                {t(`pay_${account}`)}
                <small>{money(shop.balance[account])}</small>
              </button>
            ))}
          </div>
          <p className={`said ${said?.ok === false ? "bad-news" : "good-news"}`} role="status">
            {said?.text}
          </p>
        </aside>
      </div>
      <Keys />
    </main>
  );
}
