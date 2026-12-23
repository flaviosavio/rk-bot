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


class ChannelTest(unittest.TestCase):
    def test_channel_by_name_or_id(self):
        channel = SimpleNamespace(id=42, name="test")
        for wanted in ("Test", "test", "42"):
            self.assertTrue(bot.channel_matches(channel, wanted))
        for wanted in ("testo", "43"):
            self.assertFalse(bot.channel_matches(channel, wanted))

    def test_direct_messages_have_no_name(self):
        self.assertFalse(bot.channel_matches(SimpleNamespace(id=1), "Test"))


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


if __name__ == "__main__":
    unittest.main()
