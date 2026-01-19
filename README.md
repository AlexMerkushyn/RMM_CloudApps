# Service Support System

A comprehensive Service Desk and Company Management application built with **FastAPI** and **React**.
This project is designed to manage client companies, their configurations (including SMTP settings), and support tickets.

![Version](https://img.shields.io/badge/version-0.5-blue.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)

## 🚀 Features

### Core Functionality
- **Company Management**: centralized dashboard to manage client companies.
- **SMTP Configuration**: Per-company SMTP settings for email notifications.
- **Connection Testing**: Built-in tool to verify SMTP credentials with real-time feedback.
- **SSL Flexibility**: Option to ignore SSL certificate errors (useful for local/self-signed servers).

### User Interface
- **Modern UI**: Built with React and Material UI (MUI).
- **Localization**: Full **Hebrew (RTL)** support.
- **Responsive Design**: Optimized for various screen sizes.
- **Secure Handling**: Passwords are encrypted in the database; "Set but hidden" status in UI.

## 🛠️ Tech Stack

### Backend
- **Framework**: FastAPI (Python)
- **Database**: PostgreSQL (Async SQLAlchemy + Alembic)
- **Security**: PassLib (Argon2), Jose (JWT)
- **Validation**: Pydantic v2

### Frontend
- **Framework**: React (Vite)
- **UI Library**: Material UI (MUI) v5/v6
- **State/API**: Axios, React Router

## 📦 Installation & Setup

### Prerequisites
- Python 3.10+
- Node.js 18+
- PostgreSQL
- Git

### Backend Setup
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
   DATABASE_URL=postgresql+asyncpg://user:pass@localhost/servicedesk
   ```
5. Run migrations (if applicable) or start the server:
   ```bash
   uvicorn app.main:app --reload
   ```

### Frontend Setup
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

1. Open the application at `http://localhost:3000`.
2. Navigate to **Companies** to add or manage clients.
3. Configure **SMTP** settings for a company.
4. Use the **Test Connection** button to verify settings before saving.
   - If using a self-signed certificate, uncheck "Verify SSL Certificate".

## 🛡️ License
This project is open-source and available under the MIT License.
