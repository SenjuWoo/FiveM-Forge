// SQLite for the test engine's oxmysql stand-in. sim/shims/oxmysql.lua translates the MySQL dialect; this
// file only binds values, steps statements and lets Lua add SQL functions.
//
//   db = rt.db([path])              ":memory:" by default
//   db:run(sql, params)             -> { rows = {...}, columns = {...}, types = {[i] = declared type}, changes = n, id = n } | nil, message
//   db:func(name, fn)               fn(...) answers the SQL function `name`
//   db:close()

#include <cstring>

#include "lua.h"
#include "lualib.h"
#include "lauxlib.h"
#include "sqlite3.h"

namespace {

struct Db {
  sqlite3 *db = nullptr;
};

struct Fn {
  lua_State *L;
  int ref;
};

Db *check(lua_State *L) {
  Db *d = static_cast<Db *>(luaL_checkudata(L, 1, "cfxhost.db"));
  if (!d->db) luaL_error(L, "the database is closed");
  return d;
}

void pushValue(lua_State *L, sqlite3_value *v) {
  switch (sqlite3_value_type(v)) {
    case SQLITE_INTEGER: lua_pushinteger(L, sqlite3_value_int64(v)); break;
    case SQLITE_FLOAT: lua_pushnumber(L, static_cast<lua_Number>(sqlite3_value_double(v))); break;
    case SQLITE_NULL: lua_pushnil(L); break;
    default: {
      const void *p = sqlite3_value_blob(v);
      lua_pushlstring(L, p ? static_cast<const char *>(p) : "", static_cast<size_t>(sqlite3_value_bytes(v)));
    }
  }
}

void callFn(sqlite3_context *ctx, int argc, sqlite3_value **argv) {
  Fn *f = static_cast<Fn *>(sqlite3_user_data(ctx));
  lua_State *L = f->L;
  const int top = lua_gettop(L);
  if (!lua_checkstack(L, argc + 4)) return sqlite3_result_error_nomem(ctx);
  lua_rawgeti(L, LUA_REGISTRYINDEX, f->ref);
  for (int i = 0; i < argc; ++i) pushValue(L, argv[i]);
  if (lua_pcall(L, argc, 1, 0) != LUA_OK) {
    const char *msg = lua_tostring(L, -1);
    sqlite3_result_error(ctx, msg ? msg : "error", -1);
  } else if (lua_isinteger(L, -1)) {
    sqlite3_result_int64(ctx, lua_tointeger(L, -1));
  } else if (lua_type(L, -1) == LUA_TNUMBER) {
    sqlite3_result_double(ctx, static_cast<double>(lua_tonumber(L, -1)));
  } else if (lua_type(L, -1) == LUA_TBOOLEAN) {
    sqlite3_result_int(ctx, lua_toboolean(L, -1));
  } else if (lua_type(L, -1) == LUA_TSTRING) {
    size_t n;
    const char *s = lua_tolstring(L, -1, &n);
    sqlite3_result_text(ctx, s, static_cast<int>(n), SQLITE_TRANSIENT);
  } else {
    sqlite3_result_null(ctx);
  }
  lua_settop(L, top);
}

void freeFn(void *p) { delete static_cast<Fn *>(p); }

int dbFunc(lua_State *L) {
  Db *d = check(L);
  const char *name = luaL_checkstring(L, 2);
  luaL_checktype(L, 3, LUA_TFUNCTION);
  lua_pushvalue(L, 3);
  Fn *f = new Fn{L, luaL_ref(L, LUA_REGISTRYINDEX)};
  // The main state outlives every coroutine that might register a function.
  lua_rawgeti(L, LUA_REGISTRYINDEX, LUA_RIDX_MAINTHREAD);
  f->L = lua_tothread(L, -1);
  lua_pop(L, 1);
  if (sqlite3_create_function_v2(d->db, name, -1, SQLITE_UTF8, f, callFn, nullptr, nullptr, freeFn) != SQLITE_OK)
    return luaL_error(L, "%s", sqlite3_errmsg(d->db));
  return 0;
}

int fail(lua_State *L, Db *d, sqlite3_stmt *st) {
  lua_pushnil(L);
  lua_pushstring(L, sqlite3_errmsg(d->db));
  if (st) sqlite3_finalize(st);
  return 2;
}

int dbRun(lua_State *L) {
  Db *d = check(L);
  size_t n;
  const char *sql = luaL_checklstring(L, 2, &n);
  const char *end = sql + n;
  lua_settop(L, 3);
  lua_newtable(L);  // 4: result
  lua_newtable(L);  // 5: rows
  lua_newtable(L);  // 6: columns
  lua_newtable(L);  // 7: declared types
  lua_Integer row = 0, param = 0;
  lua_Integer changes = 0;
  while (sql < end) {
    sqlite3_stmt *st = nullptr;
    const char *rest = nullptr;
    if (sqlite3_prepare_v2(d->db, sql, static_cast<int>(end - sql), &st, &rest) != SQLITE_OK) return fail(L, d, st);
    sql = rest;
    if (!st) continue;
    const int want = sqlite3_bind_parameter_count(st);
    for (int i = 1; i <= want; ++i) {
      ++param;
      if (lua_istable(L, 3)) lua_rawgeti(L, 3, param); else lua_pushnil(L);
      switch (lua_type(L, -1)) {
        case LUA_TNUMBER:
          if (lua_isinteger(L, -1)) sqlite3_bind_int64(st, i, lua_tointeger(L, -1));
          else sqlite3_bind_double(st, i, static_cast<double>(lua_tonumber(L, -1)));
          break;
        case LUA_TBOOLEAN: sqlite3_bind_int(st, i, lua_toboolean(L, -1)); break;
        case LUA_TSTRING: {
          size_t len;
          const char *s = lua_tolstring(L, -1, &len);
          sqlite3_bind_text(st, i, s, static_cast<int>(len), SQLITE_TRANSIENT);
          break;
        }
        default: sqlite3_bind_null(st, i);
      }
      lua_pop(L, 1);
    }
    const int cols = sqlite3_column_count(st);
    const int before = sqlite3_total_changes(d->db);
    for (int c = 0; c < cols; ++c) {
      lua_pushstring(L, sqlite3_column_name(st, c));
      lua_rawseti(L, 6, c + 1);
      if (const char *type = sqlite3_column_decltype(st, c)) {
        lua_pushstring(L, type);
        lua_rawseti(L, 7, c + 1);
      }
    }
    int rc;
    while ((rc = sqlite3_step(st)) == SQLITE_ROW) {
      lua_createtable(L, 0, cols);
      for (int c = 0; c < cols; ++c) {
        pushValue(L, sqlite3_column_value(st, c));
        lua_setfield(L, -2, sqlite3_column_name(st, c));
      }
      lua_rawseti(L, 5, ++row);
    }
    if (rc != SQLITE_DONE) return fail(L, d, st);
    sqlite3_finalize(st);
    // total_changes also counts triggers and cascades; the caller wants the rows of the statement itself.
    if (sqlite3_total_changes(d->db) != before) changes += sqlite3_changes(d->db);
  }
  lua_pushvalue(L, 5);
  lua_setfield(L, 4, "rows");
  lua_pushvalue(L, 6);
  lua_setfield(L, 4, "columns");
  lua_pushvalue(L, 7);
  lua_setfield(L, 4, "types");
  lua_pushinteger(L, changes);
  lua_setfield(L, 4, "changes");
  lua_pushinteger(L, sqlite3_last_insert_rowid(d->db));
  lua_setfield(L, 4, "id");
  lua_settop(L, 4);
  return 1;
}

int dbClose(lua_State *L) {
  Db *d = static_cast<Db *>(luaL_checkudata(L, 1, "cfxhost.db"));
  if (d->db) sqlite3_close_v2(d->db);
  d->db = nullptr;
  return 0;
}

int newDb(lua_State *L) {
  const char *path = luaL_optstring(L, 1, ":memory:");
  Db *d = static_cast<Db *>(lua_newuserdatauv(L, sizeof(Db), 0));
  d->db = nullptr;
  if (sqlite3_open(path, &d->db) != SQLITE_OK) return luaL_error(L, "cannot open the database %s", path);
  luaL_setmetatable(L, "cfxhost.db");
  return 1;
}

const luaL_Reg kMethods[] = {{"run", dbRun}, {"func", dbFunc}, {"close", dbClose}, {nullptr, nullptr}};

}  // namespace

// Adds `db` to the table on top of the stack.
void cfxhost_add_db(lua_State *L) {
  luaL_newmetatable(L, "cfxhost.db");
  luaL_newlib(L, kMethods);
  lua_setfield(L, -2, "__index");
  lua_pushcfunction(L, dbClose);
  lua_setfield(L, -2, "__gc");
  lua_pop(L, 1);
  lua_pushcfunction(L, newDb);
  lua_setfield(L, -2, "db");
}
