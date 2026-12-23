"""Articoli della Kingdoms Associated Press, il giornale dei Regni."""

import asyncio
import difflib
import html
import re
import time
import unicodedata
from dataclasses import dataclass

import aiohttp

BASE_URL = "https://www.degloriaregni.com/KAP/"
COUNT = 10
MAX_AGE = 24 * 3600
WHOLE_KINGDOM = "-1"
FREE_TOWNS = {"ville franche", "ciudad franca"}  # una per regno, senza nome proprio
# Il giornale scrive i nomi nella lingua del posto: (regno, provincia) -> italiano.
ITALIAN_NAMES = {
    ("0", "-1"): ("francia", "regno di francia"),
    ("1", "-1"): ("inghilterra", "regno d inghilterra"),
    ("2", "-1"): ("sacro romano impero", "sri", "sring", "impero"),
    ("4", "-1"): ("aragona", "corona d aragona"),
    ("5", "-1"): ("bulgaria",),
    ("6", "-1"): ("polonia",),
    ("7", "-1"): ("danimarca",),
    ("8", "-1"): ("portogallo",),
    ("9", "-1"): ("grecia",),
    ("10", "-1"): ("valacchia",),
    ("11", "-1"): ("impero ottomano",),
    ("12", "-1"): ("scozia",),
    ("13", "-1"): ("ungheria e croazia",),
    ("14", "-1"): ("castiglia", "castiglia e leon"),
    ("15", "-1"): ("novgorod",),
    ("16", "-1"): ("irlanda",),
    ("17", "-1"): ("due sicilie",),
    ("18", "-1"): ("serbia",),
    ("19", "-1"): ("albania",),
    ("20", "-1"): ("venezia",),
    ("21", "-1"): ("bosnia",),
    ("22", "-1"): ("unione di kalmar",),
    ("23", "-1"): ("boemia",),
    ("2", "14"): ("savoia",),
    ("2", "16"): ("provenza",),
    ("2", "32"): ("svizzera",),
    ("2", "37"): ("baviera",),
    ("2", "44"): ("austria",),
    ("2", "70"): ("firenze", "repubblica di firenze"),
    ("13", "51"): ("croazia",),
    ("13", "55"): ("ungheria",),
    ("22", "38"): ("danimarca",),
    ("22", "84"): ("finlandia",),
    ("22", "85"): ("svezia",),
}
_OPTION = re.compile(r'<option value="(\d+)"[^>]*>(.*?)</option>', re.S)
_PROVINCE = re.compile(
    r"<id>(\d+)</id>\s*<intitule>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</intitule>", re.S
)
_ARTICLE = re.compile(
    r'id="depeche_titre(\d+)".*?class="heure">(.*?)</span>\s*<span>(.*?)</span></b>',
    re.S,
)
_lock = asyncio.Lock()
_cache = (0.0, ())


class PressError(Exception):
    """Il giornale non risponde o le pagine sono cambiate."""


@dataclass(frozen=True)
class Place:
    kingdom: str
    province: str
    name: str

    @property
    def is_kingdom(self):
        return self.province == WHOLE_KINGDOM


@dataclass(frozen=True)
class Article:
    id: str
    date: str
    title: str

    @property
    def url(self):
        return f"{BASE_URL}index.php?id_depeche={self.id}"


def clean(text):
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", "", text)).split())
    try:  # alcuni nomi sono codificati due volte: "AragÃ³n"
        return text.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return text


def normalize(text):
    """Confronto senza maiuscole, accenti e punteggiatura."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.translate(
        str.maketrans({"æ": "ae", "ı": "i", "đ": "d", "ł": "l", "ø": "o"})
    )
    return " ".join(re.findall(r"\w+", text))


def parse_kingdoms(page):
    return [Place(i, WHOLE_KINGDOM, clean(n)) for i, n in _OPTION.findall(page)]


def parse_provinces(xml, kingdom):
    places = [Place(kingdom, i, clean(n)) for i, n in _PROVINCE.findall(xml)]
    return [p for p in places if normalize(p.name) not in FREE_TOWNS]


def parse_articles(page):
    articles = [
        Article(number, clean(date), clean(title) or "(senza titolo)")
        for number, date, title in _ARTICLE.findall(page)
    ]
    if not articles and page.strip():
        raise PressError("elenco degli articoli non riconosciuto")
    return articles


def find_places(places, wanted):
    """Un solo luogo se il nome è chiaro, altrimenti tutti quelli possibili."""
    wanted = normalize(wanted)
    if not wanted:
        return []
    names = {
        p: (normalize(p.name), *ITALIAN_NAMES.get((p.kingdom, p.province), ()))
        for p in places
    }
    words = set(wanted.split())
    found = [p for p in places if wanted in names[p]] or [
        p for p in places if any(words <= set(n.split()) for n in names[p])
    ]
    if not found and wanted.startswith("provincia "):
        provinces = [p for p in places if not p.is_kingdom]
        # Il nome italiano può essere solo sul regno: "provincia Grecia".
        names_of = find_places(places, wanted.removeprefix("provincia "))
        same = {normalize(p.name) for p in names_of}
        return [p for p in provinces if normalize(p.name) in same]
    # Venezia, Bosnia e altri: regno e provincia hanno lo stesso nome.
    # Vince il regno; per l'altra si scrive "provincia Venezia".
    unique = {}
    for place in found:
        unique.setdefault(normalize(place.name), place)
    return list(unique.values())


def similar_names(places, wanted):
    names = {normalize(p.name): p.name for p in places}
    for place in places:
        for name in ITALIAN_NAMES.get((place.kingdom, place.province), ()):
            names.setdefault(name, place.name)
    close = difflib.get_close_matches(normalize(wanted), names, n=5, cutoff=0.6)
    return list(dict.fromkeys(names[n] for n in close))


async def _request(session, method, path, **options):
    try:
        async with session.request(method, BASE_URL + path, **options) as response:
            response.raise_for_status()
            # L'XML si dichiara ISO-8859-1, ma il contenuto è UTF-8.
            return (await response.read()).decode("utf-8", "replace")
    except (aiohttp.ClientError, asyncio.TimeoutError) as error:
        raise PressError(f"{path}: {error!r}") from error


async def _load_places(session):
    page = await _request(
        session, "POST", "Include/contenu_aap.php", data={"id_jeu": "0"}
    )
    kingdoms = parse_kingdoms(page.partition('id="royaume"')[2].partition("</select>")[0])
    if not kingdoms:
        raise PressError("elenco dei regni non riconosciuto")
    limit = asyncio.Semaphore(4)

    async def provinces(kingdom):
        query = {"royaumeid": kingdom.kingdom, "ws": "getComtes", "game": "0"}
        async with limit:
            xml = await _request(
                session, "GET", "Include/WebservicesDGR.php", params=query
            )
        return parse_provinces(xml, kingdom.kingdom)

    groups = await asyncio.gather(*map(provinces, kingdoms))
    return (*kingdoms, *(place for group in groups for place in group))


async def get_places(session):
    """Regni e province; l'elenco si rilegge una volta al giorno."""
    global _cache
    async with _lock:
        loaded, places = _cache
        if not places or time.monotonic() - loaded > MAX_AGE:
            places = await _load_places(session)
            _cache = (time.monotonic(), places)
        return places


async def latest_articles(session, place, count=COUNT):
    """I più recenti per primi. Il sito ne dà cinque per volta e ricorda nella
    sessione a che punto si è: ogni ricerca usa quindi cookie propri."""
    articles = {}
    async with aiohttp.ClientSession(
        connector=session.connector,
        connector_owner=False,
        timeout=session.timeout,
        trust_env=session.trust_env,
    ) as reader:
        while len(articles) < count:
            query = {
                "id_jeu": "rr",
                "id_royaume": place.kingdom,
                "id_comte": place.province,
                "nbr_depeche": "0",
                "initialiser": "0" if articles else "1",
            }
            page = parse_articles(
                await _request(reader, "GET", "Include/ajoutDepeche.php", params=query)
            )
            new = {a.id: a for a in page if a.id not in articles}
            if not new:
                break
            articles.update(new)
    return list(articles.values())[:count]
