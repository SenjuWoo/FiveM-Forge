# Workspace ownership

- Project root: `.` (this file's directory; one owner shared by every agent).
- Active source: `.` on `main`. The version comes from `src/fivemforge/__init__.py`. See `STATE.md` for the published tag and verified checksum.
- Versioning: one source tree under Git at the project root, a tag per release (local Git works offline; GitHub only when publication is asked for). No version-copy folders; a project already in snapshot folders keeps only its active and previous folder.
- Repository: existing repository; preserve its remote and visibility.
- Publication intent: public on GitHub since 0.1.0; releases follow `docs/RELEASE.md`.
- Explicit GitHub publication: public and MIT for original work by default, subject to rights/platform terms; preserve existing licences. Generic publication uses the appropriate destination (Nexus for Skyrim); do not create duplicate source hosting for mods needing no compilation.
- Existing-repository maintenance: preserve its remote/visibility and follow the requested update, documentation, push and release scope.
- Read-only inputs: installed products, game Data/staging/saves and supplied references.
- Release staging: separate runtime payload from source, ownership notes, STATE/PLAN/validation, changelogs, logs and backups. Keep required licences.
- Recovery: read STATE.md and version/build/run metadata before continuing; keep one last known-good artifact (the previous release) and prune older release archives, snapshots and backups (bundle `TOOLS/prune_backups.py`).


Read the existing evidence and update the active-source/version fields before substantive edits. Do not create another owner or move files merely to match a template.
