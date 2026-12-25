---
title: Discord: logs, roles, bot, rich presence
summary: What a person sets up in Discord and what the script does, where webhook and token go, limits, errors Discord answers with, status text of the players
runs: yes
group: server
keywords: discord, webhook, bot, token, role, roles, guild, embed, rate limit, 429, 401, 403, 404, rich presence, discord status, allowed_mentions, forum channel, thread
---
| You want | Way |
|---|---|
| events in a Discord channel | `fivemforge recipe discord-log --into <resource>` |
| a Discord role gives rights in the game | `fivemforge recipe discord-roles --into <resource>` |
| only people with a role may join | `fivemforge new connection <name> --set access=discord` |
| text and buttons in the players' Discord profile | [Rich presence](#rich-presence), a few natives |
| a bot that answers in Discord | a program of its own next to the server. The forge has no template for it |

Both recipes have a queue, wait as long as Discord says, and stop by themselves when the address or the token is wrong. Facts below: Discord's developer documentation, and requests from a Legacy server (build 38435) to a local stand-in for Discord, December 2026.

## What the person does in Discord

The forge and an agent never create, see or type these values.

**Webhook, for logs.** Needs the right Manage Webhooks. Settings of the channel, Integrations, Webhooks, New Webhook, Copy Webhook URL. Whoever has the address can write into the channel. For a thread or a post of a forum channel add `?thread_id=<id>`; a forum channel refuses messages without it.

**Bot, for roles.**

1. discord.com/developers/applications, Create App.
2. Page Bot, Reset Token. The token is shown once.
3. Page Installation: Guild Install with the scope `bot`. No permission has to be selected and no privileged intent switched on: reading one member by id needs neither. Listing all members would need the Server Members intent.
4. Open the install link and add the bot to the server. A bot that is not a member gets 404.
5. Ids: switch on developer mode in Discord's settings, then right click on the server or the role, Copy ID.

## Where the values go

```
# secrets.cfg, by the person's hand
set myscript:webhook "<webhook address>"
set myscript:bot_token "<token>"

# server.cfg
exec secrets.cfg
add_convar_permission myscript read myscript:webhook
add_convar_permission myscript read myscript:bot_token
ensure myscript
```

- `set`, never `setr` (every client gets it) or `sets` (it shows in the public server information).
- Without `add_convar_permission` every resource on the server can read the value. The line works only before the `ensure` lines.
- Never in `config.lua`, in a shared or client file, in Git, or in a screenshot. `fivemforge check` finds them and hides the value in its answer.
- A value that got out is replaced: delete the webhook, press Reset Token.

## Asking Discord from Lua

| What happens | What it means |
|---|---|
| status 400 and above | the body is `nil` and the headers are empty. Discord's answer is only in the fourth value: `HTTP 429: {"message": ..., "retry_after": 0.7}` |
| status 0 | no connection |
| header names | arrive in lower case |
| `json.encode({})` | gives `[]`, not `{}` |

```lua
-- server
local TOKEN <const> = GetConvar(GetCurrentResourceName() .. ':bot_token', '')
local GUILD <const> = GetConvar(GetCurrentResourceName() .. ':guild', '')

---@param discordId string
---@return string[]? roles nil when Discord did not answer
local function rolesOf(discordId)
    local url = ('https://discord.com/api/v10/guilds/%s/members/%s'):format(GUILD, discordId)
    local status, body, _, problem = PerformHttpRequestAwait(url, 'GET', '', { Authorization = 'Bot ' .. TOKEN })
    if status == 200 then return json.decode(body).roles end
    if status == 404 then return {} end -- not on this Discord
    print(('Discord: %d %s'):format(status, problem or ''))
end

exports('rolesOf', rolesOf)
```

- Ask once when a player joins, keep the answer, and turn it into an ACE group. Check the right with `IsPlayerAceAllowed` on each action. Never ask Discord in the middle of an action.
- `discord:` is missing when Discord does not run on the player's PC. Two accounts can show the same one, so it opens no character and no bank account.
- After the wait look again whether the same person is still behind the server id.

## Limits

- A webhook message: 2000 characters of content, 10 embeds, 256 in a title, 4096 in a description, 6000 in all embeds together.
- 50 requests a second for one bot. After 10,000 answers of 401, 403 or 429 in ten minutes Discord blocks the address of the server for a while: stop at 401 and 403, wait at 429.
- Limits for a single route change. Read `x-ratelimit-remaining` and `x-ratelimit-reset-after` instead of writing numbers down.
- Names of players go through a filter, and `allowed_mentions = { parse = {} }` goes into each message. Otherwise somebody called `@everyone` calls everybody.
- One webhook per kind of log keeps a busy channel from delaying the important one.

## What an answer means

| Status, code | Cause |
|---|---|
| 401 | the token is wrong or was reset |
| 403, 50001 or 50013 | the bot has no access, or lacks a right |
| 404, 10004 | wrong server id, or the bot is not on that server |
| 404, 10007 or 10013 | this person is not on the server; no error |
| 404, 10015 | the webhook was deleted: stop sending |
| 400 | the message is wrong: too long, or a forum channel without a thread. Sending it again changes nothing |
| 429 | too fast: `retry_after` is in seconds |
| 0 | no connection from the server to Discord |

`fivemforge explain "<the line from the console>"` knows these too.

## Rich presence

The text under the game in a player's Discord profile. The application id is public; it comes from the same developer page and needs no bot.

```lua
-- server
local function count() GlobalState.online = #GetPlayers() end
AddEventHandler('playerJoining', count)
AddEventHandler('playerDropped', function() SetTimeout(0, count) end) -- the one who leaves still counts in this moment
count()
```

```lua
-- client
SetDiscordAppId('123')
SetDiscordRichPresenceAsset('logo') -- name of a picture you uploaded for the application
SetDiscordRichPresenceAction(0, 'Join', 'https://example.com')

CreateThread(function()
    while true do
        SetRichPresence(('%d players online'):format(GlobalState.online or 1))
        Wait(60000)
    end
end)
```

Two buttons at most, 0 and 1. Their addresses start with `https://` or `fivem://connect/`.
