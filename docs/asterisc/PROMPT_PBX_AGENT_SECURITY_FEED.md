# Задание агенту АТС: данные для мониторинга безопасности портала (только чтение) — AMI `security` и операция helper `security.status`

Контекст: портал (этап B плана `SECURITY_PLAN.md` §4) уже следит за звонками и регистрациями сам. Не хватает того, что видно только на АТС: события входа/подбора (AMI `security`) и состояние защиты (fail2ban, открытые порты, дрейф конфигурации). **Всё только чтение** — ничего не отключать, не менять, не перезагружать. Запускать после того, как сдан отчёт по заданию доступов (`PROMPT_PBX_AGENT_HARDEN_ACCESS.md`). Это **helper v4** (версия растёт только из-за новой операции).

## Жёсткие правила
1. Только чтение: новая операция helper не меняет ни файлов, ни конфигурации, ни fail2ban, ни FreePBX. AMI-пользователь `portal_ro` остаётся **только на чтение** (`write =` пусто).
2. **В ответах и логах нет секретов**: ни паролей, ни хешей паролей, ни ключей, ни содержимого `secret=`/`password=`; в `config_hash` — только хеши канонической выгрузки без секретных полей (см. ниже). Адреса атакующих и внутренние адреса можно.
3. Файлы и отчёт — вне рабочей копии портала (`/root/pbx-security/`), helper — на месте, как прежние версии (`/usr/local/sbin/pbx-portal-helper`, контракт `pbx-portal/1`, тот же вход `{"op","args"}`, тот же ответ `{"ok":true,"data"}` / `{"ok":false,"error","message"}`, лимит ответа и тайм-аут как у остальных).
4. Бэкап прежнего helper и откат — в отчёт. Новую версию не ставить без `sha256sum -c` и самопроверки `status` (должен вернуть `helper_version: 4`, все прежние операции работают).

## Часть 1. AMI: класс `security` для `portal_ro`
`/etc/asterisk/manager*.conf` (там, где определён `portal_ro`; FreePBX может генерировать файл — править способом, который FreePBX не затирает): `read = call,cdr,security` (было `call,cdr`), `write =` пусто. `asterisk -rx "manager reload"`.
Проверка (без записи): под `portal_ro` через туннель `Events: on` — приходят события `SuccessfulAuth`, `FailedACL`, `InvalidPassword`, `ChallengeResponseFailed`, `InvalidAccountID`, `UnexpectedAddress`, `ChallengeSent` и т. п.; сохраните **по одному образцу каждого вида в `ami-fixtures/`** (как делали для звонков; пароли и хеши в поле `Challenge`/`ResponseHash` заменить на `<masked>`, адреса — оставить как есть или заменить на 192.0.2.x). Если какого-то события нет — «не наблюдалось».
В отчёте: список всех событий класса `security`, которые пришли за наблюдение (≥ 10 минут), и сколько в минуту при обычной работе (оценка нагрузки на слушатель).

## Часть 2. Операция helper `security.status` (без аргументов)
Ответ `data` (все поля обязательны; нет данных — `null`/пустой список; все списки ограничить 200 элементами):
```json
{
  "fail2ban": {"running": true, "dbpurgeage_s": 2592000,
    "jails": [{"name":"asterisk-iptables","enabled":true,"currently_banned":0,"total_banned":7,"bantime_s":3600,"findtime_s":3600,"maxretry":5}],
    "bans": [{"jail":"asterisk-iptables","ip":"203.0.113.9","since":"2026-11-11T10:19:00+02:00"}],
    "ignoreip": ["127.0.0.1"]},
  "ports": [{"proto":"tcp","bind":"0.0.0.0","port":22,"process":"sshd"}],
  "config_hash": {"extensions":"<sha256>","trunks":"<sha256>","outbound_routes":"<sha256>","pinsets":"<sha256>","pjsip_settings":"<sha256>","ampusers":"<sha256>","sshd":"<sha256>","fail2ban":"<sha256>"},
  "admins": ["compu"],
  "ssh": {"password_auth":"no|yes|restricted","permit_root":"prohibit-password","allow_users":["compu","portalprov","portalami","root@172.18.100.53"]},
  "versions": {"freepbx":"17.0.x","asterisk":"22.x","helper":4,"pending_module_updates":8},
  "backup": {"last_at": null}
}
```
Правила:
- **`config_hash`**: SHA-256 от канонического JSON (ключи по алфавиту, строки в UTF-8) выгрузки из БД `asterisk` **без секретных полей**: `extensions` — список номеров (id, name, outboundcid, max_contacts, настройки PJSIP кроме `secret`/`password`/`auth_password`), `trunks` — id, name, tech, `maxchans`, patterns (без паролей/реквизитов регистрации), `outbound_routes` — маршруты, порядок, шаблоны, транки, PIN-набор (id, **без значений PIN**), `pinsets` — только id, описание и число PIN (не сами значения), `pjsip_settings` — общие настройки PJSIP/SIP Settings без секретов, `ampusers` — только имена и права (без `password_sha1`), `sshd` — вывод `sshd -T` (без ключей), `fail2ban` — конфигурация jail'ов (без путей к секретам). Цель: портал сравнивает с прошлым значением и поднимает «конфигурация изменилась не из портала».
- `ports`: слушающие сокеты (`ss -ltnup`), без командных строк процессов (только имя).
- `admins`: имена из `ampusers` (без прав и хешей).
- `bans`: текущие баны всех jail'ов (`fail2ban-client status <jail>`); `since` — по возможности время бана, иначе `null`.
- `pending_module_updates`: число модулей FreePBX с доступным обновлением (по уже скачанному списку, без выхода в сеть, если это невозможно — `null`).
- Лимит частоты: не чаще 1 вызова в 20 секунд (как у других операций helper'а), ошибка `rate_limited`.
- Права: helper работает от root через sudoers `portalprov` как сейчас; **новые права/пользователей не создавать**.

## Фикстуры и контракт
Сохраните настоящие ответы в `helper-fixtures/`: `security.status.json` (обычное состояние), `security.status.banned.json` (с одним банящимся IP, если появится — иначе поставьте тестовый бан **только если владелец разрешит** в чате; без разрешения не создавать), `err.security.status.rate_limited.json`. В фикстурах секретов нет (проверьте `grep -i -E 'secret|password|BEGIN|token'`). Обновите `README.md` фикстур (число файлов) и приложите **контракт** операции (текст выше, с реальными значениями полей).

## Проверка
`status` (v4, все прежние операции целы), `security.status` под `portalprov` через портал, `pjsip show contacts` — те же регистрации; AMI-туннель портала не прервался (слушатель `servicedesk-pbx` переподключается сам — предупредить владельца о паузе в секунды, когда будет `manager reload`).

## Отчёт
`/root/pbx-security/PBX_REPORT_<дата>_security-feed.md`: что изменено (путь к файлам, до/после AMI), список событий `security` и нагрузка, образец ответа `security.status` (без секретов), хеши файлов helper'а (`sha256`), команды отката, вопросы владельцу. Без секретов и полных номеров телефонов.
