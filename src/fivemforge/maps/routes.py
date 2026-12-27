"""Read-only MLO portal topology. A link is undirected, regardless of its corners or flags."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path

from ..util import ForgeError, dumps, read_text
from . import check, meta


def _links(path, m):
    """Keep missing or malformed XML indices distinct from the reader's default of 0 (outside)."""
    if m["_binary"]:
        return {}
    root = ET.fromstring(read_text(path).lstrip("\ufeff \r\n\t"))
    invalid = {}
    for i, item in enumerate(root.findall("./archetypes/*")):
        for j, portal in enumerate(item.findall("./portals/*")):
            for key in ("roomFrom", "roomTo"):
                fields = portal.findall(key)
                raw = fields[0].get("value", fields[0].text) if len(fields) == 1 else None
                try:
                    int(raw or "", 0)
                except ValueError:
                    invalid[i, j] = f"{key} needs one integer, got {raw!r}"
    return invalid


def _cuts(graph):
    """Iterative low-link search from limbo. Skip the incoming edge, never a parallel one."""
    order = {0: 0}
    low, size = {0: 0}, {0: 1}
    stack = [(0, None, iter(graph[0]))]
    cuts = []
    while stack:
        u, incoming, edges = stack[-1]
        for v, portal in edges:
            if portal == incoming:
                continue
            if v in order:
                low[u] = min(low[u], order[v])
                continue
            order[v] = low[v] = len(order)
            size[v] = 1
            stack.append((v, portal, iter(graph[v])))
            break
        else:
            stack.pop()
            if stack:
                parent = stack[-1][0]
                size[parent] += size[u]
                low[parent] = min(low[parent], low[u])
                if low[u] > order[parent]:
                    cuts.append({"portal": incoming, "from": parent, "to": u, "rooms_cut_off": size[u]})
    return sorted(cuts, key=lambda c: c["portal"])


def _walk(graph, outside):
    """Shortest paths first. Each subsequent breadth-first search finds one unreachable component."""
    parent, groups = {}, []
    for start in range(len(graph)):
        if start in parent:
            continue
        parent[start] = None
        queue = deque([start])
        component = []
        while queue:
            u = queue.popleft()
            component.append(u)
            for v, portal in graph[u]:
                if v not in parent:
                    parent[v] = (u, portal)
                    queue.append(v)
        if start or not outside:
            groups.append(sorted(component))
    return parent, groups


def _report(a, index, invalid, selected, full):
    names = [r["name"] for r in a["rooms"]]
    outside = bool(names and meta.name_hash(names[0]) == meta.name_hash("limbo"))
    graph = [[] for _ in names]
    bad = []
    for j, p in enumerate(a["portals"]):
        u, v = p.get("roomFrom"), p.get("roomTo")
        error = invalid.get((index, j))
        if not error and not all(isinstance(x, int) and 0 <= x < len(names) for x in (u, v)):
            error = f"room index out of range for {len(names)} rooms"
        if not error and u == v:
            error = "both ends name the same room"
        if error:
            bad.append({"portal": j, "from": u, "to": v, "error": error,
                        "rooms": {str(x): names[x] for x in (u, v) if isinstance(x, int) and 0 <= x < len(names)}})
            continue
        graph[u].append((v, j))
        graph[v].append((u, j))

    parent, groups = _walk(graph, outside)
    lost = {i for group in groups for i in group}
    cuts = _cuts(graph) if outside else []
    rows = []
    for i in selected if full else selected[:20]:
        ids, route = [], [i]
        if i not in lost:
            while route[-1]:
                prev, portal = parent[route[-1]]
                ids.append(portal)
                route.append(prev)
        row = {"index": i, "name": names[i], "portals": None, "path": None}
        if i not in lost:
            row.update(hops=len(ids), portals=ids[::-1], path=route[::-1])
            if not full and len(ids) > 100:
                row.update(portals=row["portals"][:100], path=row["path"][:101], truncated=True)
        rows.append(row)
    result = {"interior": a["name"], "limbo": outside, "room_count": len(names), "reachable": len(names) - len(lost) - int(outside),
              "unreachable": len(lost), "cluster_count": len(groups), "invalid_count": len(bad), "cut_count": len(cuts),
              "rooms": rows, "disconnected": groups, "invalid": bad, "cuts": cuts}
    if not outside:
        result["error"] = "Missing limbo at room 0. Insert it first and adjust room indices."
    if len(selected) > len(rows) or any(r.get("truncated") for r in rows):
        result["truncated"] = True
    return result


def _compact(result):
    """Keep counts even when a single route, component or name exceeds the answer budget."""
    rows = result["interiors"]
    while len(dumps(result).encode()) > 7600:
        result["truncated"] = True
        if len(rows) > 1:
            del rows[(len(rows) + 1) // 2:]
            continue
        row = rows[0]
        tables = [row[k] for k in ("rooms", "disconnected", "invalid", "cuts") if row[k]]
        if not tables:
            rows.clear()
            break
        longest = max(tables, key=lambda items: len(dumps(items).encode()))
        del longest[len(longest) // 2:]


def analyze(path: Path, room=None, interior=None, full=False):
    found = check.files(path)
    known = check.texts(found)
    rows = []
    for source in found.get("ytyp", {}).values():
        if check.escrowed(source):
            raise ForgeError(f"{source.name} is encrypted", "give the readable .ytyp or its CodeWalker XML")
        try:
            m = meta.load(source, known)
        except (OverflowError, RecursionError) as e:
            raise ForgeError(f"{source.name}: {e}", "check XML integer values and nesting") from e
        if m["_type"] != "CMapTypes":
            raise ForgeError(f"{source.name} holds {m['_type']}", "give a CMapTypes .ytyp or .ytyp.xml")
        invalid = _links(source, m)
        for index, a in enumerate(m["archetypes"]):
            if a["_type"] != "CMloArchetypeDef" or (interior and meta.name_hash(a["name"]) != meta.name_hash(interior)):
                continue
            if any(r.get("_type") != "CMloRoomDef" for r in a["rooms"]) or any(
                    p.get("_type") != "CMloPortalDef" for p in a["portals"]):
                raise ForgeError(f"{source.name}: unexpected room or portal type", "use CMloRoomDef and CMloPortalDef")
            selected = [i for i, r in enumerate(a["rooms"]) if room is None or str(i) == room or r["name"].casefold() == room.casefold()]
            if room is not None and not selected:
                continue
            row = _report(a, index, invalid, selected, full)
            row["file"] = source.relative_to(path).as_posix() if path.is_dir() else source.name
            rows.append(row)
    if not rows:
        raise ForgeError("no matching MLO interior or room", "give a .ytyp, .ytyp.xml or MLO resource and check --interior and --room",
                         next=f'fivemforge map info "{path}"')
    failures = sum(bool(r["unreachable"] or r["invalid_count"] or not r["limbo"]) for r in rows)
    result = {"ok": not failures, "checked": "undirected room links from limbo (0), shortest portal paths and single portal cuts",
              "not_checked": "geometry, flags, visibility or physical walkability in game",
              "interior_count": len(rows), "with_findings": failures, "interiors": rows}
    if failures:
        result["fix"] = "Use distinct valid room indices. Link each disconnected group to a reachable room at an actual opening."
        rows.sort(key=lambda r: (r["limbo"] and not r["unreachable"] and not r["invalid_count"]))
    result["next"] = f'fivemforge map check "{path}"'
    if not full:
        if any(r.get("truncated") for r in rows):
            result["truncated"] = True
        _compact(result)
        if result.get("truncated"):
            options = "".join(f' --{key} "{value}"' for key, value in (("interior", interior), ("room", room)) if value is not None)
            result["next"] = f'fivemforge map routes "{path}"{options} --full'
            if len(dumps(result).encode()) > 7900:
                result["next"] = f'fivemforge map routes "{path}" --full'
    return result
