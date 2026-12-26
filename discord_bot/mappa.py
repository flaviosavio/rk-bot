"""Immagini della mappa dei Regni, composte dai dati di kralstvata.com."""

import asyncio
import io
import re
import time
from dataclasses import dataclass
from pathlib import Path

import aiohttp
from PIL import Image, ImageDraw

SOURCE_URL = "https://kralstvata.com/?t=map"
TILE_URL = "https://raw.githubusercontent.com/kmanev/RKMap/master/{}/{}/{}.png"
FOLDER = Path(__file__).with_name("mappe")
MAX_AGE = 7 * 24 * 3600
TILE = 512
FULL_ZOOM = 6  # a questo livello un pixel del riquadro è un pixel della mappa
CELL = 80
TOWNS = {
    "mapTownsCoords1": "#29d329",
    "mapTownsCoords2": "#3355ff",
    "mapTownsCoords3": "#e68a00",
}


class MapError(Exception):
    """La mappa non è disponibile."""


@dataclass(frozen=True)
class Area:
    zoom: int
    box: tuple  # sinistra, alto, destra, basso in pixel della mappa intera
    overlay: bool  # strade e città in evidenza: servono solo da lontano

    @property
    def scale(self):
        return 2 ** (FULL_ZOOM - self.zoom)


AREAS = {
    "regni": Area(4, (0, 0, 19200, 21200), True),
    "italia": Area(5, (7140, 12560, 10900, 16060), False),
}
_lock = asyncio.Lock()


def parse_coords(html, name):
    match = re.search(rf"\b{name}\s*=\s*(?:new Array\(|\[)([\d,\s]*)[\])]", html)
    if not match:
        raise MapError(f"{name} assente nella pagina")
    return [int(number) for number in re.findall(r"\d+", match.group(1))]


def cell_center(code):
    """Il sito numera le celle come riga * 300 + colonna."""
    row, column = divmod(code, 300)
    return (
        (column - 60) * CELL + CELL // 2,
        (row - 25) * CELL + CELL // 2,
    )


def tile_numbers(area):
    left, top, right, bottom = (value // area.scale for value in area.box)
    return [
        (x, y)
        for x in range(left // TILE, (right - 1) // TILE + 1)
        for y in range(top // TILE, (bottom - 1) // TILE + 1)
    ]


def compose(area, tiles, html):
    left, top, right, bottom = (value // area.scale for value in area.box)
    image = Image.new("RGB", (right - left, bottom - top))
    for (x, y), data in tiles.items():
        with Image.open(io.BytesIO(data)) as tile:
            image.paste(tile.convert("RGB"), (x * TILE - left, y * TILE - top))
    if area.overlay:
        draw = ImageDraw.Draw(image)

        def place(code):
            x, y = cell_center(code)
            return x // area.scale - left, y // area.scale - top

        links = parse_coords(html, "mapLinksCoords")
        for start, end in zip(links[::2], links[1::2]):
            draw.line((place(start), place(end)), fill="#e6b800", width=2)
        for name, color in TOWNS.items():
            for code in parse_coords(html, name):
                x, y = place(code)
                draw.rectangle(
                    (x - 5, y - 5, x + 5, y + 5), fill=color, outline="black"
                )
    output = io.BytesIO()
    image.save(output, "JPEG", quality=85, optimize=True)
    return output.getvalue()


async def _download(session, url):
    async with session.get(url) as response:
        response.raise_for_status()
        return await response.read()


async def _build(session, area):
    limit = asyncio.Semaphore(8)

    async def tile(x, y):
        async with limit:
            return await _download(session, TILE_URL.format(area.zoom, x, y))

    html = ""
    if area.overlay:
        html = (await _download(session, SOURCE_URL)).decode("utf-8", "replace")
    numbers = tile_numbers(area)
    data = await asyncio.gather(*(tile(x, y) for x, y in numbers))
    return await asyncio.to_thread(
        compose, area, dict(zip(numbers, data)), html
    )


async def get_map(session, name):
    """Il file della mappa, rifatto se manca o ha più di una settimana."""
    path = FOLDER / f"{name}.jpg"
    async with _lock:
        if path.exists() and time.time() - path.stat().st_mtime < MAX_AGE:
            return path
        try:
            image = await _build(session, AREAS[name])
        except (aiohttp.ClientError, TimeoutError, OSError, MapError) as error:
            if path.exists():  # meglio una mappa vecchia che nessuna
                return path
            raise MapError(str(error) or type(error).__name__) from error
        FOLDER.mkdir(exist_ok=True)
        path.write_bytes(image)
        return path
