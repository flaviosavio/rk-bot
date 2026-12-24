"""Viaggi via terra, con le strade e i tempi del calcolatore di kralstvata.com."""

import asyncio
import difflib
import json
import re
import time
from collections import deque
from dataclasses import dataclass

import aiohttp

from notizie import normalize

SOURCE_URL = "https://kralstvata.com/?t=pathfind"
MAP_URL = "https://kralstvata.com/?t=map"  # ha anche le province delle città
MAX_AGE = 24 * 3600
# Nomi italiani e trascrizioni delle città scritte in altro modo nel gioco.
OTHER_NAMES = {
    "Mantua": ("mantova",),
    "Wien": ("vienna",),
    "München": ("monaco", "monaco di baviera"),
    "Nürnberg": ("norimberga",),
    "Augsburg": ("augusta",),
    "Regensburg": ("ratisbona",),
    "Konstanz": ("costanza",),
    "Mainz": ("magonza",),
    "Frankfurt": ("francoforte",),
    "Stuttgart": ("stoccarda",),
    "Genève": ("ginevra",),
    "Luzern": ("lucerna",),
    "Fribourg": ("friburgo",),
    "Freiburg": ("friburgo",),
    "Lyon": ("lione",),
    "Marseille": ("marsiglia",),
    "Dijon": ("digione",),
    "Toulouse": ("tolosa",),
    "Antwerpen": ("anversa",),
    "Gent": ("gand",),
    "Barcelona": ("barcellona",),
    "Zaragoza": ("saragozza",),
    "Lisboa": ("lisbona",),
    "Warszawa": ("varsavia",),
    "Kraków": ("cracovia",),
    "Rijeka": ("fiume",),
    "Dyrrah": ("durazzo",),
    "Edirne": ("adrianopoli",),
    "Видин": ("vidin",),
    "Лом": ("lom",),
    "Кутловица": ("kutlovitsa", "kutlovica"),
    "Враца": ("vratsa", "vraca"),
    "София": ("sofia",),
    "Самоков": ("samokov",),
    "Ловеч": ("lovech", "lovec"),
    "Велико Търново": ("veliko tarnovo",),
    "Новгород": ("novgorod",),
    "Смедерево": ("smederevo",),
    "Јагодна": ("jagodna",),
    "Рудник": ("rudnik",),
    "Σέρρες": ("serres",),
    "Κιλκίς": ("kilkis",),
    "Άγιος Γεώργιος": ("agios georgios",),
}
_LINK = re.compile(r"\blink\[(\d+)\]\s*=\s*\[([\d,\s]*)\]")
_SEPARATOR = re.compile(r"\s*(?:->|→|>|,|;|/)\s*|\s+[-–—]+\s+")
_lock = asyncio.Lock()
_cache = (0.0, None)


class RouteError(Exception):
    """Il calcolatore non risponde o le pagine sono cambiate."""


@dataclass(frozen=True)
class Town:
    node: int
    name: str
    province: str = ""


@dataclass(frozen=True)
class Roads:
    towns: dict  # casella -> Town
    links: dict  # casella -> caselle confinanti


@dataclass(frozen=True)
class Route:
    steps: int
    towns: tuple  # (Town, caselle dalla partenza), estremi compresi


def days(steps, paying=False):
    """Due caselle al giorno, tre con Nobiltà di spada."""
    speed = 3 if paying else 2
    return (steps + speed - 1) // speed


def _values(page, name):
    pattern = rf'\b{name}\[(\d+)\]\s*=\s*("(?:[^"\\]|\\.)*"|\d+)\s*;'
    return {int(key): json.loads(value) for key, value in re.findall(pattern, page)}


def parse_roads(page, map_page=""):
    links = {
        int(cell): tuple(int(n) for n in near.split(",") if n.strip())
        for cell, near in _LINK.findall(page)
    }
    try:
        names = _values(page, "ti_n")
        counties, county_names = _values(map_page, "ti_c"), _values(map_page, "ci_n")
    except ValueError as error:
        raise RouteError(f"nomi non leggibili: {error}") from error
    towns = {
        node: Town(node, str(name), str(county_names.get(counties.get(node), "")))
        for node, name in names.items()
        if node in links
    }
    if not towns:
        raise RouteError("strade o città assenti nella pagina")
    return Roads(towns, links)


def find_towns(roads, wanted):
    """Una sola città se il nome è chiaro, altrimenti tutte quelle possibili."""
    wanted = normalize(wanted)
    if not wanted:
        return []
    towns = roads.towns.values()
    exact = [
        t
        for t in towns
        if wanted == normalize(t.name) or wanted in OTHER_NAMES.get(t.name, ())
    ]
    if exact:
        return exact
    words = set(wanted.split())
    found = []
    for town in towns:  # "Spezia", oppure "Clermont Champagne" per distinguere
        name = set(normalize(town.name).split())
        if words & name and words <= name | set(normalize(town.province).split()):
            found.append(town)
    return found


def similar_towns(roads, wanted):
    names = {}
    for town in roads.towns.values():
        for name in (normalize(town.name), *OTHER_NAMES.get(town.name, ())):
            names[name] = town.name
    close = difflib.get_close_matches(normalize(wanted), names, n=5, cutoff=0.6)
    return list(dict.fromkeys(names[n] for n in close))


def split_request(roads, text):
    """Partenza e arrivo: "A - B", "da A a B" o "A B". None se non è chiaro."""
    parts = _SEPARATOR.split(text.strip())
    if len(parts) == 2:
        return tuple(parts) if all(parts) else None
    if len(parts) > 2:
        return None
    match = re.fullmatch(r"(?:da\s+)?(.+?)\s+ad?\s+(.+)", text.strip(), re.I)
    if match:
        return match.groups()
    if find_towns(roads, text):  # una città sola, per esempio "La Spezia"
        return None
    words = text.split()
    splits = [
        (" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))
    ]
    if len(splits) == 1:
        return splits[0]
    known = [s for s in splits if all(find_towns(roads, name) for name in s)]
    return known[0] if len(known) == 1 else None


def shortest_route(roads, start, end):
    """Il percorso più breve; a parità, quello che tocca più città."""
    best = {start.node: (0, 0, None)}  # casella -> (caselle, -città, precedente)
    queue = deque([start.node])
    while queue:
        cell = queue.popleft()
        steps, towns, _ = best[cell]
        for near in roads.links[cell]:
            if near not in roads.links:
                continue
            option = (steps + 1, towns - (near in roads.towns), cell)
            known = best.get(near)
            if known is None:
                queue.append(near)
            if known is None or option[:2] < known[:2]:
                best[near] = option
    if end.node not in best:
        return None
    passed = []
    cell = end.node
    while cell is not None:
        steps, _, previous = best[cell]
        if cell in roads.towns:
            passed.append((roads.towns[cell], steps))
        cell = previous
    return Route(best[end.node][0], tuple(reversed(passed)))


async def _page(session, url):
    try:
        async with session.get(url) as response:
            response.raise_for_status()
            return (await response.read()).decode("utf-8", "replace")
    except (aiohttp.ClientError, asyncio.TimeoutError) as error:
        raise RouteError(f"{url}: {error!r}") from error


async def get_roads(session):
    """Strade e città; si rileggono una volta al giorno."""
    global _cache
    async with _lock:
        loaded, roads = _cache
        if roads is None or time.monotonic() - loaded > MAX_AGE:
            roads = parse_roads(
                *await asyncio.gather(
                    _page(session, SOURCE_URL), _page(session, MAP_URL)
                )
            )
            _cache = (time.monotonic(), roads)
        return roads
