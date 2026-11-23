"""
Read-only audit of the portal ↔ Priority on a server (owner 2026-11-22: status names may differ between companies — check
production before «כתיבה ל-Priority» is turned on). Task for the production agent: docs/service_calls/PROMPT_PROD_PRIORITY_AUDIT.md.

What it does:
* reads the portal's own DB / Redis (free): the connection mode, «קריאות שירות» settings and status map, the statuses and
  technicians of the tickets already copied, failed writes, the WhatsApp limit, the API calls per day;
* only when the connection is LIVE and `--budget` > 0: a few GETs to Priority (each counted as «check», at most `--budget`,
  default 12) — whether every field the portal selects exists, and the statuses of tickets opened in the last 90 days.

It NEVER writes (no POST / PATCH / DELETE, no portal setting changed) and the report holds no customer / contact name, phone,
e-mail, password, token or the API user — only status codes, technician logins, field names, counts and Priority's error texts.

Run as the app user (it reads backend/.env), from backend/:
    set -a; . ./.env; set +a; PYTHONPATH=. venv/bin/python scripts/priority_audit.py --out /path/report.md [--budget 12]
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from sqlalchemy import func, select

from app.db.session import AsyncSessionLocal
from app.models.service_calls import SvcOutbox, SvcSettings, SvcTechnician, SvcTicket
from app.services.service_calls import settings as cfg

MAX_PAGES = 5           # 5 × 1000 tickets for the 90-day status read
SKIP = ("PASS", "PASSWORD")


class Budget:
    def __init__(self, n: int):
        self.left = n
        self.used = 0

    def take(self) -> bool:
        if self.left <= 0:
            return False
        self.left -= 1
        self.used += 1
        return True


def _err(e: Exception) -> str:
    return str(e).replace("\n", " ")[:300]


async def _portal(db) -> dict:
    from app.version import VERSION
    from app.services.mail2priority.settings_store import get_settings
    m2p = await get_settings(db)
    svc = await db.get(SvcSettings, 1)
    rules = cfg.normalize_rules(svc.rules if svc else None)
    status_map = cfg.normalize_status_map(svc.status_map if svc else None)
    since = datetime.now(timezone.utc) - timedelta(days=90)
    st_all = dict((await db.execute(select(SvcTicket.prio_status, func.count()).group_by(SvcTicket.prio_status))).all())
    st_90 = dict((await db.execute(select(SvcTicket.prio_status, func.count()).where(SvcTicket.started_at >= since)
                                   .group_by(SvcTicket.prio_status))).all())
    techs = dict((await db.execute(select(SvcTicket.prio_technician, func.count()).where(SvcTicket.prio_active.is_(True))
                                   .group_by(SvcTicket.prio_technician))).all())
    mapped = [r[0] for r in (await db.execute(select(SvcTechnician.priority_login))).all() if r[0]]
    month = datetime.now(timezone.utc) - timedelta(days=30)
    fails = (await db.execute(select(SvcOutbox.state, SvcOutbox.error, func.count()).where(
        SvcOutbox.state.in_(("failed", "conflict")), SvcOutbox.created_at >= month).group_by(SvcOutbox.state, SvcOutbox.error))).all()
    by_state = dict((await db.execute(select(SvcOutbox.state, func.count()).where(SvcOutbox.created_at >= month)
                                      .group_by(SvcOutbox.state))).all())
    wa_limit = None
    try:
        from app.models.whatsapp import WhatsAppSettings
        from app.services.whatsapp.flow_config import normalize_flow
        wa = await db.get(WhatsAppSettings, 1)
        if wa is not None:
            wa_limit = {"priority_source": wa.priority_source, **normalize_flow(getattr(wa, "flow", None))["limit"]}
    except Exception as e:      # the report says so
        wa_limit = {"error": _err(e)}
    return {
        "version": VERSION,
        "connection": {"host": urlparse(m2p.priority_base_url or "").netloc if m2p else "", "company_path": (urlparse(m2p.priority_base_url or "").path if m2p else ""),
                       "mock": bool(m2p.is_mock_mode) if m2p else True,
                       "configured": bool(m2p and m2p.priority_base_url and m2p.priority_api_user and m2p.priority_api_pass_enc)},
        "svc": {"exists": svc is not None, "writes_enabled": bool(svc and svc.writes_enabled), "auto_sync": bool(svc and svc.auto_sync),
                "monitor_from": svc.monitor_from.isoformat() if svc and svc.monitor_from else None,
                "daily_call_limit": svc.daily_call_limit if svc else None, "last_sync": (svc.last_sync or {}) if svc else {},
                "saved_status_map": (svc.status_map or {}) if svc else {}},
        "rules": rules, "status_map": status_map, "statuses_all": st_all, "statuses_90": st_90, "technicians": techs,
        "mapped_logins": mapped, "outbox_30": by_state, "outbox_fail": [(s, (e or "")[:300], n) for s, e, n in fails], "wa_limit": wa_limit,
    }


def _usage() -> list:
    from app.services.priority_sync.port import usage
    return usage(14)


async def _creds(db) -> tuple:
    """Only for the client below — never printed or written to the report."""
    from app.services.mail2priority.settings_store import decrypt, get_settings
    m = await get_settings(db)
    return m.priority_base_url, m.priority_api_user, decrypt(m.priority_api_pass_enc) or ""


def _priority(creds: tuple, budget: Budget) -> dict:
    """GETs only, each one taken from the budget and counted as «check». Values are never kept except status codes."""
    from app.services.mail2priority.priority_client import _CONTACT_FIELDS, PriorityAPIClient
    from app.services.priority_sync.port import counter, select_list
    from app.services.service_calls import sync

    base, user, pw = creds
    client = PriorityAPIClient(base, user, pw, is_mock=False)
    client.on_call = counter("check")
    out: dict = {"fields": [], "statuses": None, "call_types": None, "budget_used": 0}

    def get(path, params):
        if not budget.take():
            raise RuntimeError("budget")
        return client._request("GET", path, params=params, retries=1)

    wa_select = "DOCNO,NAME,PHONENUM,CALLSTATUSCODE,STARTDATE,DETAILS"
    checks = [("DOCUMENTS_Q — «קריאות שירות» (sync.FIELDS)", "DOCUMENTS_Q", sync.FIELDS),
              ("DOCUMENTS_Q — WhatsApp limit", "DOCUMENTS_Q", wa_select),
              ("PHONEBOOK — Mail2Priority / WhatsApp / voice", "PHONEBOOK", _CONTACT_FIELDS),
              ("CUSTOMERS — status / inactive", "CUSTOMERS", "CUSTNAME,CUSTDES,STATDES,INACTIVEFLAG")]
    first_cust = None
    try:
        for label, path, sel in checks:
            try:
                data = get(path, {"$select": sel, "$top": 1}) or {}
                out["fields"].append((label, "ok", ""))
                if path == "CUSTOMERS" and data.get("value"):
                    first_cust = data["value"][0].get("CUSTNAME")
            except RuntimeError:
                raise
            except Exception as e:
                out["fields"].append((label, "error", _err(e)))
        if first_cust:
            sel = ",".join(c for c in select_list().split(",") if not any(s in c.upper() for s in SKIP))
            try:
                get(f"CUSTOMERS({client._quote_literal(first_cust)})/CUSTPERSONNEL_SUBFORM", {"$select": sel, "$top": 1})
                out["fields"].append(("CUSTPERSONNEL_SUBFORM — employees sync (without the password column)", "ok", ""))
            except RuntimeError:
                raise
            except Exception as e:
                out["fields"].append(("CUSTPERSONNEL_SUBFORM — employees sync", "error", _err(e)))
        try:     # «סוג קריאה»: what the portal writes when a person moves a ticket (owner 2026-11-23)
            ct = get("CALLTYPES", {"$select": "CODE,INACTIVEFLAG"}) or {}
            out["call_types"] = [r.get("CODE") for r in ct.get("value", []) if r.get("CODE") and r.get("INACTIVEFLAG") != "Y"]
        except RuntimeError:
            raise
        except Exception as e:
            out["fields"].append(("CALLTYPES — «סוג קריאה»", "error", _err(e)))
        since = (datetime.now(timezone.utc) - timedelta(days=90)).strftime("%Y-%m-%dT00:00:00Z")
        counts: Counter = Counter()
        complete = False
        for page in range(MAX_PAGES):
            data = get("DOCUMENTS_Q", {"$select": "DOCNO,CALLSTATUSCODE,TECHNICIANLOGIN", "$filter": f"STARTDATE ge {since}",
                                       "$orderby": "DOC", "$top": 1000, "$skip": page * 1000}) or {}
            rows = data.get("value", [])
            counts.update((r.get("CALLSTATUSCODE") or "(ריק)") for r in rows)
            if len(rows) < 1000:
                complete = True
                break
        out["statuses"] = {"since": since[:10], "counts": dict(counts), "complete": complete}
    except RuntimeError:
        out["budget_stop"] = True
    except Exception as e:
        out["statuses_error"] = _err(e)
    finally:
        client.close()
    out["budget_used"] = budget.used
    return out


def _md(p: dict, usage: list, prio: dict | None) -> str:
    L: list[str] = []
    a = L.append
    rules, smap = p["rules"], p["status_map"]
    prio_counts = ((prio or {}).get("statuses") or {}).get("counts", {})
    seen = {k for k in p["statuses_all"] if k} | set(prio_counts)
    a(f"# Priority ↔ портал: отчёт проверки ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)\n")
    a(f"Версия портала: **{p['version']}**. Скрипт `backend/scripts/priority_audit.py` (только чтение).\n")
    c = p["connection"]
    a("## 1. Подключение\n")
    a(f"- Хост: `{c['host'] or '—'}`, путь компании: `{c['company_path'] or '—'}`")
    a(f"- Режим: **{'MOCK' if c['mock'] else 'LIVE'}**, настроено: {'да' if c['configured'] else 'нет'}")
    s = p["svc"]
    a(f"- «קריאות שירות»: «כתיבה ל-Priority» **{'вкл' if s['writes_enabled'] else 'выкл'}**, автосинхронизация {'вкл' if s['auto_sync'] else 'выкл'}, "
      f"«מעקב מתאריך» {s['monitor_from'] or 'не задан'}, дневной лимит {s['daily_call_limit'] or 'нет'}")
    ls = s["last_sync"] or {}
    a(f"- Последняя синхронизация: {ls.get('at') or '—'}, ok={ls.get('ok')}, {('ошибка: ' + str(ls.get('error'))[:200]) if ls.get('error') else ''}\n")

    a("## 2. Статусы Priority и состояния портала\n")
    a("| Статус (CALLSTATUSCODE) | В копии портала (всего / 90 дн.) | В Priority за 90 дн. | Состояние портала |")
    a("|---|---|---|---|")
    for st in sorted(seen | set(smap), key=lambda x: (-(p["statuses_all"].get(x, 0) + prio_counts.get(x, 0)), x)):
        if st not in seen and st not in smap:
            continue
        state = smap.get(st)
        mark = cfg.STATES.get(state, "⚠ НЕ СОПОСТАВЛЕН") if state else "⚠ НЕ СОПОСТАВЛЕН"
        a(f"| {st} | {p['statuses_all'].get(st, 0)} / {p['statuses_90'].get(st, 0)} | {prio_counts.get(st, '—') if prio else 'не читали'} | {mark} |")
    if None in p["statuses_all"]:
        a(f"\nТикетов без статуса в копии: {p['statuses_all'][None]}.")
    a(f"\nСохранённые владельцем изменения карты: `{json.dumps(s['saved_status_map'], ensure_ascii=False)}`\n")

    a("## 3. Что портал пишет в Priority — «סוג קריאה» (CALLTYPECODE), статус не пишется\n")
    types = (prio or {}).get("call_types")
    a(f"Активные «סוג קריאה» в Priority: {', '.join(types) if types else ('не читали' if types is None else 'нет')}\n")
    a("| Настройка | Значение | Есть в Priority |")
    a("|---|---|---|")

    def has(v):
        return "—" if not v else ("не читали" if types is None else ("да" if v in types else "⚠ нет"))
    for key, labels in (("write_call_type", cfg.STATES), ("wait_call_type", cfg.WAIT_REASONS), ("close_call_type", cfg.CLOSE_CODES)):
        for k, v in rules[key].items():
            a(f"| {key}[{k}] ({labels.get(k, k)}) | {v or '(не меняется)'} | {has(v)} |")
    for v in rules.get("vip_statuses", []):
        a(f"| vip_statuses | {v} | {'да' if v in seen else '⚠ нет'} |")
    a(f"| vip_call_types | {', '.join(rules.get('vip_call_types', [])) or '—'} | (типы, не статусы) |")
    a(f"| unassigned_logins | {', '.join(rules.get('unassigned_logins', []))} | см. §4 |")
    w = p["wa_limit"]
    if w and "statuses" in w:
        for v in w["statuses"]:
            a(f"| WhatsApp limit.statuses ({'вкл' if w.get('enabled') else 'выкл'}, источник {w.get('priority_source')}) | {v} | {'да' if v in seen else '⚠ нет'} |")
    elif w:
        a(f"| WhatsApp limit | ошибка чтения: {w.get('error')} | |")
    a("")

    a("## 4. Техники в открытых тикетах копии\n")
    a("| TECHNICIANLOGIN | Открытых | Связан с пользователем портала | «עוד לא שובץ» |")
    a("|---|---|---|---|")
    for login, n in sorted(p["technicians"].items(), key=lambda x: -x[1]):
        a(f"| {login or '(пусто)'} | {n} | {'да' if login in p['mapped_logins'] else 'нет'} | {'да' if login in rules.get('unassigned_logins', []) else ''} |")
    a("")

    a("## 5. Записи в Priority за 30 дней (svc_outbox)\n")
    a(f"По состояниям: `{json.dumps(p['outbox_30'], ensure_ascii=False)}`\n")
    if p["outbox_fail"]:
        a("| Состояние | Текст Priority / портала | Сколько |")
        a("|---|---|---|")
        for st, e, n in p["outbox_fail"]:
            a(f"| {st} | {e.replace('|', '/') or '—'} | {n} |")
    else:
        a("Неудачных и конфликтных нет.")
    a("")

    a("## 6. Поля, которые выбирает портал\n")
    if prio is None:
        a("Priority не читали (MOCK, не настроено или `--budget 0`).")
    else:
        for label, res, e in prio["fields"]:
            a(f"- {label}: **{res}** {e}")
        st = prio.get("statuses")
        if st:
            a(f"\nСтатусы тикетов с {st['since']}: {'все' if st['complete'] else f'первые {MAX_PAGES * 1000} (неполно)'} — в таблице §2.")
        if prio.get("statuses_error"):
            a(f"\nЧтение статусов: ошибка {prio['statuses_error']}")
        if prio.get("budget_stop"):
            a("\nОстановлено: закончился лимит запросов `--budget`.")
        a(f"\nЗапросов к Priority этим скриптом: **{prio['budget_used']}** (счётчик «check»).")
    a("")

    a("## 7. Платные вызовы Priority за 14 дней (Redis `prio:api:*`, сутки UTC)\n")
    a("| День | Всего | По операциям |")
    a("|---|---|---|")
    for d in usage:
        if d["total"]:
            a(f"| {d['day']} | {d['total']} | {', '.join(f'{k} {v}' for k, v in sorted(d['calls'].items()))} |")
    if not any(d["total"] for d in usage):
        a("| — | 0 | |")
    a("")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True, help="the report file (Markdown), outside the app folder")
    ap.add_argument("--budget", type=int, default=12, help="max GETs to Priority (0 = none)")
    args = ap.parse_args()

    async def portal():
        async with AsyncSessionLocal() as db:
            return await _portal(db), await _creds(db)
    p, creds = asyncio.run(portal())
    prio = None
    if args.budget > 0 and not p["connection"]["mock"] and p["connection"]["configured"]:
        prio = _priority(creds, Budget(min(args.budget, 20)))
    del creds
    text = _md(p, _usage(), prio)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"report: {args.out} ({len(text)} chars, Priority GETs: {prio['budget_used'] if prio else 0})")


if __name__ == "__main__":
    main()
