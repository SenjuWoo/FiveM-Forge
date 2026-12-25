# {{title}}

Decides who comes onto the server, between "Connect" and the loading screen.

- **Names and identifiers**: no licence, no entry. Names with markup, invisible letters or words like `admin` are sent back with the reason.
- **Bans** hold for the account, for every identifier it showed, and for the PC. They have an end or not, a number, and a reason the player reads.
<!--@if access=list-->
- **Whitelist**: a stranger is told a number such as `account:12`; staff lets it in with `/invite account:12`. People can be invited by Discord id before their first visit.
<!--@end-->
<!--@if access=discord-->
- **Whitelist by Discord role**: the bot reads the roles while the player connects. When Discord is down, a role seen in the last days still counts.
<!--@end-->
<!--@if rules=yes-->
- **Rules**: a card a new player has to accept. Raise `Version` in the config and everybody is asked again.
<!--@end-->
<!--@if queue=yes-->
- **Queue**: ranks stand in front, some slots are kept for them, and whoever lost the connection comes back in front of new people.
<!--@end-->
- When the database fails, nobody but staff comes in: a ban that cannot be read is not ignored.

Needs ox_lib and oxmysql. Works alone and beside ESX, QBCore, Qbox and ox_core. The tables make themselves.

## Set up

1. In `server.cfg`, after ox_lib and oxmysql:

```
add_ace resource.ox_lib command.add_ace allow
add_ace group.admin {{name}}.staff allow
<!--@if access=discord-->
set {{name}}:guild "your Discord server id"
set {{name}}:bot_token ""
add_convar_permission {{name}} read {{name}}:bot_token
<!--@end-->
ensure {{name}}
```

<!--@if access=discord-->
   The token comes from your bot in the Discord developer portal. Put it into a file that is not shared, such as `secrets.cfg`. The bot has to be on your Discord.
<!--@end-->
2. Go through `config/server.lua`. Everything a server owner decides is there.
3. Restart and read the console. The resource names other scripts that do the same job.
<!--@if queue=yes-->
4. On Qbox its own queue is on. While it is, this one stays off. To use this one: `set qbx:enablequeue "false"` above `ensure qbx_core`.
<!--@end-->

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## Commands

For `Config.StaffGroup`, in the chat and in the server console. `<who>` is a server id, `account:12`, or an identifier such as `discord:123`.

| Command | Does |
|---|---|
| `/ban <who> <time> <reason>` | time: `30m`, `12h`, `7d`, `4w` or `perm`; works for people who are offline |
| `/unban <number>` | ends a ban |
| `/account <who>` | shows name, identifiers and active bans |
| `/linkaccount <new> <old>` | joins two accounts of one person who came back with a new licence |
<!--@if access=list-->
| `/invite <who>`, `/uninvite <who>` | the whitelist |
<!--@end-->
<!--@if queue=yes-->
| `/queue` | who waits |
<!--@end-->

The ACE `{{name}}.staff` is another right. Whoever has it comes in past the blocked names and the whitelist, and while the database is down.

An account here is not a character. ESX, QBCore and Qbox find characters by licence, so after a changed licence their rows have to be moved as well: `fivemforge guide joining`.

## For other scripts

```lua
exports['{{name}}']:getAccount(source)                      -- number of the person, the same after every reconnect
exports['{{name}}']:ban(source, 'Aimbot', 7 * 86400)        -- number of the ban; without seconds it has no end
```

A check of your own is a file in `server/`, listed in `fxmanifest.lua` where it should run:

```lua
Gate.add('evening', function(player, ui)
    if tonumber(os.date('%H')) < 18 then return 'We open at 18:00.' end
end)
```

## Tests

`fivemforge test {{name}}`
