"""Lettura dei dati pubblici dei personaggi da RK-Tools (ryence.de)."""

import re
from dataclasses import dataclass
from html.parser import HTMLParser

import aiohttp

BASE_URL = "https://www.ryence.de/RK/evaluation/"
MAX_RESULTS = 50  # il sito tronca l'elenco delle persone trovate
MAX_SIGHTINGS = 200  # e quello degli avvistamenti di una persona


class RyenceError(Exception):
    """Il sito non risponde o la pagina non ha la struttura attesa."""


@dataclass(frozen=True)
class Person:
    id: str
    name: str
    created: str
    former_names: tuple
    town: str
    province: str
    kingdom: str
    kingdom_name: str


@dataclass(frozen=True)
class Sighting:
    date: str
    town: str
    province: str
    kingdom: str
    status: str


@dataclass(frozen=True)
class Stats:
    job: str
    fields: tuple
    level: str
    studies: str
    status: str
    updated: str  # ultimo caricamento dei dati della città


@dataclass(frozen=True)
class SearchResult:
    person: Person | None
    suggestions: tuple = ()
    truncated: bool = False


@dataclass
class _Cell:
    text: str = ""
    title: str = ""
    value: str = ""

    @property
    def clean(self):
        return " ".join(self.text.split())

    @property
    def full(self):
        """Il nome esteso sta nel title, la cella mostra solo la sigla."""
        return self.title or self.clean


class _TableParser(HTMLParser):
    def __init__(self, table_id):
        super().__init__()
        self.table_id = table_id
        self.found = False
        self.rows = []
        self._inside = False
        self._cell = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and attrs.get("id") == self.table_id:
            self.found = self._inside = True
        if not self._inside:
            return
        if tag == "tr":
            self.rows.append([])
        elif tag == "td" and self.rows:
            self._cell = _Cell()
            self.rows[-1].append(self._cell)
        elif self._cell is not None:
            self._cell.title = self._cell.title or attrs.get("title") or ""
            if tag == "input":
                self._cell.value = attrs.get("value") or ""

    def handle_endtag(self, tag):
        if tag == "table":
            self._inside = False
        if tag in ("td", "table"):
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.text += data


def _rows(html, table_id, columns):
    parser = _TableParser(table_id)
    parser.feed(html)
    if not parser.found:
        raise RyenceError(f"tabella {table_id} assente")
    rows = [row for row in parser.rows if row]
    if any(len(row) != columns for row in rows):
        raise RyenceError(f"colonne inattese nella tabella {table_id}")
    return rows


def parse_people(html):
    return [
        Person(
            id=row[0].value,
            name=row[1].clean,
            created=row[2].clean,
            former_names=tuple(
                n.strip() for n in row[3].clean.split(",") if n.strip()
            ),
            town=row[5].clean,
            province=row[6].full,
            kingdom=row[7].clean,
            kingdom_name=row[7].full,
        )
        for row in _rows(html, "selectiontable", 8)
    ]


def parse_sightings(html):
    sightings = [
        Sighting(
            date=row[0].clean,
            town=row[2].clean,
            province=row[3].full,
            kingdom=row[4].clean,
            status=row[5].clean,
        )
        for row in _rows(html, "sightingstable", 6)
    ]
    return sorted(sightings, key=lambda s: s.date, reverse=True)


def parse_stats(html, name):
    """Le statistiche di un residente, None se non è nell'elenco."""
    updated = re.search(
        r"Letzte Einspielung.*?(\d{4}-\d\d-\d\d|</tr>)", html, re.DOTALL
    )
    date = updated.group(1) if updated else ""
    for row in _rows(html, "datatable", 8):
        # La cella è "Nome" oppure "Nome (nome precedente)".
        if row[0].clean.split(" ")[0].casefold() == name.casefold():
            return Stats(
                job=row[1].clean,
                fields=tuple(c.clean for c in row[2:4] if c.clean),
                level=row[4].clean,
                studies=row[5].clean,
                status=row[6].clean,
                updated="" if date == "</tr>" else date,
            )
    return None


def pick_person(people, name):
    """Il sito cerca per parte di nome: qui serve il nome esatto.

    Il nome attuale ha la precedenza su un nome precedente.
    """
    wanted = name.casefold()
    for person in people:
        if person.name.casefold() == wanted:
            return SearchResult(person)
    former = [
        p for p in people if wanted in (n.casefold() for n in p.former_names)
    ]
    if len(former) == 1:
        return SearchResult(former[0])
    return SearchResult(
        None,
        tuple(p.name for p in (former or people)[:5]),
        len(people) >= MAX_RESULTS,
    )


async def _post(session, page, data):
    try:
        async with session.post(BASE_URL + page, data=data) as response:
            response.raise_for_status()
            return await response.text(encoding="utf-8")
    except (aiohttp.ClientError, TimeoutError, UnicodeDecodeError) as error:
        raise RyenceError(str(error) or type(error).__name__) from error


async def find_person(session, name):
    html = await _post(
        session, "person/person_browser.php", {"pname": name, "pSelectedIds": ""}
    )
    return pick_person(parse_people(html), name)


async def all_sightings(session, person):
    """Dal più recente al più vecchio."""
    html = await _post(
        session, "person/person_overview.php", {"pSelectedIds": person.id}
    )
    return parse_sightings(html)


async def last_sighting(session, person):
    sightings = await all_sightings(session, person)
    return sightings[0] if sightings else None


async def resident_stats(session, person):
    html = await _post(
        session,
        "overview_residents.php",
        {
            "KoenigreichName": person.kingdom_name,
            "ProvinzName": person.province,
            "StadtName": person.town,
            "FORM_SENT": "Aktualisieren",
        },
    )
    return parse_stats(html, person.name)
