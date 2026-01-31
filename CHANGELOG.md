# Changelog

All notable changes to this project will be documented in this file.

## [1.0.0] - 2026-01-31

### Added
- **Role-Based Access Control (RBAC)**:
    - Three user roles: Admin, Technician, Helpdesk
    - Admin: Full system access
    - Technician: Read/write access except user and company management
    - Helpdesk: Read-only access with restricted UI
- **UI Restrictions for Helpdesk Role**:
    - Hidden "Management" (Companies) tab in header
    - Hidden "Edit Details" button on Company Home page
    - Hidden "Field Settings" button on Employees page
- **User Deactivation**:
    - Soft delete functionality - users can be set as inactive
    - Inactive users cannot log in
    - Active/Inactive toggle in user management dialog
    - User data preserved when deactivated
- **User Management Page**:
    - Create, edit, and delete users (Admin only)
    - Role assignment
    - Password management
    - User status display

### Changed
- **Companies Page UI**: Removed employees icon from action buttons for cleaner interface
- **Authentication**: Enhanced login validation to check user active status

### Fixed
- **PostgreSQL Connectivity**: 
    - Fixed database connection issues by using 127.0.0.1 instead of localhost
    - Resolved IPv6 resolution problems on Windows
- **Login System**:
    - Fixed password hash validation
    - Implemented proper Argon2 password hashing
    - Resolved hanging/failing login attempts
- **Database Models**: Reverted all models from JSON to JSONB for PostgreSQL compatibility

## [0.9.0] - 2026-01-28

### Added
- **Company Home Tab**:
    - Dedicated dashboard for each company
    - Customizable fields for General Info, Services Location, and Used Services
    - Data isolation per company
- **Knowledge Base Tables**:
    - Added table support to the article editor (`quill-better-table`)
    - Support for copying and pasting tables from Excel
    - Added "Table" button to the toolbar

### Fixed
- **Editor**: Fixed "Cannot register format" errors in `KnowledgeBasePage`
- **UI**: Improved layout stability in `CompanyHome` by replacing `Grid` with `Box`

## [0.7.0] - 2026-01-28

### Added
- **Customer Portfolio Module**:
    - **Employees Management**: View, add, edit, and delete company employees
    - **Knowledge Base**: Create, read, update, and delete rich-text articles with image support
- **Rich Text Editor**: Integrated `react-quill-new` for article editing
- **File Uploads**: Backend support for uploading images to `data/uploads`

### Fixed
- **Routing**: Flattened Portfolio module routes to resolve white page errors
- **Performance**: Implemented lazy loading for `react-quill-new` to prevent bundle load failures
- **Backend Stability**:
    - Fixed `IndentationError` and `ModuleNotFoundError` in `knowledge.py`
    - Fixed async/sync session mismatch in database queries
    - Fixed `created_at` validation errors by generating defaults on save
- **Static Files**: Configured Vite proxy to correctly serve uploaded images from `/static`
