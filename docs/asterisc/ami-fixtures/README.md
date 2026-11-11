# Записанные события AMI (09.11.2026)

Это настоящие последовательности событий AMI нашей АТС (Asterisk 22 / FreePBX 17). Записаны во время тестовых звонков 09.11.2026 с 13:44 до 13:59. Нужны для слушателя AMI в портале (`services/pbx/calls.ingest`) и его тестов.

## Как записано

- Пользователь AMI: `portal_ro` (`read = call,cdr`, `write` пусто), подключение с 127.0.0.1 на самой АТС, `Events: call,cdr`. Это те же права, что будут у портала.
- Каждая строка — одно событие. Поля и их написание такие, как отдаёт Asterisk; повторяющиеся ключи собраны в список.
- `_rx` — время получения на АТС (местное время Израиля, мс). Его добавил записывающий скрипт, Asterisk его не присылает: `timestampevents` выключен, поля `Timestamp` в событиях нет.
- В одном файле — все события одного звонка (`Linkedid`). Сюда же добавлены события без верхнего `Linkedid`: `Cdr` (по `UniqueID`), `BridgeCreate` / `BridgeDestroy` (по `BridgeUniqueid`), `BlindTransfer` / `AttendedTransfer` (по полям `*Linkedid`).
- `device-state.jsonl` — события `DeviceStateChange` и `ExtensionStatus` за всё время записи. Они ни к какому звонку не привязаны.

## Обезличивание

Номера заменены вымышленными, одинаково во всех файлах. Формат (`+972…`, `972…`, `0…`) сохранён.

| Что | В файлах |
|---|---|
| Номер компании (DID) | `+97221110000` / `021110000` |
| Шидурит | `+97239990000` / `039990000` |
| Мобильный «внешнего» звонящего | `+972500000001` / `0500000001` |
| IP телефонов | `192.0.2.10` |
| Push-токены Linphone и параметры контакта (`pn-*`, `rinstance`, `ob`, `gr`) | `MASKED` |

Внутренние номера и имена техников (`203` Alex, `204` Avi) не менялись: они есть в отчётах АТС. Секретов в событиях нет.

## Звонки

| Файл | Что происходило | На что обратить внимание |
|---|---|---|
| `01-in-day-601-noanswer-to-shidurit` | Входящий днём, в группе 601 никто не ответил 15 с → переадресация к Шидурит, Шидурит ответила | Переадресация — `DialBegin` на канале входящего с `Context=trunk-dial-with-exten`, `Exten=+97239990000`, `DestChannel=PJSIP/Bezeq-…`, а `CallerIDNum` меняется на номер компании. Это **не** пропущенный: по правилу `calls.missed_cond()` звонок, ушедший к Шидурит, пропущенным не считается |
| `02-in-day-601-answered` | Входящий, группа 601 (203 и 204), ответил 204 через 2 с | У 204 `DialEnd ANSWER`, у 203 `DialEnd CANCEL` и `Hangup` с `Cause=26` (Answered elsewhere) |
| `03-in-day-601-answered-mobile` | То же, звонок с мобильного | `CallerIDNum` в `Newchannel` = `+9725…`, после `from-pstn-il` в `DialBegin` = `05…` |
| `04-in-jlm-missed-caller-hangup` | Входящий **через Bezeq_JLM**, звонящий положил трубку через 9 с | Канал `PJSIP/Bezeq_JLM-…`. Пропущенный: все `DialEnd CANCEL`, нет `BridgeEnter` с `PJSIP/2xx` |
| `05-in-missed-short` | Входящий, звонящий положил трубку через 2 с | Пропущенный (короткий) |
| `06-out-bezeq-answered` | Исходящий с 203 (Linphone) на мобильный, ответ | `Newchannel` `PJSIP/203` с `Context=from-internal`, `Exten=05…`; `DialBegin` с `Context=trunk-dial-with-exten`, `Exten=+9725…`, `DestChannel=PJSIP/Bezeq-…`. Номер звонящего наружу — номер компании |
| `07-in-jlm-smart-return-pressed-1` | Перезвон клиента после №06, нажата 1 → звонок напрямую технику 203 | `Context=custom-smart-return`, `DialBegin` с `Exten=1` прямо на `PJSIP/203` без группы 601. Мелодия `ring2` — SIP-заголовок, в AMI её не видно |
| `08-in-blind-transfer-hashhash` | Входящий, 204 ответил и перевёл `##203` | Событие `BlindTransfer` (`Result=Success`, `Extension=203`), каналы `Local/203@from-internal-xfer-…;1/;2`, канал входящего переходит в `from-internal-xfer-dest`, 204 кладёт трубку |
| `09-feature-code-271-night-on`, `10-feature-code-271-night-off` | Сервисный код `*271` (ручное переключение день/ночь), без звонка | `Newchannel` с `Exten=*271`, затем `macro-toggle-tc`, нет `Dial`. Портал должен такие события пропускать |
| `11-out-to-shidurit-with-hold` | Исходящий с 204 на внешний номер; во время разговора 204 ставит его на удержание (ответ на вторую линию) | `Hold` / `Unhold` |
| `12-internal-203-to-204-call-waiting` | Внутренний 203 → 204, пока 204 разговаривает (тест «занято») | M7 принял **второй звонок**, `DialEnd ANSWER`, а не `BUSY`. Настоящего «занято» на этих телефонах не будет, пока включена вторая линия |
| `13-out-star-misdial-to-trunk` | 204 набрал `*2203` как новый звонок (вместо перевода) | Ушло в Bezeq как номер `*2203`: шаблон `*X.` в маршруте `Bezeq_Outbound`. Внешним звонком такой вызов считать не нужно |
| `14-in-jlm-smart-return-nopress-attended-transfer` | Входящий через JLM. На этот номер недавно звонил техник, поэтому сработал Smart Return, цифру не нажали, звонок ушёл в группу. 204 ответил и перевёл с консультацией на 203 | `Newstate` в `custom-smart-return`, затем через ≈10 с `DialBegin` на 601. Событие `AttendedTransfer` (`Result=Success`, `DestType=Bridge`) связывает два `Linkedid`: `TransfereeLinkedid` = этот звонок, `TransferTargetLinkedid` = №15. После перевода `Hangup` канала 203 приходит уже с `Linkedid` этого звонка |
| `15-internal-consult-leg-of-attended-transfer` | Консультационное плечо перевода: 204 → 203 | Отдельный `Linkedid`. В журнал портала как отдельный внутренний звонок его писать не нужно: его надо склеить с №14 по `AttendedTransfer` |
| `16-out-emergency-SYNTHETIC` | **Синтетический**: копия №06, набранный номер заменён на `100` | У каждой строки есть поле `_synthetic`. Настоящий экстренный звонок не делали (решение владельца). Маршрут `Emergency` отправляет номер как есть (`100`, `101`, `102`, `112`). По правилу портала такой звонок не записывается |

## Что важно знать слушателю портала

- С `read = call,cdr` событий `Newexten` и `VarSet` **нет**. Путь по диалплану виден только по полю `Context` в событиях канала (`from-pstn-il`, `dial-with-exten`, `custom-smart-return`, `trunk-dial-with-exten`, `from-internal-xfer-dest`, `macro-hangupcall`).
- Транк входящего — по имени канала: `PJSIP/Bezeq-…` (Jaffa) или `PJSIP/Bezeq_JLM-…` (Jerusalem). Обработка одинаковая, в записи есть оба.
- На один звонок приходит несколько событий `Cdr`: по одному на плечо, у каждого свой `Disposition`. Самое надёжное поле для связи — `linkedid` (строчными, CDR-поле FreePBX) или `UniqueID`. Есть также `did`, `StartTime`, `AnswerTime`, `EndTime` (время АТС).
- Причины `Hangup` в записи: `16` Normal Clearing, `26` Answered elsewhere, `0` Unknown (не ответили в группе). Статусы `DialEnd`: `ANSWER`, `CANCEL`, `NOANSWER`.
- Получить текущее состояние запросом (`CoreShowChannels`) портал не может: проверено, ответ «Permission denied». Звонок, начавшийся до подключения слушателя, портал увидит только частично.

## Чего в записи нет

- **Ночной режим** (сообщение «закрыто», затем Шидурит) — владелец проверит отдельно.
- **Исходящий через Bezeq_JLM.** Он идёт только при отказе основного Bezeq. Чтобы проверить, пришлось бы отключать транк, а это без отдельного решения владельца не делается.
- **Несколько устройств на одном номере.** Во время записи у каждого номера было одно устройство. Ожидается несколько `DialBegin` на `PJSIP/<номер>-…` одновременно (по одному на контакт), но это не проверено.
- **Шаг «секретарь» (группа 600).** 200 был не в сети, и группа 600 пропускалась сразу.
- **Настоящий BUSY** (см. №12).
- **Настоящий экстренный звонок** (см. №16).


## События безопасности (11.11.2026)
Записано под `portal_ro` (`read = call,cdr,security`), `Events: on`, 127.0.0.1, 11 минут ночью (см. `PBX_REPORT_2026-11-11_security-feed.md` §2). `17-security-events.jsonl` — по одному настоящему событию: `SuccessfulAuth` (AMI), `ChallengeSent` (PJSIP), `ChallengeResponseFailed` (PJSIP, неверный пароль 205), `InvalidAccountID` (AMI). `Challenge`, `Response`, `ExpectedResponse`, `UsingPassword` → `<masked>`; адреса → `192.0.2.x`. Не наблюдались: `InvalidPassword`, `FailedACL`, `UnexpectedAddress`. REGISTER несуществующего SIP-пользователя события не даёт — такой перебор виден только fail2ban (`security.status`). Слушатель звонков эти события пропускает (`test_real_security_events_are_skipped_by_the_call_assembler`). `security-observation-summary.json` — счётчики (12,5 события/мин ночью).
