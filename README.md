# Service Support System

A comprehensive Service Desk and Company Management application built with **FastAPI** and **React**.
This project is designed to manage client companies, their configurations (including SMTP settings), support tickets, and knowledge base.

![Version](https://img.shields.io/badge/version-1.2.0-blue.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)

## 🚀 Features

### Core Functionality
- **Company Management**: Centralized dashboard to manage client companies
- **User Management**: Role-based access control with Admin, Technician, and Helpdesk roles
- **SMTP Configuration**: Per-company SMTP settings for email notifications
- **Connection Testing**: Built-in tool to verify SMTP credentials with real-time feedback
- **SSL Flexibility**: Option to ignore SSL certificate errors (useful for local/self-signed servers)
- **Customer Portfolio**: Employee management and knowledge base per company
- **Notes Board**: Google Keep-style interactive notes board for each company (NEW in v1.1)
- **Dynamic Form Builder**: Customizable ticket submission forms
- **Excel Export**: Automated export of ticket data based on configurable rules

### Notes Board (New in v1.1)
- **Masonry Grid Layout**: Responsive 4/2/1 column layout for desktop/tablet/mobile
- **8 Color Themes**: Organize notes by color (yellow, orange, pink, purple, blue, green, gray, white)
- **Inline Editing**: Double-click to edit note content
- **Auto-Save**: Changes saved automatically with 500ms debounce
- **Rich UI**: Smooth animations, FAB button, color picker menu
- **Company-Specific**: Each company has its own notes board

### Knowledge Base Enhancements (v1.1)
- **Code Copy Button**: One-click code copying from code blocks with visual feedback
- **Minimalist Design**: Clean, modern UI with glassmorphism effects
- **RTL Table Support**: Automatic alignment for Hebrew content

### Security & Access Control
- **Role-Based Access Control (RBAC)**:
  - **Admin**: Full system access including user and company management
  - **Technician**: Read/write access except user and company management
  - **Helpdesk**: Read-only access with restricted UI
- **User Deactivation**: Soft delete functionality preserving user data
- **JWT Authentication**: Secure token-based authentication
- **Password Encryption**: Argon2 hashing for secure password storage

### User Interface
- **Modern UI**: Built with React and Material UI (MUI)
- **Localization**: Full **Hebrew (RTL)** support
- **Responsive Design**: Optimized for various screen sizes
- **Rich Text Editor**: Advanced article creation with table support
- **Secure Handling**: Passwords are encrypted; "Set but hidden" status in UI
- **Optimized Spacing**: Reduced padding for better content density (v1.1)

## 🛠️ Tech Stack

### Backend
- **Framework**: FastAPI (Python)
- **Database**: PostgreSQL (Async SQLAlchemy + Alembic)
- **Security**: PassLib (Argon2), Jose (JWT)
- **Validation**: Pydantic v2
- **Background Tasks**: Celery with Redis

### Frontend
- **Framework**: React (Vite)
- **UI Library**: Material UI (MUI) v5/v6
- **State/API**: Axios, React Router
- **Form Builder**: React JSON Schema Form Builder
- **Rich Text**: React Quill with table support
- **Animations**: Framer Motion

## 📦 Installation & Setup

### Prerequisites
- Python 3.10+
- Node.js 18+
- PostgreSQL 14+
- Docker (optional, for containerized deployment)
- Git

### Quick Start with Docker

```bash
# Clone the repository
git clone <repository-url>
cd Service

# Start all services
docker-compose up -d

# Access the application
# Frontend: http://localhost:3000
# Backend API: http://localhost:8000
```

### Manual Setup

#### Backend Setup
1. Navigate to the backend directory:
   ```bash
   cd backend
   ```
2. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   # Windows
   .\venv\Scripts\activate
   # Linux/Mac
   source venv/bin/activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Configure database in `.env`:
   ```env
   DATABASE_URL=postgresql+asyncpg://user:pass@127.0.0.1/servicedesk
   SECRET_KEY=your-secret-key-here
   ACCESS_TOKEN_EXPIRE_MINUTES=30
   ```
5. Run database migrations:
   ```bash
   alembic upgrade head
   ```
6. Seed admin user (optional):
   ```bash
   python scripts/seed_admin.py
   ```
7. Start the server:
   ```bash
   python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

#### Frontend Setup
1. Navigate to the frontend directory:
   ```bash
   cd frontend
   ```
2. Install dependencies:
   ```bash
   npm install
   ```
3. Start the development server:
   ```bash
   npm run dev
   ```

## 📝 Usage

### First Login
Default admin credentials (if using seed script):
- Username: `admin`
- Password: `admin123`

**Important**: Change the default password immediately after first login.

### Common Tasks

1. **Managing Companies**:
   - Navigate to "ניהול" (Management) → Companies
   - Add new companies with unique slugs
   - Configure SMTP settings per company
   - Test SMTP connection before saving

2. **Managing Users** (Admin only):
   - Navigate to "משתמשים" (Users)
   - Create users and assign roles
   - Deactivate users instead of deleting to preserve data

3. **Customer Portfolio**:
   - Select a company from the portfolio dropdown
   - Manage employees, knowledge base articles, and tickets
   - Customize employee fields and labels per company
   - Use the Notes Board on the Home tab for quick notes

4. **Notes Board** (New):
   - Navigate to Portfolio → Company → "דום" (Home) tab
   - Click the "+" FAB button to create a note
   - Double-click any note to edit
   - Use the color palette icon to change note colors
   - Notes auto-save after 500ms of inactivity

5. **Form Builder**:
   - Navigate to company form settings
   - Design custom ticket submission forms
   - Configure Excel export rules

## 🔒 Security Best Practices

- Always use HTTPS in production
- Change default admin password immediately
- Use strong passwords for all users
- Regularly update dependencies
- Enable SSL verification for SMTP in production
- Keep database credentials secure in `.env` file
- Never commit `.env` files to version control

## 📊 Database Migrations

Create a new migration after model changes:
```bash
cd backend
alembic revision --autogenerate -m "Description of changes"
alembic upgrade head
```

## 🤝 Contributing

This is a private project. For questions or support, contact the development team.

## 🛡️ License

This project is open-source and available under the MIT License.

## 📅 Version History

See [CHANGELOG.md](CHANGELOG.md) for detailed release notes.

### Latest Release - v1.2.0 (2026-03-06)
- **Production Readiness**: Prepared for standalone VM deployment (non-Docker)
- **GitHub Sync**: Synchronized with GitHub repository and tagged v1.2
- **Documentation**: Updated deployment guides for ESXi 8 and Google Antigravity support

### Previous Release - v1.1.0 (2026-02-03)
- **Notes Board**: Google Keep-style notes for each company
- **Code Copy Button**: One-click code copying in Knowledge Base
- **UI Improvements**: Reduced padding, better spacing
- **Bug Fixes**: Backend startup issues, async database operations
- **Performance**: Optimized async operations throughout

### Previous Release - v1.0.0 (2026-01-31)
- Complete RBAC implementation
- User deactivation functionality
- Enhanced authentication and authorization
- PostgreSQL stability improvements
- UI enhancements and accessibility improvements
