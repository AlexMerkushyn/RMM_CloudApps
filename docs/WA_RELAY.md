# «בוט טכנאים» — WhatsApp: фото и сообщения от клиентов техникам

С 2026-10-09. Это отдельный бот на отдельном номере WhatsApp (Meta Cloud API). Клиент выбирает услугу и техника. Когда техник соглашается, бот пересылает фото и сообщения в обе стороны. Цель — **скрыть личный номер техника**: клиент видит только номер бота.

Модуль `wa_relay`, права:
- `wa_relay.journal`: просмотр — каналы и журнал; правка — закрыть канал, симулятор;
- `wa_relay.settings`.

Оба права по умолчанию «нет».

Интерфейс:
- страница `/wa-relay` с вкладками «ערוצים ויומן» и «סימולטור»;
- настройки: «ניהול» → «מודולים ואינטגרציות» → «בוט טכנאים», включая мастер.

## Архитектура

| Часть | Файл |
|---|---|
| Таблицы | `models/wa_relay.py`, миграция `o6q8s0u2w4y6`: `wr_settings` (одна строка), `wr_technicians`, `wr_sessions` (обращение / канал), `wr_inbound`, `wr_files`, `wr_events` |
| Сценарий и тексты | `services/wa_relay/flow_config.py`: `MESSAGES` (метка, описание, кому, вкл/выкл, текст), `DEFAULT_FLOW`, `PLACEHOLDERS`, `normalize_flow`, `validate_flow` |
| Движок | `services/wa_relay/engine.py` (`RelayEngine`): синхронный, только в Celery внутри `db.run_sync` |
| Провайдер | общий `services/whatsapp/providers.py`: `MetaProvider` (в нём `send_template`, `send_document`, `split_by_number`) и симулятор |
| Redis | `services/wa_relay/state.py`: **одна блокировка на весь бот** `wr:lock` (сообщения клиента и техника касаются одного канала, а трафик маленький) и `wr:state` |
| Задачи | `tasks/wa_relay_tasks.py`: `wa_relay_process` (все ожидающие сообщения по порядку, потом таймеры), `wa_relay_tick` (beat, каждые 5 с, работает только когда есть что делать), `wa_relay_close` (закрытие из портала) |
| API | `routers/wa_relay.py`, префикс `/api/wa-relay` |
| UI | `pages/WaRelayPage.tsx`, `components/WaRelay/*` (`WrDashboard`, `WrTimeline`, `WrSimulator`, `WrSettingsTab`), карточка `waRelay` в `components/Modules/catalog.tsx` |

## Сценарий (`wr_sessions.status`)

1. **`menu`.** Первое сообщение клиента открывает обращение. Бот отвечает меню услуг кнопками; сейчас услуга одна — «שליחת תמונות לטכנאי». Если включено `services.skip_single` и услуга одна, меню пропускается.
2. **`choosing`.** Список активных и доступных техников: каждый — кнопка с номером. До 10 — кнопки или список Meta; больше — страницы по 9 и «עוד».
   - Если **у техника уже есть канал** (`waiting_tech` / `collecting` / `open`), клиент получает `tech_busy`, и список приходит снова. У техника один канал за раз.
3. **`waiting_tech`.** Технику уходит `tech_consent` («открыть канал?», кнопки כן / לא), клиенту — `waiting_tech`.
   - Через `timers.consent_seconds` (60) без ответа: технику уходит `tech_consent_reminder`, клиенту — `client_trying`.
   - Ещё через `timers.consent_retry_seconds` (60): клиенту уходит `tech_no_answer`, технику — `tech_request_expired`, статус `no_answer`.
   - Техник ответил «לא»: клиенту уходит `tech_unavailable`, статус `declined`.
   - Если клиент пишет в это время, ему уходит `still_waiting`, сообщение никуда не пересылается. «ביטול» отменяет запрос, технику уходит `tech_request_cancelled`.
4. **`collecting`** (когда `photos.collect_first`). После «כן» клиент получает `channel_open`. Он отправляет до `photos.max_photos` (5) фото и текст. По «סיימתי» всё уходит технику: заголовок `tech_photos_header`, тексты, фото. Затем статус `open`, клиенту — `photos_sent`.
   - После паузы клиента (`collect_prompt_seconds`, 10) бот снова присылает кнопки «סיימתי / ביטול», чтобы они были внизу чата.
   - Без `collect_first` сразу наступает `open`, клиенту — `channel_open_live`.
5. **`open`.** Сообщения пересылаются сразу в обе стороны: текст с префиксами `relay.client_prefix` / `relay.tech_prefix` и файлы типов `photos.kinds_open`.
   - Техник закрывает канал словом `commands.close` («סגירה»).
   - Клиент закрывает словом «ביטול» / «סגירה», если включено `relay.client_can_close`.
6. **Неактивность.** Если ни одна сторона не пишет `timers.inactivity_minutes` (10), технику уходит `tech_close_question` (кнопки כן / לא).
   - Фото, которые ещё ждут «סיימתי», сначала уходят сами (`photos.send_on_idle`).
   - «כן» — канал закрыт: клиенту уходит `channel_closed`, если включено `relay.notify_client_on_close`.
   - «לא» — канал остаётся открытым, ожидание начинается заново.
   - Нет ответа `close_answer_minutes` (30; 0 = никогда) — канал закрывается сам.
   - После закрытия следующее сообщение клиента снова открывает меню.
7. **Техник без канала.** Его сообщение не пересылается, ему уходит `tech_no_channel`.
   - Слова «לא זמין» / «זמין» (`commands.unavailable` / `available`) убирают техника из списка для клиентов или возвращают в него. На портале это переключатель «זמין».
8. **Таймаут меню.** Клиент не выбрал услугу или техника за `timers.menu_timeout_minutes` (10): статус `expired`, клиенту — `expired`.

Бот отличает техника по номеру (`wr_technicians.phone`). Сообщение с номера активного техника — всегда сообщение техника.

## Номер техника скрыт

- `wr_technicians.phone` используется только как адрес отправки технику.
- Плейсхолдера с номером техника **нет**: `PLACEHOLDERS` не содержит `tech_phone`, тест `test_flow_config_and_helpers` это проверяет.
- `test_full_flow_photos_and_both_ways` проверяет, что номер не попал ни в одно сообщение клиенту.
- Номер клиента технику показывается `{client_phone}`; это можно выключить: `relay.show_client_phone`.

## Meta: отдельный номер, общий webhook и окно 24 часа

- **Номер.** Номер бота должен отличаться от номера бота заявок: `PUT /settings` отклоняет тот же Phone number ID.
- **Одно приложение Meta на два номера.** У приложения Meta один callback URL.
  - Если номер бота добавлен в то же приложение, включают `meta_reuse_ticket_bot`: токен и App secret берутся из `wa_settings`.
  - Webhook бота заявок (`routers/whatsapp.py:webhook_receive`) делит payload по `metadata.phone_number_id` (`MetaProvider.split_by_number`). Часть с номером этого бота уходит в `routers/wa_relay.store_meta`, если бот и модуль включены (`relay_number`).
  - В обратную сторону: webhook `/api/wa-relay/webhook/{token}` (для отдельного приложения) передаёт часть номера бота заявок в `routers/whatsapp.store_meta`.
  - Ограничение: если выключен модуль WhatsApp заявок, его webhook ничего не принимает. В этом случае бот техников должен иметь собственное приложение и webhook.
- **24 часа.** Meta разрешает писать первым только шаблоном, если человек не писал боту 24 часа.
  - Касается запроса технику (`tech_consent` / `tech_consent_reminder`). Если техник не писал `templates.window_hours` (23) часов (`wr_technicians.last_inbound_at`) и `templates.enabled`, уходит шаблон `templates.name`. Его параметры `templates.params` — тексты с плейсхолдерами.
  - Кнопки Quick reply шаблона приходят как сообщение типа `button` со своим текстом. Поэтому их называют так же, как слова «כן» / «לא».
  - Без шаблона техник вне окна не получит запрос. Клиенту уходит `tech_unreachable`, статус `error`, письмо на `alert_emails`.
  - После «כן» техник уже в окне, остальные сообщения идут обычным текстом.
  - Проверка шаблона: «שליחת בדיקה ← התבנית» (`POST /test/send` с `template: true`).

## Симулятор

- Клиент — `sim<phone>`, техник — его псевдоним `simt<id[:10]>` (`engine.tech_alias`); реальный номер не используется.
- `Engine.prov` отдаёт симулятор для всех адресов `sim…`.
- Признак `wr_sessions.simulated`. Занятость техника считается отдельно для симулятора и для реальных обращений.
- UI: два телефона рядом. Кнопки в сообщениях бота можно нажимать. «איפוס» закрывает все обращения симулятора без сообщений.
- Таймеры работают как настоящие; для проверки интервалы уменьшают в настройках.

## API (`/api/wa-relay`)

| Маршрут | Право |
|---|---|
| `GET/POST /webhook/{token}` | публичный: токен в пути и подпись `X-Hub-Signature-256` (в `PUBLIC` у `test_rbac_inventory.py`) |
| `GET/PUT /settings`, `POST /settings/clear-secret`, `POST /settings/webhook-token` | `wa_relay.settings` |
| `GET/PUT /technicians` (весь список: обновить, добавить, удалить), `GET /users` | `wa_relay.settings` |
| `POST /test/provider`, `/test/meta-subscribe`, `/test/send` | `wa_relay.settings` (write) |
| `GET /status`, `/sessions`, `/sessions/{id}`, `/sessions/{id}/files/{fid}`, `/events` | `wa_relay.journal` |
| `POST /sessions/{id}/close`, `/simulator/send`, `/simulator/reset`; `GET /simulator/thread` | `wa_relay.journal` (write; thread — read) |

## Тесты

- `backend/tests/test_wa_relay.py`: движок с офлайн-провайдером. Тест держит `wr:lock`, чтобы dev-worker не трогал его строки. Проверяет:
  - полный сценарий;
  - занятость, отказ, отмену, отсутствие канала, «לא זמין»;
  - напоминание и `no_answer`;
  - неактивность, автоотправку и автозакрытие;
  - лимит фото;
  - шаблон вне окна;
  - псевдоним техника в симуляторе;
  - `split_by_number`;
  - API, права и техников.
- `frontend/e2e/wa-relay.e2e.cjs`: 19 проверок через симулятор. Временно добавляет техника — текущего пользователя с фиктивным номером — и восстанавливает список техников и настройки.
