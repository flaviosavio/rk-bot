"""Crea conoscenza.db dalla wiki ufficiale (inglese e francese) e da storia.md.

Uso: python raccogli.py
Legge solo pagine pubbliche, una richiesta alla volta e con una pausa.
"""

import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

import conoscenza

WIKI = "https://wiki.renaissancekingdoms.com"
LANGUAGES = ("en", "fr")
PAUSE = 1  # secondi tra una richiesta e l'altra
HISTORY = Path(__file__).with_name("storia.md")
MEDIA = re.compile(r"\[\[\s*(?:file|image|fichier|media|category|catégorie)\s*:", re.I)


def _template(match):
    """Le schede della wiki sono template: tiene i campi compilati."""
    name, *fields = match.group(1).split("|")
    if name.strip().casefold() == "note":  # etichetta di qualità della voce
        return ""
    lines = []
    for field in fields:
        key, equals, value = field.partition("=")
        value = (value if equals else key).strip()
        if not value or value == "-":
            continue
        key = key.strip()
        if key.casefold().startswith("image"):
            continue
        named = equals and not key.isdecimal()
        lines.append(f"{key}: {value}" if named else value)
    if not lines:
        return "" if ":" in name or name.isupper() else name.strip()
    return "\n" + "\n".join(lines) + "\n"


def _link(match):
    if MEDIA.match(match.group(0)):
        return ""
    return match.group(1).split("|")[-1].lstrip(":")


def clean(wikitext):
    """Testo leggibile dal codice di una pagina MediaWiki."""
    text = re.sub(r"<!--.*?-->|<ref[^>]*/>|<ref.*?</ref>", "", wikitext, flags=re.S)
    text = re.sub(r"<(gallery|style|script)\b.*?</\1>", "", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</?[a-zA-Z][^<>]*>", "", text)
    text = re.sub(r"\{\|[^\n]*|^\s*\|\}|^\s*\|-[^\n]*|__[A-Z]+__", "", text, flags=re.M)
    # Dall'interno verso l'esterno: link e template possono essere annidati.
    for _ in range(12):
        previous = text
        text = re.sub(r"\[\[([^\[\]]*)\]\]", _link, text)
        text = re.sub(r"\{\{([^{}]*)\}\}", _template, text)
        if text == previous:
            break
    text = re.sub(r"\[https?://\S+\s+([^\]]+)\]", r"\1", text)
    # Celle di tabella: | stile | testo || testo
    text = re.sub(
        r"^\s*[|!]\+?\s*(?:[\w-]+\s*=\s*\"[^\"]*\"\s*)*\|?\s*", "", text, flags=re.M
    )
    text = re.sub(r"\s*(?:\|\||!!)\s*(?:[\w-]+=\"[^\"]*\"\s*)*\|?", " | ", text)
    text = re.sub(
        r'\b(?:style|class|align|width|rowspan|colspan)\s*=\s*(?:[\w-]+=)?'
        r'(?:"[^"]*"|\w+)\s*\|?', "", text
    )
    text = re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"\n\1\n", text, flags=re.M)
    text = html.unescape(text.replace("'''", "").replace("''", ""))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def page_url(language, title):
    return f"{WIKI}/{language}/" + urllib.parse.quote(title.replace(" ", "_"), "/:()',")


def fetch_wiki(language):
    """Genera titolo, data e codice di ogni articolo."""
    parameters = {
        "action": "query",
        "format": "json",
        "formatversion": 2,
        "generator": "allpages",
        "gapnamespace": 0,
        "gapfilterredir": "nonredirects",
        "gaplimit": 50,
        "prop": "revisions",
        "rvprop": "content|timestamp",
        "rvslots": "main",
    }
    following = {}
    while following is not None:
        query = urllib.parse.urlencode({**parameters, **following})
        request = urllib.request.Request(
            f"{WIKI}/{language}/api.php?{query}", headers={"User-Agent": "rk-bot/1.0"}
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            data = json.load(response)
        for page in data.get("query", {}).get("pages", []):
            for revision in page.get("revisions", []):
                yield (
                    page["title"],
                    revision["timestamp"][:10],
                    revision["slots"]["main"]["content"],
                )
        following = data.get("continue")
        time.sleep(PAUSE)


def read_history(text):
    """Le sezioni di storia.md: titolo, riga 'Fonte: url | data', testo."""
    for section in re.split(r"^## ", text, flags=re.M)[1:]:
        title, source, body = section.split("\n", 2)
        url, updated = source.removeprefix("Fonte: ").split(" | ")
        yield "it", title.strip(), url.strip(), updated.strip(), body.strip()


def pages():
    yield from read_history(HISTORY.read_text(encoding="utf-8"))
    for language in LANGUAGES:
        for number, (title, updated, text) in enumerate(fetch_wiki(language), 1):
            if number % 250 == 0:
                print(f"{language}: {number} pagine")
            yield language, title, page_url(language, title), updated, clean(text)


if __name__ == "__main__":
    print(f"Fatto: {conoscenza.build(pages())} pagine in {conoscenza.DATABASE.name}")
