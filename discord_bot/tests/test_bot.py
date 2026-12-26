import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import bot
import ryence


def person_row(id_, name, former="", town="Guastalla"):
    return f"""<tr>
      <td><input type="checkbox" name="pSelection[]" value="{id_}"></td>
      <td><a href="http://x/?login={name}">{name}</a></td>
      <td> 2007-10-02 </td><td> {former} </td><td> </td><td> {town} </td>
      <td><span title="Ducato di Modena">DdM</span></td>
      <td><span title="Sacrum Romanorum Imperium">SRING</span></td></tr>"""


def people_page(*rows):
    head = '<thead><tr><th><input type="checkbox"></th></tr></thead>'
    return (
        f'<table><tr><td><table id="selectiontable">{head}{"".join(rows)}</table>'
        f'<table id="deselectiontable">{head}</table></td></tr></table>'
    )


def sightings_page(*rows):
    cells = "".join(
        f"<tr><td> {date} </td><td>Mahya</td><td> {town} </td>"
        '<td><span title="Ducato di Modena">DdM</span></td>'
        f'<td><span title="Impero">SRING</span></td><td> {status} </td></tr>'
        for date, town, status in rows
    )
    return f'<table id="sightingstable"><tr><th>Datum</th></tr>{cells}</table>'


class PositionTest(unittest.IsolatedAsyncioTestCase):
    async def reply(self, name, *pages):
        with mock.patch.object(
            ryence, "_post", mock.AsyncMock(side_effect=pages)
        ) as self.post:
            return await bot.position_reply(None, name)

    async def test_same_format_as_old_bot(self):
        text = await self.reply(
            "mahya",
            people_page(person_row(1, "Mahya2"), person_row(2, "Mahya")),
            sightings_page(
                ("2021-04-20", "Modena", ""), ("2021-04-21", "Guastalla", "")
            ),
        )
        self.assertEqual(
            text,
            "**Link**: https://www.renaissancekingdoms.com/"
            "FichePersonnage.php?login=Mahya\n```\nData: 2021-04-21\n"
            "Città: Guastalla\nPrincipato: Ducato di Modena\nRegno: SRING\n```",
        )
        self.assertEqual(self.post.call_args.args[2], {"pSelectedIds": "2"})

    async def test_history(self):
        pages = (
            people_page(person_row(2, "Mahya")),
            sightings_page(
                ("2021-04-19", "Modena", ""),
                ("2021-04-21", "Guastalla", "Kloster"),
                ("2021-04-20", "Modena", ""),
            ),
        )
        text = await self.reply("Mahya  2", *pages)
        self.assertIn(
            "**Ultimi 2 avvistamenti**\n```\n"
            "2021-04-21  Guastalla (Ducato di Modena) - In convento\n"
            "2021-04-20  Modena (Ducato di Modena)\n```",
            text,
        )
        text = await self.reply("Mahya 50", *pages)
        self.assertIn("Ultimi 3 avvistamenti** (RK-Tools non ne ha altri", text)
        text = await self.reply("Mahya 1", *pages)
        self.assertIn("Data: 2021-04-21", text)

    async def test_history_without_sightings_or_with_zero(self):
        text = await self.reply(
            "Mahya 5", people_page(person_row(2, "Mahya")), sightings_page()
        )
        self.assertIn("Nessun avvistamento", text)
        self.assertIn("almeno 1", await self.reply("Mahya 0"))
        self.post.assert_not_called()

    async def test_long_history_is_split(self):
        rows = [(f"2021-04-{d % 28 + 1:02}", "Guastalla", "") for d in range(200)]
        text = await self.reply(
            "Mahya 500", people_page(person_row(2, "Mahya")), sightings_page(*rows)
        )
        self.assertIn("al massimo 200", text)
        parts = bot.split_blocks(text)
        self.assertGreater(len(parts), 1)
        for part in parts:
            self.assertLessEqual(len(part), 2000)
            self.assertEqual(part.count("```"), 2)
        self.assertEqual("".join(parts).count("2021-04-"), 200)

    async def test_status_is_translated(self):
        text = await self.reply(
            "Mahya",
            people_page(person_row(2, "Mahya")),
            sightings_page(("2021-04-21", "Guastalla", "Kloster")),
        )
        self.assertIn("Stato: In convento", text)

    async def test_former_name(self):
        text = await self.reply(
            "vecchia",
            people_page(person_row(2, "Mahya", "altra, Vecchia")),
            sightings_page(("2021-04-21", "Guastalla", "")),
        )
        self.assertIn("login=Mahya", text)

    async def test_no_sightings_shows_residence(self):
        text = await self.reply(
            "Mahya", people_page(person_row(2, "Mahya")), sightings_page()
        )
        self.assertIn("Nessun avvistamento", text)
        self.assertIn("Residenza: Guastalla", text)

    async def test_similar_names_are_not_guessed(self):
        text = await self.reply("Mahy", people_page(person_row(2, "Mahya")))
        self.assertIn("Nessun personaggio", text)
        self.assertIn("`Mahya`", text)

    async def test_unknown_name(self):
        text = await self.reply("Mahya", people_page())
        self.assertEqual(text, "Nessun personaggio di nome `Mahya` su RK-Tools.")

    async def test_invalid_names_do_not_reach_the_site(self):
        for name in ("", "a", "due nomi", "a%b", "x`y"):
            self.assertIn("un solo nome", await self.reply(name))
            self.post.assert_not_called()

    async def test_changed_page_is_reported(self):
        with self.assertLogs("rk-discord", "WARNING"):
            text = await self.reply("Mahya", "<html>Wartung</html>")
        self.assertIn("non risponde o è cambiato", text)


def residents_page(*rows, updated="2026-12-22 22:30"):
    cells = "".join(
        "<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return (
        f"<table><tr><td><b>Letzte Einspielung</b></td><td>{updated}</td></tr>"
        "<tr><td><b>Letzte Auswertung</b></td><td>2026-12-23 23:00</td></tr>"
        f'</table><table id="datatable"><tr><th>Name</th></tr>{cells}</table>'
    )


class ProfileTest(unittest.IsolatedAsyncioTestCase):
    async def reply(self, people, residents, sightings=sightings_page()):
        pages = {
            "person/person_browser.php": people,
            "overview_residents.php": residents,
            "person/person_overview.php": sightings,
        }
        self.queries = {}

        async def post(session, page, data):
            self.queries[page] = data
            return pages[page]

        with mock.patch.object(ryence, "_post", post):
            self.text, embed = await bot.profile_reply(None, "Mahya")
            return embed

    async def test_same_layout_as_old_bot(self):
        embed = await self.reply(
            people_page(person_row(2, "Mahya", "vecchia")),
            residents_page(
                ("Altra", "", "", "", "10", "", "", ""),
                (
                    '<a href="http://x/">Mahya</a> (vecchia)',
                    *("Bäcker", "Weizenfeld", "Maisfeld", "573", "Staat"),
                    *("", "Anwesend"),
                ),
            ),
            sightings_page(("2021-07-09", "Guastalla", "")),
        )
        self.assertEqual(embed.title, "Mahya")
        self.assertTrue(embed.url.endswith("FichePersonnage.php?login=Mahya"))
        self.assertEqual(
            embed.description,
            "Nomi precedenti: vecchia\nStatus: Attivo\nLivello: 573\n"
            "Mestiere: Fornaio\nCampi: Campo di grano, Campo di mais\n"
            "Studi: Stato\n"
            "Residenza: Guastalla, Ducato di Modena, Sacrum Romanorum Imperium\n"
            "Dati della città: 22 Dicembre 2026",
        )
        self.assertEqual(embed.footer.text, "Ultimo avvistamento: 09 Luglio 2021")
        self.assertEqual(
            self.queries["overview_residents.php"]["KoenigreichName"],
            "Sacrum Romanorum Imperium",
        )
        self.assertEqual(self.text, f"**Link**: {embed.url}")
        self.assertIn("Livello: 573", bot.embed_as_text(embed))

    async def test_city_never_uploaded_has_no_date(self):
        embed = await self.reply(
            people_page(person_row(2, "Mahya")),
            residents_page(
                ("Mahya", *[""] * 3, "10", "", "Kloster", ""), updated="-"
            ),
        )
        self.assertIn("Status: In convento", embed.description)
        self.assertNotIn("Dati della città", embed.description)
        self.assertNotIn("Mestiere", embed.description)
        self.assertEqual(embed.footer.text, "Ultimo avvistamento: nessuno")

    async def test_not_among_residents(self):
        embed = await self.reply(
            people_page(person_row(2, "Mahya")), residents_page()
        )
        self.assertIn("Residenza: Guastalla", embed.description)
        self.assertIn("Statistiche non disponibili", embed.description)

    async def test_link_is_shown_without_data(self):
        for page in (people_page(), "<html>Wartung</html>"):
            with mock.patch.object(bot.log, "warning"):
                self.assertIsNone(await self.reply(page, ""))
            self.assertIn("FichePersonnage.php?login=Mahya\n", self.text)

    async def test_command_sends_link_and_embed(self):
        for allowed in (True, False):
            ctx = mock.MagicMock()
            ctx.send = mock.AsyncMock()
            ctx.channel.permissions_for.return_value.embed_links = allowed
            embed = bot.discord.Embed(title="Mahya", description="Livello: 1")
            reply = mock.AsyncMock(return_value=("**Link**: https://x/y", embed))
            with mock.patch.object(bot, "profile_reply", reply):
                await bot.profilo.callback(ctx, nome="Mahya")
            text = ctx.send.call_args.args[0]
            if allowed:
                self.assertEqual(text, "**Link**: <https://x/y>")
                self.assertIs(ctx.send.call_args.kwargs["embed"], embed)
            else:
                self.assertIn("Livello: 1", text)


class ChannelTest(unittest.TestCase):
    def test_channel_by_name_or_id(self):
        channel = SimpleNamespace(id=42, name="test")
        for wanted in ("Test", "test", "42"):
            self.assertTrue(bot.channel_matches(channel, wanted))
        for wanted in ("testo", "43"):
            self.assertFalse(bot.channel_matches(channel, wanted))

    def test_direct_messages_have_no_name(self):
        self.assertFalse(bot.channel_matches(SimpleNamespace(id=1), "Test"))


class PrefixTest(unittest.TestCase):
    def test_commands_start_with_a_dot(self):
        client = bot.RKBot("Test")
        self.assertEqual(client.command_prefix, ".")


class TokenTest(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "token.txt")
            path.write_bytes(data)
            with mock.patch.object(bot, "TOKEN_FILE", path), mock.patch.dict(
                os.environ, clear=True
            ):
                return bot.read_token()

    def test_notepad_encodings(self):
        for encoding in ("utf-8", "utf-8-sig", "utf-16"):
            self.assertEqual(self.read(" abc.def\r\n".encode(encoding)), "abc.def")

    def test_empty_file(self):
        self.assertEqual(self.read(b""), "")


def fake_channel(id_, name, allowed=True):
    permissions = SimpleNamespace(view_channel=allowed, send_messages=allowed)
    return SimpleNamespace(
        id=id_,
        name=name,
        guild=SimpleNamespace(name="Test", me=None),
        permissions_for=lambda member: permissions,
    )


class ChooseChannelTest(unittest.IsolatedAsyncioTestCase):
    async def ready(self, channels, answers=()):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name, "canale.txt")
        client = bot.RKBot("Test")
        client._connection.user = SimpleNamespace(id=7)
        with (
            mock.patch.object(bot, "CHANNEL_FILE", self.file),
            mock.patch.object(client, "visible_channels", lambda: channels),
            mock.patch("builtins.input", side_effect=answers) as self.input,
            mock.patch("builtins.print") as printed,
            self.assertLogs("rk-discord", "INFO") as logs,
        ):
            await client.on_ready()
            self.saved = bot.read_channel()
        self.printed = "\n".join(str(c.args[0]) for c in printed.call_args_list)
        self.logs = "\n".join(logs.output)
        return client

    async def test_known_channel_is_not_asked(self):
        await self.ready([fake_channel(1, "test")])
        self.input.assert_not_called()
        self.assertIn("Rispondo in: #test (Test)", self.logs)

    async def test_choice_is_remembered(self):
        client = await self.ready(
            [fake_channel(1, "generale"), fake_channel(2, "🧪│test")],
            ["x", "3", "2"],
        )
        self.assertIn("2. #🧪│test (Test)", self.printed)
        self.assertEqual((client.channel, self.saved), ("2", "2"))
        self.assertIn("Rispondo in: #🧪│test (Test)", self.logs)

    async def test_missing_permissions_are_reported(self):
        await self.ready([fake_channel(1, "test", allowed=False)])
        self.assertIn("non può leggere o scrivere", self.logs)

    async def test_no_server_shows_invite(self):
        await self.ready([])
        self.input.assert_not_called()
        self.assertIn("client_id=7", self.printed)
        self.assertIn("permissions=52224", self.printed)


if __name__ == "__main__":
    unittest.main()
