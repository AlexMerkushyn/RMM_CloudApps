"""The shared ALE M7 settings template (/etc/ale-prov/common.xml on the PBX): <setting id=… value=… override="true"/> lines.
The portal never writes it by hand: an administrator imports the XML exported from a reference phone (Maintenance → Config File → All
Settings → Export); the helper (`template.put`) throws away the personal and secret keys and adds override="true". The portal only shows
what would happen (this module mirrors the helper's rule for the preview) and keeps the versions."""
import re
from xml.sax.saxutils import quoteattr
from typing import Optional

from defusedxml import ElementTree as SafeET

MAX_BYTES = 256 * 1024
# keys that are personal / secret or written by ale-prov-gen itself: never part of the shared template (the rule of pbx-portal-helper, `DROP_IDS` /
# `DROP_RE` in docs/asterisc/pbx-portal-helper.py — the PBX decides, this mirrors it for the preview)
PERSONAL = {"Account1RegName", "Account1DisplayName", "Account1UserName", "Account1Label", "Account1Server1Address", "Account1Server1Port",
            "Account1Password", "SipAdminPwd", "Account1Enable", "Account1Server1Transport"}
SECRET_RE = re.compile(r"(?i)password|pwd|^DeviceProvision|^Account1Auth")
ID_RE = re.compile(r"[A-Za-z0-9_.]{1,80}")
_DECL_RE = re.compile(r"^\s*<\?xml[^>]*\?>")


def is_personal(setting_id: str) -> bool:
    return setting_id in PERSONAL or bool(SECRET_RE.search(setting_id))


def parse_all(xml: str) -> list[tuple[str, str]]:
    """Every <setting id=… value=…> in file order as (id, value). Accepts both shapes the PBX knows: an export of a phone (<settings>…</settings>)
    and its own answer (`template.get`: bare <setting/> lines and comments, no root element). ValueError: empty, too_large, not_xml (also any
    DOCTYPE / ENTITY), bad_setting (a setting without a valid id and a value), no_settings."""
    if not isinstance(xml, str) or not xml.strip():
        raise ValueError("empty")
    if len(xml.encode("utf-8")) > MAX_BYTES:
        raise ValueError("too_large")
    if re.search(r"<!(DOCTYPE|ENTITY)", xml, re.I):
        raise ValueError("not_xml")
    body = _DECL_RE.sub("", xml)
    try:
        root = SafeET.fromstring(("<portal-wrap>" + body + "</portal-wrap>").encode("utf-8"))
    except Exception:
        raise ValueError("not_xml")
    out: list[tuple[str, str]] = []
    for el in root.iter("setting"):
        sid, val = el.get("id"), el.get("value")
        if sid is None or val is None or not ID_RE.fullmatch(sid):
            raise ValueError("bad_setting")
        out.append((sid, val))
    if not out:
        raise ValueError("no_settings")
    return out


def parse(xml: str) -> dict[str, dict]:
    """id → {"value"} of the settings (a repeated id keeps its first value); same errors as parse_all."""
    out: dict[str, dict] = {}
    for sid, val in parse_all(xml):
        out.setdefault(sid, {"value": val})
    return out


def preview(current_xml: Optional[str], new_xml: str) -> dict:
    """What `template.put` of `new_xml` would do (the PBX's own answer is authoritative): the settings it keeps, the keys it throws away
    (personal / secret / written by the generator, and repeated ids — names only, never values), and the difference from the template now."""
    kept: dict[str, str] = {}
    dropped: list[str] = []
    for sid, val in parse_all(new_xml):
        if is_personal(sid) or sid in kept:
            dropped.append(sid)
        else:
            kept[sid] = val
    try:
        cur = {k: v["value"] for k, v in parse(current_xml).items() if not is_personal(k)} if current_xml and current_xml.strip() else {}
    except ValueError:
        cur = {}
    changed = [{"id": k, "old": cur[k], "new": kept[k]} for k in sorted(kept) if k in cur and cur[k] != kept[k]]
    return {"settings": len(kept), "dropped": sorted(set(dropped)), "added": sorted(set(kept) - set(cur)), "removed": sorted(set(cur) - set(kept)),
            "changed": changed, "unchanged": len(set(kept) & set(cur)) - len(changed)}


_HEBREW = re.compile("[\u0590-\u05ff]")


def unmirror(xml: str) -> tuple[str, list[dict]]:
    """The labels of the phones were once written back to front (an English phone showed Hebrew reversed; the export keeps that order). A Hebrew
    phone shows them right, so they must be written in the normal order. Reversing the characters of a value is its own inverse, so this works
    both ways. Only values with a Hebrew letter are touched (numbers, URLs, codes stay); personal and secret keys are left out (the PBX drops them
    anyway). Returns the whole template as plain <setting/> lines — saved only after the person has seen the difference (`preview`) — and the
    list of changed settings {id, old, new}."""
    lines, changed, seen = [], [], set()
    for sid, val in parse_all(xml):
        if is_personal(sid) or sid in seen:
            continue
        seen.add(sid)
        new = val[::-1] if _HEBREW.search(val) else val
        if new != val:
            changed.append({"id": sid, "old": val, "new": new})
        lines.append(f'<setting id={quoteattr(sid)} value={quoteattr(new)} override="true"/>')
    return "\n".join(lines) + "\n", changed


# ---- the BLF buttons (stage 7): the list of numbers kept in the portal is laid over the keys of the template ----
BLF_TYPE = "59"                                           # ProgramKeyNType of a busy-lamp-field key, as in the reference phone's export
_KEY_RE = re.compile(r"^ProgramKey(\d{1,3})(Type|Label|Value)$")            # Aom* (expansion modules) do not match: not touched
LABEL_MAX = 24


def program_keys(xml: str) -> tuple[list[dict], int]:
    """([{ext, label}] of the BLF keys now in the template, in key order; the number of ProgramKey slots the template has)."""
    vals = {sid: v for sid, v in parse_all(xml)}
    slots = sorted(int(m.group(1)) for sid in vals if (m := _KEY_RE.match(sid)) and m.group(2) == "Type")
    rows = [{"ext": vals.get(f"ProgramKey{n}Value", ""), "label": vals.get(f"ProgramKey{n}Label", "")} for n in slots
            if vals.get(f"ProgramKey{n}Type") == BLF_TYPE and vals.get(f"ProgramKey{n}Value")]
    return rows, (slots[-1] if slots else 0)


def apply_blf(xml: str, rows: list[dict]) -> tuple[str, list[dict], int]:
    """The template with keys 1…N set to the BLF rows (Type, Label, Value) and the remaining slots cleared (type 0), everything else (the account of a key,
    expansion modules, the ringer…) kept as it is. Returns (the whole template as plain lines, [{id, old, new}] changed, number of slots). ValueError
    'no_slots' / 'too_many_keys'. Nothing is saved: the page shows the difference first."""
    seen: dict[str, str] = {}
    for sid, val in parse_all(xml):
        if not is_personal(sid):
            seen.setdefault(sid, val)
    slots = max((int(m.group(1)) for sid in seen if (m := _KEY_RE.match(sid)) and m.group(2) == "Type"), default=0)
    if not slots:
        raise ValueError("no_slots")
    if len(rows) > slots:
        raise ValueError("too_many_keys")
    new = dict(seen)
    for n in range(1, slots + 1):
        r = rows[n - 1] if n <= len(rows) else None
        new[f"ProgramKey{n}Type"], new[f"ProgramKey{n}Label"], new[f"ProgramKey{n}Value"] = (BLF_TYPE, r["label"], r["ext"]) if r else ("0", "", "")
    changed = [{"id": k, "old": seen.get(k, ""), "new": v} for k, v in new.items() if _KEY_RE.match(k) and seen.get(k) != v]
    return "\n".join(f'<setting id={quoteattr(k)} value={quoteattr(v)} override="true"/>' for k, v in new.items()) + "\n", changed, slots


def count(xml: str) -> int:
    try:
        return len(parse(xml))
    except ValueError:
        return 0
