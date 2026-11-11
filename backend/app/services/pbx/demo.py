"""A stand-in for the PBX helper that obeys the same rules (docs/asterisc/HELPER_REQUEST.md): the demo transport («מצב הדגמה» — dev,
training) and the fake of the tests. State is in memory; nothing leaves the process. Never used unless `pbx_settings.simulate` is on."""
import re
from datetime import datetime, timedelta, timezone

from app.services.pbx import template as tpl
from app.services.pbx.contract import CONTRACT, PbxError, norm_mac

NAMES = {"200": "Secretary", "201": "Arie", "202": "Tomer", "203": "Alex", "204": "Avi", "205": "Eyal", "206": "Ron", "207": "Dima", "208": "Dudi"}
# the shape of the real `template.get`: a comment and bare <setting/> lines, no root element (docs/asterisc/helper-fixtures/template.get.json)
DEMO_TEMPLATE = ('<!-- demo template -->\n<setting id="SettingRingerText1" value="ring2" override="true"/>\n'
                 '<setting id="SettingRingerFile1" value="12" override="true"/>\n<setting id="SettingDateFormat" value="2" override="true"/>\n')
MAX_PHONES, MAX_REMOVED = 300, 3


def _demo_csr() -> str:
    """A real CSR for the PBX name (EC P-256) — what `cert.csr` returns; the key is thrown away (the demo never installs anything)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    csr = (x509.CertificateSigningRequestBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pbx.cloudapps.co.il")]))
           .add_extension(x509.SubjectAlternativeName([x509.DNSName("pbx.cloudapps.co.il")]), critical=False).sign(key, hashes.SHA256()))
    return csr.public_bytes(serialization.Encoding.PEM).decode()


class FakeHelper:
    def __init__(self, phones: dict | None = None, unknown: list | None = None, template: str = DEMO_TEMPLATE, version: int = 1):
        self.phones = dict(phones if phones is not None else {"3c28a620dc74": "201", "3c28a620dc41": "202"})
        self.unknown = list(unknown if unknown is not None else [{"mac": "3c28a6200099", "requests": 4}])
        self.template = template
        self.exts = dict(NAMES)
        self.version = version                     # helper_version of the status (3 = rotates a number with a desk phone safely)
        self.links_issued = 0
        self.cert_days = 90                        # days left on the certificate (cert.install renews it to 90)
        self.pending_key = False
        self.rotated: list[str] = []
        self.admin_pwd: str | None = None
        self.admin_set_at: str | None = None
        self.calls: list[tuple[str, dict]] = []
        self.fail: dict[str, str] = {}            # op → error code to answer with (tests)
        self.restrictions: dict | None = None     # the state behind restrictions.get (tests set it; helper v5+); writes (v6) change it
        self.changes: list[dict] = []             # the journal of writes (helper v6): newest last
        self.writes: list[float] = []             # times of real writes (the limit is 10 per hour)
        self.security: dict | None = None         # the answer of security.status (tests set it; helper v4+)

    def _status(self) -> dict:
        now = datetime.now(timezone.utc)
        return {"helper_version": self.version, "contract": CONTRACT, "demo": True,
                "cert": {"cn": "pbx.cloudapps.co.il", "not_after": (now + timedelta(days=self.cert_days)).date().isoformat()},
                "files": len(self.phones),
                "unknown_macs": [{"mac": u["mac"], "last_seen": now.isoformat(), "requests": u["requests"]} for u in self.unknown],
                "registrations": [{"ext": e, "contacts": ([{"ip": "10.0.0.50", "user_agent": "ALE-M7", "expires_in": 3300}] if e in ("200", "202", "203") else [])}
                                  for e in self.exts],
                "phones": [{"mac": m, "ext": e, "last_fetch": (now.isoformat() if e == "201" else None)} for m, e in sorted(self.phones.items())],
                "last_pbx_backup": None}

    def _restr(self) -> dict:
        if self.restrictions is None:
            self.restrictions = {
                "routes": [{"id": 3, "name": "Emergency", "order": 0, "emergency": True, "patterns": [], "trunks": ["Bezeq"], "pinset": None},
                           {"id": 2, "name": "Bezeq_Outbound", "order": 1, "emergency": False, "patterns": ["+972X.", "0[2-9]X.", "1800X.", "972X."], "trunks": ["Bezeq"], "pinset": None},
                           {"id": 4, "name": "International", "order": 2, "emergency": False, "patterns": ["+X.", "00X."], "trunks": ["Bezeq"], "pinset": 2}],
                "trunks": [{"id": 1, "name": "Bezeq", "tech": "pjsip", "maxchans": 8, "disabled": False}],
                "pinsets": [{"id": 2, "description": "International", "pins": 1}],
                "extensions": [{"ext": e, "name": n, "max_contacts": 3, "desk_phone": False} for e, n in self.exts.items()],
                "lockdown": {"on": False}}
        return self.restrictions

    def _target(self, op: str, a: dict):
        """(object name, field, holder dict, key, new value) of a writing operation, validated like the real helper."""
        from app.services.pbx import restrictions as rs
        r = self._restr()
        if op == "route.patterns.set":
            route = next((x for x in r["routes"] if x["name"] == a.get("route")), None)
            if route is None:
                raise PbxError("unknown_route")
            if route["emergency"]:
                raise PbxError("emergency_route")
            return f"route:{route['name']}", "patterns", route, "patterns", rs.clean_patterns(a.get("patterns"), route.get("pinset") is not None)
        if op == "trunk.maxchans.set":
            t = next((x for x in r["trunks"] if x["name"] == a.get("trunk")), None)
            n = a.get("maxchans")
            if t is None:
                raise PbxError("unknown_trunk")
            if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= 50:
                raise PbxError("bad_request")
            return f"trunk:{t['name']}", "maxchans", t, "maxchans", (n or None)
        x = next((e for e in r["extensions"] if e["ext"] == a.get("ext")), None)
        n = a.get("max_contacts")
        if x is None:
            raise PbxError("unknown_ext")
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 5:
            raise PbxError("bad_request")
        return f"ext:{x['ext']}", "max_contacts", x, "max_contacts", n

    def _write(self, op: str, args: dict) -> dict:
        import time
        allowed = {"route.patterns.set": {"route", "patterns"}, "trunk.maxchans.set": {"trunk", "maxchans"}, "ext.max_contacts.set": {"ext", "max_contacts"}, "change.rollback": {"change_id"}}[op]
        common = {"dry_run", "by", "reason"}
        if set(args) - allowed - common or not allowed <= set(args):
            raise PbxError("bad_request")
        dry = args.get("dry_run", True)
        if dry is not True and dry is not False:
            raise PbxError("bad_request")
        by, reason = str(args.get("by") or "portal")[:64], str(args.get("reason") or "").strip()[:200]
        if not dry and not reason:
            raise PbxError("bad_request")
        if op == "change.rollback":
            return self._rollback(args["change_id"], dry, by, reason)
        obj, field, holder, key, new = self._target(op, {k: args[k] for k in allowed})
        before = holder[key]
        diff = [] if before == new else [{"object": obj, "field": field, "before": before, "after": new}]
        if dry or not diff:
            return {"change_id": None, "applied": False, "diff": diff, "reloaded": False}
        return self._apply(op, holder, key, new, diff, {obj: before}, by, reason, f"{obj}: {field}")

    def _apply(self, op, holder, key, new, diff, snap, by, reason, summary, rolled=None) -> dict:
        import time
        now = time.time()
        self.writes = [t for t in self.writes if now - t < 3600]
        if len(self.writes) >= 10:
            raise PbxError("rate_limited")
        self.writes.append(now)
        stamp = datetime.now(timezone.utc)
        cid = f"{stamp:%Y%m%d-%H%M%S}-{len(self.changes):04x}"
        holder[key] = new
        self.changes.append({"change_id": cid, "at": stamp.isoformat(), "op": op, "by": by, "reason": reason, "summary": summary, "rollbackable": op != "change.rollback",
                             "rolled_back": False, "diff": diff, "snap": snap, "holder": holder, "key": key, "objects": set(snap)})
        if rolled is not None:
            rolled["rolled_back"] = True
        return {"change_id": cid, "applied": True, "diff": diff, "reloaded": True}

    def _rollback(self, change_id: str, dry: bool, by: str, reason: str) -> dict:
        c = next((c for c in self.changes if c["change_id"] == change_id), None)
        if c is None:
            raise PbxError("not_found")
        if c["rolled_back"] or not c["rollbackable"]:
            raise PbxError("conflict")
        newer = [x for x in self.changes if x["change_id"] > change_id and not x["rolled_back"] and x["objects"] & c["objects"]]
        if newer:
            raise PbxError("conflict", newer[0]["change_id"])
        (obj, value), = c["snap"].items()
        diff = [{"object": d["object"], "field": d["field"], "before": d["after"], "after": d["before"]} for d in c["diff"]]
        if dry:
            return {"change_id": None, "applied": False, "diff": diff, "reloaded": False}
        return self._apply("change.rollback", c["holder"], c["key"], value, diff, {obj: value}, by, reason, f"rollback of {change_id}", rolled=c)

    def handle(self, op: str, args: dict) -> dict:
        self.calls.append((op, args))
        if op in self.fail:
            return {"ok": False, "error": self.fail[op], "message": "x"}
        try:
            return {"ok": True, "data": self._run(op, args or {})}
        except PbxError as e:
            return {"ok": False, "error": e.code, "message": e.message}

    def _run(self, op: str, args: dict):
        if op == "status":
            return self._status()
        if op == "restrictions.get":
            if self.version < 5 or args:
                raise PbxError("bad_request")
            return self._restr()
        if op == "change.list":
            if self.version < 5 or args:
                raise PbxError("bad_request")
            return {"changes": [{k: c[k] for k in ("change_id", "at", "op", "by", "reason", "summary", "rollbackable", "rolled_back")} for c in reversed(self.changes)][:200]}
        if op == "change.get":
            c = next((c for c in self.changes if c["change_id"] == args.get("change_id")), None) if self.version >= 6 and set(args) == {"change_id"} else None
            if c is None:
                raise PbxError("not_found" if self.version >= 6 else "bad_request")
            return {k: c[k] for k in ("change_id", "at", "op", "by", "reason", "summary", "rollbackable", "rolled_back", "diff")}
        if op in ("route.patterns.set", "trunk.maxchans.set", "ext.max_contacts.set", "change.rollback"):
            if self.version < 6:
                raise PbxError("bad_request")
            return self._write(op, args)
        if op == "security.status":
            if self.version < 4 or args:
                raise PbxError("bad_request")
            return self.security if self.security is not None else {"fail2ban": {"running": True, "dbpurgeage_s": 2592000, "jails": [], "bans": [], "ignoreip": ["127.0.0.1"]}, "ports": [],
                                                                      "config_hash": {}, "admins": ["compu"], "ssh": {"password_auth": "restricted", "permit_root": "prohibit-password", "allow_users": []},
                                                                      "versions": {"helper": self.version}, "backup": {"last_at": None}}
        if op == "ext.list":
            return [{"ext": e, "name": n} for e, n in self.exts.items()]
        if op == "phones.get":
            return [{"mac": m, "ext": e} for m, e in sorted(self.phones.items())]
        if op == "phones.put":
            return self._put(args)
        if op == "template.get":
            return {"xml": self.template}
        if op == "template.put":
            xml = args.get("xml", "")
            try:
                rows = tpl.parse_all(xml)
            except ValueError as e:
                raise PbxError("too_large" if str(e) == "too_large" else "bad_request")
            kept, dropped = {}, []
            for sid, val in rows:
                if tpl.is_personal(sid) or sid in kept:
                    dropped.append(sid)
                else:
                    kept[sid] = val
            if not kept:
                raise PbxError("bad_request")
            self.template = "<!-- demo template -->\n" + "".join(
                f'<setting id="{k}" value="{re.sub(r"[<>&\"]", "", v)}" override="true"/>\n' for k, v in kept.items())
            return {"settings": len(kept), "dropped": dropped}
        if op == "prov.generate":
            return {"output": f"ale-prov-gen: config.xml + {len(self.phones)} phone file(s)"}
        if op == "linphone.link":
            if args.get("ext") not in self.exts:
                raise PbxError("unknown_ext")
            self.links_issued += 1
            if self.links_issued > 10:
                raise PbxError("rate_limited")
            return {"url": "https://pbx.example.invalid:8443/l/?t=" + "0" * 64, "expires_unused_s": 86400}
        if op == "ext.rotate_secret":
            if args.get("ext") not in self.exts:
                raise PbxError("unknown_ext")
            if set(args) - {"ext", "protect"} or ("protect" in args and (args["protect"] is not True or self.version < 3)):
                raise PbxError("bad_request")
            self.rotated.append(args["ext"])
            out = {"ext": args["ext"], "rotated": True, "devices": sum(1 for e in self.phones.values() if e == args["ext"])}      # never the new secret
            if args.get("protect"):
                out |= {"protected_s": 1800, "resync_sent": out["devices"]}
            return out
        if op == "admin.password.set":
            if not re.fullmatch(r"[A-Za-z0-9]{12,32}", str(args.get("password") or "")):
                raise PbxError("bad_request")
            self.admin_pwd, self.admin_set_at = args["password"], datetime.now(timezone.utc).isoformat()
            return {"set": True, "phones": len(self.phones)}
        if op == "admin.password.status":
            return {"set": self.admin_pwd is not None, "updated_at": self.admin_set_at}
        if op == "cert.status":
            return self._status()["cert"] | {"issuer": "Demo CA"}
        if op == "cert.csr":
            self.pending_key = True
            return {"csr_pem": _demo_csr()}
        if op == "cert.install":
            pem = args.get("fullchain_pem")
            if not isinstance(pem, str) or "BEGIN CERTIFICATE" not in pem or "PRIVATE KEY" in pem:
                raise PbxError("bad_request")
            if not self.pending_key:
                raise PbxError("cert_mismatch")
            self.pending_key, self.cert_days = False, 90
            return {"not_after": (datetime.now(timezone.utc) + timedelta(days=90)).date().isoformat()}
        raise PbxError("bad_request", "פעולה זו לא זמינה במצב הדגמה")

    def _put(self, args: dict) -> dict:
        rows = args.get("phones")
        if not isinstance(rows, list):
            raise PbxError("bad_request")
        if not rows:
            raise PbxError("empty_list")
        if len(rows) > MAX_PHONES:
            raise PbxError("too_large")
        new, skipped = {}, []
        for r in rows:
            mac = norm_mac(str(r.get("mac", "")))
            if not mac:
                raise PbxError("bad_mac")
            if str(r.get("ext")) not in self.exts:
                skipped.append({"mac": mac, "reason": "unknown extension"})
                continue
            new[mac] = str(r["ext"])
        if not new:
            raise PbxError("empty_list")                     # nothing left after the skips: a request cannot wipe every phone
        removed = sorted(set(self.phones) - set(new))
        if len(removed) > MAX_REMOVED and args.get("confirm_removals") is not True:
            raise PbxError("too_many_removed")
        self.phones = new
        self.unknown = [u for u in self.unknown if u["mac"] not in new]
        return {"files": len(new), "skipped": skipped, "removed": removed}


class DemoTransport:
    """One shared FakeHelper for the whole process: demo-mode changes survive between requests (and vanish on restart)."""
    helper = FakeHelper()

    @property
    def cache_key(self) -> str:
        return f"demo:{id(self.helper)}"

    async def call(self, op: str, args: dict | None, timeout: float) -> dict:
        return self.helper.handle(op, args or {})


class FakeTransport:
    """The tests' transport over a FakeHelper of their own."""
    def __init__(self, helper: FakeHelper | None = None):
        self.helper = helper or FakeHelper()
        self.cache_key = f"fake:{id(self.helper)}"

    async def call(self, op: str, args: dict | None, timeout: float) -> dict:
        return self.helper.handle(op, args or {})
