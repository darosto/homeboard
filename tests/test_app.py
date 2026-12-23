"""Tests für Homeboard."""

import os
from pathlib import Path

os.environ["HOMEBOARD_DATABASE_URL"] = "sqlite:///" + str(Path(__file__).parent / "test.db")
os.environ["HOMEBOARD_ADMIN_PASSWORD"] = "geheim"

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine

import app.db as db
import app.main as main
from app.models import Link


@pytest.fixture()
def client(tmp_path):
    # Frische Test-DB pro Test
    engine = create_engine(
        f"sqlite:///{tmp_path}/test.db", connect_args={"check_same_thread": False}
    )
    db.engine = engine
    main.app.dependency_overrides[main.get_session] = lambda: Session(engine)
    SQLModel.metadata.create_all(engine)
    with TestClient(main.app) as c:
        yield c
    main.app.dependency_overrides.clear()


def login(client: TestClient, password: str = "geheim"):
    return client.post("/admin/login", data={"password": password}, follow_redirects=False)


def test_dashboard_oeffentlich_und_leer(client: TestClient):
    r = client.get("/")
    assert r.status_code == 200
    assert "Homeboard" in r.text


def test_admin_geschuetzt(client: TestClient):
    r = client.get("/admin", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/admin/login"


def test_login_falsches_passwort(client: TestClient):
    r = login(client, "falsch")
    assert r.status_code == 401


def test_kategorie_und_link_anlegen_und_sehen(client: TestClient):
    assert login(client).status_code == 303
    assert client.get("/admin", follow_redirects=False).status_code == 200

    r = client.post(
        "/admin/categories",
        data={"name": "Medien", "sort_order": "10"},
        follow_redirects=False,
    )
    assert r.status_code == 303

    client.post(
        "/admin/links",
        data={
            "title": "Jellyfin",
            "url": "https://jellyfin.example.org",
            "description": "Medienserver",
            "category_id": "1",
            "sort_order": "0",
        },
        follow_redirects=False,
    )

    page = client.get("/").text
    assert "Medien" in page
    assert "Jellyfin" in page
    assert "https://jellyfin.example.org" in page
    assert "jellyfin.example.org" in page  # Favicon-URL


def test_favicon_url_lokal_und_oeffentlich():
    # Lokale/private Ziele: kein externer Favicon -> None (Monogramm-Fallback)
    assert main.favicon_url("https://192.168.1.123:8006") is None
    assert main.favicon_url("http://nas.local/") is None
    assert main.favicon_url("http://localhost:9090") is None
    # Öffentliche Ziele: Google-S2-URL
    url = main.favicon_url("https://jellyfin.example.org")
    assert url is not None
    assert "jellyfin.example.org" in url


def test_link_icon_url_fallback_kette():
    # Mit gültigem selfh.st-Slug: lokaler Proxy-Pfad (funktioniert auch im LAN)
    link = Link(id=1, title="Jellyfin", url="http://192.168.1.5:8096", icon="jellyfin")
    assert main.link_icon_url(link) == "/icons/jellyfin.svg"
    # Ohne Slug, lokales Ziel: None (Monogramm)
    link.icon = ""
    assert main.link_icon_url(link) is None
    # Ohne Slug, öffentliches Ziel: Google-S2
    link.url = "https://example.org"
    assert main.link_icon_url(link) is not None
    # Ungültiger Slug wird ignoriert
    link.icon = "../etc/passwd"
    assert main.link_icon_url(link) is not None  # Google-S2-Fallback, nicht der Proxy


def test_icon_slug_bereinigung():
    assert main._clean_icon(" Jellyfin ") == "jellyfin"
    assert main._clean_icon("../evil") == ""
    assert main._clean_icon("") == ""
    assert main._clean_icon("home-assistant") == "home-assistant"


def test_icon_proxy_ungueltiger_slug_404(client: TestClient):
    # Ungültiger Slug (Großbuchstaben) -> keine Netzwerkabfrage, 404
    r = client.get("/icons/NOT_A_VALID_SLUG.svg")
    assert r.status_code == 404


def test_icon_slug_api_admin_geschuetzt(client: TestClient):
    assert client.get("/admin/api/icon-slugs", follow_redirects=False).status_code == 303


def test_link_loeschen(client: TestClient):
    login(client)
    client.post(
        "/admin/links",
        data={"title": "X", "url": "https://x.example", "sort_order": "0"},
        follow_redirects=False,
    )
    r = client.post("/admin/links/1/delete", follow_redirects=False)
    assert r.status_code == 303
    assert "X" not in client.get("/").text


def test_hintergrund_url_setzen_und_entfernen(client: TestClient):
    assert login(client).status_code == 303
    r = client.post(
        "/admin/appearance",
        data={"background": "https://example.org/wall.jpg"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    page = client.get("/").text
    assert "has-bg" in page
    assert "https://example.org/wall.jpg" in page

    # Entfernen
    assert client.post("/admin/appearance/delete", follow_redirects=False).status_code == 303
    assert "has-bg" not in client.get("/").text


def test_hintergrund_ungueltige_werte_ignoriert(client: TestClient):
    login(client)
    # CSS-/Script-Injection-Versuche werden verworfen
    client.post(
        "/admin/appearance",
        data={"background": 'red; } body { background: url("javascript:alert(1)")'},
        follow_redirects=False,
    )
    client.post(
        "/admin/appearance",
        data={"background": "/uploads/../etc/passwd"},
        follow_redirects=False,
    )
    page = client.get("/").text
    assert "has-bg" not in page


def test_hintergrund_upload(client: TestClient):
    login(client)
    r = client.post(
        "/admin/appearance/upload",
        files={"file": ("bg.png", b"\x89PNG fake", "image/png")},
        follow_redirects=False,
    )
    assert r.status_code == 303
    path = os.path.join(main.UPLOAD_DIR, "background.png")
    try:
        assert os.path.exists(path)
        assert "/uploads/background.png" in client.get("/").text
        assert client.get("/uploads/background.png").status_code == 200
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_hintergrund_upload_falscher_typ(client: TestClient):
    login(client)
    r = client.post(
        "/admin/appearance/upload",
        files={"file": ("evil.sh", b"#!/bin/sh", "text/x-shellscript")},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "error=typ" in r.headers["location"]
