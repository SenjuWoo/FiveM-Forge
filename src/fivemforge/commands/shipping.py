"""package: a release zip of one or more resources."""
from __future__ import annotations

import re
from pathlib import Path

from .. import frameworks, handover, lint, packing, simrun
from ..registry import arg, command
from ..resources import locate
from ..util import ForgeError, read_text, shell_word


def _changelog(res) -> str | None:
    """The version of the newest changelog heading, to compare with the manifest."""
    for name in res.files:
        if name.lower() in ("changelog.md", "changes.md"):
            m = re.search(r"^#{1,3}\s*\[?v?(\d+\.\d+(?:\.\d+)?)", read_text(res.path / name), re.M)
            return m[1] if m else None
    return None


@command("package", "Zip a resource, or several with a list of what goes where: checks first, development files left out, secrets refused", "ship",
         args=[arg("path", nargs="?", default=".", help="a resource, or a folder of resources that ship together"),
               arg("--out", default="dist", metavar="DIR", help="where the zip goes (default ./dist)"),
               arg("--name", help="file name without .zip (default <resource>-<version>)"),
               arg("--keep", action="append", default=[], metavar="GLOB", help="ship these files although they look like development files"),
               arg("--force", action="store_true", help="pack although `check` or the secret scan found errors"),
               arg("--shop", action="store_true", help="all a store page and a buyer need, in dist/<name>-shop: zip, texts, pictures, cover, clip, proof, steps before the sale"),
               arg("--contact", metavar="TEXT", help="--shop: where buyers get help, such as a Discord invite"),
               arg("--store", metavar="NAME", help="--shop: name of your store, for the notice every listing needs"),
               arg("--license", metavar="KIND", help="--shop: personal (one server, no resale), mit, or a file with your text"),
               arg("--list", action="store_true", help="only show what would ship"),
               arg("--full", action="store_true", help="every file and every finding instead of the first ones")],
         examples=["fivemforge package resources/[local]/shop", 'fivemforge package shop --keep "web/src/**"', "fivemforge package . --list",
                   'fivemforge package shop --shop --store "Night Market" --license personal'])
def package(a) -> dict:
    root, found = locate(a.path)
    lint.load()
    search = [d for d in (root, *root.parents) if d.name == "resources"][:1]
    everything, _ = simrun.with_dependencies(found, search + frameworks.library_dirs(None), [])
    rep = lint.run(found, everything, "legacy", root)
    errors = [{"at": f"{f['resource']}/{f['file'] or 'fxmanifest.lua'}:{f['line']}", "message": f["message"]} for f in rep.findings if f["level"] == "error"]
    picked, left, bad = [], {}, []
    notes = [f"{f['resource']}: {f['message']}: {f['fix']}" for f in rep.findings if f["rule"] == "ESCROW-OPEN"]
    notes += [f"{f['resource']}/{f['file']}:{f['line']}: {f['message']}, and whoever gets the package gets it too: {f['fix']}" for f in rep.findings if f["rule"] == "SECRET-IN-SOURCE"]
    for r in found:
        files, out = packing.select(r, a.keep)
        picked.append((r, files))
        left.update({f"{r.name}/{k}" if len(found) > 1 else k: v for k, v in out.items()})
        bad += [{"resource": r.name, **p} for p in packing.problems(r, files)]
        maps = packing.open_maps(files)
        if maps and not r.manifest.meta.get("escrow_ignore"):
            notes.append(f"{r.name}: before an upload for escrow, add escrow_ignore {{ {', '.join(map(repr, maps))} }} to the manifest")
        version, logged = r.manifest.first("version"), _changelog(r)
        if not version:
            notes.append(f"{r.name}: no version in fxmanifest.lua")
        elif logged and logged != version:
            notes.append(f"{r.name}: fxmanifest says {version}, the changelog says {logged}")
        outside = packing.outside_sources(r, files)
        if outside:
            notes.append(
                f"{r.name}: a map spec that ships names {', '.join(outside[:4])}{' and more' if len(outside) > 4 else ''}, which does not ship: "
                "the map works, but nobody else can build it again"
            )
        for want in ("readme", "license"):
            if not any(f.lower().startswith((want, want.replace("se", "ce"))) for f in files):
                notes.append(f"{r.name}: no {want.upper()} file")
    most = 10**6 if a.full else 20
    main = found[0]
    version = main.manifest.first("version") or "0.0.0"
    name = a.name or (f"{main.name}-{version}" if len(found) == 1 else f"{root.name.strip('[]') or 'resources'}-{version}")
    text, extra, about = handover.document(name, found, rep, search[0] if search else None)
    if len(found) > 1:
        extra = {"INSTALL.md": text, **extra}
    elif "adds_to" in about or extra:
        notes.append(f"{main.name}: needs entries that do not ship with it: {', '.join(about.get('adds_to') or extra)}. Put them into its README; "
                     "the zip of a folder with several resources brings them along")
    pack = {"install": about, "also_ships": list(extra)} if len(found) > 1 else {}
    if not a.shop and (a.contact or a.store or a.license):
        raise ForgeError("--contact, --store and --license belong to --shop", "add --shop", next=f"fivemforge package {shell_word(a.path)} --shop")
    if a.list:
        return {
            "ships": {
                r.name: files if len(files) <= max(most, 150) else {"files": len(files), "first": files[:150], "more": "--full"}
                for r, files in picked
            },
            "left_out": left,
            "notes": notes,
            "problems": bad,
            "errors": errors[:most],
            **pack,
        }
    if (errors or bad) and not a.force:
        raise ForgeError(f"not packed: {len(errors)} check errors, {len(bad)} files that must not ship", "fix them, or pass --force",
                         next=f"fivemforge check {a.path}", errors=errors[:most], problems=bad[:most])
    if a.shop:
        from .. import shop
        if len(found) > 1:
            raise ForgeError("--shop makes the page of one resource, and this folder has several", "name the one you sell", next=f"fivemforge package {shell_word(main.path)} --shop")
        out = Path(a.out).resolve()
        return {**shop.build(main, picked[0][1], rep, about, out / f"{main.name}-shop", contact=a.contact, store=a.store, licence=a.license, force=a.force,
                             pack=lambda texts: packing.write_zip(picked, out / f"{main.name}-shop" / f"{name}.zip", texts)), "left_out": left}
    result = packing.write_zip(picked, Path(a.out).resolve() / f"{name}.zip", extra if len(found) > 1 else {})
    return {**result, "resources": [r.name for r in found], "version": version, "left_out": left, "notes": notes, **pack,
            **({"packed_despite": {"errors": errors[:most], "problems": bad[:most]}} if errors or bad else {}),
            "next": "fivemforge guide escrow" if any(f.manifest.meta.get("escrow_ignore") for f in found) else f"unpack it into an empty server and run: fivemforge boot <folder>/{main.name}"}
