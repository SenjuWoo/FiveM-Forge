---
title: What the platform allows
summary: Selling, chances for money, brands, music, names and notices: the rules with date and link, and what check --policy can find
group: production
keywords: policy, rules, platform license agreement, PLA, terms, allowed, forbidden, loot box, gambling, casino, crypto, sell money, tebex, brands, trademark, logo, music rights, disclaimer, not affiliated, delisted, listing, gta 6
---
```
fivemforge check <server> --policy
fivemforge check <server> --policy --rule <id>
fivemforge check <server> --policy --pictures seen
fivemforge data platform-rules
```

The first line reads the files and says which rules they touch: what was found and where, the rule restated, the document, its date and its link, and what people do about it. It is advice. It never makes `check` fail, and the owner of the server decides.

## What it looks for

| Subject | Found in files | Not found |
|---|---|---|
| paid chances: boxes, spins, raffles, casino | scripts, items and texts with such names | what the web shop sells: look there yourself |
| selling money of the game, or what Rockstar made | hooks of a web shop that hand out money, items or cars | |
| real brands | names of cars, clothes and textures, texts for players | a logo inside a picture: `--pictures` puts those into a folder to look at |
| music | long sound files, links to streams and video pages | whether you have the rights |
| names and notices | server name, description, a missing sentence about Rockstar Games in a shop | |
| escrow and leaks | files that try to get around the protection | |
| other games | names that point to a port | |

`sure` says how much a finding is worth: a word can mean something else. A name that is only in the code and never shown is not reported.

## What to do

- Read the text behind the link. The table was checked at the source on the date it carries, and the documents change. `fivemforge data platform-rules` shows that date.
- For a real brand most servers use names and badges of their own. A licence of the owner of the brand is the other way.
- Boxes, spins, raffles and other draws that cost something are out, also when they cost money of the game (licence agreement 3.1 (2)). Sell or give the thing itself, or let people earn it by playing.
- A casino: money or anything worth money in and out again is out (3.1 (1)). Whether black jack for play money counts as a paid chance is not written anywhere; a slot machine was taken from the Cfx.re forum in November 2026 as a violation, without a reason (forum topic 5435929). Whoever is careful leaves it out.
- Characters that answer through a language model: not settled. Rockstar's terms forbid feeding game content to generative AI; Cfx.re pointed to that clause and said no more (github.com/citizenfx/rfc/discussions/667).
- The sentence for a shop is written by `package --shop`: `guide selling`.

This is no legal advice. For a business with real income ask somebody whose job it is.
