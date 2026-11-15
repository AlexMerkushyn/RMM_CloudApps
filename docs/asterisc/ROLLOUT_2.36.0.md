# Выпуск 2.36.0 — что сделать после деплоя (2026-11-15)

Кто что делает: **агент production** (сервер портала 172.18.100.53) — часть A; **владелец** — часть B (вход в портал, ключи, токен); **агент АТС** — часть C
(`PROMPT_PBX_AGENT_VOICE_AI.md`). Агент production не создаёт себе доступов, не читает и не выводит секреты (`backend/.env`, ключи, токены), не трогает АТС,
FortiGate, nginx и Acronis.

## A. Задание агенту production (sudo есть)

Контекст: в `main` вышла 2.36.0 — Acronis «כספים ורווחיות» и модуль телефонии «עוזר קולי» (ИИ вместо Шидурит, `docs/asterisc/VOICE_AI.md`).
Автодеплой (GitHub Actions → `/opt/servicedesk/update.sh`, пользователь `compu`) сам делает `git reset`, `pip install -r requirements.txt`, миграции через
`servicedesk-migrate`, рестарт api / worker / beat (и `servicedesk-pbx`), сборку фронта. Новая служба `servicedesk-voice` ставится **один раз вручную** — это твоя задача.
Пока модуль в портале выключен, служба на каждый звонок отвечает «off»: звонящие ничего не заметят.

Правила: не выводить содержимое `.env`, ключи и токены (ни в терминал, ни в отчёт); `pkill -f` не использовать (только `ss -ltnp` + `kill <pid>`);
перед правкой любого системного файла — копия рядом с датой; sudoers — только через `visudo -cf`; чужие правила не менять; при любом сбое — стоп и отчёт.

1. **Деплой прошёл.**
   - `tail -20 /var/log/servicedesk/deploy.log` — «✅ Обновление завершено!» для 2.36.0; `cd /opt/servicedesk/app && git log -1 --oneline` — «Release 2.36.0».
   - Миграции: `sudo -u servicedesk bash -c 'cd /opt/servicedesk/app/backend && set -a && . ./.env && set +a && venv/bin/alembic current'` → `g6i8k0m2o4q6 (head)`.
     Если ниже — `sudo -n -u servicedesk /usr/local/sbin/servicedesk-migrate` (от `compu`) и снова проверить.
   - Пакеты: `/opt/servicedesk/app/backend/venv/bin/python -c "import anthropic, websockets; print(anthropic.__version__, websockets.__version__)"` → `2.8.0 16.0`.
     Если нет — `sudo -u servicedesk -H /opt/servicedesk/app/backend/venv/bin/pip install -r /opt/servicedesk/app/backend/requirements.txt`.
   - `systemctl is-active servicedesk-api servicedesk-worker servicedesk-beat servicedesk-pbx` — все `active`; `grep VERSION /opt/servicedesk/app/backend/app/version.py`
     → `2.36.0`; `curl -s http://127.0.0.1:8000/` → «Service Desk API is running»; время старта служб (`systemctl show -p ActiveEnterTimestamp servicedesk-api`)
     позже времени деплоя.
2. **Ресурсы.** `python3 --version` в venv (`/opt/servicedesk/app/backend/venv/bin/python --version`), `nproc`, `free -g`, `df -h /opt`. Для речи на нашем
   сервере нужен Python ≥ 3.12 и ~1 GB диска (с Whisper — ~3 GB); если Python < 3.12 — шаг 3 с `LOCAL_SPEECH=0` и отметить в отчёте.
3. **Установить службу.**
   ```
   sudo APP_DIR=/opt/servicedesk/app APP_USER=servicedesk PBX_IP=176.88.15.10 LOCAL_SPEECH=1 MODELS="zipformer noa renikud" \
        bash /opt/servicedesk/app/scripts/install_voice_service.sh
   ```
   Скрипт пишет `/etc/systemd/system/servicedesk-voice.service`, ставит библиотеки локальной речи (`requirements-voice-local.txt`, ~300 MB, только CPU),
   скачивает 3 модели (~170 MB с huggingface.co; Whisper 1.6 GB не качать — владелец решит кнопкой), включает и запускает службу, при активном ufw открывает
   9092/9093 только для 176.88.15.10. Ожидается `active`. Если скачивание моделей упало (нет выхода в huggingface.co) — не страшно: служба стоит, модели
   владелец скачает кнопкой «הורדה»; отметить в отчёте.
4. **Проверить службу.**
   - `systemctl is-active servicedesk-voice`; `journalctl -u servicedesk-voice -n 80 --no-pager` — без Traceback.
   - `ss -ltnp | grep -E ':(9092|9093|9094)\b'` — 9092 и 9093 слушают, 9094 — только `127.0.0.1` (если локальная речь стоит).
   - `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9093/health` → **403** — так и должно быть: пока в портале не заданы адреса АТС, служба
     отказывает всем (ответ «off»). Важно, что ответ есть.
5. **Добавить службу в деплой.**
   - `/opt/servicedesk/update.sh`: в строку/блок рестартов (где `servicedesk-api servicedesk-worker servicedesk-beat servicedesk-pbx`) дописать
     `servicedesk-voice`. Копия до правки, `bash -n` после.
   - `/etc/sudoers.d/servicedesk-deploy`: в существующее правило рестарта для `compu` добавить ту же команду для `servicedesk-voice` (в том же формате,
     что для остальных служб). Копия → правка во временном файле → `visudo -cf` → установка `0440 root:root`.
   - Проверка от `compu`: `sudo -n systemctl restart servicedesk-voice && systemctl is-active servicedesk-voice`.
6. **Сеть.**
   - Исходящие (служба ходит наружу сама): `curl -sS -o /dev/null -w '%{http_code}\n' https://api.vapi.ai/call` (ожидается 401 — без ключа, значит доступен),
     `curl -sS -o /dev/null -w '%{http_code}\n' https://api.anthropic.com/v1/models` (401). Если таймаут — FortiGate режет исходящие, в отчёт владельцу.
   - Входящие от АТС: служба должна принимать TCP 9092 и 9093 **только с АТС**. `sudo ufw status` (если активен — правила от шага 3 есть) и
     `sudo iptables -S | head -40` / `nft list ruleset | head -60` — ничто на хосте не режет 9092–9093 от 176.88.15.10. Проброс через FortiGate (если АТС
     видит портал через внешний адрес) — решение владельца; ничего не менять на FortiGate, только написать в отчёте, что нужно:
     «176.88.15.10 → 172.18.100.53 TCP 9092–9093».
7. **Отчёт** — `/opt/servicedesk/ROLLOUT_2.36.0_report.md` и в ответе владельцу: результаты шагов 1–6 (версии, `alembic current`, `active`, порты, 403 на
   health, что изменено в `update.sh` и sudoers — diff без секретов, Python / ядра / память / диск, скачанные модели, доступность api.vapi.ai /
   api.anthropic.com), что нужно от владельца (FortiGate). Без ключей, токенов и содержимого `.env`.

После того как АТС подключена (часть C): `journalctl -u servicedesk-voice -n 50 --no-pager | grep -i refused` — если там адрес, а не 176.88.15.10
(например, адрес FortiGate из-за NAT), сообщить его владельцу: именно его нужно вписать в «כתובות המרכזייה».

## B. Владелец — в портале
1. «ניהול» → «מודולים ואינטגרציות» → «עוזר קולי» → включить модуль. «משתמשים» → «קבוצות והרשאות»: «השיחות של העוזר הקולי», «הגדרות העוזר הקולי והפעלה / כיבוי»
   и Acronis «כספים ורווחיות» — кому нужно (Creator имеет всё).
2. Вкладка «קול ובינה מלאכותית» → «מפתחות API»: ключ Claude (Anthropic — с пополненным кредитом) и «Vapi.ai (Private key)» → «בדיקת Claude», «בדיקת Vapi».
3. Там же «מי מנהל את השיחה החיה (מצב C)» → «Vapi.ai» (модель, распознавание, голос); «אופן המענה» → C; «מתי העוזר עונה» — только день для начала.
   «קריאות והתראות»: «מצב בדיקה — לא לפתוח קריאות ולא לשלוח אותן באמת» не выключать до конца проверки; «לאן הולכת שיחה עם בקשה» — Priority или почта.
4. Вкладка «חיבור למרכזייה» → «שירות הקול בשרת הפורטל» → «כתובות המרכזייה (IP, מופרדות בפסיק)»: `176.88.15.10` (или адрес из отчёта агента production) → «שמירה».
   «טוקן למרכזייה» → создать; передать агенту АТС вместе с текстом «המשימה לסוכן המרכזייה» (токен показывается один раз).
5. Переключатель на вкладке «טלפוניה» → «עוזר קולי» оставить выключенным до конца части C.

## C. Агент АТС
`docs/asterisc/PROMPT_PBX_AGENT_VOICE_AI.md` (контекст `[compu-voice-ai]`, три запасных пути, проверка, откат) + токен и текст из «המשימה לסוכן המרכזייה».

## D. Проверка (владелец)
1. Выключатель выключен → звонок на офис, не отвечать 30 с → Шидурит, как раньше.
2. Включить → звонок: отвечает ассистент (Vapi). В журнале «עוזר קולי» — звонок, расшифровка, стоимость Vapi; обращение — «מצב בדיקה» (не создано).
3. Проверить на первых звонках: темп и чистоту звука, перебивание, качество иврита у выбранных распознавания и голоса; сравнить с «הפורטל».
4. Выключить → следующий звонок снова в Шидурит без перезагрузки АТС. После нескольких удачных звонков — выключить «מצב בדיקה».

## Acronis (владелец)
«Acronis» → «חיוב ושימוש» → «SKU ועלויות»: «טעינת מחירון Acronis» и «טעינת מחירים ללקוחות» (Billing report); затем «רווחיות לקוחות».
