---
title: Server builds (artifacts) and updates
summary: Which FXServer build to run, how long it is supported, how to update with a way back, and blocked vulnerable resources
group: server
keywords: artifact, artifacts, fxserver, build, update, recommended, latest, end of support, outdated, download, advisories, vulnerability
---
```
fivemforge server artifacts                          recommended, latest, installed, support dates
fivemforge server artifacts --install recommended    downloads that build next to the pinned one
fivemforge server start myserver --build 38790       tries another installed build
```

The numbers come live from the official service. The forge itself is tested with one pinned build per edition; `fivemforge setup fxserver` and `fivemforge setup fxserver-enhanced` install those, checked by SHA-256. For other builds the service publishes no checksum, so the answer of `--install` shows the one of the downloaded file.

## Which build

- `recommended` for a server with players. It is supported until six weeks after the next recommended one.
- `latest` when a fix in it is needed. Its support ends two weeks after the next.
- Players cannot join builds older than 35245 at all since 15 October 2026, and builds out of support for long are not joinable from the server list. `server artifacts` shows the dates.
- txAdmin comes with the build. The build number has nothing to do with the game build in `sv_enforceGameBuild`.
- Enhanced servers have their own program and numbers.

## Update a server with players

1. Read what changed between the two builds, and try the new one on a copy: `fivemforge server scan <copy> --build <new>`, then start it.
2. Announce, stop, `fivemforge server backup <server>`: database, `secrets.cfg` and `txData`.
3. `fivemforge server update <folder of the build> --server <server>`; `--dry-run` shows it first. It unpacks the new build beside the old one, starts it once and only then changes the names. By hand: unpack into an empty folder, never over the old one, because files that are gone stay and get loaded; then rename both.
4. Start. `http://<address>:30120/info.json` answers, one person joins, `fivemforge server logs --file <log>` shows no new errors.
5. Something is wrong: `fivemforge server update <folder of the build> --undo`. Delete the old build after a few days.

Folders, backups and Linux: `fivemforge guide production`.

Server folder, `txData` and database must not be inside the build folder. txAdmin puts `txData` beside it by default; on Linux set `TXHOST_DATA_PATH`.

On Linux the build is `fx.tar.xz`; unpack it with `tar xJf`, start it with `bash run.sh`.

## Resources the server refuses

Since December 2026 the Legacy server knows a list of resources with security holes. It compares the resource name and the `version` in the manifest. A critical entry blocks the resource 7 days after publication, a high one after 30 days: it does not start any more, and a running copy is stopped. That is why a resource can stop working overnight.

- `fivemforge server advisories <server>` compares a folder with the list, `--refresh` fetches the list again. `check` reports hits as ADVISORY.
- The fix is always an update of that resource. Renaming it or changing the version hides the hole and leaves it open.
- A resource without `version` cannot be judged; give your own ones a version.
- `resource_advisories status` in the console of a Legacy server shows the server's own view.
