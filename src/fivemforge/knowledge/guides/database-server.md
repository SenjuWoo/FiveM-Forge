---
title: The database of a server
summary: A local MariaDB for development, checking and importing schemas, the connection string, backups, and why a database does not answer
group: server
keywords: mysql, mariadb, database, oxmysql, sql, import, schema, connection string, dump, backup, heidisql, xampp, econnrefused, access denied
---
```
fivemforge setup mariadb
fivemforge db start myserver
fivemforge db import myserver sql/01_qbox.sql
fivemforge db status myserver
```

`db start` runs a MariaDB of its own for that server folder. It listens on this PC only, makes a user with a random password and writes the connection string into `secrets.cfg`, the only place where the password stands. Data lives in `<server>/mariadb`. XAMPP is not needed; if one runs already, the forge takes the next free port.

An existing local database works too: put its login into `mysql_connection_string` and every `db` command uses it. `db` never touches a database on another machine.

| Command | Does |
|---|---|
| `fivemforge db check schema.sql` | runs a file without touching any server, twice, and names line and error |
| `fivemforge db import myserver a.sql b.sql` | imports, without the file's own `CREATE DATABASE` and `USE` |
| `fivemforge db query "SELECT * FROM jobs" --server myserver` | rows as JSON; also `UPDATE`, `DELETE`, `DESCRIBE users` |
| `fivemforge db dump myserver` | a file that `db import` reads back |
| `fivemforge db stop myserver` | writes everything to disk and ends it |

## Check a schema first

`db check` uses the SQL dialect of the simulator, and MariaDB as well once it is installed. It also imports the file a second time, because people do. `second_run` lists what fails then: write `CREATE TABLE IF NOT EXISTS`, `INSERT IGNORE`, `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`.

Good columns for FiveM:

- `citizenid VARCHAR(50)`, `identifier VARCHAR(60)`, `plate VARCHAR(8)`: same type and collation as the framework's column, or a foreign key fails.
- Money as `INT` or `BIGINT`, never `FLOAT`. `CHECK (balance >= 0)` or an `UPDATE ... WHERE balance >= ?` guards against double spending.
- An index on every column you search by. `hints` in the answer names the ones without.
- `DEFAULT CHARSET=utf8mb4`, or names with emoji fail.

Dates come back from oxmysql as milliseconds, `TINYINT(1)` as true or false, JSON columns as text for `json.decode`.

## The connection string

```
set mysql_connection_string "mysql://fivem:password@127.0.0.1:3306/myserver?charset=utf8mb4"
```

- `set`, never `setr`: `setr` sends the password to every player.
- In `secrets.cfg`, executed above `ensure oxmysql`.
- Special characters in the password are written as `%40` for `@`, `%3A` for `:`, `%2F` for `/`, `%23` for `#`. The other form needs no escaping: `"host=127.0.0.1;user=fivem;password=...;database=myserver"`.
- `add_convar_permission` can lock it to the resources that need it: `fivemforge guide permissions`.

## When it does not work

| Message | Reason |
|---|---|
| `ECONNREFUSED` | no database runs at that address: `fivemforge db status`, `db start` |
| `Access denied for user` | user, password, or a special character that is not escaped |
| `Unknown database` | the name after the last `/` was never created |
| `Table ... doesn't exist` | the schema was not imported: `sql/` of the server, or a `.sql` file in the resource |
| `Unknown column` | the resource is newer than the table; look for an update file |
| `Duplicate entry` on import | the file was imported before |
| oxmysql answers, one resource says there is no database | a missing `add_convar_permission` line |

`set mysql_debug true` prints every query, `set mysql_slow_query_warning 100` the slow ones.

## With players

Install MariaDB as a service of the machine, version 11.8 or 12.3 (both with long support). One user per server with rights on its database only. Port 3306 closed to the outside; look at the data through an SSH tunnel.

Back up daily with `fivemforge server backup <server> --out <folder>`, copy the zip to another machine, and restore one into a new folder as a test: `fivemforge guide production#back-up`. By hand: `mariadb-dump --single-transaction --quick --routines --events <database>`, with the password in an option file that only that user can read, not on the command line. Characters and inventories belong into the same dump.
