# Security

## Report a hole

Use **Security > Report a vulnerability** on the GitHub page of this repository: only the maintainer reads it. When the button is missing, open an issue that says you found something and nothing about how it works. You get an answer within a week.

Interesting are above all:

- a resource, archive, model or picture from somebody else that makes the forge run code, write outside its folder or read files it was not given
- a command that prints or stores a licence key, a password or a token
- a way for a player to abuse a resource the forge made from a template, or a check that calls such a hole safe
- a download that is accepted although its content changed

Only the newest version gets repairs.

## What the forge does to stay safe

- **Foreign files are data.** Archives are unpacked with limits and never outside their folder. Scripts are read, not started; `test` and `boot` run their Lua in a process of its own, without network and without other programs, and what a script writes lands in a temporary folder; it can still read files. `ui` opens pages in a real browser and `real` starts a real server: look at code you do not trust with `fivemforge audit` first.
- **Every download has a checksum** in the source or is compared with the commit it belongs to. `fivemforge setup --list` shows what would be fetched. Nothing is sent anywhere: no statistics, no account.
- **Keys stay with you.** The licence key of a server goes into its `secrets.cfg`, by your hand. Commands that show configuration mask keys and passwords.
- **Nothing in the system.** Tools live in `.forge/` inside the forge's folder, without administrator rights. The installer adds one folder to the PATH of your user and one skill folder per AI agent; `fivemforge uninstall` takes both back.
- **Your files are yours.** A command overwrites only what the forge itself made, and only with `--force`.
- The MCP server is started by nobody but you, has no network port and runs the same commands as the command line. An assistant that uses it can do what `fivemforge` can do.
