# RMM CloudApps (v1.3.12)

A comprehensive Remote Monitoring & Management (RMM) and Service Support application providing features such as:
- IT Infrastructure Diagrams (draw.io-like tool)
- Network Topology Mapping
- Device and VLAN Management
- Support Ticketing System
- Knowledge Base with article versioning
- Wikipedia-style internal linking and previews
- Scheduled backups and maintenance tasks

## Technologies
- **Backend**: Python 3.12, FastAPI, SQLAlchemy, PostgreSQL, Redis, Celery
- **Frontend**: React 19, Vite, TypeScript, MUI (Material-UI), React Flow, Zustand

## Prerequisites
- Node.js 20.19+ or 22.12+ 
- Python 3.12+
- PostgreSQL
- Redis
- Nginx (for production)

## Local Development Setup

### Backend
1. Go to the backend directory:
   ```bash
   cd backend
   ```
2. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Copy the environment variables example and configure your database:
   ```bash
   cp .env.example .env
   # Edit .env with your actual PostgreSQL and Redis credentials
   ```
5. Run Alembic migrations to set up the database:
   ```bash
   alembic upgrade head
   ```
6. Start the FastAPI server (dev mode):
   ```bash
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
7. Start the Celery worker (in a separate terminal):
   ```bash
   celery -A app.celery_app worker --loglevel=info
   ```
8. Start the Celery beat process for scheduled tasks (in another terminal):
   ```bash
   celery -A app.celery_app beat --loglevel=info
   ```

### Frontend
1. Go to the frontend directory:
   ```bash
   cd frontend
   ```
2. Install dependencies:
   ```bash
   npm install
   ```
3. Start the Vite development server:
   ```bash
   npm run dev
   ```

## Production Deployment
To build the frontend for production, run the following commands:
```bash
cd frontend
npm run build
```
Copy the contents of the `frontend/dist` directory to your web server's documented root (e.g. `/var/www/html` for Nginx). Configure Nginx to proxy API requests to your FastAPI backend on port 8000.

## Versioning
Current application version: **1.3.12**. This release focuses on Knowledge Base professional features, Git history security cleanup, and RBAC interaction improvements.

### Recent Changes (v1.3.11 - v1.3.12)
- **Knowledge Base Security & RBAC**: 
    - Resolved critical interaction bug where Read-Only users were blocked from navigating articles. 
    - Implemented UI whitelisting via `.allow-read` class to bypass pointer-event restrictions for essential navigation.
- **Wiki-links System**: Introduced Wikipedia-style internal article linking with popover previews for cross-referencing articles.
- **Article Relationships**: Added "See Also" section to Knowledge Base with bidirectional many-to-many relationship support.
- **RTL Support**: Implemented full Right-to-Left (Hebrew) interface support across the Knowledge Base module.
- **Batch Operations**: New Batch Export tool for compiling multiple articles into a Word-compatible ZIP archive.
- **Git History Scrubbing**: Performed professional cleanup of the entire repository history to remove accidentally committed sensitive files (.env, system reports).
- **Hardened Security**: Updated `.gitignore` with robust patterns to prevent future leakage of sensitive environment and process ID files.

### Previous Changes (v1.3.10)
- **Granular RBAC System**: Full migration from static roles to dynamic group-based permissions.
- **Creator Protection**: Added security guards for the 'Creator' group, preventing unauthorized modifications.
- **Permission Inheritance**: Improved logic where sub-modules correctly inherit permissions from parent modules.
- **Knowledge Base Attachments**: Visual indicator (paperclip icon) in the article list for articles with files.
- **Knowledge Base Security**: Article version restoration is now restricted to users with write access.
- **UI Consistency**: Updated `PermissionGuard` to use `display: contents`, fixing layout and spacing issues in Read-Only mode.
