# Pezejul Raiding Club - WoW Raid Manager

A Flask web application for managing WoW raid boost runs.

## Requirements

- Python 3.8+
- MySQL or MariaDB (XAMPP works for local development)
- A Discord application — https://discord.com/developers/applications

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Run the installer:
```bash
python install.py
```

It asks for your database connection, the admin account to create, your public
site address, and your Discord Client ID/Secret — then creates the database,
every table, the admin user, and a `.env` with a freshly generated session key.

Part-way through it prints the callback URLs to register in the Discord portal
under **OAuth2 → Redirects**. Add all of them; Discord matches redirect URLs
exactly, and the app uses whichever host the visitor actually came in on.

3. Start the server:
```bash
python app.py
```

The installer refuses to run twice. To change settings later, edit `.env`
directly.

## Usage

- New members sign up at `/register`, which requires authorizing with Discord —
  their Discord name and tag are pulled in automatically.
- Existing members log in with the username and password they chose at signup.
- Admins create raids at `/create` and manage the roster from each raid page.

## Deployment

Run behind nginx or Apache with a WSGI server:

```bash
pip install gunicorn
gunicorn -b 127.0.0.1:5000 app:app
```

Point the proxy at that port and forward `X-Forwarded-Proto` / `X-Forwarded-Host`.
Answer yes to the installer's reverse-proxy question (or set `TRUST_PROXY=1`)
so the app builds `https://yourdomain/...` callback URLs instead of
`http://127.0.0.1:5000/...`.
