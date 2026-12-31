# ApproveFlow – Multi-Level Approval & Escalation Management System

A beginner-friendly full-stack approval workflow application built with Python Flask, SQLite, HTML and CSS.

## Features
- Role-based login: Employee, Manager and Admin
- Employee request submission
- Two-level approval workflow: Manager (Level 1) → Admin / Department Head (Level 2)
- Approve, reject and request clarification
- Employee clarification and resubmission
- Deadline tracking
- Automatic overdue escalation (checked whenever a user opens the dashboard or request page)
- Approval timeline and audit history

## Requirements
- Python 3.9 or newer
- VS Code (recommended)

## Run on Windows
1. Extract the project ZIP.
2. Open the `ApproveFlow_Python` folder in VS Code.
3. Open Terminal → New Terminal.
4. Create a virtual environment:
   ```powershell
   python -m venv venv
   ```
5. Activate it:
   ```powershell
   .\venv\Scripts\Activate
   ```
6. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
7. Start the application:
   ```powershell
   python app.py
   ```
8. Open http://127.0.0.1:5000 in your browser.

The SQLite database `approvals.db` is created automatically on first run.

## Demo accounts
| Role | Username | Password |
|---|---|---|
| Employee | employee | emp123 |
| Manager | manager | mgr123 |
| Admin | admin | admin123 |

## Demo workflow
1. Log in as `employee` and create a request with a future deadline.
2. Log out and log in as `manager`.
3. Open the request and approve it. It moves to Level 2.
4. Log out and log in as `admin`.
5. Approve the request to complete the workflow.
6. Open the request to view its timeline and audit history.

To test clarification, use the Manager or Admin account and choose **Request clarification**. Log back in as Employee, open the request, update the description and resubmit.

To test escalation, create a request with a deadline of today or earlier is prevented by the form. For a quick demo, create a request and change its `deadline` in the `approval_requests` table in `approvals.db` to a past date, then visit the dashboard. The application flags the request as escalated and records the event in audit history. In this demo implementation, escalation is checked on page visits, not by a background scheduler.

## Notes
- This is a local academic demonstration project. Change the Flask secret key and demo passwords before any public deployment.
- Admin represents the second-level approver / department head in this simulated workflow.
- For production, add CSRF protection, password reset, stronger session settings, notification delivery and a background scheduler.
