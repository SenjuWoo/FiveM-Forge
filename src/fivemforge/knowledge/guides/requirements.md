---
title: Check runtime requirements before changing a resource
summary: Read slash dependencies and compare them with server.cfg and facts about the target server
group: server
keywords: requirements, runtime constraints, dependency, dependencies, gameBuild, artifact, server version, policy, native, onesync
---
Run `fivemforge requirements ./server` for all resources under a server or `fivemforge requirements ./server/resources/demo` for one. It reads manifests without executing Lua. Disabled resources count too. Use `fivemforge check ./server` for ordinary dependencies, syntax and startup issues.

## Supply the facts

For example, `fivemforge requirements ./demo --artifact 4500 --game-build h4 --onesync on --policy subdir_file_mapping --native 0xE27C97A0` tests a specific target. Substitute facts you have verified.

| Manifest entry | How to read the result |
|---|---|
| `/server:4500` | The FXServer artifact must be at least 4500. Supply its number with `--artifact`. |
| `/gameBuild:h4` | The game build must be at least 2189. Use `fivemforge data game-builds` to look up names. |
| `/onesync` | Both on and legacy enable state awareness. Off fails. |
| `/policy:subdir_file_mapping` | Supply the granted policy name with `--policy`. Never enter the licence key. |
| `/native:0xE27C97A0` | Supply a supported server native hash with `--native`. A catalogue entry alone cannot prove support on your server. |

Repeat `--policy` and `--native` for additional confirmations. An omitted grant or hash stays unknown.

## Resolve unknowns

The last settings for `sv_enforceGameBuild` and `onesync` in server.cfg and its exec files count unless an include is missing. Use `--game-build` and `--onesync` to override them, especially for settings supplied by a panel. The comparison uses Legacy build aliases and numeric thresholds. On Enhanced supply the actual target build. A matching threshold does not establish that an edition supports a particular build.

Exit 1 means a known mismatch. Exit 0 can still include unknowns. Inspect `counts` and rerun with `--full` for all file and line references. For an unreadable manifest use `fivemforge check ./demo`. Verify dynamic declarations and effective settings on the target server before deployment.

Checked against the Cfx documentation on 2026-12-27, [manifest runtime constraints](https://docs.fivem.net/docs/scripting-reference/resource-manifest/#dependency) and [server commands](https://docs.fivem.net/docs/server-manual/server-commands/).
