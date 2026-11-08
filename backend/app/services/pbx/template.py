"""The shared ALE M7 settings template (/etc/ale-prov/common.xml on the PBX): <setting id=… value=… override="true"/> lines.
The portal never writes it by hand: an administrator imports the XML exported from a reference phone (Maintenance → Config File → All
Settings → Export); the helper (`template.put`) throws away the personal and secret keys and adds override="true". The portal only shows
what would happen (this module mirrors the helper's rule for the preview) and keeps the versions."""
import re
from typing import Optional

from defusedxml import ElementTree as SafeET

MAX_BYTES = 256 * 1024
# personal and secret keys (PBX_REPORT_2026-11-07 §2.5): they come from the extension's own data, never from the shared template
PERSONAL = {"Account1RegName", "Account1DisplayName", "Account1UserName", "Account1Label", "Account1Server1Address", "Account1Server1Port",
            "Account1Password", "SipAdminPwd"}
SECRET_RE = re.compile(r"(password|pwd)", re.I)


def is_personal(setting_id: str) -> bool:
    return setting_id in PERSONAL or bool(SECRET_RE.search(setting_id))


def parse(xml: str) -> dict[str, dict]:
    """id → {"value", "override"} of every <setting id=…>; ValueError when it is not XML, too big or has no settings."""
    if not isinstance(xml, str) or not xml.strip():
        raise ValueError("empty")
    if len(xml.encode("utf-8")) > MAX_BYTES:
        raise ValueError("too_large")
    try:
        root = SafeET.fromstring(xml.encode("utf-8"))
    except Exception:
        raise ValueError("not_xml")
    out: dict[str, dict] = {}
    for el in root.iter():
        if el.tag == "setting" and el.get("id"):
            out[el.get("id")] = {"value": el.get("value", ""), "override": el.get("override")}
    if not out:
        raise ValueError("no_settings")
    return out


def preview(current_xml: Optional[str], new_xml: str) -> dict:
    """What `template.put` of `new_xml` would do (the PBX's own answer is authoritative): the settings it keeps, the personal / secret
    keys it throws away (names only — never values), and the difference from the template now."""
    new = parse(new_xml)
    kept = {k: v for k, v in new.items() if not is_personal(k)}
    dropped = sorted(k for k in new if is_personal(k))
    try:
        cur = {k: v for k, v in parse(current_xml).items() if not is_personal(k)} if current_xml and current_xml.strip() else {}
    except ValueError:
        cur = {}
    changed = [{"id": k, "old": cur[k]["value"], "new": kept[k]["value"]} for k in sorted(kept) if k in cur and cur[k]["value"] != kept[k]["value"]]
    return {"settings": len(kept), "dropped": dropped, "added": sorted(set(kept) - set(cur)), "removed": sorted(set(cur) - set(kept)),
            "changed": changed, "unchanged": len(set(kept) & set(cur)) - len(changed)}


def count(xml: str) -> int:
    try:
        return len(parse(xml))
    except ValueError:
        return 0
