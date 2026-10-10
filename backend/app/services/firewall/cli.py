"""
The FortiOS configuration the portal generates for one company (docs/FIREWALL.md): Automation Stitches that run read-only
CLI commands and send their output to the portal by a webhook (outbound HTTPS only). Nothing else is changed on the
FortiGate; the block removes cleanly (`removal`).

  cloudapps-daily    scheduled once a day: status (model, firmware, HA, VPN, interfaces, FortiGuard) + the configuration
                     + last, the FortiOS images FortiGuard offers the device
  cloudapps-change   on a configuration change: the configuration (a backup of every change)
  cloudapps-reboot / -ha / -license   events: reboot, HA failover, licence about to expire

`%%results%%` is the output of the previous action (the CLI script right before the webhook in the stitch) — FortiOS
inserts it as a JSON value (a quoted string); `%%results.<x>%%` would be a property of it, not an action name (a FGT60E sent
the placeholder literally, 2026-10-10). The token is the first line of every body («cloudapps-token: …») — no HTTP headers (their syntax differs between 7.0 and
7.2+) and it never shows in a URL / web server log. FortiOS 7.0 uses «set action …» in a stitch, 7.2+ «config actions».
"""
from urllib.parse import urlparse

# a webhook body is cut at about 16 KB (seen on a FortiGate 60F, FortiOS 7.4.12, 2026-10-10): the status goes in three small
# parts; each starts with the serial number so the portal knows the device, and updates only what it carries
SERIAL = "get system status | grep Serial-Number"
STATUS_PARTS = {
    "status": ["get system status", "get system performance status", "get system ha status"],
    "network": [SERIAL, "get vpn ipsec tunnel summary", "get system interface physical"],
    "licenses": [SERIAL, "diagnose autoupdate versions"],
}
STATUS_COMMANDS = [c for part in STATUS_PARTS.values() for c in part]
# what FortiGuard offers this device (catalog.py fallback, parse.offered): the LAST actions of the daily stitch, so a FortiOS
# without one of these commands (or without a FortiCare contract) never stops the status / backup before it
FIRMWARE_PART = [SERIAL, "diagnose test application forticldd 14", "diagnose fdsm image-list"]
CONFIG_COMMANDS = ["get system status", "show"]
PREFIX = "cloudapps"


def target(base_url: str) -> tuple[str, int]:
    u = urlparse(base_url if "://" in base_url else f"https://{base_url}")
    return u.hostname or "", u.port or 443


def _script(cmds: list[str]) -> str:
    return "\n".join(cmds)


def render(base_url: str, token: str, hour: int = 2, minute: int = 17, syntax: str = "7.2", events: bool = True,
           sftp: dict | None = None) -> str:
    """`sftp` = {host, port, user, password}: the whole configuration goes by `execute backup config sftp` (the webhook body is
    cut at ~16 KB); without it the configuration goes by webhook — only its security checks, never a backup."""
    host, port = target(base_url)
    path = "/api/integrations/fortigate/push"

    def webhook(name: str, kind: str, body: str, extra: str = "") -> str:
        # no «?» in the URI: the FortiOS CLI treats it as help and cuts the line — the kind is in the path
        return (f'    edit "{PREFIX}-{name}-send"\n'
                f'        set action-type webhook\n'
                f'        set protocol https\n'
                f'        set uri "{host}{path}/{kind}{extra}"\n'
                f'        set port {port}\n'
                f'        set method post\n'
                f'        set http-body "cloudapps-token: {token}\n{body}"\n'
                f'    next\n')

    def cli(name: str, cmds: list[str]) -> str:
        return (f'    edit "{PREFIX}-{name}"\n'
                f'        set action-type cli-script\n'
                f'        set script "{_script(cmds)}"\n'
                f'        set accprofile "super_admin"\n'
                f'    next\n')

    actions = ("config system automation-action\n"
               + "".join(cli(part, cmds) + webhook(part, "status", "%%results%%") for part, cmds in STATUS_PARTS.items())
               + (cli("backup", [f"execute backup config sftp cloudapps.conf {sftp['host']}:{sftp['port']} {sftp['user']} {sftp['password']}"])
                  + cli("backup-change", [f"execute backup config sftp cloudapps-change.conf {sftp['host']}:{sftp['port']} {sftp['user']} {sftp['password']}"])
                  if sftp else
                  cli("config", CONFIG_COMMANDS) + webhook("config", "config", "%%results%%", "/schedule") + webhook("change", "config", "%%results%%", "/change"))
               + cli("firmware", FIRMWARE_PART) + webhook("firmware", "status", "%%results%%", "/firmware")
               + (webhook("event", "event", "%%log%%") if events else "")
               + "end\n")
    triggers = ("config system automation-trigger\n"
                f'    edit "{PREFIX}-daily"\n        set trigger-type scheduled\n        set trigger-frequency daily\n'
                f'        set trigger-hour {hour}\n        set trigger-minute {minute}\n    next\n'
                f'    edit "{PREFIX}-change"\n        set event-type config-change\n    next\n')
    if events:
        triggers += (f'    edit "{PREFIX}-reboot"\n        set event-type reboot\n    next\n'
                     f'    edit "{PREFIX}-ha"\n        set event-type ha-failover\n    next\n'
                     f'    edit "{PREFIX}-license"\n        set event-type license-near-expiry\n    next\n')
    triggers += "end\n"

    def stitch(name: str, trigger: str, acts: list[str]) -> str:
        head = f'    edit "{PREFIX}-{name}"\n        set trigger "{PREFIX}-{trigger}"\n'
        if syntax == "7.0":
            return head + "        set action " + " ".join(f'"{PREFIX}-{a}"' for a in acts) + "\n    next\n"
        body = "".join(f"            edit {i}\n                set action \"{PREFIX}-{a}\"\n                set required enable\n            next\n"
                       for i, a in enumerate(acts, 1))
        return head + "        config actions\n" + body + "        end\n    next\n"

    stitches = ("config system automation-stitch\n"
                + stitch("daily", "daily", [a for part in STATUS_PARTS for a in (part, f"{part}-send")] + (["backup"] if sftp else ["config", "config-send"])
                         + ["firmware", "firmware-send"])
                + stitch("change", "change", ["backup-change"] if sftp else ["config", "change-send"])
                + ((stitch("reboot", "reboot", ["event-send"]) + stitch("ha", "ha", ["event-send"]) + stitch("license", "license", ["event-send"]))
                   if events else "")
                + "end\n")
    return actions + triggers + stitches


def test_commands() -> str:
    return (f"diagnose automation test {PREFIX}-daily\n"
            f"diagnose automation test {PREFIX}-change\n")


def removal(events: bool = True) -> str:
    stitches = ["daily", "change"] + (["reboot", "ha", "license"] if events else [])
    triggers = stitches
    actions = ([a for part in STATUS_PARTS for a in (part, f"{part}-send")] + ["config", "config-send", "change-send", "backup", "backup-change", "firmware", "firmware-send"]
               + (["event-send"] if events else []))
    block = lambda section, names: f"config {section}\n" + "".join(f'    delete "{PREFIX}-{n}"\n' for n in names) + "end\n"  # noqa: E731
    return block("system automation-stitch", stitches) + block("system automation-trigger", triggers) + block("system automation-action", actions)
