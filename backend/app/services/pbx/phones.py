"""Desk phones: MAC → internal number. Pure helpers (normalising, the ALE prefix, the difference between the portal's list and the PBX's)."""
from app.services.pbx.contract import norm_mac

ALE_OUI = "3c28a6"            # Alcatel-Lucent Enterprise (the M7 phones); another prefix is a warning, not an error


def is_ale(mac: str) -> bool:
    return norm_mac(mac).startswith(ALE_OUI)


def pretty(mac: str) -> str:
    m = norm_mac(mac)
    return ":".join(m[i:i + 2] for i in range(0, 12, 2)) if m else mac


def drift(portal: list[dict], pbx: list[dict]) -> dict:
    """{"only_portal": [mac], "only_pbx": [mac], "different": [{mac, portal, pbx}]} — empty lists = in sync."""
    p = {norm_mac(r["mac"]): str(r["ext"]) for r in portal}
    b = {norm_mac(r["mac"]): str(r["ext"]) for r in pbx if norm_mac(r.get("mac", ""))}
    return {"only_portal": sorted(set(p) - set(b)), "only_pbx": sorted(set(b) - set(p)),
            "different": [{"mac": m, "portal": p[m], "pbx": b[m]} for m in sorted(set(p) & set(b)) if p[m] != b[m]]}
