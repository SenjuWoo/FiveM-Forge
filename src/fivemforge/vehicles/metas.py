"""The game's .meta files as trees that know their place in the file.

    meta = load(path)                    # ForgeError with the line when the XML is broken
    for item in meta.items("InitDatas"): item.text_of("modelName"), item.get("wheelScale").value, item.line
    meta.set(node, "0.35")               # queue an edit: value="..." or the text; meta.save() changes only those bytes
    obj(node)  <->  render(tag, value)   # plain data for our own tables, and canonical XML from it

Editing in place keeps comments, order and formatting of a file somebody else maintains.

Plain data: a key ends with how the element is written: "fMass=" value attribute, "vecCentreOfMassOffset@" x y z (w), "lodDistances#float" a
float_array, "indices#char" a char_array; no suffix = text, a dict of children or a list of <Item>. "!" is a type attribute, "=" an Item's own value,
"&" a ref attribute.
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.parsers import expat

from ..util import ForgeError, plain_comments, write_bytes

# root element -> (kind, the data_file type that loads it)
ROOTS = {
    "CVehicleModelInfo__InitDataList": ("vehicles", "VEHICLE_METADATA_FILE"),
    "CHandlingDataMgr": ("handling", "HANDLING_FILE"),
    "CVehicleModelInfoVariation": ("carvariations", "VEHICLE_VARIATION_FILE"),
    "CVehicleModelInfoVarGlobal": ("carcols", "CARCOLS_FILE"),
    "CVehicleMetadataMgr": ("vehiclelayouts", "VEHICLE_LAYOUTS_FILE"),
}
FILE_TYPE = {kind: dtype for kind, dtype in ROOTS.values()}


class Node:
    __slots__ = ("tag", "attrs", "text", "kids", "line", "start", "head_end", "end")

    def __init__(self, tag, attrs, line, start):
        self.tag, self.attrs, self.line, self.start = tag, attrs, line, start
        self.text, self.kids, self.head_end, self.end = "", [], start, start

    def __iter__(self):
        return iter(self.kids)

    def get(self, tag: str) -> Node | None:
        return next((k for k in self.kids if k.tag == tag), None)

    def items(self, tag: str) -> list[Node]:
        """The <Item> children of a list field."""
        field = self.get(tag)
        return [k for k in field.kids if k.tag == "Item"] if field else []

    @property
    def value(self) -> str:
        """What the element says, wherever it says it: value="..." or its text."""
        v = self.attrs.get("value")
        return (self.text if v is None else v).strip()

    def text_of(self, tag: str) -> str:
        field = self.get(tag)
        return field.value if field else ""


class Meta:
    def __init__(self, path, raw: bytes, root: Node):
        self.path, self.raw, self.root, self.edits = Path(path), raw, root, []

    @property
    def kind(self) -> str | None:
        return ROOTS.get(self.root.tag, (None,))[0]

    def items(self, tag: str) -> list[Node]:
        return self.root.items(tag)

    def replace(self, start: int, end: int, text: str) -> None:
        self.edits.append((start, end, text.replace("\n", newline(self.raw)).encode("utf-8")))

    def set(self, node: Node, value: str) -> None:
        """Change the element's value attribute, or its text when it has none."""
        head = self.raw[node.start : node.head_end]
        if "value" in node.attrs:
            m = re.search(rb"""\bvalue\s*=\s*("[^"]*"|'[^']*')""", head)
            self.replace(node.start + m.start(1), node.start + m.end(1), f'"{escape(value)}"')
        elif self.raw[node.start : node.end].rstrip().endswith(b"/>"):
            self.replace(node.start, node.end, f"<{node.tag}>{escape(value)}</{node.tag}>")
        else:
            close = self.raw.rindex(b"</", node.start, node.end)
            self.replace(node.head_end, close, escape(value))

    def set_vector(self, node: Node, values) -> None:
        self.replace(node.start, node.end, render(node.tag + "@", " ".join(fmt(v) for v in values)))

    def insert_after(self, node: Node, xml: str) -> None:
        """Add a sibling below `node`, at the same indent."""
        line = self.raw.rfind(b"\n", 0, node.start) + 1
        indent = self.raw[line : node.start].decode("utf-8", "replace")
        self.replace(node.end, node.end, "\n" + (indent if not indent.strip() else "") + xml)

    def remove(self, node: Node) -> None:
        start = self.raw.rfind(b"\n", 0, node.start) + 1
        if self.raw[start : node.start].strip():
            start = node.start
        end = node.end + (1 if self.raw[node.end : node.end + 1] == b"\n" else 2 if self.raw[node.end : node.end + 2] == b"\r\n" else 0)
        self.replace(start, end, "")

    def result(self) -> bytes:
        out, at = [], 0
        for start, end, text in sorted(self.edits, key=lambda e: (e[0], e[1])):
            if start < at:
                raise ForgeError(f"{self.path.name}: two edits touch the same place", "run them one after the other")
            out += [self.raw[at:start], text]
            at = end
        return b"".join(out) + self.raw[at:]

    def save(self, path=None) -> Path:
        path = Path(path or self.path)
        write_bytes(path, self.result())
        return path


def newline(raw: bytes) -> str:
    return "\r\n" if b"\r\n" in raw[:2000] else "\n"


def escape(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def parse(raw: bytes, name="meta", limit: int = 64) -> Node:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        raise ForgeError(f"{name} is UTF-16", "save it as UTF-8 without BOM; the game reads bytes")
    if raw[:4] in (b"PSIN", b"RSC7") or raw[:4] == b"RBF0":
        raise ForgeError(f"{name} is a binary meta", "convert it to XML first: fivemforge asset xml <file>")
    skip = 3 if raw[:3] == b"\xef\xbb\xbf" else 0
    plain = plain_comments(raw)
    parser = expat.ParserCreate()
    top: list[Node] = []
    stack: list[Node] = []

    def tag_end(at: int) -> int:
        quote = None
        while at < len(raw):
            c = raw[at : at + 1]
            if quote:
                quote = None if c == quote else quote
            elif c in (b'"', b"'"):
                quote = c
            elif c == b">":
                return at + 1
            at += 1
        return at

    def start(tag, attrs):
        at = parser.CurrentByteIndex + skip
        node = Node(tag, attrs, parser.CurrentLineNumber, at)
        node.head_end = tag_end(at)
        if len(stack) >= limit:
            raise ForgeError(f"{name}: elements nested deeper than {limit}", "this is not a game meta")
        (stack[-1].kids if stack else top).append(node)
        stack.append(node)

    def end(_tag):
        node = stack.pop()
        node.end = node.head_end if raw[node.head_end - 2 : node.head_end] == b"/>" else tag_end(parser.CurrentByteIndex + skip)

    def chars(data):
        if not stack[-1].kids:
            stack[-1].text += data

    def entity(*_):
        raise ForgeError(f"{name} declares an entity", "a game meta has none; remove the DOCTYPE")

    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler, parser.EntityDeclHandler = start, end, chars, entity
    parser.buffer_text = True
    try:
        parser.Parse(plain[skip:], True)
    except expat.ExpatError as e:
        raise ForgeError(f"{name}:{e.lineno}: broken XML: {expat.errors.messages[e.code]}", _hint(raw, e), line=e.lineno) from None
    return top[0]


def _hint(raw: bytes, e) -> str:
    lines = raw.split(b"\n")
    line = lines[e.lineno - 1].decode("utf-8", "replace").strip() if e.lineno <= len(lines) else ""
    if re.search(r"&(?!#?\w+;)", line):
        return "write & as &amp;"
    if e.code in (expat.errors.codes[expat.errors.XML_ERROR_JUNK_AFTER_DOC_ELEMENT],):
        return "a file holds one root element: move the items of the second into the first"
    return f"look at: {line[:120]}" if line else "the file ends early: a closing tag is missing"


def load(path) -> Meta:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no file {path}", "check the path")
    raw = path.read_bytes()
    return Meta(path, raw, parse(raw, path.name))


# ---- numbers ------------------------------------------------------------------------------------------

_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_HEX = re.compile(r"0[xX][0-9a-fA-F]+")


def is_number(text: str) -> bool:
    return bool(_NUM.fullmatch(text.strip()))


def fmt(v) -> str:
    """The shortest spelling that keeps six decimals; whole floats keep `.0`."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    s = f"{float(v):.6f}".rstrip("0")
    return "0.0" if s in ("-0.", "0.") else s + "0" if s.endswith(".") else s


def norm(text: str) -> str:
    """The same number in its canonical spelling; anything that is not a number stays."""
    t = text.strip()
    if re.fullmatch(r"[-+]?\d+", t):
        return str(int(t))
    return fmt(float(t)) if is_number(t) else t


# ---- plain data <-> XML ------------------------------------------------------------------------------


def obj(node: Node):
    """(key, data) for one element."""
    a = node.attrs
    if "x" in a:
        return node.tag + "@", " ".join(norm(a[k]) for k in "xyzw" if k in a)
    if "value" in a and node.tag != "Item":
        return node.tag + "=", norm(a["value"])
    if "ref" in a and node.tag != "Item":
        return node.tag + "&", a["ref"]
    if a.get("content", "").endswith("_array"):
        return f"{node.tag}#{a['content'][:-6]}", " ".join(norm(t) for t in node.text.split())
    if node.tag != "Item" and node.kids and all(k.tag == "Item" for k in node.kids):
        return node.tag, [obj(k)[1] for k in node.kids]
    if node.kids or "type" in a or "value" in a or "ref" in a:
        out = {mark: a[name] for mark, name in (("!", "type"), ("&", "ref")) if name in a}
        if "value" in a:
            out["="] = norm(a["value"])
        out.update(obj(k) for k in node.kids)
        return node.tag, out
    return node.tag, " ".join(node.text.split())


def render(key: str, data, indent: int = 0) -> str:
    """Canonical XML of (key, data), two spaces per level."""
    pad = "  " * indent
    if key.endswith("@"):
        return f"{pad}<{key[:-1]} " + " ".join(f'{k}="{v}"' for k, v in zip("xyzw", str(data).split())) + " />"
    if key[-1] in "=&":
        return f'{pad}<{key[:-1]} {"value" if key[-1] == "=" else "ref"}="{escape(data)}" />'
    if "#" in key:
        tag, kind = key.split("#")
        rows = "".join(f"\n{pad}  {v}" for v in str(data).split())
        return f'{pad}<{tag} content="{kind}_array">{rows}\n{pad}</{tag}>'
    if isinstance(data, list):
        if not data:
            return f"{pad}<{key} />"
        return "\n".join([f"{pad}<{key}>", *(render("Item", d, indent + 1) for d in data), f"{pad}</{key}>"])
    if isinstance(data, dict):
        head = key + "".join(f' {name}="{escape(data[mark])}"' for mark, name in (("!", "type"), ("&", "ref"), ("=", "value")) if mark in data)
        kids = [render(k, v, indent + 1) for k, v in data.items() if k not in ("!", "=", "&")]
        return "\n".join([f"{pad}<{head}>", *kids, f"{pad}</{key}>"]) if kids else f"{pad}<{head} />"
    return f"{pad}<{key}>{escape(data)}</{key}>" if data not in ("", None) else f"{pad}<{key} />"


def document(root: str, fields: dict) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + "\n".join([f"<{root}>", *(render(k, v, 1) for k, v in fields.items()), f"</{root}>"]) + "\n"


def hex_flags(text: str) -> int | None:
    """A flag field: hexadecimal, with or without 0x; None when it is not one."""
    t = text.strip()
    t = t[2:] if t[:2].lower() == "0x" else t
    return int(t or "0", 16) if re.fullmatch(r"[0-9a-fA-F]*", t) else None
