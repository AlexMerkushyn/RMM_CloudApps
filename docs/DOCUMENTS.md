# «ספריית מסמכים» — библиотека документов (с 2026-10-27, просьба владельца)

Хранилище разных документов: справа дерево папок и названий файлов (тот же `KbSidebar`, что в «מאגר מידע»), слева содержимое выбранного документа с редактированием. Документы прикрепляются к письмам портала (`docs/EMPLOYEE_MAIL.md`).

Решение владельца по редактированию (2026-10-27): **всё в редакторе** — Word / PDF превращаются в редактируемый текст, при отправке документ уходит как PDF, собранный из текста.

## Модель

- `doc_folders` (дерево, цвет, порядок, закрепление), `doc_files` (`models/documents.py`, миграция `u0w2y4a6c8e0`).
- Документ: `title`, `content` (HTML статьи — `prepare_article_html`), `kind` (`doc` — есть текст; `file` — только оригинал), оригинал `orig_name / orig_mime / orig_size / orig_data` (`deferred`, до 25 МБ), `orig_stale` (текст правили после загрузки).
- Загрузка (`POST /documents/upload`): расширения из `kb_import.EXTENSIONS` (docx / doc / odt / rtf / pdf / txt / md / html / xlsx / xls / ods / csv) → текст через `kb_import.import_document` (те же правила, что импорт статей, в т.ч. PDF-слайды и OCR); PDF с повреждённым текстовым слоем (импорт пишет «פגומה») показывается **картинками страниц** (`routers/documents._import_file` → `kb_pdf.pdf_pages_html`, оригинал уходит в письмо как есть); картинки png / jpg / gif / webp → документ с `<img>`; всё остальное (zip, pptx…) — `kind=file`, только оригинал.

## Что уходит из библиотеки (`services/documents.attachment`)

- загруженный документ, текст которого не правили (`orig_stale=false`), и `kind=file` → **оригинальный файл** как есть;
- документ, созданный в портале, или с правленым текстом → **PDF из текущего текста** (`knowledge_utils.export_to_pdf`, шрифт DejaVu с ивритом);
- оригинал всегда доступен: `GET /documents/{id}/download?as=original`; `as=pdf` — PDF из текста; `as=sent` (по умолчанию) — как уйдёт в письмо. «החלפת קובץ» (`POST /documents/{id}/replace`) загружает новую версию: текст пересобирается, `orig_stale` сбрасывается.

## API (`routers/documents.py`, право `documents`, модуль `documents`)

`GET /documents/tree`, `GET /documents/search?q=`, `GET /documents/{id}`, `GET …/download`; запись: `POST /documents`, `POST /documents/upload?folder_id=`, `PUT /documents/{id}` (название / текст / `move`+`folder_id`), `POST …/replace`, `DELETE`, `POST|PUT|DELETE /documents/folders…`, `PUT /documents/reorder` (те же правила, что `PUT /kb/reorder`: `_check_parent`, нет циклов). Удаление папки переносит документы и подпапки в родительскую; удаление документа — окончательное (нет корзины). Аудит: `DOC_CREATE / UPLOAD / UPDATE / REPLACE / DOWNLOAD / DELETE`, `DOC_FOLDER_DELETE`.

## Экраны

`pages/DocumentsPage.tsx` → `components/Documents/DocLayout.tsx` (сайдбар + область), `DocView` (текст, «הורדה», «עריכה», «החלפת קובץ», метка «בצירוף למייל: …»), `DocEditor` (`RichTextEditor`), `DocPicker` (выбор документов для письма). Загрузка: «העלאת קבצים» / «ייבוא» в меню сайдбара / перетаскивание файлов на список. Ссылка `/documents?open=<id>`. Пункт «ספריית מסמכים» в **меню пользователя** (не в верхней полосе; решение владельца 2026-10-27), виден только при праве `documents` read + включённом модуле (`Header.tsx`, `data-testid="menu-documents"`).

## Модуль и права

Переключатель `documents` в «ניהול» → «מודולים ואינטגרציות» (`ModuleSettings.documents`, `module_status._documents`, карточка в `catalog.tsx`). Право `documents` (צפייה / עריכה) в каталоге; по умолчанию «нет».

## Проверки

`tests/test_documents.py`; UI: `env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY node e2e/documents.e2e.cjs`. Справка: `help/articles/knowledge/documents-library.md`.
