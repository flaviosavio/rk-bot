import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import bot
import conoscenza
import esperto
import raccogli

PAGES = [
    ("en", "Mayor", "https://w/en/Mayor", "2024-01-02", "The mayor is elected by the town residents."),
    ("en", "Mill", "https://w/en/Mill", "2020-01-02", "The mill makes flour. The mayor may set a tax."),
    ("fr", "Maire", "https://w/fr/Maire", "2021-01-02", "Le maire est élu par les villageois."),
]


def reply(text, reason="STOP"):
    parts = [{"text": "ragionamento", "thought": True}, {"text": text}]
    return 200, {"candidates": [{"finishReason": reason, "content": {"parts": parts}}]}


class FakeSession:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    @contextlib.asynccontextmanager
    async def post(self, url, **options):
        self.requests.append((url, options))
        status, data = self.replies.pop(0)
        yield SimpleNamespace(status=status, json=mock.AsyncMock(return_value=data))


def fake_client(*replies):
    return FakeSession(*replies), "chiave"


class ArchiveCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "prova.db"
        conoscenza.build(PAGES, self.path)
        search = conoscenza.search
        patcher = mock.patch.object(
            conoscenza, "search", lambda q, lang: search(q, lang, path=self.path)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_title_match_comes_first(self):
        found = conoscenza.search("mayor", "en")
        self.assertEqual([p.title for p in found], ["Mayor", "Mill"])

    def test_search_ignores_accents_and_operators(self):
        self.assertEqual(conoscenza.search('elu" OR (', "fr")[0].title, "Maire")
        self.assertEqual(conoscenza.search("?!", "fr"), [])

    async def test_answer_cites_only_used_pages(self):
        client = fake_client(
            reply(json.dumps({"it": [], "en": ["mayor"], "fr": ["maire"]})),
            reply("Lo eleggono i residenti [2][1]. Vedi anche [9]."),
        )
        text = await esperto.answer(client, "Chi elegge il sindaco?")
        self.assertEqual(
            text,
            "Lo eleggono i residenti [1][2]. Vedi anche .\n\n**Fonti**\n"
            "[1] Maire: <https://w/fr/Maire>\n[2] Mayor: <https://w/en/Mayor>",
        )
        sent = client[0].requests[1][1]["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("aggiornato: 2024-01-02", sent)
        self.assertTrue(sent.endswith("Domanda: Chi elegge il sindaco?"))

    async def test_nothing_found_skips_second_request(self):
        client = fake_client(reply('{"it": [], "en": ["dragon"], "fr": []}'))
        text = await esperto.answer(client, "Ci sono i draghi?")
        self.assertIn("Non ho trovato", text)

    async def test_falls_back_when_quota_is_over(self):
        client = fake_client(
            reply('{"it": [], "en": ["mayor"], "fr": []}'), (429, {}), reply("Ecco [1].")
        )
        self.assertIn("Ecco [1].", await esperto.answer(client, "Sindaco?"))
        self.assertIn(esperto.ANSWER_MODELS[1], client[0].requests[2][0])

    async def test_errors_become_messages(self):
        invalid = {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}
        for replies, message in (
            ([reply("x", "SAFETY")], "non ha completato"),
            ([(200, {"promptFeedback": {"blockReason": "SAFETY"}})], "non ha completato"),
            ([(400, invalid)], "chiave"),
            ([(429, {})] * 2, "occupata"),
        ):
            with self.assertRaisesRegex(esperto.ExpertError, message):
                await esperto.answer(fake_client(*replies), "Sindaco?")


class SplitTest(unittest.TestCase):
    def test_chunks_keep_all_words(self):
        text = "\n\n".join(["parola " * 400, "breve", "x" * 5000])
        chunks = conoscenza.split_text(text)
        self.assertLessEqual(max(map(len, chunks)), conoscenza.CHUNK)
        self.assertEqual("".join("".join(chunks).split()), "".join(text.split()))

    def test_message_parts_fit_discord(self):
        text = "riga di prova\n" * 400 + "y" * 2500
        parts = bot.split_message(text)
        self.assertLessEqual(max(map(len, parts)), 2000)
        self.assertEqual("".join("".join(parts).split()), "".join(text.split()))


class CollectTest(unittest.TestCase):
    def test_clean_keeps_readable_text(self):
        text = raccogli.clean(
            "{{note|great}}\n{{Food|\nimage=x|\nname=Bread|\nbonus=+2 of [[hunger|food]]}}\n"
            "== Price ==\n[[File:x.png|thumb|[[Mill]]]]\'\'\'Cheap\'\'\'<ref>a</ref>&nbsp;[[Item]]"
        )
        self.assertEqual(text, "name: Bread\nbonus: +2 of food\n\nPrice\n\nCheap Item")

    def test_history_file_is_valid(self):
        sections = list(raccogli.read_history(raccogli.HISTORY.read_text("utf-8")))
        self.assertGreater(len(sections), 5)
        for language, title, url, updated, body in sections:
            self.assertEqual(language, "it")
            self.assertTrue(url.startswith("https://") and title and body)
            self.assertRegex(updated, r"^\d{4}-\d\d$")
