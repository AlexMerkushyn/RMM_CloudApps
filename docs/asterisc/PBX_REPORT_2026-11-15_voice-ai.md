# Отчёт агента АТС: подключение «עוזר קולי», 15.11.2026

Задание: `docs/asterisc/PROMPT_PBX_AGENT_VOICE_AI.md`. Владелец открыл порты на FortiGate и написал «проверь… если работает то доделай все настройки» (15.11, ~14:45). Изменения внесены в 14:48:05, при 0 активных звонков. Автооткат не понадобился. Токена в отчёте нет.

## Связь
- **До правила FortiGate (14:38–14:42).** С АТС не проходили TCP 9093, 9092, 443 и ping до 172.18.100.53. tcpdump на портале показал 0 пакетов: их отбрасывал шлюз 176.88.15.254.
- **После правила (14:46).** `curl http://172.18.100.53:9093/health` → `ok` (HTTP 200); TCP 9092 открыт.
- **Отказов в журнале `servicedesk-voice` нет.** АТС приходит со своим адресом 176.88.15.10, без NAT, и в «כתובות המרכזייה» нужен именно он.

## Модули Asterisk
`app_audiosocket`, `chan_audiosocket`, `res_audiosocket`, `func_curl`, `res_curl` — Running. У `CURLOPT` есть `httpheader`, поэтому токен передаётся заголовком `X-Voice-Token`, как в тексте портала.

## Что было → что стало
| Где | Было | Стало (запасной путь `VAI_BACK` = прежняя цель) |
|---|---|---|
| Ring Group 601 «All-Technic-Extension», failover | `ext-miscdests,1,1` (Misc «Shidurit») | `customdests,dest-2,1` «Voice AI (day)» → `compu-voice-ai,day,1`; back `ext-miscdests,1,1` |
| Time Condition «Main-Office-Hours», нерабочее время | `app-announcement-1,s,1` («We_are_closed» → Шидурит) | `customdests,dest-3,1` «Voice AI (night)» → `compu-voice-ai,night,1`; back `app-announcement-1,s,1` |
| Праздник: `[custom-holiday-check]` в `extensions_custom.conf` | `Goto(app-announcement-1,s,1)` | `Goto(compu-voice-ai,holiday,1)`; back `app-announcement-1,s,1` |
| `extensions_custom.conf` | — | дописан контекст `[compu-voice-ai]` — точно текст портала с тремя целями `VAI_BACK` (копия: `/root/pbx-voice-ai/compu-voice-ai.conf`) |
| `globals_custom.conf` | пустой | `VAI_TOKEN` — токен установлен, 32 символа, последние 4 — `…` (видны в портале). Права `asterisk:asterisk 640`: строже, чем 664 у остальных `*_custom.conf`, потому что это секрет |
| Custom Destinations (`kvstore_FreePBX_modules_Customappsreg`) | `dest-1` «Smart Return Logic» | + `dest-2` «Voice AI (day)», `dest-3` «Voice AI (night)», `dest-4` «Voice AI (holiday)». Return = No (`destret` 0). `dest-1` не тронут |

Не менялись: транки, номера, Smart Return, исходящие маршруты, helper, fail2ban, блокировка. Announcement «We_are_closed» по-прежнему ведёт в Шидурит.

## Проверки
- **После `fwconsole reload`** (код 0, `need_reload` false):
  - `dialplan show compu-voice-ai` — 4 extension (day, night, holiday, run);
  - `customdests` — dest-1..4 с верными `Goto`;
  - у `601@ext-group`, `timeconditions` и `custom-holiday-check` новые цели;
  - глобальная переменная `VAI_TOKEN` загружена.
- **`/route` с АТС с токеном** → `off` (модуль в портале выключен). Значит, звонки сейчас идут ровно как раньше.
- **Проверки звонками** (задание, проверка 1–4) — за владельцем:
  1. При выключенном модуле позвонить на офис с мобильного и не отвечать 30 с → должна ответить Шидурит.
  2. Включить «עוזר קולי» (режим D или C, «מצב בדיקה» включён) → отвечает ассистент, звонок появляется в журнале «עוזר קולי».
  3. Выключить → снова Шидурит, без перезагрузки АТС.
  4. Остановить `servicedesk-voice` на портале → через ~3 с Шидурит.

## Откат
- **Быстро, без отката:** выключатель «עוזר קולי» в портале. Портал отвечает `off`, звонки идут по старым целям.
- **Полный:** `sudo bash /root/pbx-voice-ai/rollback.sh`. Скрипт:
  - возвращает 601 → `ext-miscdests,1,1` и Time Condition → `app-announcement-1,s,1`;
  - удаляет назначения dest-2..4;
  - восстанавливает оба файла из `/root/pbx-voice-ai/backup-2026-11-15/`;
  - выполняет `fwconsole reload`.
- В бэкапе (с `SHA256SUMS`): `extensions_custom.conf`, `globals_custom.conf`, дамп таблиц `announcement`, `custom_extensions`, `incoming`, `miscdests`, `ringgroups`, `timeconditions`, `timegroups_*`. Заданий `fwconsole backup` на АТС нет.

## Вопросы владельцу / DEV
1. **Токен попадёт в лог Asterisk.** В `/var/log/asterisk/full` пишется уровень `verbose` (`logger_logfiles_additional.conf`), поэтому на каждый звонок в ветке строка `Set(CURLOPT(httpheader)=X-Voice-Token: …)` попадёт в лог с токеном в открытом виде. Файл `asterisk:asterisk 640`, хранится 30 дней. В `NoOp(voice-ai … ${CALLERID(num)})` туда же попадает полный номер звонящего; номера в этом логе и так есть. Предложение для DEV:
   - не печатать токен в диалплане, а передавать его так, чтобы `verbose` его не раскрывал (например, проверять токен по адресу АТС без заголовка);
   - либо принять это: токен действует только с адреса АТС.
2. **Токен прошёл через чат.** Если переписку видят другие, создайте в портале новый токен; я поменяю строку в `globals_custom.conf`, это одна строка и `fwconsole reload`.
3. **Ночь и праздники.** Пока в портале «לילה» и «חגים» выключены, на эти ветки портал отвечает `off`: звонящий слышит «We_are_closed», затем Шидурит, как раньше.
