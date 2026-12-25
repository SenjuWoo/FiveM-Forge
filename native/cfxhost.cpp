// cfxhost - runs FiveM Lua outside the game, for fivemforge.
//
// It embeds the CfxLua virtual machine (citizenfx/lua, the same commit FiveM vendors) plus the
// msgpack and rapidjson bindings FiveM ships, and adds one small library, `rt`, that lets a
// controller script own many isolated resource states. Every rule about events, exports, natives,
// state bags or timers lives in Lua (sim/host.lua and sim/prelude.lua); this file only moves
// primitive values between states, compiles chunks and counts instructions.
//
//   cfxhost run <script.lua> [args...]     controller state with the full standard library
//   cfxhost syntax [-]                     read file paths on stdin, one JSON line per file
//   cfxhost version
//
// rt library (controller side):
//   rt.new(hostfn)                         -> state; hostfn(op, ...) answers __host(op, ...) calls
//   state:run(source, chunkname, ...)      -> true, results... | false, message
//   state:call(name, ...)                  -> calls registry function `name` (see __export)
//   state:has(name)                        -> bool
//   state:close()
//   state:instructions()                   -> VM instructions executed by this state (counted in steps)
//   state:limit(n)                         -> error a thread that runs n instructions without yielding to the host
//   state:cover(on)                        -> line coverage on or off
//   state:lines()                          -> { [chunk] = { [line] = hits } }
//   rt.compile(source, chunkname)          -> true | false, message
//   rt.db([path])                          -> SQLite, see cfxhost_db.cpp
//   rt.readfile(path)                      -> contents without a UTF-8 BOM, or nil; UTF-8 paths work on Windows
//   rt.readdir(path)                       -> names in a folder, one per line, or nil
//
// resource side: __host(op, ...) and __export(name, fn), both removed by the prelude.

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>

#include "lua.h"
#include "lualib.h"
#include "lauxlib.h"
#include "lgrit_lib.h"
#include "lglmlib.hpp"
#include "lua_cmsgpacklib.h"
#include "lua_rapidjsonlib.h"

#if defined(_WIN32)
#include <fcntl.h>
#include <io.h>
#else
#include <dirent.h>
#endif

#ifndef CFXHOST_VERSION
#define CFXHOST_VERSION "dev"
#endif

#if defined(_WIN32)
extern "C" __declspec(dllimport) int __stdcall MultiByteToWideChar(unsigned, unsigned long, const char *, int, wchar_t *, int);
extern "C" __declspec(dllimport) int __stdcall WideCharToMultiByte(unsigned, unsigned long, const wchar_t *, int, char *, int, const char *, int *);
static int cfxhost_widen(const char *s, wchar_t *out, int cap) { return MultiByteToWideChar(65001, 0, s, -1, out, cap); }
#endif

void cfxhost_add_db(lua_State *L);  // cfxhost_db.cpp

namespace {

constexpr int kHookStep = 1000;
const char kRtKey = 0;      // registry key of the Rt* in a resource state
const char kExportKey = 0;  // registry key of the exported function table

struct Rt {
  lua_State *main = nullptr;  // the resource's main state
  lua_State *cur = nullptr;   // the thread that is inside __host right now
  int hostRef = LUA_NOREF;    // hostfn in the controller registry
  long long instructions = 0;
  long long slice = 0;  // instructions since the host last entered this state
  long long limit = 0;
  bool cover = false;
  std::map<std::string, std::map<int, long long>> lines;
};

lua_State *g_ctl = nullptr;  // the controller thread that most recently called into rt

// ---- value transfer --------------------------------------------------------------------------

bool transfer(lua_State *from, int idx, lua_State *to) {
  switch (lua_type(from, idx)) {
    case LUA_TNONE:
    case LUA_TNIL: lua_pushnil(to); return true;
    case LUA_TBOOLEAN: lua_pushboolean(to, lua_toboolean(from, idx)); return true;
    case LUA_TNUMBER:
      if (lua_isinteger(from, idx)) lua_pushinteger(to, lua_tointeger(from, idx));
      else lua_pushnumber(to, lua_tonumber(from, idx));
      return true;
    case LUA_TSTRING: {
      size_t n = 0;
      const char *s = lua_tolstring(from, idx, &n);
      lua_pushlstring(to, s, n);
      return true;
    }
    case LUA_TLIGHTUSERDATA: lua_pushlightuserdata(to, lua_touserdata(from, idx)); return true;
    default: break;
  }
  if (int variant = lua_isvector(from, idx, V_NOTABLE | V_NONUMBER)) {
    lua_Float4 f4{};
    lua_tovector(from, idx, V_NOTABLE | V_NONUMBER, &f4);
    lua_pushvector(to, f4, variant);
    return true;
  }
  return false;
}

// Move `n` values starting at absolute index `first`; returns 0 or the 1-based position of a value
// that cannot cross (tables and functions must be packed first).
int transferRange(lua_State *from, int first, int n, lua_State *to) {
  if (!lua_checkstack(to, n + 8)) return -1;
  for (int i = 0; i < n; ++i)
    if (!transfer(from, first + i, to)) {
      lua_settop(to, lua_gettop(to) - i);
      return i + 1;
    }
  return 0;
}

int traceback(lua_State *L) {
  const char *msg = lua_tostring(L, 1);
  if (!msg) {
    if (luaL_callmeta(L, 1, "__tostring") && lua_type(L, -1) == LUA_TSTRING) return 1;
    msg = lua_pushfstring(L, "(error object is a %s value)", luaL_typename(L, 1));
  }
  luaL_traceback(L, L, msg, 1);
  return 1;
}

Rt *rtOf(lua_State *L) {
  lua_rawgetp(L, LUA_REGISTRYINDEX, &kRtKey);
  Rt *rt = static_cast<Rt *>(lua_touserdata(L, -1));
  lua_pop(L, 1);
  return rt;
}

// ---- hook: instruction counting, runaway threads, line coverage --------------------------------

void hook(lua_State *L, lua_Debug *ar) {
  Rt *rt = rtOf(L);
  if (!rt) return;
  if (ar->event == LUA_HOOKLINE) {
    lua_Debug d;
    if (lua_getstack(L, 0, &d) && lua_getinfo(L, "S", &d) && d.source && d.source[0] == '@')
      rt->lines[d.source + 1][ar->currentline]++;
    return;
  }
  rt->instructions += kHookStep;
  rt->slice += kHookStep;
  if (rt->limit > 0 && rt->slice > rt->limit) {
    rt->slice = 0;
    luaL_error(L, "RUNAWAY: this thread ran %d million instructions without a Wait; in game it would freeze the thread (hitch or hang)",
               static_cast<int>(rt->limit / 1000000));
  }
}

void installHook(Rt *rt, lua_State *L) {
  lua_sethook(L, hook, LUA_MASKCOUNT | (rt->cover ? LUA_MASKLINE : 0), kHookStep);
}

// ---- resource side -----------------------------------------------------------------------------

int hostCall(lua_State *L) {
  Rt *rt = rtOf(L);
  lua_State *C = g_ctl;
  if (!rt || !C) return luaL_error(L, "host is gone");
  const int nargs = lua_gettop(L);
  const int base = lua_gettop(C);
  if (!lua_checkstack(C, nargs + 10)) return luaL_error(L, "controller stack overflow");
  lua_pushcfunction(C, traceback);
  lua_rawgeti(C, LUA_REGISTRYINDEX, rt->hostRef);
  int bad = transferRange(L, 1, nargs, C);
  if (bad) {
    lua_settop(C, base);
    return luaL_error(L, "host argument %d is a %s; pack tables and functions first", bad, luaL_typename(L, bad));
  }
  lua_State *prev = rt->cur;
  rt->cur = L;
  int status = lua_pcall(C, nargs, LUA_MULTRET, base + 1);
  rt->cur = prev;
  rt->slice = 0;
  if (status != LUA_OK) {
    size_t n = 0;
    const char *msg = lua_tolstring(C, -1, &n);
    lua_pushlstring(L, msg ? msg : "host error", msg ? n : 10);
    lua_settop(C, base);
    return lua_error(L);
  }
  const int nres = lua_gettop(C) - (base + 1);
  bad = transferRange(C, base + 2, nres, L);
  lua_settop(C, base);
  if (bad) return luaL_error(L, "host result %d cannot cross states", bad);
  return nres;
}

int exportFn(lua_State *L) {
  luaL_checkstring(L, 1);
  luaL_checktype(L, 2, LUA_TFUNCTION);
  lua_rawgetp(L, LUA_REGISTRYINDEX, &kExportKey);
  lua_pushvalue(L, 1);
  lua_pushvalue(L, 2);
  lua_rawset(L, -3);
  return 0;
}

const luaL_Reg kResourceLibs[] = {
    {LUA_GNAME, luaopen_base},          {LUA_TABLIBNAME, luaopen_table}, {LUA_STRLIBNAME, luaopen_string},
    {LUA_MATHLIBNAME, luaopen_math},    {LUA_COLIBNAME, luaopen_coroutine}, {LUA_UTF8LIBNAME, luaopen_utf8},
    {LUA_DBLIBNAME, luaopen_debug},     {LUA_IOLIBNAME, luaopen_io},     {LUA_OSLIBNAME, luaopen_os},
    {LUA_GLMLIBNAME, luaopen_glm},      {"msgpack", luaopen_cmsgpack},   {"json", luaopen_rapidjson},
    {nullptr, nullptr}};

// ---- controller side: the state object -----------------------------------------------------------

Rt *checkRt(lua_State *C, int idx) {
  Rt **ud = static_cast<Rt **>(luaL_checkudata(C, idx, "cfxhost.rt"));
  if (!*ud || !(*ud)->main) luaL_error(C, "this state is closed");
  return *ud;
}

int closeRt(lua_State *C) {
  Rt **ud = static_cast<Rt **>(luaL_checkudata(C, 1, "cfxhost.rt"));
  Rt *rt = *ud;
  if (!rt) return 0;
  if (rt->cur) return luaL_error(C, "cannot close a state from inside itself");
  lua_State *prev = g_ctl;
  g_ctl = C;
  if (rt->main) lua_close(rt->main);
  g_ctl = prev;
  rt->main = nullptr;
  luaL_unref(C, LUA_REGISTRYINDEX, rt->hostRef);
  delete rt;
  *ud = nullptr;
  return 0;
}

int newRt(lua_State *C) {
  luaL_checktype(C, 1, LUA_TFUNCTION);
  Rt *rt = new Rt();
  lua_pushvalue(C, 1);
  rt->hostRef = luaL_ref(C, LUA_REGISTRYINDEX);
  lua_State *L = luaL_newstate();
  if (!L) {
    delete rt;
    return luaL_error(C, "out of memory");
  }
  rt->main = L;
  lua_pushlightuserdata(L, rt);
  lua_rawsetp(L, LUA_REGISTRYINDEX, &kRtKey);
  lua_newtable(L);
  lua_rawsetp(L, LUA_REGISTRYINDEX, &kExportKey);
  for (const luaL_Reg *lib = kResourceLibs; lib->func; ++lib) {
    luaL_requiref(L, lib->name, lib->func, 1);
    lua_pop(L, 1);
  }
  lua_pushcfunction(L, hostCall);
  lua_setglobal(L, "__host");
  lua_pushcfunction(L, exportFn);
  lua_setglobal(L, "__export");
  installHook(rt, L);
  Rt **ud = static_cast<Rt **>(lua_newuserdatauv(C, sizeof(Rt *), 0));
  *ud = rt;
  luaL_setmetatable(C, "cfxhost.rt");
  return 1;
}

// The function and its arguments are on L above `base`; run it and hand the results to C.
int finishCall(lua_State *C, Rt *rt, lua_State *L, int handler, int nargs) {
  lua_State *prev = g_ctl;
  g_ctl = C;
  if (!rt->cur) rt->slice = 0;
  int status = lua_pcall(L, nargs, LUA_MULTRET, handler);
  g_ctl = prev;
  if (status != LUA_OK) {
    lua_pushboolean(C, 0);
    size_t n = 0;
    const char *msg = lua_tolstring(L, -1, &n);
    lua_pushlstring(C, msg ? msg : "error", msg ? n : 5);
    lua_settop(L, handler - 1);
    return 2;
  }
  const int nres = lua_gettop(L) - handler;
  lua_pushboolean(C, 1);
  int bad = transferRange(L, handler + 1, nres, C);
  if (bad) {
    const char *tn = bad > 0 ? luaL_typename(L, handler + bad) : "stack overflow";
    lua_settop(L, handler - 1);
    return luaL_error(C, "result %d is a %s and cannot cross states", bad, tn);
  }
  lua_settop(L, handler - 1);
  return nres + 1;
}

int runRt(lua_State *C) {
  Rt *rt = checkRt(C, 1);
  size_t n = 0;
  const char *src = luaL_checklstring(C, 2, &n);
  const char *name = luaL_checkstring(C, 3);
  const int nargs = lua_gettop(C) - 3;
  lua_State *L = rt->cur ? rt->cur : rt->main;
  luaL_checkstack(L, nargs + 10, "resource stack overflow");
  lua_pushcfunction(L, traceback);
  const int handler = lua_gettop(L);
  if (luaL_loadbufferx(L, src, n, name, "t") != LUA_OK) {
    lua_pushboolean(C, 0);
    lua_pushstring(C, lua_tostring(L, -1));
    lua_settop(L, handler - 1);
    return 2;
  }
  int bad = transferRange(C, 4, nargs, L);
  if (bad) {
    lua_settop(L, handler - 1);
    return luaL_error(C, "argument %d is a %s and cannot cross states", bad, luaL_typename(C, 3 + bad));
  }
  return finishCall(C, rt, L, handler, nargs);
}

int callRt(lua_State *C) {
  Rt *rt = checkRt(C, 1);
  const char *name = luaL_checkstring(C, 2);
  const int nargs = lua_gettop(C) - 2;
  lua_State *L = rt->cur ? rt->cur : rt->main;
  luaL_checkstack(L, nargs + 10, "resource stack overflow");
  lua_pushcfunction(L, traceback);
  const int handler = lua_gettop(L);
  lua_rawgetp(L, LUA_REGISTRYINDEX, &kExportKey);
  lua_getfield(L, -1, name);
  lua_remove(L, -2);
  if (!lua_isfunction(L, -1)) {
    lua_settop(L, handler - 1);
    return luaL_error(C, "the state exports no '%s'", name);
  }
  int bad = transferRange(C, 3, nargs, L);
  if (bad) {
    lua_settop(L, handler - 1);
    return luaL_error(C, "argument %d is a %s and cannot cross states", bad, luaL_typename(C, 2 + bad));
  }
  return finishCall(C, rt, L, handler, nargs);
}

int hasRt(lua_State *C) {
  Rt *rt = checkRt(C, 1);
  lua_State *L = rt->cur ? rt->cur : rt->main;
  lua_rawgetp(L, LUA_REGISTRYINDEX, &kExportKey);
  lua_getfield(L, -1, luaL_checkstring(C, 2));
  lua_pushboolean(C, lua_isfunction(L, -1));
  lua_pop(L, 2);
  return 1;
}

int instructionsRt(lua_State *C) {
  lua_pushinteger(C, checkRt(C, 1)->instructions);
  return 1;
}

int limitRt(lua_State *C) {
  checkRt(C, 1)->limit = luaL_checkinteger(C, 2);
  return 0;
}

int coverRt(lua_State *C) {
  Rt *rt = checkRt(C, 1);
  rt->cover = lua_toboolean(C, 2);
  installHook(rt, rt->main);
  return 0;
}

int linesRt(lua_State *C) {
  Rt *rt = checkRt(C, 1);
  lua_newtable(C);
  for (auto &chunk : rt->lines) {
    lua_newtable(C);
    for (auto &line : chunk.second) {
      lua_pushinteger(C, line.second);
      lua_rawseti(C, -2, line.first);
    }
    lua_setfield(C, -2, chunk.first.c_str());
  }
  return 1;
}

// Active lines of a chunk: every line that holds code, functions included. Coverage divides by these.
int activeLines(lua_State *C) {
  size_t n = 0;
  const char *src = luaL_checklstring(C, 1, &n);
  if (luaL_loadbufferx(C, src, n, "=lines", "t") != LUA_OK) return luaL_error(C, "%s", lua_tostring(C, -1));
  lua_newtable(C);
  const int out = lua_gettop(C);
  std::vector<int> refs;
  lua_pushvalue(C, out - 1);
#if !defined(CFXHOST_NO_TOPROTOS)
  int extra = lua_toprotos(C, -1);
#else
  int extra = 0;
#endif
  for (int i = lua_gettop(C); i > out; --i) {
    if (!lua_isfunction(C, i)) continue;
    lua_pushvalue(C, i);
    lua_Debug d;
    lua_getinfo(C, ">L", &d);
    if (lua_istable(C, -1)) {
      lua_pushnil(C);
      while (lua_next(C, -2)) {
        lua_pop(C, 1);
        lua_pushvalue(C, -1);
        lua_pushboolean(C, 1);
        lua_rawset(C, out);
      }
    }
    lua_pop(C, 1);
  }
  (void)extra;
  lua_settop(C, out);
  return 1;
}

int compile(lua_State *C) {
  size_t n = 0;
  const char *src = luaL_checklstring(C, 1, &n);
  const char *name = luaL_optstring(C, 2, "=chunk");
  if (luaL_loadbufferx(C, src, n, name, "t") == LUA_OK) {
    lua_pushboolean(C, 1);
    return 1;
  }
  lua_pushboolean(C, 0);
  lua_insert(C, -2);
  return 2;
}

const luaL_Reg kRtMethods[] = {{"run", runRt},     {"call", callRt},   {"has", hasRt},
                               {"close", closeRt}, {"instructions", instructionsRt},
                               {"limit", limitRt}, {"cover", coverRt}, {"lines", linesRt},
                               {nullptr, nullptr}};
bool readFile(const char *path, std::string &out);

int readFileLua(lua_State *C) {
  std::string data;
  if (!readFile(luaL_checkstring(C, 1), data)) return 0;
  size_t skip = data.size() >= 3 && !memcmp(data.data(), "\xEF\xBB\xBF", 3) ? 3 : 0;
  lua_pushlstring(C, data.data() + skip, data.size() - skip);
  return 1;
}

int readDirLua(lua_State *C) {
  const std::string path = luaL_checkstring(C, 1);
  std::string out;
  auto add = [&out](const std::string &name) {
    if (name != "." && name != "..") out += name + "\n";
  };
#if defined(_WIN32)
  const std::string pattern = path + "/*";
  std::vector<wchar_t> wide(pattern.size() + 1);
  if (!cfxhost_widen(pattern.c_str(), wide.data(), static_cast<int>(wide.size()))) return 0;
  _wfinddata_t fd;
  const intptr_t h = _wfindfirst(wide.data(), &fd);
  if (h == -1) return 0;
  do {
    char name[1024];
    if (WideCharToMultiByte(65001, 0, fd.name, -1, name, sizeof name, nullptr, nullptr) > 0) add(name);
  } while (_wfindnext(h, &fd) == 0);
  _findclose(h);
#else
  DIR *d = opendir(path.c_str());
  if (!d) return 0;
  while (dirent *e = readdir(d)) add(e->d_name);
  closedir(d);
#endif
  lua_pushlstring(C, out.data(), out.size());
  return 1;
}

const luaL_Reg kRtLib[] = {{"new", newRt},           {"compile", compile}, {"activelines", activeLines},
                           {"readfile", readFileLua}, {"readdir", readDirLua}, {nullptr, nullptr}};

int openRt(lua_State *C) {
  luaL_newmetatable(C, "cfxhost.rt");
  luaL_newlib(C, kRtMethods);
  lua_setfield(C, -2, "__index");
  lua_pushcfunction(C, closeRt);
  lua_setfield(C, -2, "__gc");
  lua_pop(C, 1);
  luaL_newlib(C, kRtLib);
  cfxhost_add_db(C);
  lua_pushstring(C, CFXHOST_VERSION);
  lua_setfield(C, -2, "version");
  return 1;
}

// ---- commands -----------------------------------------------------------------------------------

bool readFile(const char *path, std::string &out) {
#if defined(_WIN32)
  // Paths arrive as UTF-8; open through the wide API so any folder name works.
  std::vector<wchar_t> wide(strlen(path) + 1);
  if (!cfxhost_widen(path, wide.data(), static_cast<int>(wide.size()))) return false;
  FILE *f = _wfopen(wide.data(), L"rb");
#else
  FILE *f = fopen(path, "rb");
#endif
  if (!f) return false;
  char buf[65536];
  size_t n;
  while ((n = fread(buf, 1, sizeof buf, f)) > 0) out.append(buf, n);
  fclose(f);
  return true;
}

std::string jsonEscape(const std::string &s) {
  std::string o;
  char tmp[8];
  for (unsigned char c : s) {
    if (c == '"' || c == '\\') { o += '\\'; o += static_cast<char>(c); }
    else if (c < 0x20) { snprintf(tmp, sizeof tmp, "\\u%04x", c); o += tmp; }
    else o += static_cast<char>(c);
  }
  return o;
}

int cmdSyntax() {
  lua_State *L = luaL_newstate();
  std::string line;
  int bad = 0, c;
  auto check = [&]() {
    while (!line.empty() && (line.back() == '\r' || line.back() == '\n')) line.pop_back();
    if (line.empty()) return;
    std::string src, err;
    bool ok = readFile(line.c_str(), src);
    if (!ok) err = "cannot read the file";
    else {
      const char *p = src.data();
      size_t n = src.size();
      if (n >= 3 && !memcmp(p, "\xEF\xBB\xBF", 3)) { p += 3; n -= 3; }
      ok = luaL_loadbufferx(L, p, n, "=file", "t") == LUA_OK;
      if (!ok) err = lua_tostring(L, -1);
      lua_settop(L, 0);
    }
    if (!ok) ++bad;
    printf("{\"file\":\"%s\",\"ok\":%s,\"error\":\"%s\"}\n", jsonEscape(line).c_str(), ok ? "true" : "false", jsonEscape(err).c_str());
    line.clear();
  };
  while ((c = getchar()) != EOF) {
    if (c == '\n') check();
    else line += static_cast<char>(c);
  }
  check();
  lua_close(L);
  return bad ? 1 : 0;
}

int cmdRun(int argc, char **argv) {
  std::string src;
  if (argc < 3 || !readFile(argv[2], src)) {
    fprintf(stderr, "cfxhost: cannot read %s\n", argc < 3 ? "(no script)" : argv[2]);
    return 2;
  }
  lua_State *C = luaL_newstate();
  luaL_openlibs(C);
  luaL_requiref(C, "msgpack", luaopen_cmsgpack, 1);
  luaL_requiref(C, "json", luaopen_rapidjson, 1);
  luaL_requiref(C, "rt", openRt, 1);
  lua_settop(C, 0);
  g_ctl = C;
  lua_newtable(C);
  for (int i = 2; i < argc; ++i) {
    lua_pushstring(C, argv[i]);
    lua_rawseti(C, -2, i - 2);
  }
  lua_setglobal(C, "arg");
  lua_pushcfunction(C, traceback);
  std::string name = std::string("@") + argv[2];
  if (luaL_loadbufferx(C, src.data(), src.size(), name.c_str(), "t") != LUA_OK || lua_pcall(C, 0, 1, 1) != LUA_OK) {
    fprintf(stderr, "%s\n", lua_tostring(C, -1));
    fflush(stderr);
    return 3;
  }
  int code = lua_isinteger(C, -1) ? static_cast<int>(lua_tointeger(C, -1)) : 0;
  fflush(stdout);
  lua_close(C);
  return code;
}

}  // namespace

int main(int argc, char **argv) {
#if defined(_WIN32)
  _setmode(_fileno(stdout), _O_BINARY);
  _setmode(_fileno(stdin), _O_BINARY);
#endif
  if (argc >= 2 && !strcmp(argv[1], "syntax")) return cmdSyntax();
  if (argc >= 2 && !strcmp(argv[1], "run")) return cmdRun(argc, argv);
  if (argc >= 2 && !strcmp(argv[1], "version")) {
    printf("cfxhost %s (%s)\n", CFXHOST_VERSION, LUA_RELEASE);
    return 0;
  }
  fprintf(stderr, "usage: cfxhost run <script.lua> [args] | syntax < paths | version\n");
  return 2;
}
