<!-- Copy of the production agent's report, received 2026-11-20 in /root/קומפיוסנטר/Files/portal-incident-2026-11-20/ (sha256 269796f0…). Unchanged below. Follow-up: docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md, sections 4 and 6. -->

# Выполнено: docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md, разделы 3 и 4 (production)

Production 172.18.100.53, портал 2.42.0, 2026-11-20 20:00–20:10 (Израиль). Выполнено по команде владельца «выполни docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md». АТС не затрагивалась.

## Раздел 3 — удаление TimescaleDB

| Шаг | Результат |
|---|---|
| 1. Проверки | Кластеры: 17/main :5432 online, 16/main :5433 down (start.conf manual). `shared_preload_libraries = 'timescaledb'` в обоих. Расширение только в `servicedesk` (2.32.0). hypertables / continuous_aggregates / зависимые объекты = 0 / 0 / 0. Пакеты: `postgresql-16-timescaledb`, `postgresql-17-timescaledb` 2.32.0 (из PGDG). Отдельного репозитория и ключа Timescale нет. `conf.d/` пустой. В `postgresql.auto.conf` предзагрузки нет. |
| 2. Бэкап | `/var/lib/postgresql/backup-2026-11-20-pre-drop-timescaledb.dump`: 169 МБ, права 0600, `pg_restore -l` дал 1173 записи без ошибок. |
| 3. Остановка служб | Пять служб остановлены. `servicedesk-api` не уложился в 90 с SIGTERM и был остановлен через SIGKILL (см. «Замечания»). |
| 4. DROP EXTENSION | `DROP EXTENSION timescaledb;` без CASCADE прошёл без ошибок. |
| 5. Предзагрузка | В `/etc/postgresql/{16,17}/main/postgresql.conf` строка 752 закомментирована. Копии лежат рядом: `postgresql.conf.bak-2026-11-20`. Других значений в строке не было. Строк `timescaledb.*` нет. |
| 6. Проверка | `SHOW shared_preload_libraries` пустой. В `pg_extension` нет timescale. После перезапуска журнал PostgreSQL чистый. |
| 7. Запуск служб | Все 5 active. `POST /api/auth/token` с несуществующим пользователем вернул 401. В журналах служб ошибок нет. AMI-туннель (portalami) переподключился. |
| 8. Пакеты | Выполнен `apt-get purge postgresql-17-timescaledb postgresql-16-timescaledb`. Пробный прогон показал ровно эти 2 пакета. В `dpkg -l` timescale больше нет. `autoremove` не запускался (он предлагает `libfwupd2`, `libllvm17t64`, к TimescaleDB они не относятся). |
| 9. «Как после перезагрузки» | Выполнены `systemctl restart postgresql`, затем запуск служб: все active, 401 на вход, журнал PostgreSQL чистый, ошибок в службах нет. |

`post-update-check.sh` (уже есть в 2.42.0) выдал FAIL в одной строке: `18:00:00 UTC ERROR: functionality not supported under the current "apache" license`. Эта строка появилась до DROP (DROP был в 18:01 UTC). Её источник — собственная ежечасная задача TimescaleDB «Job History Log Retention Policy [3]», она падала так 22 раза. Вместе с расширением задачи больше нет. Строка выходит из 30-минутного окна скрипта в 18:31 UTC. Всё остальное в выводе OK: кластеры, службы, nginx, redis, cloudflared, `GET /api/health 200`.

**Откат** (если понадобится): установить пакет обратно, вернуть `postgresql.conf` из `.bak-2026-11-20`, перезапустить PostgreSQL, выполнить `CREATE EXTENSION timescaledb;`. Данные портала от TimescaleDB не зависят.

## Раздел 4 — порядок обновлений

| Что | Результат |
|---|---|
| `unattended-upgrades` | Уже установлен (2.9.1). |
| `50unattended-upgrades` | Копия `50unattended-upgrades.bak-2026-11-20`. Закомментирован основной источник `"${distro_id}:${distro_codename}"`. `-updates` / `-proposed` / `-backports` уже были закомментированы. Добавлено `Unattended-Upgrade::Automatic-Reboot "false";`. |
| `20auto-upgrades` | Уже соответствовал инструкции (`Update-Package-Lists "1"`, `Unattended-Upgrade "1"`), не менялся. |
| Проверка `--dry-run` | `Allowed origins are: o=Ubuntu,a=noble-security, o=UbuntuESMApps,a=noble-apps-security, o=UbuntuESM,a=noble-infra-security`. Ближайший автоматический запуск поставит: `nginx nginx-common openjdk-8-jre openjdk-8-jre-headless python3-jwt` (это исправления безопасности). |
| Напоминания | Для пользователя `compu` (единственная сессия рабочего стола) создан `~/.config/autostart/update-notifier.desktop` с `Hidden=true`. GNOME Software не установлен. Ничего не удалено. |

## Замечания

- **Сторонние репозитории** (`pgdg`, `cloudflared`, `nodesource`, `google-chrome`, `antigravity`) в автоматические обновления не входят и обновляются только вручную по разделу 4.3.
- **Ubuntu оставляет основной источник релиза** в Allowed-Origins: изредка исправлению безопасности нужна новая зависимость оттуда. После того как его убрали, такое исправление не встанет автоматически. Оно появится при ручном ежемесячном обновлении.
- **Ждут ручного обновления:** 34 пакета. Нужна перезагрузка, она уже ждёт: новое ядро `linux-image-6.8.0-151`.
- **Для DEV.** `servicedesk-api` не останавливается за 90 с (`stop-sigterm timed out`, затем SIGKILL). С 19.11 так было 5 раз. Скорее всего, uvicorn ждёт открытые соединения (websocket / long-poll). Остановка ради этого занимает 1,5 минуты. Стоит задать `--timeout-graceful-shutdown` или `TimeoutStopSec`.
- **Документ в репозитории** (`docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md`, таблица состояния) не правился: production-репозиторий перезаписывается деплоем. Обновить статус разделов 3 и 4 на «✅ выполнено 2026-11-20» нужно в `beta`.
