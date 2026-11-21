# Обновления сервера production и удаление TimescaleDB

Подготовлено 2026-11-20 после аварии, описанной в [INCIDENT_2026-11-20_TIMESCALEDB.md](INCIDENT_2026-11-20_TIMESCALEDB.md). **Решение владельца 2026-11-20: сделать всё, кроме внешнего сервиса мониторинга.**

| Часть | Где | Состояние |
|---|---|---|
| Удаление TimescaleDB (раздел 3) | dev | ✅ выполнено 2026-11-20 — репетиция инструкции, см. «Репетиция на dev» |
| Удаление TimescaleDB (раздел 3) | production | ✅ выполнено 2026-11-20 20:00–20:10 (Израиль), отчёт — [PROD_UPDATES_DONE_2026-11-20.md](PROD_UPDATES_DONE_2026-11-20.md) |
| Порядок обновлений (раздел 4) | production | ✅ выполнено 2026-11-20. ⏳ Вернуть основной источник Ubuntu (раздел 4, п. 1 — исправлено); ⏳ ручное окно: 34 пакета и перезагрузка на ядро 6.8.0-151 |
| Остановка `servicedesk-api` за 90 с (раздел 6) | dev | ✅ 2026-11-20 |
| Остановка `servicedesk-api` за 90 с (раздел 6) | production | ⏳ владелец передаёт раздел 6 агенту production |
| `/api/health`, 503 при отказе базы, честные тексты ошибок, «אבחון מערכת», `scripts/ops/post-update-check.sh` (раздел 5) | код | ✅ в `beta`, выйдут со следующим выпуском |
| Внешний монитор | — | ✖ владелец отказался |
| Журнал звонков за время простоя | — | не делается, пока владелец не скажет, что эти звонки нужны |

## 1. Разбор: что на самом деле сломалось

| Фактор | Факт | Вклад в аварию |
|---|---|---|
| Ненужный компонент | Портал не использует TimescaleDB с 2.0.0 (2026-09-26). Тогда RMM удалили вместе с единственной hypertable `rmm_system_metrics`. Расширение осталось в базе `servicedesk` и в `shared_preload_libraries` как остаток. | Основная причина. Без расширения обновление пакета ничего бы не сломало. |
| Пакет без старых библиотек | На production стоит `postgresql-17-timescaledb`, он хранит только текущую версию `.so`. Пакеты на dev (`timescaledb-2-postgresql-16` из репозитория Timescale) хранят все версии, поэтому dev с базой на 2.25.2 и пакетом 2.32.1 не падает. | Объясняет, почему авария не проявилась на dev. |
| Обновление вручную без проверки | «Обновление программ» Ubuntu в 23:57 поставило всё подряд. После установки работу портала никто не проверил. | Запустило аварию. |
| Нет мониторинга | Портал лежал 19 часов, и никто об этом не знал. Исправление заняло одну команду. | Почти весь ущерб. |
| Вводящая в заблуждение ошибка | При ошибке 500 экран входа показывает «שם משתמש או סיסמה שגויים»: `apiErrorText` подставляет текст по умолчанию, когда в ответе нет `detail`. «שכחתי סיסמה» показывает «הבקשה לא נשלחה». | Авария выглядела как проблема с паролем, а не как отказ сервера. |
| Релиз портала | 2.41.0 выкатили 19.11 около 20:56, за 3 часа до обновления пакетов. Миграций в нём не было. | Не причина. |

## 2. Нужно ли обновлять сервер

Да. Портал доступен из интернета через Cloudflare Tunnel и NAT. В пакетах, которые пришли тем же обновлением (ядро, nginx, OpenSSL, cloudflared, Node.js), регулярно закрывают уязвимости. Если не обновлять сервер, риск со временем только растёт.

Варианты, коротко:

- **`apt-mark hold` на TimescaleDB** (предложение агента). Быстро, но лечит симптом. Удержанный пакет легко забыть, а следующее обновление выйдет большим скачком через несколько версий. Нужно, только если TimescaleDB оставить.
- **Вообще не обновлять.** Отказ от исправлений безопасности. Не рекомендуется.
- **Автоматически ставить всё.** Риск такой же аварии, а без мониторинга её снова никто не заметит.
- **Рекомендация.** Убрать TimescaleDB (раздел 3). Исправления безопасности Ubuntu ставить автоматически. Остальное ставить вручную раз в месяц по чек-листу (раздел 4). Добавить внешний мониторинг (раздел 5).

## 3. Инструкция для агента production: удалить TimescaleDB

Выполнять только после «делать» от владельца. АТС не трогать. Секреты не выводить. Если любая проверка дала неожиданный результат, остановиться, вернуть то, что уже было изменено, и прислать отчёт.

1. **Проверки, только чтение.**
   - `pg_lsclusters`: все кластеры и порты.
   - В каждом кластере выполнить `sudo -u postgres psql -p <порт> -XAtc "SHOW shared_preload_libraries"`.
   - В каждой базе каждого кластера выполнить `SELECT extname, extversion FROM pg_extension WHERE extname LIKE 'timescale%'`.
   - В базе `servicedesk` все три запроса должны вернуть `0`:
     - `SELECT count(*) FROM timescaledb_information.hypertables`;
     - `SELECT count(*) FROM timescaledb_information.continuous_aggregates`;
     - `SELECT count(*) FROM pg_depend d JOIN pg_extension x ON d.refobjid = x.oid WHERE x.extname = 'timescaledb' AND d.deptype = 'n'`.
   - `dpkg -l | grep -i timescale` и `grep -ril timescale /etc/apt/sources.list /etc/apt/sources.list.d/`.
   - Если в базе есть данные TimescaleDB (хоть один ответ не `0`), остановиться и прислать отчёт.

2. **Бэкап.** Теперь `pg_dump` работает.
   - `sudo -u postgres pg_dump -Fc -d servicedesk -f /var/lib/postgresql/backup-<дата>-pre-drop-timescaledb.dump`.
   - Проверить: `pg_restore -l <файл> | wc -l` — больше 0, без ошибок.

3. **Остановить службы портала.**
   - `systemctl stop servicedesk-api servicedesk-worker servicedesk-beat servicedesk-voice servicedesk-pbx`.

4. **Удалить расширение.**
   - `sudo -u postgres psql -X -d servicedesk -c "DROP EXTENSION timescaledb;"`. Без `CASCADE`.
   - Если ответ — ошибка о зависимых объектах, остановиться: запустить службы обратно и прислать отчёт.
   - Повторить в каждой другой базе, где на шаге 1 нашлось расширение.

5. **Убрать предзагрузку во всех кластерах, где она есть.**
   - В `/etc/postgresql/<ver>/main/postgresql.conf` убрать из `shared_preload_libraries` только `timescaledb`, остальные значения сохранить.
   - Закомментировать строки `timescaledb.*`.
   - Проверить `postgresql.auto.conf` и `conf.d/`.
   - Сохранить копию файла рядом: `postgresql.conf.bak-<дата>`.
   - `systemctl restart postgresql@<ver>-main`, затем `pg_lsclusters`: всё `online`.

6. **Проверить.**
   - `SHOW shared_preload_libraries` без `timescaledb`.
   - В `pg_extension` нет `timescaledb`.
   - Журнал PostgreSQL без ошибок.

7. **Запустить службы портала.**
   - `systemctl start` тех же пяти служб.
   - `POST /api/auth/token` с несуществующим пользователем возвращает 401.
   - Журналы api / worker без ошибок.
   - AMI переподключился.

8. **Удалить пакеты.** Только после шагов 5–6 во всех кластерах: если предзагрузка осталась хоть в одном кластере, после удаления пакета он не запустится.
   - `apt-get purge` пакетов TimescaleDB из шага 1, например `postgresql-17-timescaledb postgresql-16-timescaledb`.
   - Перед подтверждением проверить список удаляемого: в нём не должно быть `postgresql-<ver>` и других пакетов.
   - Удалить репозиторий Timescale, если он подключён.

9. **Проверка «как после перезагрузки».**
   - Ещё раз `systemctl restart postgresql`, затем службы портала.
   - Повторить проверки шага 7. Так сбой при запуске выявится сейчас, а не при следующей перезагрузке ночью.

10. **Отчёт.** Что выполнено, вывод проверок, путь бэкапа, удалённые пакеты.

**Репетиция на dev (2026-11-20).** Все шаги прошли без отклонений.
- `pg_dump` выдаёт предупреждения `circular foreign-key constraints … hypertable / chunk / continuous_agg`. Это внутренние таблицы TimescaleDB, бэкап не портят.
- При перезапуске PostgreSQL в журнале появляется строка «terminating background worker "TimescaleDB Background Worker Launcher" due to administrator command». Это нормально.
- Предзагрузку убрали и в выключенном кластере (на dev — 19). Иначе он не запустится, когда его включат.
- Кроме `sources.list.d/timescaledb.list`, остаётся ключ `/usr/share/keyrings/timescaledb-archive-keyring.gpg`. Его тоже убрать (на dev оба файла перенесены в `/root/apt-sources-removed/`).
- Бэкап на dev: `/var/lib/postgresql/backup-2026-11-20-pre-drop-timescaledb.dump`.
- Проверка в конце: `sudo bash scripts/ops/post-update-check.sh` (появится на production с ближайшим выпуском, см. раздел 5).

**Откат.**
- До шага 8: `CREATE EXTENSION timescaledb;` и вернуть `shared_preload_libraries` из `.bak`.
- После шага 8: сначала установить пакет обратно.
- Данные портала от этого не зависят: TimescaleDB не хранит ни одной таблицы портала.

## 4. Инструкция для агента production: порядок обновлений сервера

Выполнять после раздела 3. Только конфигурация обновлений, сами пакеты не ставить.

1. **Автоматически ставить только исправления безопасности Ubuntu.**
   - `apt-get install unattended-upgrades` (обычно уже стоит).
   - В `/etc/apt/apt.conf.d/50unattended-upgrades` в `Unattended-Upgrade::Allowed-Origins` оставить `"${distro_id}:${distro_codename}"`, `"${distro_id}:${distro_codename}-security"`, `"${distro_id}ESMApps:${distro_codename}-apps-security"` и `"${distro_id}ESM:${distro_codename}-infra-security"`. Строку `-updates` закомментировать.
   - **`"${distro_id}:${distro_codename}"` не убирать.** Это исходный выпуск Ubuntu, после выхода он не меняется. Новых версий он не приносит, только зависимости, которые иногда нужны исправлению безопасности. Без него такое исправление не встанет автоматически. Так настроено в Ubuntu по умолчанию. Первая версия этой инструкции требовала его убрать — это была ошибка, на production 2026-11-20 его убрали по ней.
   - Там же: `Unattended-Upgrade::Automatic-Reboot "false";`.
   - `/etc/apt/apt.conf.d/20auto-upgrades`: `APT::Periodic::Update-Package-Lists "1";` и `APT::Periodic::Unattended-Upgrade "1";`.
   - Сторонние репозитории (PGDG, nginx, cloudflared, NodeSource) в разрешённые источники не входят и автоматически не обновляются.
   - Проверка: `unattended-upgrade --dry-run --debug 2>&1 | grep -iE "allowed origins|packages that will be upgraded"`. В источниках `a=noble`, `a=noble-security` и два ESM, без `-updates`.
   - Сохранить копии изменённых файлов с суффиксом `.bak-<дата>`.
2. **Убрать графические напоминания об обновлениях.** На production «Установить» больше не нажимают.
   - Для пользователей рабочего стола на сервере скопировать `/etc/xdg/autostart/update-notifier.desktop` в `~/.config/autostart/` и дописать строку `Hidden=true`.
   - Если стоит GNOME Software: `gsettings set org.gnome.software download-updates false` от имени этого пользователя.
   - Ничего не удалять. Прислать, что сделано.
3. **Ручное обновление — раз в месяц и при срочных уязвимостях.** Днём в рабочий день, не ночью и не перед выходными. Делает один назначенный человек или агент production по его просьбе.
   1. `sudo -u postgres pg_dump -Fc -d servicedesk -f /var/lib/postgresql/backup-<дата>.dump`.
   2. `apt list --upgradable` — прочитать список. Отдельно отметить `postgresql*`, `nginx`, `cloudflared`, `nodejs` и любые расширения PostgreSQL.
   3. `apt-get upgrade`, затем перезагрузка, если есть `/var/run/reboot-required`.
   4. Через 2 минуты: `sudo bash /opt/servicedesk/scripts/ops/post-update-check.sh`. `RESULT: OK` — готово. Строка `FAIL` — разобраться сразу.
   - Минорные версии PostgreSQL обновлялись без проблем, их ставить вместе с остальным.
4. **Отчёт.** Изменённые файлы, вывод `--dry-run`, результат `post-update-check.sh`.

## 5. Изменения в портале (сделано на `beta` 2026-11-20)

1. **`GET /api/health` без входа** (`routers/health.py`, `services/health.py`).
   - Проверяет базу (`SELECT 1`), Redis и пульс `portal_heartbeat`: beat ставит его каждую минуту, worker выполняет и пишет время в Redis.
   - Ответ `200 {"status":"ok"}` или `503 {"status":"fail","failed":["db"|"redis"|"worker"]}`. Без версий и текста ошибок, `Cache-Control: no-store`, не больше 30 запросов в минуту.
   - Через Cloudflare Tunnel адрес закрыт Access, как и весь `/api`.
2. **Ошибка, которую не обработал ни один endpoint** (`main._unhandled_error`).
   - Если база недоступна — `503` с текстом «השרת אינו זמין כרגע: אין חיבור למסד הנתונים. פנו למנהל המערכת».
   - Иначе — `500` «שגיאת שרת. נסו שוב, ואם זה חוזר — פנו למנהל המערכת».
   - Состояние базы проверяется одним подключением и кэшируется на 10 секунд. Ошибка по-прежнему пишется в журнал API, клиенту она не отправляется.
3. **Фронтенд** (`apiErrorText`).
   - Нет ответа от сервера — «אין תקשורת עם שרת הפורטל…».
   - 5xx без пояснения (например, nginx 502) — «שגיאת שרת…» вместо текста действия.
   - Экран входа пишет «שם משתמש או סיסמה שגויים» только на 401. Раньше на 401 приходил английский текст API, а на 500 — этот иврит.
4. **«אבחון מערכת»**: строка «תוספים» в карточке базы. Предупреждение, если установлено расширение, которого нет в `diagnostics.USED_EXTENSIONS` (сейчас только `plpgsql`).
5. **`scripts/ops/post-update-check.sh`** — проверка после обновления или перезагрузки, только чтение. Что проверяет:
   - кластеры PostgreSQL и предзагрузка;
   - лишние расширения;
   - ошибки в журнале PostgreSQL за 30 минут (штатные сообщения перезапуска не считаются);
   - службы портала;
   - `/api/health`;
   - нужна ли перезагрузка, удержанные пакеты.

   Код выхода 0 или 1.
6. **Внешний монитор не подключён** (решение владельца). Значит, о падении портала по-прежнему никто не узнает автоматически. `/api/health` готов, если решение изменится.
7. **Журнал звонков за 19.11 23:58 – 20.11 18:56** не восстановлен. Пути дозагрузки в портале нет.

## 6. Инструкция для агента production: остановка `servicedesk-api` за 90 секунд

**Что происходит** (отчёт агента 2026-11-20).
- `servicedesk-api` не останавливается за 90 с, и systemd убивает его через SIGKILL. С 19.11 так было 5 раз.
- Каждый деплой и каждый перезапуск API из-за этого длится на полторы минуты дольше.

**Почему.**
- Открытая страница «טלפוניה» держит поток живых событий (SSE, `GET /api/telephony/events`).
- При остановке uvicorn ждёт закрытия всех соединений, и ограничения по времени у него по умолчанию нет.
- Проверено на dev 2026-11-20: с открытым потоком без ограничения uvicorn не останавливается и за 20 с. С `UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN=3` он останавливается за 4 с.
- Браузер переподключается к потоку сам, поэтому обрыв его при остановке безвреден.

**Шаги.** Только служба API, без изменения строки запуска.
1. `systemctl cat servicedesk-api` — посмотреть, как служба запускается. Если `ExecStart` запускает не `uvicorn …` (например, gunicorn), остановиться и прислать вывод.
2. Создать `/etc/systemd/system/servicedesk-api.service.d/graceful-stop.conf`:
   ```
   [Service]
   Environment=UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN=10
   TimeoutStopSec=30
   ```
3. `systemctl daemon-reload`, затем `systemctl show servicedesk-api -p Environment -p TimeoutStopUSec`. Должна быть переменная и `30s`.
4. Открыть в браузере портал, страницу «טלפוניה». Затем `time systemctl restart servicedesk-api` — остановка должна занять не больше ~10 с, без `stop-sigterm timed out` в `journalctl -u servicedesk-api`.
5. Через 2 минуты: `sudo bash /opt/servicedesk/scripts/ops/post-update-check.sh` → `RESULT: OK`.
6. Отчёт: вывод шагов 3–5.

На dev то же сделано 2026-11-20 (`/etc/systemd/system/servicedesk-api.service.d/graceful-stop.conf`).

**Заодно — раздел 4, п. 1:** вернуть строку `"${distro_id}:${distro_codename}";` в `Unattended-Upgrade::Allowed-Origins` файла `/etc/apt/apt.conf.d/50unattended-upgrades` и повторить проверку `--dry-run`.
