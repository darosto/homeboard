"""Homeboard – Dashboard im Stil von gethomepage.org mit Admin-Verwaltung."""

import hashlib
import ipaddress
import os
from collections import defaultdict
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select
from starlette.middleware.sessions import SessionMiddleware

from app import icons
from app.db import get_session, init_db
from app.models import Category, Link, Setting


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Homeboard", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("HOMEBOARD_SECRET_KEY", "change-me-in-production"),
    session_cookie="homeboard_session",
    max_age=60 * 60 * 24 * 7,
)
app.mount("/static", StaticFiles(directory="app/static"), name="static")

#: Uploads (z. B. Hintergrundbild) landen im Docker-Volume unter /data/uploads.
UPLOAD_DIR = os.environ.get("HOMEBOARD_UPLOAD_DIR", "data/uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

templates = Jinja2Templates(directory="app/templates")


def _require_admin(request: Request) -> None:
    if not request.session.get("admin"):
        raise _Unauthorized()


def monogram(title: str) -> str:
    """Monogramm aus den Initialen des Titels (max. 2 Zeichen)."""
    parts = [p for p in title.strip().split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


def monogram_color(title: str) -> str:
    """Stabile Farbe pro Titel – für Console-Theme in gedämpften Tönen."""
    digest = hashlib.md5(title.encode()).hexdigest()
    hues = [150, 170, 190, 40, 20, 300, 260]  # grüne/dominierte Akzente gemischt
    hue = hues[int(digest, 16) % len(hues)]
    return f"hsl({hue}, 60%, 55%)"


#: Hostname-Endungen, für die es keinen öffentlichen Favicon-Service gibt.
LOCAL_HOST_SUFFIXES = (".local", ".internal", ".lan", ".home.arpa", ".localdomain")
LOCAL_HOSTNAMES = frozenset({"localhost", "homeboard"})


def _hostname(url: str) -> str:
    """Nur der Host (ohne Userinfo/Port), in Kleinbuchstaben."""
    netloc = urlparse(url).netloc
    host = netloc.rsplit("@", 1)[-1].split(":", 1)[0].strip("[]").lower()
    return host


def is_local_host(url: str) -> bool:
    """True für lokale/private Ziele (LAN-IPs, localhost, *.local usw.).

    Für solche Adressen kann es keinen externen Favicon geben – der
    Google-S2-Service liefert dort nichts Sinnvolles zurück.
    """
    host = _hostname(url)
    if not host:  # z. B. relative Pfade wie "/docs"
        return True
    if host in LOCAL_HOSTNAMES or host.endswith(LOCAL_HOST_SUFFIXES):
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


def favicon_url(url: str) -> str | None:
    """Favicon-Adresse (Google S2 Favicon Service) für eine Link-URL.

    ``None`` für lokale/private Ziele – das Template rendert dann den
    Monogramm-Platzhalter.
    """
    if is_local_host(url):
        return None
    domain = urlparse(url).netloc
    return f"https://www.google.com/s2/favicons?sz=64&domain={domain}"


def _clean_icon(icon: str) -> str:
    """Icon-Slug aus dem Formular bereinigen; ungültige Werte verwerfen."""
    icon = icon.strip().lower()
    return icon if icons.valid_slug(icon) else ""


def link_icon_url(link: Link) -> str | None:
    """Icon-Adresse für einen Link, bevorzugt Quelle in dieser Reihenfolge:

    1. selfh.st-Icon, wenn im Admin-Formular ein Slug gesetzt wurde
       (läuft über den lokalen Proxy ``/icons/<slug>.svg``),
    2. Google-S2-Favicon (nur für öffentliche Ziele),
    3. ``None`` → das Template rendert das Monogramm.
    """
    if link.icon and icons.valid_slug(link.icon):
        return f"/icons/{link.icon}.svg"
    return favicon_url(link.url)


templates.env.globals["monogram"] = monogram
templates.env.globals["monogram_color"] = monogram_color
templates.env.globals["favicon_url"] = favicon_url
templates.env.globals["link_icon_url"] = link_icon_url
templates.env.globals["is_local_host"] = is_local_host


# ---------- Einstellungen (Key/Value, z. B. Dashboard-Hintergrund) ----------

#: Erlaubte Dateiendungen für hochgeladene Hintergrundbilder.
BACKGROUND_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"}
MAX_BACKGROUND_BYTES = 10 * 1024 * 1024  # 10 MiB


def get_setting(session: Session, key: str, default: str = "") -> str:
    setting = session.get(Setting, key)
    return setting.value if setting else default


def set_setting(session: Session, key: str, value: str) -> None:
    setting = session.get(Setting, key) or Setting(key=key)
    setting.value = value
    session.add(setting)
    session.commit()


def safe_background_url(value: str) -> str | None:
    """Hintergrund-Wert absichern: nur http(s)-URLs oder lokale Uploads.

    ``None`` für leere/ungültige Werte – das Template rendert dann keinen
    Hintergrund. Verhindert CSS-/Script-Injection über das Style-Attribut.
    """
    value = value.strip()
    if not value:
        return None
    if value.startswith("/uploads/"):
        # Nur einfache Dateinamen zulassen (kein "/", kein "..")
        name = value[len("/uploads/") :]
        if name and "/" not in name and ".." not in name:
            return value
        return None
    parsed = urlparse(value)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return value
    return None


class _Unauthorized(Exception):
    pass


@app.exception_handler(_Unauthorized)
async def unauthorized_handler(request: Request, exc: _Unauthorized):
    return RedirectResponse("/admin/login", status_code=303)


# ---------- Dashboard ----------


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, session: Session = Depends(get_session)):
    categories = session.exec(select(Category).order_by(Category.sort_order, Category.name)).all()
    links = session.exec(select(Link).order_by(Link.sort_order, Link.title)).all()

    by_category: dict[int | None, list] = defaultdict(list)
    uncategorized: list = []
    for link in links:
        if link.category_id is None:
            uncategorized.append(link)
        else:
            by_category[link.category_id].append(link)

    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "categories": categories,
            "by_category": dict(by_category),
            "uncategorized": uncategorized,
            "background": safe_background_url(get_setting(session, "dashboard_background")),
        },
    )


# ---------- selfh.st Icons ----------


@app.get("/icons/{slug}.svg")
async def icon_proxy(slug: str):
    """Icon-Proxy: lädt selfh.st-SVGs serverseitig (auch für LAN-Ziele nutzbar)."""
    content = icons.fetch_icon_svg(slug)
    if content is None:
        return Response(status_code=404)
    return Response(content=content, media_type="image/svg+xml")


@app.get("/admin/api/icon-slugs")
async def icon_slugs(request: Request):
    """Alle bekannten selfh.st-Slugs für die Autocomplete (Admin-only)."""
    _require_admin(request)
    return JSONResponse(icons.slug_index())


# ---------- Auth ----------


@app.get("/admin/login", response_class=HTMLResponse)
async def login_form(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/admin/login", response_class=HTMLResponse)
async def login(request: Request, password: str = Form(...)):
    expected = os.environ.get("HOMEBOARD_ADMIN_PASSWORD", "admin")
    if password == expected:
        request.session["admin"] = True
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse(
        request, "login.html", {"error": "Falsches Passwort"}, status_code=401
    )


@app.post("/admin/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


# ---------- Admin: Kategorien ----------


@app.get("/admin")
async def admin_index(request: Request, session: Session = Depends(get_session)):
    _require_admin(request)
    categories = session.exec(select(Category).order_by(Category.sort_order, Category.name)).all()
    links = session.exec(select(Link).order_by(Link.sort_order, Link.title)).all()
    return templates.TemplateResponse(
        request, "admin_index.html", {"categories": categories, "links": links}
    )


@app.get("/admin/categories/new", response_class=HTMLResponse)
async def category_new_form(request: Request):
    _require_admin(request)
    return templates.TemplateResponse(request, "category_form.html", {"category": None})


@app.post("/admin/categories")
async def category_create(
    request: Request,
    name: str = Form(...),
    sort_order: int = Form(0),
    session: Session = Depends(get_session),
):
    _require_admin(request)
    category = Category(name=name.strip(), sort_order=sort_order)
    session.add(category)
    session.commit()
    return RedirectResponse("/admin", status_code=303)


@app.get("/admin/categories/{category_id}/edit", response_class=HTMLResponse)
async def category_edit_form(
    request: Request, category_id: int, session: Session = Depends(get_session)
):
    _require_admin(request)
    category = session.get(Category, category_id)
    if category is None:
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse(request, "category_form.html", {"category": category})


@app.post("/admin/categories/{category_id}")
async def category_update(
    request: Request,
    category_id: int,
    name: str = Form(...),
    sort_order: int = Form(0),
    session: Session = Depends(get_session),
):
    _require_admin(request)
    category = session.get(Category, category_id)
    if category is None:
        return RedirectResponse("/admin", status_code=303)
    category.name = name.strip()
    category.sort_order = sort_order
    session.add(category)
    session.commit()
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/categories/{category_id}/delete")
async def category_delete(
    request: Request, category_id: int, session: Session = Depends(get_session)
):
    _require_admin(request)
    category = session.get(Category, category_id)
    if category is not None:
        # Links dieser Kategorie werden "unkategorisiert"
        for link in session.exec(select(Link).where(Link.category_id == category_id)).all():
            link.category_id = None
            session.add(link)
        session.delete(category)
        session.commit()
    return RedirectResponse("/admin", status_code=303)


# ---------- Admin: Links ----------


@app.get("/admin/links/new", response_class=HTMLResponse)
async def link_new_form(request: Request, session: Session = Depends(get_session)):
    _require_admin(request)
    categories = session.exec(select(Category).order_by(Category.name)).all()
    return templates.TemplateResponse(
        request, "link_form.html", {"link": None, "categories": categories}
    )


@app.post("/admin/links")
async def link_create(
    request: Request,
    title: str = Form(...),
    url: str = Form(...),
    description: str = Form(""),
    icon: str = Form(""),
    category_id: int | None = Form(None),
    sort_order: int = Form(0),
    session: Session = Depends(get_session),
):
    _require_admin(request)
    link = Link(
        title=title.strip(),
        url=url.strip(),
        description=description.strip(),
        icon=_clean_icon(icon),
        category_id=category_id,
        sort_order=sort_order,
    )
    session.add(link)
    session.commit()
    return RedirectResponse("/admin", status_code=303)


@app.get("/admin/links/{link_id}/edit", response_class=HTMLResponse)
async def link_edit_form(request: Request, link_id: int, session: Session = Depends(get_session)):
    _require_admin(request)
    link = session.get(Link, link_id)
    if link is None:
        return RedirectResponse("/admin", status_code=303)
    categories = session.exec(select(Category).order_by(Category.name)).all()
    return templates.TemplateResponse(
        request, "link_form.html", {"link": link, "categories": categories}
    )


@app.post("/admin/links/{link_id}")
async def link_update(
    request: Request,
    link_id: int,
    title: str = Form(...),
    url: str = Form(...),
    description: str = Form(""),
    icon: str = Form(""),
    category_id: int | None = Form(None),
    sort_order: int = Form(0),
    session: Session = Depends(get_session),
):
    _require_admin(request)
    link = session.get(Link, link_id)
    if link is None:
        return RedirectResponse("/admin", status_code=303)
    link.title = title.strip()
    link.url = url.strip()
    link.description = description.strip()
    link.icon = _clean_icon(icon)
    link.category_id = category_id
    link.sort_order = sort_order
    session.add(link)
    session.commit()
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/links/{link_id}/delete")
async def link_delete(request: Request, link_id: int, session: Session = Depends(get_session)):
    _require_admin(request)
    link = session.get(Link, link_id)
    if link is not None:
        session.delete(link)
        session.commit()
    return RedirectResponse("/admin", status_code=303)


# ---------- Admin: Darstellung (Hintergrundbild) ----------


@app.get("/admin/appearance", response_class=HTMLResponse)
async def appearance_form(request: Request, session: Session = Depends(get_session)):
    _require_admin(request)
    current = get_setting(session, "dashboard_background")
    return templates.TemplateResponse(request, "appearance_form.html", {"current": current})


@app.post("/admin/appearance")
async def appearance_update(
    request: Request, background: str = Form(""), session: Session = Depends(get_session)
):
    _require_admin(request)
    set_setting(session, "dashboard_background", safe_background_url(background) or "")
    return RedirectResponse("/admin/appearance", status_code=303)


@app.post("/admin/appearance/upload")
async def appearance_upload(
    request: Request, file: UploadFile = File(...), session: Session = Depends(get_session)
):
    _require_admin(request)
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in BACKGROUND_EXTENSIONS:
        return RedirectResponse("/admin/appearance?error=typ", status_code=303)
    content = await file.read(MAX_BACKGROUND_BYTES + 1)
    if len(content) > MAX_BACKGROUND_BYTES:
        return RedirectResponse("/admin/appearance?error=groesse", status_code=303)
    _clear_uploaded_backgrounds()
    path = os.path.join(UPLOAD_DIR, f"background{suffix}")
    with open(path, "wb") as f:
        f.write(content)
    set_setting(session, "dashboard_background", f"/uploads/background{suffix}")
    return RedirectResponse("/admin/appearance", status_code=303)


@app.post("/admin/appearance/delete")
async def appearance_delete(request: Request, session: Session = Depends(get_session)):
    _require_admin(request)
    set_setting(session, "dashboard_background", "")
    _clear_uploaded_backgrounds()
    return RedirectResponse("/admin/appearance", status_code=303)


def _clear_uploaded_backgrounds() -> None:
    """Alle zuvor hochgeladenen Hintergrunddateien entfernen."""
    try:
        for name in os.listdir(UPLOAD_DIR):
            if name.startswith("background."):
                os.remove(os.path.join(UPLOAD_DIR, name))
    except OSError:
        pass
