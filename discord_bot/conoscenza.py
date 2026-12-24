"""Archivio locale delle pagine sui Regni, con ricerca per parole."""

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

DATABASE = Path(__file__).with_name("conoscenza.db")
CHUNK = 1800  # caratteri: un brano resta leggibile e costa poco all'AI


@dataclass(frozen=True)
class Passage:
    title: str
    url: str
    updated: str
    text: str


def split_text(text, size=CHUNK):
    """Divide per paragrafi; un paragrafo troppo lungo viene spezzato."""
    chunks, current = [], ""
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        while paragraph:
            piece = paragraph[:size]
            if len(paragraph) > size:
                cut = max(piece.rfind("\n"), piece.rfind(" "))
                piece = piece[:cut] if cut > 0 else piece
            paragraph = paragraph[len(piece):].strip()
            if current and len(current) + len(piece) + 2 > size:
                chunks.append(current)
                current = ""
            current = f"{current}\n\n{piece}" if current else piece
    if current:
        chunks.append(current)
    return chunks


def build(pages, path=DATABASE):
    """Crea l'archivio da (lingua, titolo, url, data, testo).

    Il file precedente viene sostituito solo quando il nuovo è completo.
    """
    path = Path(path)
    temporary = path.with_suffix(".nuovo")
    temporary.unlink(missing_ok=True)
    count = 0
    with closing(sqlite3.connect(temporary)) as db:
        db.execute(
            "CREATE VIRTUAL TABLE brani USING fts5(titolo, testo, "
            "lingua UNINDEXED, url UNINDEXED, data UNINDEXED, "
            "tokenize = 'porter unicode61 remove_diacritics 2')"
        )
        for language, title, url, updated, text in pages:
            chunks = split_text(text)
            count += bool(chunks)
            db.executemany(
                "INSERT INTO brani VALUES (?, ?, ?, ?, ?)",
                [(title, chunk, language, url, updated) for chunk in chunks],
            )
        db.commit()
    temporary.replace(path)
    return count


def search(query, language, limit=6, path=DATABASE):
    """I brani più pertinenti. Basta una parola in comune; il titolo pesa di più."""
    words = dict.fromkeys(re.findall(r"\w+", query.casefold()))
    if not words:
        return []
    match = " OR ".join(f'"{word}"' for word in words)
    with closing(sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT titolo, url, data, testo FROM brani "
            "WHERE brani MATCH ? AND lingua = ? "
            "ORDER BY bm25(brani, 5.0, 1.0) LIMIT ?",
            (match, language, limit),
        ).fetchall()
    return [Passage(*row) for row in rows]


def page(title, language, path=DATABASE):
    """Una pagina intera, cercata per titolo; None se manca."""
    if not Path(path).exists():
        return None
    with closing(sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT titolo, url, data, testo FROM brani "
            "WHERE lower(titolo) = lower(?) AND lingua = ? ORDER BY rowid",
            (title, language),
        ).fetchall()
    if not rows:
        return None
    return Passage(*rows[0][:3], "\n\n".join(row[3] for row in rows))
