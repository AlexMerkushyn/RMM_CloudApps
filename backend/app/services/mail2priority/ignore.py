"""
«שולחים שהמערכת מתעלמת מהם» (owner 2026-11-28): addresses (or whole domains, «@example.co.il») whose e-mails in the monitored folder
never open a ticket. A reply to an existing ticket still goes into it — by the ticket number in the subject (as for everyone) or,
for these senders, also by the thread: In-Reply-To / References of an e-mail already logged with a ticket. An ignored e-mail is
only logged (`action = ignored`) — it stays in the folder as it is (not moved, not marked read: CLAUDE.md, the read-receipt rule).
"""
from __future__ import annotations

import re

ADDRESS_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")
DOMAIN_RE = re.compile(r"^@[a-z0-9.\-]+\.[a-z]{2,}$")
MAX_RULES = 500


def parse(text: str | None) -> tuple[list[str], list[str]]:
    """The panel's text (one per line; commas / semicolons too) → (rules, bad entries). Lower-case, without repeats."""
    rules: list[str] = []
    bad: list[str] = []
    for part in re.split(r"[\n,;]+", text or ""):
        v = part.strip().strip("<>").lower()
        if not v:
            continue
        if v.startswith("*@"):
            v = v[1:]
        if ADDRESS_RE.fullmatch(v) or DOMAIN_RE.fullmatch(v):
            if v not in rules:
                rules.append(v)
        else:
            bad.append(part.strip())
    return rules[:MAX_RULES], bad


def is_ignored(sender: str | None, rules: list[str]) -> bool:
    s = (sender or "").strip().strip("<>").lower()
    if not s or "@" not in s or not rules:
        return False
    domain = "@" + s.rsplit("@", 1)[1]
    return any(r == s or (r.startswith("@") and (domain == r or domain.endswith("." + r[1:]))) for r in rules)


def thread_ids(in_reply_to: str | None, references: str | None) -> list[str]:
    """The Message-IDs an e-mail answers (`<…>` tokens of In-Reply-To and References), newest first."""
    ids = re.findall(r"<[^<>\s]+>", f"{in_reply_to or ''} {references or ''}")
    out: list[str] = []
    for i in reversed(ids):
        if i not in out:
            out.append(i)
    return out[:50]
