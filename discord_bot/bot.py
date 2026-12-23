"""Bot Discord per Renaissance Kingdoms: !posizione <nome>."""

import logging
import os
import re
import sys
from urllib.parse import quote

import aiohttp
import discord
from discord.ext import commands

import ryence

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


class RKBot(commands.Bot):
    def __init__(self, channel_id):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.channel_id = channel_id
        self.http_session = None
        self.add_check(lambda ctx: ctx.channel.id == self.channel_id)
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


def main():
    token = os.environ.get("DISCORD_TOKEN")
    channel_id = os.environ.get("DISCORD_CHANNEL_ID", "")
    if not token or not channel_id.isdecimal():
        sys.exit("Imposta DISCORD_TOKEN e DISCORD_CHANNEL_ID (vedi README.md).")
    RKBot(int(channel_id)).run(token, root_logger=True)


if __name__ == "__main__":
    main()
