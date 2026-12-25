---
title: Migrations: change tables without losing data
summary: Numbered SQL files that run once on every server, how to check them before a release, what to do after a crash, and how to bring an old script along
group: code
keywords: migration, migrations, alter table, add column, rename column, drop column, schema version, update tables, numbered sql, 0001_init, sql install, database update, checksum
---
People update your script, and their tables must follow by themselves. Numbered files do that: each runs once per server, in order.

```
fivemforge recipe migrations --into <resource>
fivemforge migrate new <resource> add fuel --sql "ALTER TABLE shop_cars ADD COLUMN fuel INT NOT NULL DEFAULT 100"
fivemforge migrate check <resource>
fivemforge test <resource>
```

The recipe brings the runner, the list and the first file. `new` writes `migrations/0002_add_fuel.sql` and adds its name to `server/migrations.lua`; a file that is not in that list never runs. Put every table the script needs into the files and drop the separate `install.sql`.

Every other server file calls `Migrate.await()` before its first query, inside `CreateThread` because it waits. An event or a command that can come earlier needs it too, or it asks a table that is not there yet.

## What the runner promises

It keeps a line per statement in `<resource>_migrations`, with a checksum.

- **Once**: a file that ran is skipped. Comments and line breaks may change, statements may not.
- **After a crash** it goes on at the statement where it stopped. `CREATE` and `ALTER` are saved by the database at once and cannot be rolled back; the runner knows which one was running, and only for that one takes "already exists" as done.
- **`INSERT`, `UPDATE`, `DELETE`** run in one transaction with their line, so a crash never pays twice.
- **A changed file stops the script**: `ran here and was changed since`. Take the edit back and put it into a new file.
- **A failed statement stops the script** too. `Migrate.await()` does not return, so nothing works on half a table. Fix the statement, start again.

## Rules for the files

1. Never edit, rename or reorder a file that was released.
2. One purpose for each file, plain statements, a semicolon after each. No `DELIMITER`, no procedures, no `USE`, no `START TRANSACTION`.
3. No question mark, also not inside of quotes: oxmysql takes it for a parameter. Write `CHAR(63)`.
4. `ENGINE = InnoDB DEFAULT CHARSET = utf8mb4` on every new table, or a name with an emoji fails.
5. A new column gets a default or may be NULL. The rows that exist have no value for it.
6. Tables of a framework are not yours: join on their key, do not alter them.

## Remove or rename without a gap

`DROP` and `RENAME` lose data or break the version that still runs. Take two releases:

1. Add the new column, copy the values with `UPDATE`, let the script write both, read the new one.
2. A release later, when nobody goes back to the old version: drop the old column.

A change of many rows in one statement locks them all. Above some 100,000 rows, do it in parts in a thread of the script, with `LIMIT`, not in a migration.

## Check before a release

`fivemforge migrate check <resource>` runs all files in order on an empty database, and then every table change a second time, as after a crash. With `fivemforge setup mariadb` that is a real MariaDB, without it the simulator; the answer names which under `engine`. Give the tables of a framework with `--schema <file.sql>`. `fivemforge check` reports the same mistakes that can be seen without a database.

It cannot know the data of a server. Try a change of existing rows on a copy: `fivemforge guide production#restore`.

## See where a server stands

`fivemforge migrate status <resource> --server <server>` compares the files with what that database ran: done with the time, waiting for the next start, edited after it ran, or stopped after a statement.

## Bring an old script along

It has tables, but no numbers yet:

1. `0001_init.sql` is the schema as the last release left it, every table with `CREATE TABLE IF NOT EXISTS`. Servers that have it change nothing, new ones get it.
2. `0002_...` holds the first real change.
3. Servers that skipped old updates lack columns. In 0002, `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` repairs that on MariaDB. MySQL 8 does not know this form: say which one you support in the README.

## When it stops

| Message | Do |
|---|---|
| `statement 2 of 0003_x failed: ...` | the text after it comes from the database; `fivemforge explain "<message>"`. Nothing after that statement ran |
| `ran here and was changed since` | restore the released file, put the change into a new one |
| `is missing` | the list names a file that was not uploaded, or that has another spelling |
| `holds no statement` | an empty file, or everything in it is a comment |
| nothing at all, and the script does not answer | oxmysql is not started before it or has no connection: `fivemforge guide database-server#when-it-does-not-work` |

Before a big change on a server with players: `fivemforge server backup <server>`. That is the only way back from a `DROP`.
