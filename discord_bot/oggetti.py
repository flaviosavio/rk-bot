"""Oggetti del gioco: testi pubblici del sito ufficiale e schede della wiki."""

import asyncio
import difflib
import html
import json
import re
import time
from dataclasses import dataclass, field

import aiohttp

import conoscenza
from notizie import normalize

SOURCE_URL = "https://www.renaissancekingdoms.com/FragmentsRAR.php"
MAX_AGE = 24 * 3600
# Come le chiama il gioco, con gli altri nomi con cui si possono cercare.
STATS = {
    "Fame": ("sazieta",),
    "Forza": (),
    "Carisma": (),
    "Intelligenza": (),
    "Felicità": (),
    "Alcol": ("alcool",),
}
JOBS = {
    "allevatore": ("allevatori",),
    "apicoltore": ("apicoltori",),
    "carpentiere": ("carpentieri", "falegname"),
    "casaro": ("casari", "formaggiaio"),
    "contadino": ("contadini",),
    "distillatore": ("distillatori",),
    "fabbro": ("fabbri",),
    "macellaio": ("macellai",),
    "mugnaio": ("mugnai",),
    "panettiere": ("panettieri", "fornaio"),
    "scultore": ("scultori",),
    "tessitore": ("tessitori", "sarto"),
    "vignaiolo": ("vignaioli",),
    "vivaista": ("vivaisti", "giardiniere"),
}
# Nomi che il gioco lascia in inglese anche nella versione italiana.
ITALIAN_NAMES = {
    "Axe": ("ascia", "asce"),
    "Pickaxe": ("piccone", "picconi"),
    "Shaft": ("manico", "manici"),
    "Shield": ("scudo", "scudi"),
    "Shovel": ("badile", "badili"),
    "Sword": ("spada", "spade"),
}
_JOB_NAMES = {name: job for job, others in JOBS.items() for name in (job, *others)}
_BY = rf"da(?:l|i|gli|lla)?\s+(?:un[ao]?\s+|un')?({'|'.join(_JOB_NAMES)})\b"
_MADE_BY = re.compile(
    rf"\b(?:prodott|creat|coltivat)[oaie]\s+(?:\w+mente\s+|solo\s+)?{_BY}"
    rf"(?:\s+o(?:ppure)?\s+(?:{_BY}))?",
    re.I,
)
_EFFECT = re.compile(
    r"\b(Fame|Forza|Carisma|Intelligenza|Felicità|Alcool|Alcol)\s*:\s*([+-])\s*(\d+)"
)
_PRICE = re.compile(r"\d+(?:\.\d+)?")
_lock = asyncio.Lock()
_cache = (0.0, None)


class ItemError(Exception):
    """Il sito non risponde o i testi sono cambiati."""


@dataclass(frozen=True)
class Item:
    number: int
    name: str
    plural: str = ""
    description: str = ""
    english: str = ""
    english_plural: str = ""
    effects: dict = field(default_factory=dict)  # caratteristica -> punti
    jobs: tuple = ()

    @property
    def is_food(self):
        return (
            "Fame" in self.effects
            or "Alcol" in self.effects
            or "prelibatezza" in self.description
        )


@dataclass(frozen=True)
class WikiCard:
    url: str
    ingredients: str = ""
    lowest: str = ""
    highest: str = ""
    weight: str = ""


def clean(text):
    text = re.sub(r"\[/?\w+\]|<[^>]*>", " ", html.unescape(text))
    text = re.sub(r"%\w+%", "X", text)  # valori che il gioco inserisce al momento
    text = " ".join(text.split())
    return re.sub(r"\s+([.,;)])", r"\1", text)


def read_effects(description):
    """Effetti certi: quelli tra parentesi dipendono da una condizione."""
    return {
        "Alcol" if stat == "Alcool" else stat: int(sign + points)
        for stat, sign, points in _EFFECT.findall(
            re.sub(r"\([^)]*\)", "", description)
        )
    }


def read_jobs(description):
    names = [n for match in _MADE_BY.findall(description) for n in match if n]
    return tuple(dict.fromkeys(_JOB_NAMES[n.casefold()] for n in names))


def parse_items(italian, english):
    def text(source, key, number):
        value = source.get(f"{key}{number}")
        return clean(value) if isinstance(value, str) else ""

    items = []
    for key in italian:
        match = re.fullmatch(r"nomsObjetsNormauxSingulier(\d+)", key)
        if not match:
            continue
        number = match[1]
        name = text(italian, "nomsObjetsNormauxSingulier", number)
        if not normalize(name):
            continue
        plural = text(italian, "nomsObjetsNormauxPluriel", number)
        name, plural = ITALIAN_NAMES.get(name, (name, plural))
        description = text(italian, "DescriptionItem", number)
        items.append(
            Item(
                int(number),
                name,
                plural,
                description,
                text(english, "nomsObjetsNormauxSingulier", number),
                text(english, "nomsObjetsNormauxPluriel", number),
                read_effects(description),
                read_jobs(description),
            )
        )
    if not items:
        raise ItemError("nessun oggetto nei testi del sito")
    return sorted(items, key=lambda i: normalize(i.name))


def find_items(items, wanted):
    """Gli oggetti con quel nome; se non ce ne sono, quelli che lo contengono."""
    wanted = normalize(wanted)
    if not wanted:
        return []
    names = [(i, normalize(i.name), normalize(i.plural)) for i in items]
    exact = [i for i, *both in names if wanted in both]
    if exact:
        return [i for i in exact if i.description] or exact
    words = set(wanted.split())
    found = [i for i, *both in names if any(words <= set(n.split()) for n in both)]
    return found or [i for i, *both in names if any(wanted in n for n in both)]


def similar_names(items, wanted):
    names = {normalize(i.name): i.name for i in items}
    close = difflib.get_close_matches(normalize(wanted), names, n=5, cutoff=0.6)
    return [names[n] for n in close]


def _find_key(wanted, table):
    wanted = normalize(wanted)
    for key, others in table.items():
        if wanted == normalize(key) or wanted in others:
            return key
    return None


def find_stat(wanted):
    return _find_key(wanted, STATS)


def find_job(wanted):
    return _find_key(wanted, JOBS)


def foods_by_points(items, stat):
    """Punti -> cibi e bevande, dal più efficace."""
    groups = {}
    for item in items:
        points = item.effects.get(stat, 0)
        if item.is_food and points > 0:
            groups.setdefault(points, []).append(item)
    return dict(sorted(groups.items(), reverse=True))


def made_by(items, job):
    return [i for i in items if job in i.jobs]


def translate_ingredients(items, text):
    """Ingredienti in italiano; vuoto se anche uno solo resta in inglese."""
    names = {}
    for item in items:
        names.setdefault(item.english.casefold(), item.name)
        names.setdefault(item.english_plural.casefold(), item.plural or item.name)
    parts = re.split(r"(\s*,\s*(?:and\s+)?|\s+and\s+|\s+or\s+|\s*/\s*)", text.strip(" ."))
    result = []
    for position, part in enumerate(parts):
        if position % 2:
            word = part.strip()
            result.append(
                " e " if word.endswith("and") else " o " if word in ("or", "/") else ", "
            )
            continue
        part = re.sub(r"^an?\s+", "", part.strip().casefold())
        if not part or part not in names:
            return ""
        result.append(names[part])
    return "".join(result)


def parse_card(items, url, text):
    def value(*keys):
        match = re.search(rf"^(?:{'|'.join(keys)}): *(.*)$", text, re.M)
        return match[1].strip() if match else ""

    def number(key):
        found = value(key)
        return found if _PRICE.fullmatch(found) else ""

    return WikiCard(
        url,
        translate_ingredients(items, value("artisanIngredients", "[Rr]ecipes")),
        number("minPrice"),
        number("maxPrice"),
        number("[Ww]eight"),
    )


def wiki_card(items, item):
    """La scheda della wiki, se l'archivio di .chiedi c'è e la contiene."""
    for title in dict.fromkeys((item.english, item.english_plural)):
        page = conoscenza.page(title, "en") if title else None
        if page:
            return parse_card(items, page.url, page.text)
    return None


async def _texts(session, language):
    try:
        async with session.get(SOURCE_URL, params={"lan": language}) as response:
            response.raise_for_status()
            data = json.loads(await response.read())
        if data["Langue"] != language:
            raise ItemError(f"lingua inattesa: {data['Langue']!r}")
        return dict(data["FonctionsObjets"])
    except (
        aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError
    ) as error:
        raise ItemError(f"{SOURCE_URL} ({language}): {error!r}") from error


async def get_items(session):
    """Tutti gli oggetti; si rileggono una volta al giorno."""
    global _cache
    async with _lock:
        loaded, items = _cache
        if items is None or time.monotonic() - loaded > MAX_AGE:
            # Una lingua alla volta: il sito la ricorda anche in un cookie.
            italian = await _texts(session, "it")
            items = parse_items(italian, await _texts(session, "en"))
            _cache = (time.monotonic(), items)
        return items
