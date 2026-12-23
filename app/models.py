"""SQLModel-Modelle für Kategorien, Links und Einstellungen."""

from sqlmodel import Field, SQLModel


class Setting(SQLModel, table=True):
    """Key-Value-Einstellungen (z. B. Dashboard-Hintergrund)."""

    key: str = Field(primary_key=True)
    value: str = ""


class Category(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    sort_order: int = 0


class Link(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(index=True)
    url: str
    description: str = ""
    icon: str = ""  # selfh.st Icon-Slug (z. B. "jellyfin"); leer = Favicon/Monogramm
    category_id: int | None = Field(default=None, foreign_key="category.id", index=True)
    sort_order: int = 0
