"""native, data, search, sync, editor and the tables behind them. Offline: downloads are replaced by small files written here."""
import gzip
import http.server
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from support import Temp, needs, run

from fivemforge import data, data_sources, editor, natives, search, upstreams, util
from fivemforge.lint import manifest
from fivemforge.util import ForgeError, dumps, fetch_bytes, joaat, load_json, signed32

LIMIT = 8000


def size(answer: dict) -> int:
    return len(dumps({k: v for k, v in answer.items() if k != "_exit"}).encode())


class Home(Temp):
    """A test with a data folder of its own, so that nothing on this PC changes and nothing downloaded is seen."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": str(self.dir / "home")})
        env.start()
        data.forget()
        self.addCleanup(data.forget)
        self.addCleanup(env.stop)


class Native(unittest.TestCase):
    def names(self, *words):
        return [n["name"] for n in run("native", *words, code=0)["natives"]]

    def test_words_find_what_people_mean(self):
        for words, want in (
            ("door lock", "GetVehicleDoorLockStatus"),
            ("teleport player", "SetEntityCoords"),
            ("heal player", "SetEntityHealth"),
            ("play animation", "TaskPlayAnim"),
            ("spawn car", "CreateVehicle"),
            ("freeze ped", "FreezeEntityPosition"),
            ("draw text", "EndTextCommandDisplayText"),
            ("give gun", "GiveWeaponToPed"),
            ("nearest car", "GetClosestVehicle"),
            ("vehicel plate", "GetVehicleNumberPlateText"),
            ("set the time of day", "NetworkOverrideClockTime"),
            ("vehicle in front of player", "GetOffsetFromEntityInWorldCoords"),
        ):
            with self.subTest(words):
                self.assertIn(want, self.names(words)[:6])

    def test_a_native_whose_page_is_empty_says_its_unit(self):
        r = run("native", "GetVehicleWheelTireColliderSize", code=0)["client"]
        self.assertIn("radius", r["does"].lower())
        self.assertIn("metres", r["does"].lower())
        self.assertIn("not the diameter", r["returns"].lower())

    def test_every_curated_name_exists(self):
        known = natives.index()["by_lua"]
        self.assertEqual([n for _, names in natives.USES for n in names if n not in known], [])

    def test_out_parameters_come_back_as_results(self):
        r = run("native", "GetShapeTestResult", code=0)["client"]
        self.assertRegex(r["lua"], r"^GetShapeTestResult\(\w+: integer\) -> ")
        self.assertEqual(r["lua"].split("-> ")[1].count(","), 4)
        self.assertIn("0 is truthy", " ".join(r["watch"]))
        one = run("native", "GetGroundZFor_3dCoord", code=0)["client"]
        self.assertIn("->", one["lua"])

    def test_handling_natives_know_the_parts_of_handling(self):
        self.assertIn("CCarHandlingData", " ".join(run("native", "GetVehicleHandlingFloat", code=0)["client"]["watch"]))

    def test_the_top_speed_native_is_a_percentage(self):
        self.assertIn("call it once with 0.0", " ".join(run("native", "ModifyVehicleTopSpeed", code=0)["client"]["watch"]))

    def test_collision_shapes_are_not_called_enhanced_only(self):
        for args in (("CreateColshapeCircle",), ("CreateColshapeCircle", "--full")):
            text = str(run("native", *args, code=0))
            self.assertNotIn("only works in FiveM for GTAV Enhanced", text)
            self.assertIn("Creates a circle", text)
        for name in ("SetColshapeDimension", "SetVehicleFixed"):
            self.assertIn("exists only on FiveM for GTAV Enhanced", str(run("native", name, code=0)), name)

    def test_two_sides_with_their_own_signature(self):
        r = run("native", "SetEntityCoords", code=0)
        self.assertIn("client", r)
        self.assertIn("server", r)
        self.assertIn("owns the entity", " ".join(r["server"]["watch"]))

    def test_who_creates_an_entity_the_server_asks_for(self):
        def watch(name):
            return " ".join(run("native", name, code=0)["server"].get("watch", []))

        self.assertIn("CreateVehicleServerSetter needs no client", watch("CreateVehicle"))
        self.assertIn("0 with nobody online", watch("CreateObject"))
        self.assertEqual(["", "", ""], [watch(n) for n in ("CreatePed", "CreateObjectNoOffset", "AddBlipForEntity")])

    def test_all_spellings_lead_to_one_native(self):
        for text in ("getentitycoords", "GET_ENTITY_COORDS", "GetEntityCoords(ped)", "0x3FEF770D40960D5A"):
            with self.subTest(text):
                self.assertEqual(run("native", text, code=0)["name"], "GetEntityCoords")
        self.assertEqual(run("native", "GetGroundZFor3dCoord")["name"], "GetGroundZFor_3dCoord")

    def test_what_does_not_exist_is_said_so(self):
        r = run("native", "GetPlayerMoneyAmount", code=1)
        self.assertIn("there is no native", r["note"])
        self.assertTrue(r["nearest"])
        r = run("native", "PlayerPedId", "--side", "server", code=1)
        self.assertEqual(r["exists_on"], "client")

    def test_runtime_functions_and_events_are_told_apart(self):
        self.assertIn("not a native", run("native", "TriggerServerEvent", code=0)["kind"])
        self.assertIn("event", run("native", "playerDropped", code=0)["kind"])

    def test_values_name_a_table_that_exists(self):
        r = run("native", "TaskPlayAnim", code=0)
        self.assertIn("fivemforge data anim-flags", r["values"])

    def test_natives_the_official_list_lacks(self):
        r = run("native", "CreateVoiceChannel", code=0)["server"]
        self.assertIn("-> integer", r["lua"])
        self.assertIn("Enhanced", " ".join(r["watch"]))
        r = run("native", "GetVehicleHornOverride", code=1)
        self.assertIn("no signature is published", r["note"])
        self.assertIn("reported on Enhanced servers", " ".join(run("native", "SetVehicleLights", code=0)["client"]["watch"]))
        self.assertIn("SetPlayerName(playerSrc: string", run("native", "SetPlayerName", code=0)["server"]["lua"])
        self.assertIn("source code", run("native", "GetMinimapType", code=1)["note"])
        listed = {r["l"] for r in natives.official()}
        self.assertEqual(set(), natives.unlisted() & listed, "the official list has them now")
        self.assertEqual(
            [r["l"] for r in load_json(natives.EXTRA)["rows"] if r["l"] in listed],
            [],
            "the official list has it now: drop it from natives-extra.json",
        )

    @needs("fxserver")
    def test_every_native_of_the_server_program_is_known(self):
        """The server brings the declarations of its own natives along; the published list may be behind them."""
        known = {name for r in natives.load() for name in (r["l"], *r.get("a", []))}
        for file in sorted(util.home().glob("tools/fxserver/*/citizen/scripting/v8/natives_server.d.ts")):
            declared = set(re.findall(r"declare function (\w+)\(", file.read_text(encoding="utf-8")))
            self.assertGreater(len(declared), 300)
            self.assertEqual(set(), declared - known, file)

    def test_examples_compile_in_shape(self):
        for name in ("CreateVehicle", "GetShapeTestResult", "TaskPlayAnim", "SetEntityCoords"):
            r = run("native", name, "--full", code=0)["client"]
            self.assertIn(name + "(", r["example"])
            self.assertIn(name + "(", r["js"])
            self.assertEqual(r["example"].count("("), r["example"].count(")"))

    def test_answers_are_short(self):
        for words in (
            ["TaskPlayAnim"],
            ["SetPedConfigFlag"],
            ["vehicle"],
            ["ped", "--limit", "10"],
            ["StartShapeTestLosProbe"],
            ["SetVehicleDoorsLocked"],
        ):
            with self.subTest(words):
                self.assertLess(size(run("native", *words)), LIMIT)

    def test_refresh_refuses_a_shrunken_list(self):
        with (
            mock.patch.object(natives, "fetch_bytes", return_value=b"{}"),
            mock.patch.object(natives, "build", return_value=list(natives.official())[:1000]),
            mock.patch.object(natives, "write_bytes") as written,
        ):
            with self.assertRaises(ForgeError) as e:
                natives.refresh()
        self.assertIn("nothing was changed", str(e.exception))
        written.assert_not_called()

    def test_refresh_says_what_is_new(self):
        rows = list(natives.official())
        gone = rows[100]
        with mock.patch.object(natives, "fetch", return_value=[r for r in rows if r is not gone]), mock.patch.object(natives, "write_bytes"):
            r = natives.refresh()
        self.assertEqual((len(r["removed"]), r["added"], r["changed"]), (1, [], []))
        self.assertIn(gone["l"], r["removed"][0])


class Tables(unittest.TestCase):
    def test_every_shipped_table_is_well_formed(self):
        for p in sorted(data_sources.SHIPPED.glob("*.json")):
            t = load_json(p)
            if not isinstance(t, dict) or "columns" not in t or p.stem not in data.CATALOG:
                continue
            with self.subTest(p.stem):
                self.assertTrue(t["source"])
                self.assertTrue(t["rows"] or p.stem == "proven")  # empty says: nobody has seen it in the game
                self.assertLessEqual({len(r) for r in t["rows"]}, {len(t["columns"])})
                self.assertEqual(len({json.dumps(r) for r in t["rows"]}), len(t["rows"]), "a row is there twice")

    def test_every_table_can_be_had(self):
        """It ships, is an enum or list of the native docs, or has a builder that downloads it."""
        lost = [n for n in data.CATALOG if not data_sources.build_for(n) and data.table(n, download=False) is None]
        self.assertEqual(lost, [])

    def test_usage_lines_are_real_calls(self):
        by, wrong = natives.index()["by_lua"], []
        for table, use in data.USE.items():
            for name, args in re.findall(r"\b([A-Z][a-z]\w+[a-z0-9])\(((?:[^()]|\([^()]*\))*)\)", use):
                if name not in by:
                    if not data.search(data.table("runtime-functions"), name)[0]:
                        wrong.append(f"{table}: {name}")
                    continue
                count = 0 if not args.strip() else len(re.split(r",(?![^()]*\))", args))
                fits = {n for r in by[name] for n in (len(natives.split(r)[0]), len(r["p"]))}
                if "..." not in args and count not in fits and count > max(fits):
                    wrong.append(f"{table}: {name} takes {sorted(fits)}, shown with {count}")
        self.assertEqual(wrong, [])

    def test_names_people_use(self):
        for word, want in (
            ("car", "vehicles"),
            ("cars", "vehicles"),
            ("blip", "blips"),
            ("keys", "controls"),
            ("colors", "vehicle-colours"),
            ("weapon", "weapons"),
            ("mlo", "mlos"),
            ("anim", "anims"),
            ("vehicle-class", "vehicle-classes"),
            ("bone", "bones"),
            ("builds", "game-builds"),
        ):
            with self.subTest(word):
                self.assertEqual(data.known(word), want)

    def test_known_values(self):
        """Rows checked by hand against the FiveM docs."""
        self.assertEqual(run("data", "blips", "60", code=0)["item"]["name"].lower(), "radar_police_station")
        self.assertEqual(run("data", "controls", "38", code=0)["item"]["name"], "INPUT_PICKUP")
        self.assertEqual(run("data", "zones", "AIRP", code=0)["item"]["name"], "Los Santos International Airport")

    def test_flags_both_ways(self):
        r = run("data", "anim-flags", "49", code=0)
        self.assertEqual(sum(1 for _ in r["flags"]), 3)
        back = run("data", "anim-flags", "|".join(f["name"] if isinstance(f, dict) else str(f).split(" ")[-1] for f in r["flags"]), code=0)
        self.assertEqual(back["value"], 49)
        h = run("data", "handling-flags", "strModelFlags", "440010", code=0)
        self.assertEqual(h["value"], 0x440010)
        self.assertEqual(len(h["sets"]["strModelFlags"]["flags"]), 3)
        self.assertIn("did you mean", run("data", "anim-flags", "LOOPING|UPERBODY", code=2)["fix"].lower())

    def test_hash_both_ways(self):
        r = run("data", "hash", "adder", code=0)
        self.assertEqual((r["signed"], r["unsigned"], r["hex"]), (-1216765807, 3078201489, "0xB779A091"))
        self.assertEqual(joaat("ADDER"), 3078201489)
        self.assertEqual(signed32(3078201489), -1216765807)
        for form in ("-105925489", "4189041807", "0xF9AFB48F"):
            self.assertEqual(run("data", "hash", form, code=0)["names"], [{"name": "pickup_weapon_pistol", "in": ["pickups"]}])

    def test_near_sorts_by_distance(self):
        self.assertEqual(len(run("data", "entity-sets", "--limit", "700", code=0)["rows"]), 700, "whoever names a number gets that many")
        r = run("data", "interiors", "--near", "-1604", "-3012", "-78", "--limit", "3", code=0)
        at = r["columns"].index("distance")
        got = [row[at] for row in r["rows"]]
        self.assertEqual(got, sorted(got))
        self.assertIn("Nightclub", str(r["rows"][0]))

    def test_words_in_any_order_and_table_last(self):
        self.assertEqual(run("data", "police", "blips", code=0)["table"], "blips")
        near = run("data", "blips", "fishing", code=1)["nearest"]
        self.assertIn("410 radar_boat", near, "no such blip: what is near by meaning")
        blips = data.table("blips")
        for words in data.LIKE["blips"]:
            for word in words.split():
                self.assertTrue(data._alike(blips, word))
                self.assertEqual([], data.search(blips, word)[0] + data.search(blips, word)[1], f"{word} is found without help")

    def test_bad_input(self):
        r = run("data", "vehicels-of-doom", code=2)
        self.assertIn("next", r)
        self.assertIn("next", run("native", "()", code=2))
        r = run("data", "markers", "spaceship", code=1)
        self.assertIn("nothing in markers fits", r["note"])
        self.assertEqual(run("data", "hash", code=2)["next"], "fivemforge data hash adder")

    def test_answers_are_short(self):
        self.assertLess(size(run("data")), LIMIT)
        for t in data.available():
            with self.subTest(t):
                self.assertLess(size(run("data", t, code=None)), LIMIT)

    def test_data_file_notes_name_real_types(self):
        t = data.table("data-files")
        types, notes = {r[0] for r in t.rows}, {r[0]: r[2] for r in t.rows}
        self.assertTrue(notes["HANDLING_FILE"])
        self.assertTrue(notes["DLC_ITYP_REQUEST"])
        for bad in ("CARCONTENTUNLOCKS_FILE", "DLCTEXT_FILE"):
            self.assertNotIn(bad, types)
            self.assertIn(bad, t.note)

    def test_every_data_file_type_check_accepts_is_in_the_table(self):
        types = {r[0] for r in data.table("data-files").rows}
        self.assertEqual(types ^ (manifest.DATA_FILES - set(manifest.TWINS)), set())
        page = "| Key | Type | Root | Mounter | Example |\n| `HANDLING_FILE` | | | | `a.meta` |\n| `IPLCULLBOX_METAFILE` | | | | `b.meta` |"
        built = [r[:2] for r in data_sources._data_files(lambda _: page)["data-files"][1]]
        self.assertEqual(built[:3], [["HANDLING_FILE", "a.meta"], ["IPLCULLBOX_METAFILE", "b.meta"], ["CARCOLS_GEN9_FILE", ""]])
        self.assertEqual(len(built), 1 + len(data_sources.UNDOCUMENTED))

    @needs("gamedata")
    def test_downloaded_tables(self):
        r = run("data", "vehicles", "adder", code=0)["item"]
        self.assertEqual((r["name"], r["class"], r["seats"], r["type"]), ("adder", "super", 2, "car"))
        self.assertEqual(run("data", "weapons", "weapon_pistol", code=0)["item"]["name"].lower(), "weapon_pistol")
        self.assertTrue(run("data", "props", "bench", code=0)["rows"])
        self.assertEqual(run("data", "adder", code=2)["next"], "fivemforge data vehicles adder")
        self.assertIn("weapon_assaultrifle", json.dumps(run("data", "weapons", "ak47", code=0)["rows"]).lower())
        self.assertIn("vehicles", run("data", "hash", "0xB779A091", code=0)["names"][0]["in"])


class Search(unittest.TestCase):
    def hits(self, *words):
        return run("search", *words, code=0)["hits"]

    def test_finds_across_kinds_with_a_command_to_open(self):
        hits = self.hits("door lock")
        self.assertIn("fivemforge native SetVehicleDoorsLocked", [h["open"] for h in hits[:4]])
        self.assertIn("lock-states", [h["title"] for h in hits])
        self.assertTrue(all(h["open"].startswith("fivemforge ") for h in hits))
        self.assertEqual(len({h["open"] for h in hits}), len(hits))

    def test_recipes_actions_and_other_languages(self):
        self.assertEqual("fivemforge recipe safezone", self.hits("recipe safezone")[0]["open"])
        self.assertIn("fivemforge capabilities texture extract", [h["open"] for h in self.hits("extract a texture")])
        self.assertIn("fivemforge plan --route door-lock", [h["open"] for h in self.hits("türschloss")])
        self.assertNotIn("{1}", dumps(self.hits("attempt to index a nil value", "--kind", "error")))

    def test_another_command_holds_the_old_index_open(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(search, "path", return_value=Path(d) / "search.db"), \
                mock.patch.object(search, "replace_retry", side_effect=PermissionError):
            db = search.connect()
            self.assertGreater(db.execute("SELECT count(*) FROM docs").fetchone()[0], 1000)
            db.close()
            self.assertEqual([], list(Path(d).iterdir()))

    def test_kind_and_exact_name(self):
        self.assertEqual({h["kind"] for h in self.hits("state bag", "--kind", "native")}, {"native"})
        self.assertEqual(self.hits("GetEntityCoords")[0]["title"], "GetEntityCoords")

    def test_typo_and_nothing(self):
        r = run("search", "vehicel plate", code=0)
        self.assertIn("read as", r["note"])
        self.assertFalse(run("search", "zzxq", code=1)["ok"])
        self.assertIn("fix", run("search", "the of", code=2))

    def test_a_handling_field_leads_to_its_meaning(self):
        self.assertEqual(run("search", "fInitialDriveForce", code=0)["hits"][0]["open"], "fivemforge vehicle handling adder fInitialDriveForce")

    def test_a_hash_leads_to_its_name(self):
        self.assertEqual(run("search", "0xF9AFB48F", code=0)["hits"][0]["open"], "fivemforge data pickups pickup_weapon_pistol")

    def test_short_words_do_not_match_longer_ones(self):
        self.assertNotIn("Cookie", json.dumps(run("search", "cook", code=None)))

    def test_short_answers(self):
        for q in ("vehicle", "player", "police", "sound"):
            self.assertLess(size(run("search", q)), LIMIT)


class Index(Home):
    def test_index_is_built_once_and_again_after_a_change(self):
        run("search", "door", code=0)
        first = search.path().stat().st_mtime_ns
        run("search", "door", code=0)
        self.assertEqual(search.path().stat().st_mtime_ns, first)
        with mock.patch.object(search, "stamp", return_value="another"):
            run("search", "door", code=0)
        self.assertNotEqual(search.path().stat().st_mtime_ns, first)

    def test_a_damaged_index_is_replaced(self):
        run("search", "door", code=0)
        search.path().write_bytes(b"not a database")
        run("search", "door", code=0)


ZONES = "\n".join(["---", "title: Zones", "---", "", "| Zone Name ID | Zone Name Label |", "| --- | --- |"])


class Sync(Home):
    """The downloads come from self.web: address ending -> bytes."""

    def setUp(self):
        super().setUp()
        self.web = {}
        p = mock.patch.object(data_sources, "fetch_bytes", side_effect=self.get)
        p.start()
        self.addCleanup(p.stop)

    def get(self, url, *_):
        for end, body in self.web.items():
            if url.endswith(end):
                return body
        raise ForgeError(f"download failed: {url}", "check the network")

    def sounds(self, n, commit="a" * 40):
        self.web["commits/master.atom"] = (
            f"<feed><entry><id>tag:github.com,2008:Grit::Commit/{commit}</id><updated>2026-12-20T10:00:00Z</updated></entry></feed>".encode()
        )
        self.web["soundNames.json"] = json.dumps([{"AudioName": f"Beep_{i}", "AudioRef": "SET"} for i in range(n)]).encode("utf-8-sig")

    def sync(self, *flags):
        jobs = [b for b in data_sources.BUILDS if b.tables == ["sounds"]]
        with mock.patch.object(data_sources, "BUILDS", jobs):
            return run("sync", "gamedata", *flags, code=0)["gamedata"]

    def test_new_rows_are_named(self):
        self.sounds(1000)
        self.assertEqual(self.sync()["first_download"], "sounds")
        self.assertEqual(self.sync()["changed"], "nothing")
        self.sounds(1002, "b" * 40)
        r = self.sync()
        self.assertEqual(r["changed"]["sounds"], {"added": ["Beep_1000 SET", "Beep_1001 SET"]})
        self.assertIn("bbbbbbbbbbbb of 2026-12-20", r["at"])

    def test_a_shrunken_table_is_kept_out(self):
        self.sounds(1000)
        self.sync()
        self.sounds(850)
        self.assertIn("sounds", self.sync()["kept_old"])
        self.assertEqual(len(data.table("sounds").rows), 1000)
        self.sync("--force")
        self.assertEqual(len(data.table("sounds").rows), 850)

    def test_a_new_shape_changes_nothing(self):
        self.sounds(1000)
        self.sync()
        self.web["soundNames.json"] = b'{"items": 3}'
        jobs = [b for b in data_sources.BUILDS if b.tables == ["sounds"]]
        with mock.patch.object(data_sources, "BUILDS", jobs):
            r = run("sync", "gamedata", code=1)
        self.assertIn("new shape", r["failed"]["gamedata"])
        self.assertEqual(len(data.table("sounds").rows), 1000)

    def test_a_site_that_turns_us_away_holds_nothing_up(self):
        from fivemforge.commands import looking
        self.sounds(1000)
        jobs = [b for b in data_sources.BUILDS if b.tables == ["sounds"] or b.source in data_sources.EXTRA]
        with mock.patch.object(data_sources, "default_jobs", lambda: jobs), mock.patch.object(data_sources, "PINS", {}):
            r = looking.install_gamedata()
            self.assertEqual((r["tables"], r["rows"]), (1, 1000))
            self.assertIn("task-types", r["later"])
            self.assertTrue(looking._gamedata_probe()["ready"])
        self.web.clear()
        with mock.patch.object(data_sources, "default_jobs", lambda: jobs), self.assertRaises(ForgeError):
            looking.install_gamedata()

    def test_no_network_is_a_named_failure(self):
        r = run("sync", "docs", "gamedata", code=1)
        self.assertEqual(set(r["failed"]), {"docs", "gamedata"})
        r = run("data", "sounds", "beep", code=2)
        self.assertEqual(r["next"], "fivemforge setup gamedata")
        self.assertIn("unknown", run("data", "hash", "0x00000001", code=1)["names"])

    def test_unknown_part(self):
        self.assertIn("natives", run("sync", "everything", code=2)["fix"])

    def test_a_wrong_file_is_refused_at_the_pinned_commit(self):
        self.sounds(1000)
        with self.assertRaises(ForgeError) as e:
            data_sources.fetch([b for b in data_sources.BUILDS if b.tables == ["sounds"]])
        self.assertIn("SHA-256", f"{e.exception} {e.exception.fix}")


class Upstreams(unittest.TestCase):
    """The pins of the forge against feeds written here."""

    def feed(self, repo, *entries):
        link = f'<link type="text/html" rel="alternate" href="https://github.com/{repo}/releases"/>'
        rows = "".join(
            f"<entry><id>tag:github.com,2008:{'Grit::Commit' if len(n) == 40 else 'Repository/1'}/{n}</id><updated>{d}T00:00:00Z</updated></entry>"
            for n, d in entries
        )
        return f"<feed>{link}{rows}</feed>".encode()

    def look(self, pin, **web):
        def get(url, *_):
            return web[url.rsplit("/", 1)[1].split(".")[0]]
        with mock.patch.object(upstreams, "fetch_bytes", side_effect=get):
            return upstreams.look({"id": "x", **pin})

    def test_releases(self):
        pin = {"kind": "github-release", "source": "a/b", "tested": "v1.2.0"}
        commits = self.feed("a/b", ("c" * 40, "2026-12-01"))
        self.assertEqual(
            self.look(
                pin,
                commits=commits,
                releases=self.feed("a/b", ("enhanced-v9.0", "2026-12-02"), ("v2.0-beta", "2026-12-02"), ("v1.2.0", "2026-12-01")),
            ),
            {},
        )
        self.assertEqual(
            self.look(pin, commits=commits, releases=self.feed("a/b", ("v1.10.0", "2026-12-02"), ("v1.2.0", "2026-12-01")))["latest"], "v1.10.0"
        )
        self.assertIn("judge by the code", self.look(pin, commits=commits, releases=self.feed("a/b", ("v1.2.0", "2022-12-01")))["release_is_old"])

    def test_daily_builds_can_push_stable_releases_out_of_the_feed(self):
        pin = {"kind": "github-release", "source": "a/b", "tested": "9.0"}
        commits = self.feed("a/b", ("c" * 40, "2026-12-01"))
        releases = self.feed("a/b", ("daily-20261201", "2026-12-01"))
        stable = {"tag_name": "9.1", "published_at": "2026-11-30T15:00:00Z", "draft": False, "prerelease": False}
        rows = [
            dict(stable, tag_name="9.0", published_at="2026-11-30T12:00:00Z"),
            stable,
            dict(stable, tag_name="9.2", published_at="2026-12-01T00:00:00Z", prerelease=True),
            dict(stable, tag_name="9.3", published_at="2026-12-01T00:00:00Z", draft=True),
            dict(stable, tag_name="daily-20261201", published_at="2026-12-01T00:00:00Z"),
            dict(stable, tag_name="9.4", published_at="2026-12-32T00:00:00Z"),
        ]
        with mock.patch.object(upstreams, "fetch_bytes", side_effect=[commits, releases, json.dumps(rows).encode()]) as fetch:
            result = upstreams.look({"id": "x", **pin})
        self.assertEqual(result, {"id": "x", "tested": "9.0", "latest": "9.1", "date": "2026-11-30"})
        self.assertEqual(fetch.call_args, mock.call("https://api.github.com/repos/a/b/releases?per_page=100"))

    def test_missing_or_bad_release_history_is_unknown(self):
        pin = {"id": "x", "kind": "github-release", "source": "a/b", "tested": "9.1"}
        commits = self.feed("a/b", ("c" * 40, "2026-12-01"))
        releases = self.feed("a/b", ("daily-20261201", "2026-12-01"))
        for reply in (b"[]", b"{}", b'[null, {"tag_name": 1}]', b"invalid", ForgeError("download failed", "network")):
            with self.subTest(reply=reply), mock.patch.object(upstreams, "load_json", return_value={"upstreams": [pin]}):
                with mock.patch.object(upstreams, "fetch_bytes", side_effect=[commits, releases, reply]) as fetch:
                    result = upstreams.drift()
                self.assertEqual(fetch.call_count, 3)
                self.assertIn("x", result["unknown"])
                self.assertEqual((result["current"], result["changed"]), (0, []))

    def test_commits_and_a_moved_repository(self):
        pin = {"kind": "github-commit", "source": "a/b", "tested": "d" * 40}
        r = self.look(pin, commits=self.feed("new/b", ("e" * 40, "2026-12-03"), ("d" * 40, "2026-12-01")))
        self.assertEqual((r["behind"], r["moved_to"]), (1, "new/b"))

    def test_a_page_that_names_versions(self):
        pin = {"id": "x", "kind": "page", "source": "s", "tested": "1.9.0", "ask": {"url": "https://a.b/c", "find": r'"(1\.\d+\.\d+)"'}}
        for reply, want in ((b'["1.2.0","1.10.1","1.9.0","2.0.0"]', {"id": "x", "tested": "1.9.0", "latest": "1.10.1"}), (b'["1.9.0"]', {})):
            with mock.patch.object(upstreams, "fetch_bytes", return_value=reply):
                self.assertEqual(want, upstreams.look(pin))
        with mock.patch.object(upstreams, "fetch_bytes", return_value=b"moved"), self.assertRaises(ForgeError):
            upstreams.look(pin)

    def test_a_failed_question_is_unknown(self):
        with mock.patch.object(upstreams, "fetch_bytes", side_effect=ForgeError("download failed", "network")):
            r = run("sync", "upstreams", code=1)
        self.assertEqual((r["current"], r["changed"]), (0, []))
        self.assertGreater(len(r["unknown"]), 10)


class Editor(Home):
    def ready(self):
        for p in (editor.addon() / "plugin.lua", editor.typings("client"), editor.typings("server")):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("", encoding="utf-8")

    def test_needs_its_component(self):
        self.assertEqual(run("editor", self.resource("shop", {"client.lua": ""}), code=2)["next"], "fivemforge setup editor")

    def test_lua_resource(self):
        self.ready()
        r = run("editor", self.resource("shop", {"client.lua": "print(1)\n"}), code=0)
        self.assertEqual(sorted(r["written"]), [".luarc.json", ".vscode/extensions.json", ".vscode/settings.json", "stylua.toml"])
        rc = json.loads((self.dir / "shop/.luarc.json").read_text(encoding="utf-8"))
        self.assertEqual(rc["runtime.version"], "Lua 5.4")
        self.assertIn("`", rc["runtime.nonstandardSymbol"])
        self.assertTrue(rc["runtime.plugin"].endswith("/plugin.lua"))
        self.assertIn('syntax = "CfxLua"', (self.dir / "shop/stylua.toml").read_text(encoding="utf-8"))

    def test_existing_files_stay_without_force(self):
        self.ready()
        path = self.resource("shop", {"client.lua": "print(1)\n"})
        self.write("shop/.luarc.json", "{}")
        self.write("shop/.stylua.toml", "mine")
        r = run("editor", path, code=0)
        self.assertEqual(sorted(r["kept"]), [".luarc.json", "stylua.toml"])
        self.assertEqual((self.dir / "shop/.luarc.json").read_text(encoding="utf-8"), "{}")
        run("editor", path, "--force", "--edition", "enhanced", code=0)
        self.assertIn("Lua 5.5", (self.dir / "shop/.luarc.json").read_text(encoding="utf-8"))

    def test_typescript_gets_a_config_per_side(self):
        self.ready()
        path = self.resource("shop", {"src/client/main.ts": "", "src/server/main.ts": "", "client.lua": ""})
        run("editor", path, code=0)
        client = json.loads((path / "src/client/tsconfig.json").read_text(encoding="utf-8"))
        self.assertTrue(any("/client/" in x for x in client["include"]))
        self.assertFalse(any("/server/" in x for x in client["include"]))
        self.assertTrue((path / "src/server/tsconfig.json").is_file())

    def test_bad_folder(self):
        self.ready()
        self.assertIn("error", run("editor", self.dir / "nowhere", code=2))


class Download(unittest.TestCase):
    def test_offline_setting_stops_every_download(self):
        """The answer names what would have been fetched, nothing leaves the PC, this PC itself stays reachable. Off by default."""
        with tempfile.TemporaryDirectory(prefix="forge-test-") as d, mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": d, "FIVEM_FORGE_OFFLINE": ""}), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("asked the network")):
            with self.assertRaisesRegex(AssertionError, "asked the network"):
                fetch_bytes("https://example.invalid/list.json")
            with mock.patch.dict(os.environ, {"FIVEM_FORGE_OFFLINE": "1"}):
                self.assertTrue(util.offline())
            util.set_config(offline="true")
            for call in (lambda: fetch_bytes("https://example.invalid/list.json"), lambda: util.download("https://example.invalid/tool.zip", Path(d) / "tool.zip")):
                with self.assertRaisesRegex(util.ForgeError, r"offline mode.*https://example\.invalid/"):
                    call()
            self.assertEqual([p.name for p in Path(d).iterdir()], ["config.json"])
            with self.assertRaisesRegex(AssertionError, "asked the network"):
                fetch_bytes("http://127.0.0.1:1/")

    def test_packed_answers_are_unpacked(self):
        """fetch_bytes asks for gzip: the native lists and dumps are a tenth of the size that way."""
        asked = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked[self.path] = self.headers.get("Accept-Encoding")
                body = b"hello" * 100
                self.send_response(200)
                if self.path == "/packed":
                    body = gzip.compress(body)
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for path in ("/packed", "/plain"):
                self.assertEqual(fetch_bytes(f"http://127.0.0.1:{server.server_port}{path}"), b"hello" * 100)
                self.assertEqual(asked[path], "gzip")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
