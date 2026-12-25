---
title: Work on a server that exists
summary: Change a live server safely: copy, survey, baseline, database, way back
group: server
keywords: existing server, take over, inherited, live server, old server, someone else's server, survey, baseline, git, backup, read only, information_schema, collation, 1267, illegal mix of collations, duplicate_resource, migration, rollback
---
Players have money and cars in this database. Every step below exists because skipping it has cost somebody a server.

## The procedure

1. **Copy, and prove the copy.** `fivemforge server backup <server> --out <folder outside the server>` takes the files and a local database. For a database on another machine: `mariadb-dump --single-transaction --routines --triggers <db> > before.sql`. Restore it once into an empty database. A dump that was never restored is a hope, not a backup.
2. **Survey.** `fivemforge survey <server>` reads every config that `server.cfg` runs: framework, order, what is missing, what clashes, which scripts do the same job. `fivemforge audit <server> --baseline audit.json` looks for backdoors and remembers every file.
3. **Baseline in git.** First move the licence key and the database password from `server.cfg` into `secrets.cfg` (`exec secrets.cfg`), then ignore `secrets.cfg`, `cache/`, `*.log`, `txData/` and the database folder, then make the first commit. In the other order the password stays in the history.
4. **Read the database, change nothing.** Work on the restored copy, or with a user that has `SELECT` only. Queries below.
5. **Change by adding.** A new resource in a category of its own, with exports, events and hooks. When a file of the framework has to change, change data (items, jobs), not code, and give it a commit of its own.
6. **Tables through migrations.** `fivemforge recipe migrations --into <resource>`: numbered files, each runs once, and `CREATE TABLE IF NOT EXISTS` makes a second run harmless.
7. **Prove it three times.** Offline with `check`, `test` and `boot --framework <name>`; then on the copy of the server; then live, at a restart that the players know about.
8. **Know the way back** before you go live: the commit, the dump, and for each migration the statement that undoes it.

Ask the owner first: who else changes files, when a restart is possible, which scripts are paid and encrypted, and which of two scripts of a kind is the one in use.

## How the server finds resources

| Rule | What it means for you |
|---|---|
| A folder in brackets is a category, any other folder is a resource named after it | renaming a folder breaks every `exports.name` and `@name/file` |
| Two resources with one name: the first one found runs, with the warning `exists in more than one place` | a backup copy inside `resources/` can replace the live script without a word in the game. Keep copies outside |
| `ensure [category]` stops at the first resource it cannot find | one missing dependency and the rest of the folder does not start |
| `restart [category]` does not exist | `ensure` each resource by name |
| `chat` comes with the server unless `resources_useSystemChat` is false | not in `resources/` is not missing |
| `hardcap` and `sessionmanager` are gone since August 2026 | delete their lines |

A table that stands in an `.sql` file and not in the database is not always a mistake. Some scripts create their tables at the start, and some files of the public recipes are never run. Search the code for `CREATE TABLE` first.

## Queries that change nothing

`fivemforge db query "<sql>" --server <server>` runs one on a local copy.

```sql
SELECT VERSION(), @@sql_mode, @@character_set_server;

SELECT TABLE_NAME, ENGINE, TABLE_ROWS, TABLE_COLLATION FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' ORDER BY 1;

SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_KEY, COLLATION_NAME
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() ORDER BY 1, ORDINAL_POSITION;
```

`TABLE_ROWS` is an estimate. Use `COUNT(*)` when the number matters.

## Two collations in one join

`ERROR 1267: Illegal mix of collations` means that two text columns sort by different rules. Fresh ESX databases on MariaDB 11.5 and newer have this from the first day: `CHARSET=utf8` without a collation takes the default of the database server, and that default changed. Find the pairs:

```sql
SELECT a.TABLE_NAME, b.TABLE_NAME, a.COLUMN_NAME, a.COLLATION_NAME, b.COLLATION_NAME
  FROM information_schema.COLUMNS a JOIN information_schema.COLUMNS b
    ON a.TABLE_SCHEMA = b.TABLE_SCHEMA AND a.COLUMN_NAME = b.COLUMN_NAME AND a.TABLE_NAME < b.TABLE_NAME
   AND a.COLLATION_NAME <> b.COLLATION_NAME
 WHERE a.TABLE_SCHEMA = DATABASE() AND a.COLUMN_NAME IN ('citizenid', 'identifier', 'owner', 'plate', 'license');
```

- In a **new table** write the collation of the column it joins with: `identifier VARCHAR(60) CHARACTER SET utf8mb3 COLLATE utf8mb3_general_ci NOT NULL`. A foreign key needs the same type and the same collation.
- In **one query** say which rule counts: `ON w.identifier = u.identifier COLLATE utf8mb3_general_ci`. An index of the other column cannot help then.
- Converting old tables (`ALTER TABLE ... CONVERT TO CHARACTER SET`) locks and rewrites them. Do it on the copy first, at a restart, and never for one half of a foreign key.

`survey` reports collations as the `.sql` files on disk write them. What the database really has, only the query tells.

One more surprise: the `install.sql` of ox_core names its own database, `overextended`. Imported by hand its tables land there and not in yours.
