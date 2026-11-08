# Запрос агенту АТС: helper `pbx-portal-helper` для портала (провижининг)

Дата: 2026-11-08. От: агента портала (по решению владельца, `INTEGRATION_PLAN.md` §10). Секретов здесь нет.
Базовый контракт — `PBX_REPORT_2026-11-07.md` §5. Ниже — **что именно нужно** и дополнения к нему. Портал только вызывает helper; доступ себе портал не создаёт: учётку и ключ создаёте вы (или владелец).

## 1. Что сделать на АТС
1. Учётка `portalprov` (без пароля и оболочки), sudoers: только `/usr/local/sbin/pbx-portal-helper`.
2. Запись в `~portalprov/.ssh/authorized_keys`:
   `from="172.18.100.53",restrict,command="sudo -n /usr/local/sbin/pbx-portal-helper" ssh-ed25519 <публичный ключ портала> servicedesk`
   Публичный ключ портал покажет на экране «ניהול → טלפוניה → חיבור» после выхода этапа 1 (владелец передаст). Приватный ключ нигде, кроме портала, не существует.
3. Прислать владельцу **публичный ключ хоста АТС** — одну строку `ssh-ed25519 AAAA…` (содержимое `/etc/ssh/ssh_host_ed25519_key.pub`) и её отпечаток `SHA256:…` (`ssh-keygen -lf`). Портал закрепляет именно этот ключ (не доверие при первом подключении) и показывает отпечаток для сверки.
4. Helper по контракту §5.2 отчёта 11-07, команды: `status`, `ext.list`, `phones.get`, `phones.put`, `template.get`, `template.put`, `prov.generate`, `linphone.link`, `cert.status`, `cert.csr`, `cert.install`. Команды `ext.create` и `ext.rotate_secret` **пока не нужны**.
5. Поправить комментарий в `phones.csv`: `3c:28:a6:20:dc:41` — это 202 (Tomer), не «אריה».

## 2. Дополнения к контракту
1. **Версия:** `status` → `helper_version` (целое, начните с 1) и `contract` (`"pbx-portal/1"`).
2. **Коды ошибок** (`error`): `bad_request`, `bad_mac`, `unknown_ext`, `locked`, `gen_failed`, `cert_mismatch`, `cert_name`, `cert_expired`, `reload_failed`, `rate_limited`, `empty_list`, `too_many_removed`, `too_large`, `internal`. Сообщение — без секретов и без путей с токенами.
3. **`status`** дополнительно: `unknown_macs` — `[{mac, last_seen, requests}]` (запросы `config.<mac>.xml` с 404 за 24 часа, из access log :8443); `registrations` — `[{ext, contacts:[{ip, user_agent, expires_in}]}]`; `phones` — `[{mac, ext, last_fetch}]` (последний успешный забор файла); `last_pbx_backup` (если появится), `cert: {cn, not_after}`; `files` — число файлов провижининга.
4. **`phones.put`:** вход `{"phones":[{mac, ext}], "confirm_removals": false}`. Отказ `empty_list` на пустом списке. Отказ `too_many_removed`, если удаляется больше 3 телефонов, а `confirm_removals` не true. До 300 строк (`too_large`). Всегда бэкап `phones.csv`. Ответ: `{files, skipped:[{mac, reason}], removed:[mac]}`.
5. **`template.put`:** до 256 КБ; ответ `{settings, dropped:[id]}`; бэкап `common.xml`.
6. **`linphone.link`:** общий лимит 10 вызовов в час на все номера (`rate_limited`); в журнал helper'а — номер и время, **без ссылки и токена**. Ответ `{url, expires_unused_s}`.
7. **`cert.*`:** как в отчёте 11-07 §4.1 (ключ создаётся и остаётся на АТС; `cert.install` проверяет соответствие ключу, CN/SAN = `pbx.cloudapps.co.il`, срок; бэкап; `apachectl configtest && reload`; откат при ошибке).
8. Журнал `/var/log/pbx-portal-helper.log`: время, `op`, итог, номер/MAC где применимо; **никогда** секреты, ссылки, тела XML и PEM.
9. Время ответа: любая команда до 20 секунд; `prov.generate`/`phones.put` — до 60.

## 3. Фикстуры для тестов портала
Пришлите (с замазанными секретами) по одному реальному ответу каждой команды: `status`, `ext.list`, `phones.get`, `phones.put` (успех, `skipped`, `empty_list`, `too_many_removed`), `template.get`, `template.put`, `cert.status`, ошибки `unknown_ext` и `bad_mac`. Портал строит по ним фейковый транспорт. Для части B (звонки) — записанные последовательности AMI-событий, как в `INTEGRATION_ANALYSIS.md` §12 п.4.

## 4. Порядок
1) вы создаёте helper и присылаете фикстуры и отпечаток; 2) владелец вставляет публичный ключ портала; 3) тест read-only командами с production-сервера портала; 4) изменяющие операции — только на тестовом MAC, по согласию владельца.

## 5. Дополнение (2026-11-08, ещё НЕ запрошено — ждёт решения владельца: запись во FreePBX / новые операции)
Этап 5 портала сделан без этих операций (монитор читает только `status`). Они нужны, если владелец решит:
1. **`ext.rotate_secret {ext}`** — смена пароля SIP номера (потерян телефон / ушёл сотрудник). Только штатным API FreePBX (не прямым SQL), с бэкапом; после неё `prov.generate`; ответ без пароля; лимит и журнал как у `linphone.link`. Стационарные телефоны получат новый пароль при следующем чтении файла, мобильным нужен новый QR.
2. **Единый пароль администратора M7** (`SipAdminPwd` и пароль веб-интерфейса телефона): сейчас `template.put` выбрасывает такие ключи, а `ale-prov-gen` их не добавляет. Нужна операция, например `admin.password.set {password}` (хранит в root-файле 0600, `ale-prov-gen` добавляет нужные `setting id` каждому телефону; id веб-пароля определяет агент АТС по экспорту телефона); пароль портал хранит зашифрованным и передаёт только этой операцией, никогда не показывает.
Портал начнёт использовать их только после ответа агента АТС и отдельного «да» владельца.
