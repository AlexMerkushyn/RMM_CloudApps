# Письма сотрудникам и шаблоны (с 2026-10-27, просьба владельца)

На странице «עובדים» отмеченным сотрудникам можно отправить письмо: тема и текст с полями (`{name}`, `{mail}`, `{password}`…), которые подставляются **из данных каждого сотрудника**; файлы из «ספריית מסמכים» или с компьютера; сохраняемые шаблоны. Письмо уходит каждому отдельно.

## Поля (`services/employee_mail.py`)

`{name}` (полное имя), `{first_name}`, `{last_name}`, `{mail}` / `{email}`, `{phone}` (мобильный, иначе рабочий), `{mobile}`, `{work_phone}`, `{position}`, `{username}`, `{company}`, `{password}` («סיסמה לאתר») и собственные поля компании (`cf_…` из `employee_settings`) — список для кнопок: `GET /employee-mail/fields?company_id=`. Неизвестное `{слово}` остаётся как есть; поле без значения — пустая строка. В теле значения экранируются (`html.escape`), адреса / телефон / пароль — в `<bdi dir="ltr">`; тело проходит `sanitize_article_html`.

## Пароль

`{password}` расшифровывается только в `values_of(..., password=True)` и только для отправителя с `portfolio.employee_passwords:read` (иначе 403 ещё до расшифровки). В предпросмотре он **всегда замаскирован** (••••••), в историю сотрудника, аудит и логи значение не попадает (аудит хранит только `with_password: true`). Сотрудник без пароля пропускается (причина в предпросмотре и результате).

## API (`routers/employee_mail.py`, префикс `/employee-mail`)

| Маршрут | Право |
|---|---|
| `GET /fields`, `GET /templates` | `portfolio.employee_mail` или `portfolio.employee_mail_templates` (чтение) |
| `POST /templates`, `PUT|DELETE /templates/{id}` | `portfolio.employee_mail_templates` (запись); аудит `EMPLOYEE_MAIL_TEMPLATE_*` |
| `POST /files` (файл с компьютера, до 15 МБ; осиротевшие старше 3 дней удаляются при следующей загрузке) | `portfolio.employee_mail` / шаблоны (запись) |
| `POST /companies/{cid}/preview` | `portfolio.employee_mail` (запись): по каждому получателю — ок / причина пропуска, тема и HTML |
| `POST /companies/{cid}/send` | то же; ≤ 100 получателей; 5 параллельных отправок через `send_html` системного SMTP (никакого нового SMTP-клиента); ответ — результат по каждому |

Пропуск: нет корректного e-mail, дубль адреса, нет пароля (при `{password}`), сотрудник не в компании. Вложения (`[{type: doc|file, id}]`): документ библиотеки уходит по правилу `services/documents.attachment` (оригинал или PDF из текста), всего ≤ 10 файлов и ≤ 20 МБ. Системный SMTP не настроен → 409. Каждая отправка: запись в истории сотрудника (действие `mail`, кто / тема / число файлов) и аудит `EMPLOYEE_MAIL_SEND` (компания, число получателей, отправлено / ошибок / пропущено, с паролем или нет, имена файлов). Источник письма добавлен в `system_mail.USAGE` (`employee_mail`).

## Модель

`employee_mail_templates` (название, тема, HTML, вложения-ссылки), `employee_mail_files` (файлы с компьютера), миграция `v1x3z5b7d9f1`. В миграции создан шаблон «מייל קבלת פנים — פרטי כניסה לאתר השירות» (текст владельца: приветствие, `https://scall.cloudapps.co.il`, `{mail}` и `{password}`, «מצורפים למייל זה מדריך…»). Сами руководства нужно загрузить в «ספריית מסמכים», прикрепить к шаблону и сохранить («עדכון התבנית») — в миграции их нет.

## Права

`portfolio.employee_mail` (עריכה) — отправка; `portfolio.employee_mail_templates` (צפייה / עריכה) — шаблоны; `portfolio.employee_passwords` (צפייה) — поле пароля. Все три по умолчанию «нет», Creator — всегда.

## Экран

`components/Employees/EmployeeMailDialog.tsx` (кнопка «שליחת מייל» в панели отмеченных, `data-testid="emp-bulk-mail"`): письмо → предпросмотр по получателям → результат. Фактически письмо уходит только после «שליחה ל-N עובדים» и подтверждения.

## Проверки

`tests/test_employee_mail.py` (SMTP подменён, ничего не отправляется); UI: `env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY node e2e/employee-mail.e2e.cjs` (доходит до предпросмотра и **никогда не отправляет**). Справка: `help/articles/employees/send-mail.md`.
