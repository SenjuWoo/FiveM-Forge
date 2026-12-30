# routing

**plan understands how people ask.** In English, German and Spanish, with slang, typing errors, and names of cars, weapons and peds.
It answers in one of four ways, named in `kind`:

- `do`: the steps, with your framework and names filled in, and `fill_in` for what only you know.
- `choose`: three to five ways, each in one plain sentence with its command. It never pretends to be sure.
- `ask`: no thing was named; the question to answer and where to look.
- `gap`: no tool makes this (a script for another game, a cheat, a finished casino). It says so, and what comes nearest.

`fivemforge plan --menu` shows everything that can be made, by area; `plan --menu vehicles` one area; `plan --route add-job qbox` the steps of one route.

**next: from the wish to finished work.** `fivemforge plan "a taxi job for esx" --start .` keeps the steps in the folder. `fivemforge next` says
what is made, what was checked and whether the files changed since, and the one command to run now. Commands tick their steps by themselves.
Several jobs, notes, another model, another day: everything stands in `.fivemforge-jobs.json`.

**Is anything of mine in it?** What `new` makes passes its checks at once. `check`, `package` and `next` now say `still_the_template` until something
of yours is in it, and `make_it_yours` names file and line of the places, prices, items and texts to begin with.

**explain answers for every family of errors**: Lua, pages, database, txAdmin, ports and files, streaming, crash windows. The exact row comes first;
without one the general answer names what this line is about. Text typed from memory (`doesnt exist`) is understood.

**search** finds recipes and single command actions too, uses the words of `plan`, and takes German and Spanish.
**guide `<word>`** opens the section that is about the word, or lists the sections; it never opens a page about something else.

New guide: `jobs` (how to ask, the four answers, working on with `next`).

For who reads the JSON: `plan` has `kind`; when it is not sure, `choose` holds the ways, `route` the likeliest one, and there are no `steps`;
`also_needs[].next` and the hits of `search` open a route with `plan --route <id>`.
