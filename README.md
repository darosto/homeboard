# Homeboard

Selbst gehostetes Dashboard im Stil von [gethomepage.org](https://gethomepage.org) –
Kacheln für deine Homeserver-Instanzen, gruppiert nach Kategorien und über ein
Admin-Menü pflegbar.

- **Stack:** FastAPI + Jinja2 + HTMX-freundliche Formulare, SQLModel, SQLite
- **Auth:** Session-Login für den Admin-Bereich; das Dashboard selbst ist öffentlich
- **Deployment:** ein einzelner Docker-Container, Daten in einem Volume

## Schnellstart (Docker)

```bash
cp .env.example .env      # Passwort & SecretKey eintragen!
docker compose up -d --build
```

Danach ist das Dashboard unter `http://<host>:8090` erreichbar, der Admin-Bereich
unter `http://<host>:8090/admin/login`.

## Lokale Entwicklung

```bash
uv sync
uv run fastapi dev app/main.py     # http://127.0.0.1:8000
uv run pytest                      # Tests
uv run ruff check --fix . && uv run ruff format .
```

## Konfiguration (Umgebungsvariablen)

| Variable                  | Beschreibung                              | Default                      |
|---------------------------|-------------------------------------------|------------------------------|
| `HOMEBOARD_ADMIN_PASSWORD`| Passwort für den Admin-Bereich             | `admin` (ändern!)            |
| `HOMEBOARD_SECRET_KEY`    | Secret für signierte Sessions              | `change-me…` (ändern!)       |
| `HOMEBOARD_DATABASE_URL`  | SQLite-Pfad (im Container: `/data/…`)     | `sqlite:///data/homeboard.db`|

## Struktur

```
app/
  main.py       – Routen (Dashboard + Admin-CRUD + Login)
  db.py         – SQLite/SQLModel-Setup
  models.py     – Category- und Link-Modelle
  templates/    – Jinja2-Templates
  static/       – CSS
tests/          – Pytest-Tests
```

## Backup

Die SQLite-Datenbank liegt im Docker-Volume `homeboard-data` unter `/data/homeboard.db` –
einfach die Volume-Datei sichern oder Container stoppen und kopieren.
