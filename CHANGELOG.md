# Changelog

All notable changes to this project will be documented in this file.

## [0.9.0] - 2026-01-28

### Added
- **Company Home Tab**:
    - Dedicated dashboard for each company.
    - Customizable fields for General Info, Services Location, and Used Services.
    - Data isolation per company.
- **Knowledge Base Tables**:
    - Added table support to the article editor (`quill-better-table`).
    - Support for copying and pasting tables from Excel.
    - Added "Table" button to the toolbar.

### Fixed
- **Editor**: Fixed "Cannot register format" errors in `KnowledgeBasePage`.
- **UI**: Improved layout stability in `CompanyHome` by replacing `Grid` with `Box`.



## [0.7.0] - 2026-01-28

### Added
- **Customer Portfolio Module**:
    - **Employees Management**: View, add, edit, and delete company employees.
    - **Knowledge Base**: Create, read, update, and delete rich-text articles with image support.
- **Rich Text Editor**: Integrated `react-quill-new` for article editing.
- **File Uploads**: Backend support for uploading images to `data/uploads`.

### Fixed
- **Routing**: Flattened Portfolio module routes to resolve white page errors.
- **Performance**: Implemented lazy loading for `react-quill-new` to prevent bundle load failures.
- **Backend Stability**:
    - Fixed `IndentationError` and `ModuleNotFoundError` in `knowledge.py`.
    - Fixed async/sync session mismatch in database queries.
    - Fixed `created_at` validation errors by generating defaults on save.
- **Static Files**: Configured Vite proxy to correctly serve uploaded images from `/static`.
