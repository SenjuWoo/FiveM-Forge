---
title: An economy that stays alive
summary: Prices in hours of work, hours until a car read from a server, a design played before it opens, where money comes from and goes, numbers of an example city, how inflation shows, and changing prices on a running server
group: server
keywords: economy, inflation, prices, how much should a job pay, salary, payout, balance, money sink, wages, too much money, rich players, price list, taxes, wirtschaft, preise, lohn, economia, precios
---
Decide one number first: what an honest hour of work earns. Every price is then a number of hours. The rest of the city is arithmetic.

| Thing | Hours of work | At 2,000 an hour |
|---|---|---|
| food and drink for an hour | 0.05 | 100 |
| phone, clothes | 0.5 | 1,000 |
| driving licence | 1 | 2,000 |
| first used car | 6 to 10 | 15,000 |
| good car | 40 | 80,000 |
| flat | 60 | 120,000 |
| house | 200 | 400,000 |
| dream car, club | 400 and more | 800,000 |

These are an example to start from, not a rule. The test is a question: can a new player do something fun on the first evening, and does a player of three months still want something?

## Let the forge read and play it

```
fivemforge economy my_server --out economy
fivemforge economy economy/design.json --days 180 --out economy
fivemforge economy new my_economy.json
```

The first line reads wages, shops, car dealers and what players can sell, also of a framework it has never seen: hours until a cheap and a dear car, things sold for more than a shop asks, numbers far away from their neighbours. `not_in_these_numbers` says what was missing, above all what admins set in the game. It writes a page with charts and `design.json`.

The second plays a design with invented players: money made and destroyed, rich and poor, who reaches which goal. The third starts without a server.

| In a design | Meaning |
|---|---|
| `players`, `new_players_per_day`, `leaving_percent_per_day`, `hours_per_day`, `start_money` | who plays, and how much |
| `incomes` | `per_hour`, `share` (how many of 100 do it), `lost_percent` (police, failed runs) |
| `sinks` | `per_hour`, `per_day`, or `percent_of_income` for a tax |
| `goals` | `price`, and `back_percent` when it can be sold later |

The same `--seed` gives the same result. Use it to compare two designs, not as a forecast.

## Sources and sinks

Money appears in one place and has to disappear in another. Trade between players moves it and changes nothing.

| Appears | Disappears |
|---|---|
| wages, jobs, deliveries | food, fuel, repairs, tolls |
| selling to a shop of the server | cars and houses bought from the server |
| robberies, drugs sold to peds | fines, hospital, impound |
| bonuses from staff | rent, tax on big accounts, fees for sending money |

- Pay by result, not by time: a wage for standing around rewards an open game with nobody at it.
- Per hour, a crime pays two to three times the honest work, **after** the risk: police, prison, losing the tools.
- Every job needs an end per hour: a cooldown, a way, a limited number of goods. Else a script on a player's PC finds the fastest loop.
- Big sinks people like: a rare plate, a paint, a business, a party.

## See inflation

Keep a line for each change of money with its reason (`fivemforge guide logging`), then ask the database once a week. With a table `money_log (character_id, amount, reason, created_at)`:

```sql
-- what makes money, what takes it
SELECT reason, SUM(amount) AS total, COUNT(*) AS times FROM money_log
WHERE created_at > NOW() - INTERVAL 7 DAY GROUP BY reason ORDER BY total DESC;
```

```sql
-- who earned far more than the others
SELECT character_id, SUM(amount) AS earned FROM money_log
WHERE amount > 0 AND created_at > NOW() - INTERVAL 1 DAY GROUP BY character_id ORDER BY earned DESC LIMIT 20;
```

`fivemforge db query "SELECT ..." --server <server>` runs one. Signs: the sum of all accounts grows faster than the hours played; the middle player (not the average) can buy the dream car; players trade in goods instead of money.

One reason far above the others is a broken job or an exploit, long before it is a rich city. Look at the code of that reason first: `fivemforge surface <resource>`.

## Change prices while people play

- Down with income is felt as a punishment, up with prices as a season. Add a sink before you cut a wage.
- One change a week, announced, and then look at the same two queries.
- Never take money away by a script without a backup: `fivemforge server backup`.
- A new start (wipe) needs weeks of notice and something that stays: name, clothes, a badge.

Change the numbers in one place: `fivemforge catalog <server> items` and `fivemforge catalog <server> jobs` show where they stand. Prices belong into server files or the database, never into a file the client sends back: `fivemforge guide security`.
