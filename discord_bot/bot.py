"""Bot Discord per Renaissance Kingdoms: !posizione <nome>."""

import logging
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

import aiohttp
import discord
from discord.ext import commands

import ryence

TOKEN_FILE = Path(__file__).with_name("token.txt")
PROFILE_URL = "https://www.renaissancekingdoms.com/FichePersonnage.php?login="
STATUS = {
    "Kloster": "In convento",
    "Knast": "In prigione",
    "Tot": "Morto",
    "Abwesend": "Assente",
}
# Spazi e % hanno un significato speciale nella ricerca del sito.
VALID_NAME = re.compile(r"[^\s%`]{2,50}")

log = logging.getLogger("rk-discord")


def _header(person):
    return f"**Link**: {PROFILE_URL}{quote(person.name)}"


def format_position(person, sighting):
    if sighting is None:
        return (
            f"{_header(person)}\nNessun avvistamento registrato.\n"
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
    return f"{_header(person)}\n```\n" + "\n".join(lines) + "\n```"


def format_not_found(name, result):
    text = f"Nessun personaggio di nome `{name}` su RK-Tools."
    if result.truncated:
        text += " Ci sono troppi nomi simili: controlla di averlo scritto per intero."
    if result.suggestions:
        names = ", ".join(f"`{n}`" for n in result.suggestions)
        text += f"\nNomi simili: {names}"
    return text


async def position_reply(session, name):
    if not VALID_NAME.fullmatch(name):
        return "Scrivi un solo nome, per esempio `!posizione Mahya`."
    try:
        result = await ryence.find_person(session, name)
        if result.person is None:
            return format_not_found(name, result)
        sighting = await ryence.last_sighting(session, result.person)
    except ryence.RyenceError as error:
        log.warning("Ricerca di %r fallita: %s", name, error)
        return "RK-Tools non risponde o è cambiato. Riprova più tardi."
    return format_position(result.person, sighting)


def channel_matches(channel, wanted):
    """Il canale si indica con l'ID o con il nome, per esempio Test."""
    if wanted.isdecimal():
        return channel.id == int(wanted)
    return (getattr(channel, "name", None) or "").casefold() == wanted.casefold()


class RKBot(commands.Bot):
    def __init__(self, channel):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.channel = channel
        self.http_session = None
        self.add_check(lambda ctx: channel_matches(ctx.channel, self.channel))
        self.add_command(posizione)

    async def setup_hook(self):
        self.http_session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20)
        )

    async def close(self):
        if self.http_session:
            await self.http_session.close()
        await super().close()

    async def on_ready(self):
        log.info("Connesso come %s", self.user)
        found = [
            f"#{channel.name} ({guild.name})"
            for guild in self.guilds
            for channel in guild.text_channels
            if channel_matches(channel, self.channel)
        ]
        if found:
            log.info("Rispondo in: %s", ", ".join(found))
        else:
            log.warning(
                "Canale %r non trovato: invita il bot nel server e, se il "
                "canale è privato, aggiungilo ai suoi permessi.",
                self.channel,
            )

    async def on_command_error(self, ctx, error):
        if isinstance(error, (commands.CommandNotFound, commands.CheckFailure)):
            return
        if isinstance(error, commands.CommandOnCooldown):
            await ctx.send(f"Aspetta {error.retry_after:.0f} secondi e riprova.")
            return
        log.error("Errore nel comando", exc_info=error)


@commands.command()
@commands.cooldown(3, 15)
async def posizione(ctx, *, nome=""):
    """Ultimo avvistamento di un personaggio."""
    async with ctx.typing():
        reply = await position_reply(ctx.bot.http_session, nome.strip())
    await ctx.send(reply, suppress_embeds=True)


def read_token():
    token = os.environ.get("DISCORD_TOKEN", "")
    if not token and TOKEN_FILE.exists():
        # Il Blocco note può salvare in UTF-16 o con il BOM.
        data = TOKEN_FILE.read_bytes()
        utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        token = data.decode("utf-16" if utf16 else "utf-8-sig", "replace")
    return token.strip()


def main():
    channel = os.environ.get("DISCORD_CHANNEL", "").strip().lstrip("#")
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
