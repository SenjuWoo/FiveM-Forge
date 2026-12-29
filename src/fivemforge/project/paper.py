"""FORGE.md as a text: which parts belong to the forge, which to the people, and how both are read.

    <!-- forge:<name> ... -->      the forge writes what stands between, again and again
    <!-- /forge:<name> -->
    ## Rules                       a plain list; people edit it, `project rule` adds a line

Everything else is never touched.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..leaks import find, named
from ..util import ForgeError, read_text

NAME = "FORGE.md"
SECTIONS = {"facts": "`fivemforge project init` writes this part again", "decisions": "`fivemforge project decide` adds a line", "open": "`fivemforge project open` and `done`"}
HEAD = ["No.", "Date", "Decision", "Why", "About", "State"]
ADDRESS = re.compile(r"\b[\w.-]+@(?!example\b)[\w-]+(?:\.[\w-]+)+|\b(?!127\.|0\.0\.|10\.|192\.168\.)\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")


@dataclass
class Decision:
    no: int
    date: str
    text: str
    why: str = ""
    about: str = ""
    state: str = ""         # "" or "replaced by 5"


@dataclass
class Point:
    no: int
    text: str
    date: str
    done: str = ""          # the date


def clean(text: str, what: str = "text") -> str:
    """One line for the file. Keys stay out of it: it is committed, sent around and read by every AI."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise ForgeError(f"the {what} is empty", f'put the {what} in quotes: fivemforge project decide "Prices come from the shop editor" --why "the owner changes them in the game"')
    if len(text) > 400:
        raise ForgeError(f"the {what} has {len(text)} characters", "one sentence, 400 characters at most; longer things go into a document that the sentence names")
    if secret := next(iter([*find(text), *named(text)]), None):
        raise ForgeError(f"this looks like a key ({secret[0]}), and {NAME} is read by everybody", "name the place where the key stands, for example `in secrets.cfg`, never the key")
    return text


def _cell(text: str) -> str:
    return text.replace("|", "\\|") or " "


def _cells(line: str) -> list[str]:
    return [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


class Paper:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.text = read_text(self.path)

    def part(self, name: str) -> str:
        m = self._find(name)
        return m[2].strip("\n") if m else ""

    def _find(self, name: str):
        return re.search(rf"(<!-- forge:{name}\b[^\n]*-->\n)(.*?)(<!-- /forge:{name} -->)", self.text, re.S)

    @property
    def ours(self) -> bool:
        return "<!-- forge:facts" in self.text

    def put(self, name: str, body: str) -> None:
        m = self._find(name)
        if not m:
            raise ForgeError(f"{self.path.name} has no part `forge:{name}` any more", "put its two lines back, "
                             f"<!-- forge:{name} --> and <!-- /forge:{name} -->, or let the forge add them", next="fivemforge project init")
        self.text = f"{self.text[:m.start(2)]}{body.strip()}\n{self.text[m.end(2):]}"

    def save(self) -> None:
        new = self.path.with_name(self.path.name + ".new")
        new.write_text(self.text, encoding="utf-8", newline="\n")
        new.replace(self.path)

    # ---- the lists ------------------------------------------------------------------------------------------------

    def rules(self) -> list[str]:
        m = self._rules()
        return [re.sub(r"\s+", " ", x).strip() for x in re.findall(r"^(?:[-*]|\d+\.) +(.+(?:\n {2,}\S.*)*)", m[2], re.M)] if m else []

    def _rules(self):
        return re.search(r"(^## Rules[^\n]*\n)(.*?)(?=^## |^<!-- forge:|\Z)", self.text, re.S | re.M)

    def add_rule(self, text: str) -> None:
        m = self._rules()
        if not m:
            self.text = f"{self.text.rstrip()}\n\n## Rules\n\n- {text}\n"
            return
        body = m[2].rstrip()
        numbered = re.findall(r"^(\d+)\. ", body, re.M)
        mark = f"{int(numbered[-1]) + 1}." if numbered else "-"
        self.text = f"{self.text[:m.start(2)]}{body or chr(10)}\n{mark} {text}\n\n{self.text[m.end(2):]}"

    def decisions(self) -> list[Decision]:
        rows = [_cells(x) for x in self.part("decisions").splitlines() if re.match(r"\| *\d+ *\|", x)]
        return [Decision(int(r[0]), *(r[1:] + [""] * 5)[:5]) for r in rows]

    def set_decisions(self, rows: list[Decision]) -> None:
        lines = ["| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD)]
        lines += ["| " + " | ".join(_cell(str(x)) for x in (d.no, d.date, d.text, d.why, d.about, d.state)) + " |" for d in rows]
        self.put("decisions", "\n".join(lines) if rows else "None yet.")

    def points(self) -> list[Point]:
        found = re.findall(r"^- \[([ xX])\] (\d+)\. (.*?) \((\d{4}-\d\d-\d\d)(?:, done (\d{4}-\d\d-\d\d))?\)$", self.part("open"), re.M)
        return [Point(int(no), text, date, done or (date if mark != " " else "")) for mark, no, text, date, done in found]

    def set_points(self, rows: list[Point]) -> None:
        finished = [p for p in rows if p.done][-10:]        # git keeps the older ones
        shown = [p for p in rows if not p.done] + finished
        self.put("open", "\n".join(f"- [{'x' if p.done else ' '}] {p.no}. {p.text} ({p.date}{f', done {p.done}' if p.done else ''})" for p in shown) or "Nothing.")


def new(title: str, what: str, facts: str, rules: list[str]) -> str:
    def part(name: str, body: str) -> str:
        return f"<!-- forge:{name}: {SECTIONS[name]} -->\n{body.strip()}\n<!-- /forge:{name} -->\n"

    return "\n".join([f"# {title}", "", what, "", part("facts", facts),
                      "## Rules", "", "What the people here decided for everybody who changes something. Edit this list freely.", "", *(f"- {r}" for r in rules), "",
                      "## Decisions", "", part("decisions", "None yet."),
                      "## Open", "", part("open", "Nothing."),
                      "## Notes", "", "Room for everything else: who decides what, accounts and where their keys stand (never the keys), what was tried and did not work.", ""])
