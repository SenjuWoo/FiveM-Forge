---
title: From a rough idea to a finished thing on this server
summary: Work out what the person means, build it the way their server does it, forget no place, make it quick to try
group: start
keywords: assume, assumption, guess, idea, vague wish, what do they mean, forgot, forgotten, incomplete, not finished, half done, integrate, implement properly, everywhere it belongs, own menu, existing menu, debug menu, test menu, test command, easy to test
---
## 1. What is meant

- Words are rough and typed fast. Look for the goal behind them: "add my car" means players can buy, store, see and repair it like every other car there.
- Add what obviously belongs to it and say in one line what you decided yourself. Ask only when a wrong guess is hard to undo, and then with two or three concrete choices.
- Neither less nor more than that: no second system beside the idea, no settings nobody asked for.

## 2. How this server does it

Every server is different. Before you build:

1. `fivemforge survey <server>`: framework, inventory, phone, what runs.
2. Take the nearest thing the server already has and follow it: `fivemforge context <server> <its name>` shows every place.
3. Use its menus, its phone, its pictures, its settings and its style. Never a second one beside them.

What you did not look up, you do not know: a name, a path, a price, a way of doing it. Look, or say that it is a guess.

## 3. Forget no place

`fivemforge missing <name> <server>` compares a new car, item, weapon, job, gang or emote with the others of its kind.

- `missing`: most of them stand there and the new one does not. Put it in the way `like` shows, also the picture, and ask again until the answer is `ok`.
- `decide`: only some stand there, such as the cars a robbery uses. Put it in where it fits the idea.
- What only the database knows (items of ESX) and what has no list (clothes, a house) is compared with others that work: `--like bread,water,cola`. It does not look into the database itself.

## 4. Quick to try

- Tell the person in a few lines where to go, what to press and what should happen. They should see it in the first minute.
- A waiting time, money, a level or a second player stands in the way: use the staff menu or the test commands this server has.
- It has none: one plain command for staff only that sets it all up, checked on the server. A menu for tests only when its developers want one.
- Answer with what was tried and what was not. [Testing without the live server](preflight) has the questions in the game.
