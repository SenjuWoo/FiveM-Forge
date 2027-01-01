"""Where a script writes a state bag, read from its tokens: a table of its own that is called `state` is none, and reading one needs nobody else."""
from __future__ import annotations

OPEN = {"(": ")", "[": "]", "{": "}"}


class Bags:
    def __init__(self, tokens: list):
        self.kinds, self.words = [t.t for t in tokens], [t.v for t in tokens]

    def kind(self, i: int) -> str:
        return self.kinds[i] if 0 <= i < len(self.kinds) else ""

    def after(self, i: int) -> int:
        """The place behind the bracket that opens at i."""
        depth = 0
        for at in range(i, len(self.kinds)):
            depth += (self.kinds[at] in OPEN) - (self.kinds[at] in OPEN.values())
            if not depth:
                return at + 1
        return len(self.kinds)

    def changes(self, i: int) -> bool:
        """Does `:set(..)`, `.key = ..` or `[..] = ..` stand at i?"""
        if self.kind(i) == ":":
            return self.words[i + 1] == "set"
        if self.kind(i) == "[":
            return self.kind(self.after(i)) == "="
        return self.kind(i) == "." and self.kind(i + 2) == "="

    def given_to(self, i: int) -> str:
        """`x` in `x = ..`, for what stands at i."""
        return self.words[i - 2] if self.kind(i - 1) == "=" and self.kind(i - 2) == "name" else ""


def written(tokens: list) -> set[int]:
    """The numbers of the tokens where it happens: `Entity(x).state`, `Player(x).state`, `LocalPlayer.state`, and a local that holds one of them."""
    b = Bags(tokens)
    out, owners, bags = set(), {"LocalPlayer"}, set()
    for i, word in enumerate(b.words):
        if b.kinds[i] != "name" or b.kind(i - 1) in (".", ":"):
            continue
        if word in bags:
            out |= {i} if b.changes(i + 1) else set()
            continue
        called = word in ("Entity", "Player") and b.kind(i + 1) == "("
        if not called and word not in owners:
            continue
        end, name = b.after(i + 1) if called else i + 1, b.given_to(i)
        if b.kind(end) == "." and b.words[end + 1] == "state":
            if b.changes(end + 2):
                out.add(i)
            elif name and b.kind(end + 2) not in (".", "[", ":"):
                bags.add(name)
        elif name and called:
            owners.add(name)
    return out
