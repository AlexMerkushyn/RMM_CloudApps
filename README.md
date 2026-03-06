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

## 📅 Version History

### Latest Release - v1.2.0 (2026-03-06)
- **Production Readiness**: Prepared for standalone VM deployment (non-Docker)
- **GitHub Sync**: Synchronized with GitHub repository and tagged v1.2
- **Documentation**: Updated deployment guides for ESXi 8 and Google Antigravity support

### Previous Release - v1.1.0 (2026-02-03)
- **Notes Board**: Google Keep-style notes for each company
- **Code Copy Button**: One-click code copying in Knowledge Base

(See CHANGELOG.md for details)
