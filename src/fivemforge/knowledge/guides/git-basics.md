---
title: Git: every version kept, every mistake undone
summary: Why, the few commands somebody needs who does not program, what must never go in, and how to undo
group: start
keywords: git, version control, commit, undo, go back, history, github, gitignore, branch, restore a file, versionen, rückgängig, deshacer
---
Git remembers every version of every file in a folder. When an AI or a friend breaks something, you see which line, and one command brings the old one back. Nothing leaves your PC unless you send it somewhere.

`fivemforge server create` has done the first step already. For an old folder, after the file `.gitignore` below is there:

```
git init
git add .
git commit -m "What we had"
```

## The five that are needed

| Command | Does |
|---|---|
| `git status` | what changed since the last version |
| `git diff` | which lines |
| `git add resources/shop`, then `git commit -m "Shop: bread costs 5"` | keeps a version. One subject each; the text says what is different for a player |
| `git log --oneline -20` | the last twenty versions with their numbers |
| `git restore resources/shop` | throws away what is not kept yet. There is no way back from this one |

Undo a version that is already kept: `git revert <number>`. It adds a new version that takes the change back, so nothing is lost. One file as it was: `git restore --source <number> -- resources/shop/config.lua`.

## What never goes in

Keys and passwords, data of players, and what the server makes itself. The file `.gitignore` in the folder:

```
secrets.cfg
cache/
txData/
*.log
*.sql.gz
```

`server.cfg` goes in only when the licence key and the database password stand in `secrets.cfg`. A key that was in one version stays in the history: make a new key, deleting the line is not enough.

A repository on GitHub is for everybody unless you choose **private**.

## Big files

Packs with cars, clothes and maps make git slow: each new version keeps the whole file again. Leave them out (`resources/[[]cars]/` in `.gitignore`; a bracket needs this spelling) and keep them with `fivemforge server backup`.

## Before an AI works on it

Keep a version first. Then every change it makes is one `git diff` to read and one command to undo.
