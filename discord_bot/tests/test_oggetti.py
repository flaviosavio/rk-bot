import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import bot
import conoscenza
import oggetti


def texts(*rows):
    data = {"BonusGroupe": "Bonus"}
    for number, (name, plural, description) in enumerate(rows):
        data[f"nomsObjetsNormauxSingulier{number}"] = name
        data[f"nomsObjetsNormauxPluriel{number}"] = plural
        data[f"DescriptionItem{number}"] = description
    return data


ITALIAN = texts(
    ("pezzo di pane", "pezzi di pane", "Fame: +2 - Prodotto da un [blue]panettiere[/blue]."),
    ("sacco di farina", "sacchi di farina", "Prodotto da un mugnaio."),
    ("quintale di legna", "quintali di legna", ""),
    ("Birra al cumino", "Birre al cumino", "Prodotta da un mugnaio. Alcool: +1 (Forza: +1 se in taverna)."),
    ("Bracciale", "Bracciali", "Prodotto da un fabbro o da un tessitore. Forza: +5."),
    ("torta", "torte", "Fame : +3, Forza: + 4 - Vale %Number% punti."),
    ("mantello", "mantelli", "Di lana."),
    ("mantello", "mantelli", "Di seta."),
    ("Mantello", "", ""),
    ("Sword", "Swords", "Arma"),
    ("", "", "Senza nome"),
)
ENGLISH = texts(
    ("loaf of bread", "loaves of bread", ""),
    ("bag of flour", "bags of flour", ""),
    ("bushel of wood", "bushels of wood", ""),
)
CARD = (
    "description: Hunger\nartisanIngredients: bags of flour and bushels of wood.\n"
    "minPrice: 2.00\nmaxPrice: No\nweight: 5"
)


class ItemsTest(unittest.TestCase):
    def setUp(self):
        self.items = oggetti.parse_items(ITALIAN, ENGLISH)

    def find(self, name):
        return [i.name for i in oggetti.find_items(self.items, name)]

    def test_parse(self):
        self.assertEqual(len(self.items), 10)
        bread = oggetti.find_items(self.items, "PEZZI DI PANE")[0]
        self.assertEqual(bread.description, "Fame: +2 - Prodotto da un panettiere.")
        self.assertEqual(bread.jobs, ("panettiere",))
        with self.assertRaises(oggetti.ItemError):
            oggetti.parse_items({}, {})

    def test_find(self):
        self.assertEqual(self.find("pane"), ["pezzo di pane"])
        self.assertEqual(self.find("farin"), ["sacco di farina"])
        self.assertEqual(self.find("mantello"), ["mantello"] * 2)
        self.assertEqual(self.find("spade"), ["spada"])
        self.assertEqual(self.find("!"), [])
        self.assertEqual(oggetti.similar_names(self.items, "bracialle"), ["Bracciale"])

    def test_foods_exclude_jewels_and_conditional_effects(self):
        groups = oggetti.foods_by_points(self.items, oggetti.find_stat("FORZA"))
        self.assertEqual({p: [i.name for i in g] for p, g in groups.items()}, {4: ["torta"]})
        self.assertEqual(oggetti.find_stat("felicita"), "Felicità")
        self.assertIsNone(oggetti.find_stat(""))

    def test_jobs(self):
        self.assertEqual(oggetti.find_job("Sarto"), "tessitore")
        names = [i.name for i in oggetti.made_by(self.items, "tessitore")]
        self.assertEqual(names, ["Bracciale"])
        self.assertEqual(oggetti.read_jobs("Prodotto usato da un fabbro."), ())

    def test_ingredients(self):
        for text, expected in {
            "bags of flour and bushels of wood.": "sacchi di farina e quintali di legna",
            "a bag of flour or loaves of bread": "sacco di farina o pezzi di pane",
            "bags of flour, unknown things": "",
            ":": "",
            "": "",
        }.items():
            with self.subTest(text):
                self.assertEqual(
                    oggetti.translate_ingredients(self.items, text), expected
                )

    def test_wiki_card(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "conoscenza.db"
            self.assertIsNone(conoscenza.page("Loaf of bread", "en", path))
            conoscenza.build([("en", "Loaf of bread", "https://w/b", "2026-01-01", CARD)], path)
            page = conoscenza.page("loaf of bread", "en", path)
        card = oggetti.parse_card(self.items, page.url, page.text)
        self.assertEqual(
            card,
            oggetti.WikiCard(
                "https://w/b", "sacchi di farina e quintali di legna", "2.00", "", "5"
            ),
        )


class FakeSession:
    def __init__(self, language=None):
        self.language = language

    @contextlib.asynccontextmanager
    async def get(self, url, params):
        language = params["lan"]
        body = {
            "Langue": self.language or language,
            "FonctionsObjets": ITALIAN if language == "it" else ENGLISH,
        }
        yield SimpleNamespace(
            raise_for_status=lambda: None,
            read=mock.AsyncMock(return_value=json.dumps(body).encode()),
        )


class ReplyTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for patch in (
            mock.patch.object(oggetti, "_cache", (0.0, None)),
            mock.patch.object(conoscenza, "page", return_value=None),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    async def test_item(self):
        conoscenza.page.return_value = conoscenza.Passage("", "https://w/b", "", CARD)
        [embed] = await bot.item_reply(FakeSession(), "pane")
        self.assertEqual(embed.url, "https://w/b")
        self.assertIn("**Prezzo minimo**: 2,00 ducati", embed.description)
        self.assertNotIn("massimo", embed.description)
        self.assertEqual(len(await bot.item_reply(FakeSession(), "mantello")), 2)

    async def test_item_unclear(self):
        self.assertIn("Quale intendi?", await bot.item_reply(FakeSession(), "di"))
        self.assertIn("Non trovo", await bot.item_reply(FakeSession(), "xyzxyz"))
        self.assertIn(".oggetto", await bot.item_reply(FakeSession(), ""))

    async def test_food_and_job(self):
        [embed] = await bot.food_reply(FakeSession(), "fame")
        self.assertEqual(
            embed.description, "**+3**: torta\n**+2**: pezzo di pane (panettiere)"
        )
        [embed] = await bot.job_reply(FakeSession(), "mugnaio")
        self.assertEqual(embed.description, "Birra al cumino, sacco di farina")
        self.assertIn("`fabbro`", await bot.job_reply(FakeSession(), "papa"))

    async def test_wrong_language(self):
        with self.assertRaises(oggetti.ItemError):
            await oggetti.get_items(FakeSession("fr"))

    def test_join_names(self):
        self.assertEqual(bot.join_names(["aa", "bb", "cc"], 6), "aa, bb e altri 1")
