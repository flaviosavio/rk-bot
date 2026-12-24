"""Bot Discord per Renaissance Kingdoms: i comandi sono descritti in README.md."""

import asyncio
import logging
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

import aiohttp
import discord
from discord.ext import commands

import conoscenza
import esperto
import mappa as maps
import notizie as press
import oggetti as goods
import percorso as travel
import ryence

TOKEN_FILE = Path(__file__).with_name("token.txt")
AI_KEY_FILE = Path(__file__).with_name("chiave-ai.txt")
CHANNEL_FILE = Path(__file__).with_name("canale.txt")
PROFILE_URL = "https://www.renaissancekingdoms.com/FichePersonnage.php?login="
STATUS = {
    "Kloster": "In convento",
    "Knast": "In prigione",
    "Tot": "Morto",
    "Abwesend": "Assente",
}
JOBS = {
    "Bildhauer": "Scultore",
    "Bäcker": "Fornaio",
    "Fleischer": "Macellaio",
    "Gärtner": "Giardiniere",
    "Müller": "Mugnaio",
    "Schmied": "Fabbro",
    "Schneider": "Sarto",
    "Zimmermann": "Falegname",
}
FIELDS = {
    "Gemüsegarten": "Orto",
    "Kuhzucht": "Allevamento di mucche",
    "Maisfeld": "Campo di mais",
    "Schafzucht": "Allevamento di pecore",
    "Schweinezucht": "Allevamento di maiali",
    "Weizenfeld": "Campo di grano",
}
STUDIES = {
    "Armee": "Esercito",
    "Kirche": "Chiesa",
    "Medizin": "Medicina",
    "Staat": "Stato",
}
# Spazi e % hanno un significato speciale nella ricerca del sito.
VALID_NAME = re.compile(r"[^\s%`]{2,50}")

PERMISSIONS = discord.Permissions(
    view_channel=True, send_messages=True, embed_links=True, attach_files=True
)

MONTHS = (
    "Gennaio Febbraio Marzo Aprile Maggio Giugno Luglio Agosto Settembre "
    "Ottobre Novembre Dicembre"
).split()

log = logging.getLogger("rk-discord")


def profile_link(name):
    return f"**Link**: {PROFILE_URL}{quote(name)}"


def italian_date(date):
    year, month, day = date.split("-")
    return f"{day} {MONTHS[int(month) - 1]} {year}"


def format_position(person, sighting):
    if sighting is None:
        return (
            f"{profile_link(person.name)}\nNessun avvistamento registrato.\n"
            f"```\nResidenza: {person.town}\nPrincipato: {person.province}\n"
            f"Regno: {person.kingdom}\n```"
        )
    lines = [
        f"Data: {sighting.date}",
        f"Città: {sighting.town}",
        f"Principato: {sighting.province}",
        f"Regno: {sighting.kingdom}",
    ]
    if sighting.status:
        lines.append(f"Stato: {STATUS.get(sighting.status, sighting.status)}")
    return f"{profile_link(person.name)}\n```\n" + "\n".join(lines) + "\n```"


async def fetch_profile(session, person):
    return await asyncio.gather(
        ryence.resident_stats(session, person),
        ryence.last_sighting(session, person),
    )


def format_profile(person, data):
    stats, sighting = data
    rows = [("Nomi precedenti", ", ".join(person.former_names))]
    if stats:
        rows += [
            ("Status", STATUS.get(stats.status, stats.status) or "Attivo"),
            ("Livello", stats.level),
            ("Mestiere", JOBS.get(stats.job, stats.job)),
            ("Campi", ", ".join(FIELDS.get(f, f) for f in stats.fields)),
            ("Studi", STUDIES.get(stats.studies, stats.studies)),
        ]
    # Per alcune province il regno ha lo stesso nome: non va ripetuto.
    places = dict.fromkeys((person.town, person.province, person.kingdom_name))
    rows.append(("Residenza", ", ".join(p for p in places if p)))
    if stats and stats.updated:
        rows.append(("Dati della città", italian_date(stats.updated)))
    lines = [f"{label}: {value}" for label, value in rows if value]
    if not stats:
        lines.append("Statistiche non disponibili per questo personaggio.")
    embed = discord.Embed(
        title=discord.utils.escape_markdown(person.name),
        url=PROFILE_URL + quote(person.name),
        description=discord.utils.escape_markdown("\n".join(lines)),
    )
    seen = italian_date(sighting.date) if sighting else "nessuno"
    embed.set_footer(text=f"Ultimo avvistamento: {seen}")
    return embed


def embed_as_text(embed):
    """Per i canali dove il bot non può inserire riquadri."""
    return f"**{embed.title}**\n{embed.description}\n{embed.footer.text}"


def format_not_found(name, result):
    text = f"Nessun personaggio di nome `{name}` su RK-Tools."
    if result.truncated:
        text += " Ci sono troppi nomi simili: controlla di averlo scritto per intero."
    if result.suggestions:
        names = ", ".join(f"`{n}`" for n in result.suggestions)
        text += f"\nNomi simili: {names}"
    return text


async def _reply(session, name, command, fetch, render):
    if not VALID_NAME.fullmatch(name):
        return f"Scrivi un solo nome, per esempio `.{command} Mahya`."
    try:
        result = await ryence.find_person(session, name)
        if result.person is None:
            return format_not_found(name, result)
        data = await fetch(session, result.person)
    except ryence.RyenceError as error:
        log.warning("Ricerca di %r fallita: %s", name, error)
        return "RK-Tools non risponde o è cambiato. Riprova più tardi."
    return render(result.person, data)


async def position_reply(session, name):
    return await _reply(
        session, name, "posizione", ryence.last_sighting, format_position
    )


async def profile_reply(session, name):
    """Testo e riquadro: il link c'è sempre, anche se RK-Tools non ha dati."""
    reply = await _reply(
        session, name, "profilo", fetch_profile, format_profile
    )
    if isinstance(reply, discord.Embed):
        return f"**Link**: {reply.url}", reply
    if VALID_NAME.fullmatch(name):
        reply = f"{profile_link(name)}\n{reply}"
    return reply, None


def format_articles(place, articles, provinces=()):
    lines = []
    for article in articles:
        title = article.title.replace("[", "(").replace("]", ")")
        if len(title) > 160:
            title = title[:159].rstrip() + "…"
        title = discord.utils.escape_markdown(title)
        lines.append(f"`{article.date}` [{title}]({article.url})")
    embed = discord.Embed(
        title=f"Notizie: {place.name}",
        url=f"{press.BASE_URL}index.php",
        description="\n".join(lines) or "Nessun articolo pubblicato.",
    )
    if place.is_kingdom and provinces:
        names = ", ".join(
            f"provincia {p.name}" if p.name == place.name else p.name
            for p in provinces
        )
        embed.set_footer(
            text=f"Notizie sull'intero regno. Per quelle locali scrivi: {names}"[:2048]
        )
    return embed


def articles_as_text(place, articles):
    """Per i canali senza riquadri: titoli più corti, limite 2000 caratteri."""
    lines = [f"**Notizie: {place.name}**"]
    for article in articles:
        title = article.title
        if len(title) > 90:
            title = title[:89].rstrip() + "…"
        title = discord.utils.escape_markdown(title)
        lines.append(f"{article.date} {title} <{article.url}>")
    if not articles:
        lines.append("Nessun articolo pubblicato.")
    return "\n".join(lines)[:2000]


async def news_reply(session, wanted):
    """Testo e riquadro (assente se il luogo non è chiaro)."""
    try:
        places = await press.get_places(session)
        found = press.find_places(places, wanted)
        if len(found) == 1:
            place = found[0]
            articles = await press.latest_articles(session, place)
            provinces = [
                p
                for p in places
                if p.kingdom == place.kingdom and not p.is_kingdom
            ]
            return (
                articles_as_text(place, articles),
                format_articles(place, articles, provinces),
            )
    except press.PressError as error:
        log.warning("Notizie di %r non disponibili: %s", wanted, error)
        return "Il giornale dei Regni non risponde o è cambiato. Riprova più tardi.", None
    if found:
        text = "Quale intendi?"
        names = [p.name for p in found]
    elif wanted:
        text = "Non trovo questo regno o provincia nel giornale."
        names = press.similar_names(places, wanted)
        if names:
            text += " Forse cercavi:"
        else:
            text += " Scrivi `.notizie` per l'elenco dei regni."
    else:
        text = (
            "Scrivi un regno o una provincia, per esempio "
            "`.notizie Ducato di Milano`.\nRegni:"
        )
        names = [p.name for p in places if p.is_kingdom]
    return "\n".join([text, *(f"- {name}" for name in names)])[:2000], None


def day_count(number):
    return "1 giorno" if number == 1 else f"{number} giorni"


def format_route(start, end, route):
    """Durata e città attraversate, con il giorno di arrivo in ognuna."""
    embed = discord.Embed(
        title=discord.utils.escape_markdown(f"Da {start.name} a {end.name}"),
        url=travel.SOURCE_URL,
    )
    embed.set_footer(text="Solo via terra, secondo il calcolatore di kralstvata.com.")
    if route is None:
        embed.description = "Non ci si arriva via terra: serve una nave."
        return embed
    lines = [
        f"**{day_count(travel.days(route.steps))}** di viaggio, "
        f"{day_count(travel.days(route.steps, paying=True))} con Nobiltà di spada.",
        f"Caselle: {route.steps}",
        "",
        "**Città lungo la strada**",
        f"Partenza: {start.name}",
    ]
    for town, steps in route.towns[1:]:
        province = f" ({town.province})" if town.province else ""
        lines.append(f"Giorno {travel.days(steps)}: {town.name}{province}")
    embed.description = "\n".join(lines)
    if len(embed.description) > 1800:  # vale anche per i canali senza riquadri
        embed.description = embed.description[:1800].rsplit("\n", 1)[0] + "\n…"
    return embed


async def route_reply(session, text):
    """Testo oppure riquadro."""
    usage = (
        "Scrivi partenza e arrivo separati da un trattino, per esempio "
        "`.percorso Milano - La Spezia`."
    )
    if not text:
        return usage
    try:
        roads = await travel.get_roads(session)
    except travel.RouteError as error:
        log.warning("Percorso %r non disponibile: %s", text, error)
        return "Il calcolatore dei viaggi non risponde o è cambiato. Riprova più tardi."
    names = travel.split_request(roads, text)
    if names is None:
        return usage
    ends = []
    for name in names:
        found = travel.find_towns(roads, name)
        if len(found) == 1:
            ends.append(found[0])
            continue
        name = discord.utils.escape_markdown(name[:50])
        if found:
            question = f"Quale città intendi con {name}? Aggiungi la provincia:"
            options = [f"{t.name} {t.province}".strip() for t in found[:15]]
        else:
            question = f"Non trovo la città {name} sulla mappa."
            options = travel.similar_towns(roads, name)
            if options:
                question += " Forse cercavi:"
        return "\n".join([question, *(f"- {option}" for option in options)])
    start, end = ends
    if start == end:
        return f"Partenza e arrivo sono la stessa città: {start.name}."
    return format_route(start, end, travel.shortest_route(roads, start, end))


def italian_number(number):
    return number.replace(".", ",")


def format_item(item, card=None):
    rows = [("Prodotto da", ", ".join(item.jobs))]
    if card:
        rows += [
            ("Ingredienti", card.ingredients),
            ("Prezzo minimo", card.lowest and f"{italian_number(card.lowest)} ducati"),
            ("Prezzo massimo", card.highest and f"{italian_number(card.highest)} ducati"),
            ("Peso", italian_number(card.weight)),
        ]
    details = "\n".join(f"**{label}**: {value}" for label, value in rows if value)
    text = discord.utils.escape_markdown(item.description or "Nessuna descrizione.")
    embed = discord.Embed(
        title=discord.utils.escape_markdown(item.name)[:256],
        url=card.url if card else None,
        description=f"{text[:1500]}\n\n{details}".strip(),
    )
    source = "Testo del gioco."
    if card:
        source += " Il resto viene dalla wiki: i prezzi non sono quelli correnti del mercato."
    embed.set_footer(text=source)
    return embed


def join_names(names, size):
    """Quanti nomi entrano nello spazio, e quanti ne restano fuori."""
    text = ""
    for number, name in enumerate(names):
        longer = f"{text}, {name}" if text else name
        if len(longer) > size:
            return f"{text} e altri {len(names) - number}"
        text = longer
    return text


def format_foods(stat, groups):
    size = 3600 // len(groups)
    lines = []
    for points, items in groups.items():
        # Prima quelli che si producono: gli altri vengono quasi tutti da eventi.
        items = sorted(items, key=lambda i: not i.jobs)
        names = dict.fromkeys(
            f"{i.name} ({', '.join(i.jobs)})" if i.jobs else i.name for i in items
        )
        lines.append(f"**+{points}**: {join_names(list(names), max(size, 60))}")
    embed = discord.Embed(
        title=f"Cibi e bevande: {stat}", description="\n".join(lines)[:4000]
    )
    embed.set_footer(
        text="Tra parentesi l'artigiano che lo produce, se il gioco lo indica. "
        "Gli altri effetti: .oggetto <nome>"
    )
    return embed


def format_job(job, items):
    names = list(dict.fromkeys(i.name for i in items))
    embed = discord.Embed(
        title=f"Oggetti prodotti: {job} ({len(names)})",
        description=join_names(names, 3900),
    )
    embed.set_footer(
        text="Solo gli oggetti la cui descrizione nel gioco nomina l'artigiano. "
        "Dettagli: .oggetto <nome>"
    )
    return embed


async def item_reply(session, wanted):
    """Testo oppure riquadri: più di uno se lo stesso nome indica più oggetti."""
    if not goods.normalize(wanted):
        return "Scrivi il nome di un oggetto, per esempio `.oggetto pezzo di pane`."
    items = await goods.get_items(session)
    found = goods.find_items(items, wanted)
    if len({goods.normalize(i.name) for i in found}) == 1:
        cards = await asyncio.gather(
            *(asyncio.to_thread(goods.wiki_card, items, i) for i in found[:3])
        )
        return [format_item(*pair) for pair in zip(found, cards)]
    names = list(dict.fromkeys(i.name for i in found))
    if names:
        text = f"Quale intendi? ({len(names)} oggetti)"
    else:
        text = "Non trovo questo oggetto."
        names = goods.similar_names(items, wanted)
        if names:
            text += " Forse cercavi:"
    lines = [f"- {discord.utils.escape_markdown(n)}" for n in names[:20]]
    if len(names) > 20:
        lines.append("Aggiungi una parola per restringere la ricerca.")
    return "\n".join([text, *lines])[:2000]


async def food_reply(session, wanted):
    stat = goods.find_stat(wanted)
    if stat is None:
        names = ", ".join(f"`{s.casefold()}`" for s in goods.STATS)
        return f"Scrivi una caratteristica, per esempio `.cibo forza`: {names}."
    groups = goods.foods_by_points(await goods.get_items(session), stat)
    if not groups:
        return f"Nessun cibo aumenta questa caratteristica: {stat}."
    return [format_foods(stat, groups)]


async def job_reply(session, wanted):
    job = goods.find_job(wanted)
    if job is None:
        names = ", ".join(f"`{j}`" for j in goods.JOBS)
        return f"Scrivi un mestiere, per esempio `.mestiere fabbro`: {names}."
    items = goods.made_by(await goods.get_items(session), job)
    if not items:
        return f"Nessuna descrizione del gioco nomina questo mestiere: {job}."
    return [format_job(job, items)]


def channel_matches(channel, wanted):
    """Il canale si indica con l'ID o con il nome, per esempio Test."""
    if wanted.isdecimal():
        return channel.id == int(wanted)
    return (getattr(channel, "name", None) or "").casefold() == wanted.casefold()


def describe(channel):
    return f"#{channel.name} ({channel.guild.name})"


def can_reply(channel):
    allowed = channel.permissions_for(channel.guild.me)
    send = (
        allowed.send_messages_in_threads
        if isinstance(channel, discord.Thread)
        else allowed.send_messages
    )
    return allowed.view_channel and send


class RKBot(commands.Bot):
    def __init__(self, channel):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(
            command_prefix=".",
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.channel = channel
        self.choosing = False
        self.http_session = None
        self.ai_key = ""
        self.add_check(lambda ctx: channel_matches(ctx.channel, self.channel))
        self.add_command(posizione)
        self.add_command(profilo)
        self.add_command(mappa)
        self.add_command(notizie)
        self.add_command(percorso)
        self.add_command(oggetto)
        self.add_command(cibo)
        self.add_command(mestiere)
        self.add_command(chiedi)

    async def setup_hook(self):
        self.http_session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20)
        )
        self.ai_key = read_secret("GEMINI_API_KEY", AI_KEY_FILE)
        if not self.ai_key:
            log.warning(".chiedi è spento: manca la chiave in %s", AI_KEY_FILE.name)

    async def close(self):
        if self.http_session:
            await self.http_session.close()
        await super().close()

    async def on_ready(self):
        log.info("Connesso come %s", self.user)
        if self.choosing:  # on_ready si ripete a ogni riconnessione
            return
        found = [
            c for c in self.visible_channels() if channel_matches(c, self.channel)
        ]
        if not found:
            self.choosing = True
            try:
                found = await self.choose_channel()
            finally:
                self.choosing = False
        for channel in found:
            log.info("Rispondo in: %s", describe(channel))
            if not can_reply(channel):
                log.warning(
                    "Qui il bot non può leggere o scrivere: nelle impostazioni "
                    "del canale, in Permessi, aggiungi RK-Bot."
                )

    def visible_channels(self):
        return [
            channel
            for guild in self.guilds
            for channel in (
                *guild.text_channels,
                *guild.voice_channels,
                *guild.threads,
            )
        ]

    async def choose_channel(self):
        """Fa scegliere il canale nella finestra e ricorda la scelta."""
        log.warning("Canale %r non trovato.", self.channel)
        channels = self.visible_channels()
        if not channels:
            print(
                "\nIl bot non è in nessun server, oppure non vede canali.\n"
                "Invitalo con questo link, poi chiudi e riavvia:\n"
                f"{discord.utils.oauth_url(self.user.id, permissions=PERMISSIONS)}"
            )
            return []
        print("\nCanali disponibili:")
        for number, channel in enumerate(channels, 1):
            note = "" if can_reply(channel) else "  [mancano i permessi]"
            print(f"  {number}. {describe(channel)}{note}")
        while True:
            try:
                answer = await asyncio.to_thread(
                    input, "\nScrivi il numero del canale e premi Invio: "
                )
            except EOFError:
                return []
            if answer.strip().isdecimal() and 1 <= int(answer) <= len(channels):
                break
            print(f"Serve un numero da 1 a {len(channels)}.")
        channel = channels[int(answer) - 1]
        self.channel = str(channel.id)
        CHANNEL_FILE.write_text(self.channel, encoding="utf-8")
        return [channel]

    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.NotOwner):
            await ctx.send("Per ora `.chiedi` risponde solo al proprietario del bot.")
            return
        if isinstance(error, (commands.CommandNotFound, commands.CheckFailure)):
            return
        if isinstance(error, commands.CommandOnCooldown):
            await ctx.send(f"Aspetta {error.retry_after:.0f} secondi e riprova.")
            return
        if isinstance(error, commands.MaxConcurrencyReached):
            await ctx.send("Sto già rispondendo ad altre domande: riprova tra poco.")
            return
        log.error("Errore nel comando", exc_info=error)


@commands.command()
@commands.cooldown(3, 15)
async def posizione(ctx, *, nome=""):
    """Ultimo avvistamento di un personaggio."""
    async with ctx.typing():
        reply = await position_reply(ctx.bot.http_session, nome.strip())
    await ctx.send(reply, suppress_embeds=True)


@commands.command()
@commands.cooldown(3, 15)
async def profilo(ctx, *, nome=""):
    """Statistiche di un personaggio."""
    async with ctx.typing():
        text, embed = await profile_reply(ctx.bot.http_session, nome.strip())
    if embed and ctx.channel.permissions_for(ctx.me).embed_links:
        # Tra < > il link resta cliccabile ma senza anteprima.
        await ctx.send(re.sub(r"(https\S+)", r"<\1>", text), embed=embed)
        return
    if embed:
        text = f"{text}\n{embed_as_text(embed)}"
    await ctx.send(text, suppress_embeds=True)


@commands.command()
@commands.cooldown(2, 15)
async def mappa(ctx, *, zona="regni"):
    """Mappa dei Regni, intera o di una zona."""
    source = f"**Fonte**: <{maps.SOURCE_URL}>"
    zona = zona.strip().casefold()
    if zona not in maps.AREAS:
        await ctx.send(
            f"Mappe disponibili: `.mappa` e `.mappa italia`.\n{source}"
        )
        return
    if not ctx.channel.permissions_for(ctx.me).attach_files:
        await ctx.send(
            f"{source}\nPer mostrare l'immagine mi serve il permesso "
            "**Allegare file** in questo canale."
        )
        return
    async with ctx.typing():
        try:
            path = await maps.get_map(ctx.bot.http_session, zona)
        except maps.MapError as error:
            log.warning("Mappa %s non disponibile: %s", zona, error)
            await ctx.send(f"{source}\nImmagine non disponibile, riprova più tardi.")
            return
        await ctx.send(source, file=discord.File(path))


@commands.command()
@commands.cooldown(3, 15)
async def notizie(ctx, *, luogo=""):
    """Ultimi articoli del giornale su un regno o una provincia."""
    async with ctx.typing():
        text, embed = await news_reply(ctx.bot.http_session, luogo.strip())
    if embed and ctx.channel.permissions_for(ctx.me).embed_links:
        await ctx.send(embed=embed)
        return
    await ctx.send(text, suppress_embeds=True)


@commands.command()
@commands.cooldown(3, 15)
async def percorso(ctx, *, viaggio=""):
    """Giorni di viaggio da una città a un'altra."""
    async with ctx.typing():
        reply = await route_reply(ctx.bot.http_session, viaggio.strip())
    if isinstance(reply, discord.Embed):
        if ctx.channel.permissions_for(ctx.me).embed_links:
            await ctx.send(embed=reply)
            return
        reply = embed_as_text(reply)
    await ctx.send(reply, suppress_embeds=True)


def split_message(text, size=2000):
    """Divide a fine riga i testi oltre il limite di Discord."""
    parts = []
    while len(text) > size:
        cut = max(text.rfind("\n", 0, size), 0) or text.rfind(" ", 0, size)
        cut = cut if cut > 0 else size
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [*parts, text] if text else parts


async def send_goods(ctx, reply, wanted):
    async with ctx.typing():
        try:
            answer = await reply(ctx.bot.http_session, wanted.strip())
        except goods.ItemError as error:
            log.warning("Oggetti non disponibili: %s", error)
            answer = "Il sito dei Regni non risponde o è cambiato. Riprova più tardi."
    if not isinstance(answer, str):
        if ctx.channel.permissions_for(ctx.me).embed_links:
            await ctx.send(embeds=answer)
            return
        answer = "\n\n".join(embed_as_text(embed) for embed in answer)
    for part in split_message(answer):
        await ctx.send(part, suppress_embeds=True)


@commands.command()
@commands.cooldown(3, 15)
async def oggetto(ctx, *, nome=""):
    """Descrizione, produzione e prezzi di un oggetto."""
    await send_goods(ctx, item_reply, nome)


@commands.command()
@commands.cooldown(3, 15)
async def cibo(ctx, *, caratteristica=""):
    """Cibi e bevande che aumentano una caratteristica."""
    await send_goods(ctx, food_reply, caratteristica)


@commands.command()
@commands.cooldown(3, 15)
async def mestiere(ctx, *, nome=""):
    """Oggetti prodotti da un artigiano."""
    await send_goods(ctx, job_reply, nome)


@commands.command()
@commands.cooldown(3, 60)
@commands.max_concurrency(2)
@commands.is_owner()  # nell'UE il piano gratuito di Gemini vale solo per chi ha la chiave
async def chiedi(ctx, *, domanda=""):
    """Domanda libera sui Regni, con risposta basata sull'archivio."""
    domanda = domanda.strip()
    if not 3 <= len(domanda) <= 500:
        await ctx.send(
            "Scrivi una domanda, al massimo 500 caratteri: per esempio "
            "`.chiedi come si diventa sindaco?`"
        )
        return
    if not ctx.bot.ai_key:
        await ctx.send(f"Manca la chiave dell'AI in `{AI_KEY_FILE.name}`.")
        return
    if not conoscenza.DATABASE.exists():
        await ctx.send(f"Manca l'archivio `{conoscenza.DATABASE.name}`.")
        return
    async with ctx.typing():
        try:
            reply = await esperto.answer(
                (ctx.bot.http_session, ctx.bot.ai_key), domanda
            )
        except esperto.ExpertError as error:
            log.warning(".chiedi non riuscito: %r", error.__cause__ or error)
            reply = str(error)
    for part in split_message(reply):
        await ctx.send(part, suppress_embeds=True)


def read_secret(variable, path):
    value = os.environ.get(variable, "")
    if not value and path.exists():
        # Il Blocco note può salvare in UTF-16 o con il BOM.
        data = path.read_bytes()
        utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        value = data.decode("utf-16" if utf16 else "utf-8-sig", "replace")
    return value.strip()


def read_token():
    return read_secret("DISCORD_TOKEN", TOKEN_FILE)


def read_channel():
    """La scelta fatta nella finestra vale più di DISCORD_CHANNEL."""
    if CHANNEL_FILE.exists():
        chosen = CHANNEL_FILE.read_text(encoding="utf-8").strip()
        if chosen.isdecimal():
            return chosen
    return os.environ.get("DISCORD_CHANNEL", "").strip().lstrip("#")


def main():
    channel = read_channel()
    if not channel:
        sys.exit("Imposta DISCORD_CHANNEL con il nome o l'ID del canale.")
    token = read_token()
    if not token:
        sys.exit("Manca il token: incollalo in token.txt, salva e riavvia.")
    try:
        RKBot(channel).run(token, root_logger=True)
    except discord.LoginFailure:
        sys.exit("Discord ha rifiutato il token: correggi token.txt e riavvia.")
    except discord.PrivilegedIntentsRequired:
        sys.exit("Attiva Message Content Intent nella pagina Bot del portale.")


if __name__ == "__main__":
    main()
