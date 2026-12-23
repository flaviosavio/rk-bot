import unittest
from types import SimpleNamespace
from unittest import mock

import bot
import percorso

# 1 e 6 sono collegate da due strade di quattro caselle: una passa da La Spezia.
PAGE = """var link = new Array();link[1]=[2,3];
link[2]=[1,4];link[3]=[1,5];link[4]=[2,7];link[5]=[3,8];
link[6]=[7,8];link[7]=[4,6];link[8]=[5,6];link[9]=[];link[10]=[11];link[11]=[10];
ti_n[1]="Milano";ti_n[4]="La Spezia";ti_n[6]="Venezia";ti_n[9]="Turku";
ti_n[10]="Clermont";ti_n[11]="Clermont";ti_n[99]="Senza strade";"""
MAP = """ti_c[1]=33;ti_c[10]=1;ti_c[11]=7;ci_n[33]="Ducato di Milano";
ci_n[1]="Duché de Champagne";ci_n[7]="Duché du Bourbonnais-Auvergne";"""


class RoadsTest(unittest.TestCase):
    def setUp(self):
        self.roads = percorso.parse_roads(PAGE, MAP)

    def nodes(self, name):
        return [t.node for t in percorso.find_towns(self.roads, name)]

    def test_towns(self):
        self.assertNotIn(99, self.roads.towns)
        self.assertEqual(self.roads.towns[1].province, "Ducato di Milano")
        for name, expected in {
            "MILANO": [1],
            "spezia": [4],
            "Clermont": [10, 11],
            "clermont champagne": [10],
            "champagne": [],
            "": [],
            "Atlantide": [],
        }.items():
            with self.subTest(name):
                self.assertEqual(self.nodes(name), expected)

    def test_other_names_exist_once(self):
        for names in percorso.OTHER_NAMES.values():
            for name in names:
                self.assertEqual(name, percorso.normalize(name))

    def test_split(self):
        for text, expected in {
            "Milano - La Spezia": ("Milano", "La Spezia"),
            "Milano > La Spezia": ("Milano", "La Spezia"),
            "Milano, La Spezia": ("Milano", "La Spezia"),
            "da Milano a La Spezia": ("Milano", "La Spezia"),
            "Venezia ad Atlantide": ("Venezia", "Atlantide"),
            "La Spezia Milano": ("La Spezia", "Milano"),
            "Milano Veneza": ("Milano", "Veneza"),
            "Saint-Brieuc - Milano": ("Saint-Brieuc", "Milano"),
            "La Spezia": None,
            "Milano": None,
            "Milano -": None,
            "Milano - Venezia - Turku": None,
        }.items():
            with self.subTest(text):
                self.assertEqual(percorso.split_request(self.roads, text), expected)

    def test_route_prefers_towns(self):
        towns = self.roads.towns
        for start, end in ((1, 6), (6, 1)):
            route = percorso.shortest_route(self.roads, towns[start], towns[end])
            self.assertEqual(route.steps, 4)
            self.assertEqual([t.node for t, _ in route.towns], [start, 4, end])
        self.assertIsNone(percorso.shortest_route(self.roads, towns[1], towns[9]))

    def test_days(self):
        self.assertEqual([percorso.days(n) for n in range(1, 6)], [1, 1, 2, 2, 3])
        self.assertEqual(
            [percorso.days(n, True) for n in range(1, 8)], [1, 1, 1, 2, 2, 2, 3]
        )

    def test_changed_page(self):
        with self.assertRaises(percorso.RouteError):
            percorso.parse_roads("<html></html>")


class ReplyTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        patch = mock.patch.object(percorso, "_cache", (0.0, None))
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(
            percorso, "_page", mock.AsyncMock(side_effect=[PAGE, MAP])
        )
        self.page = patch.start()
        self.addCleanup(patch.stop)

    async def test_route(self):
        embed = await bot.route_reply(None, "Milano - Venezia")
        self.assertEqual(embed.title, "Da Milano a Venezia")
        self.assertIn("**2 giorni** di viaggio, 2 giorni con Nobiltà di spada.", embed.description)
        self.assertIn("Giorno 1: La Spezia\nGiorno 2: Venezia", embed.description)
        await bot.route_reply(None, "Venezia - Milano")
        self.assertEqual(self.page.await_count, 2)

    async def test_other_replies(self):
        for text, expected in {
            "": "separati da un trattino",
            "Milano": "separati da un trattino",
            "Milano - Venesia": "- Venezia",
            "Milano - Clermont": "- Clermont Duché de Champagne",
            "Milano - milano": "stessa città",
        }.items():
            with self.subTest(text):
                self.assertIn(expected, await bot.route_reply(None, text))
        embed = await bot.route_reply(None, "Milano - Turku")
        self.assertIn("serve una nave", embed.description)

    async def test_site_down(self):
        self.page.side_effect = percorso.RouteError("giù")
        with self.assertLogs(level="WARNING"):
            self.assertIn("Riprova", await bot.route_reply(None, "Milano - Venezia"))

    async def test_command_without_embeds(self):
        ctx = mock.MagicMock()
        ctx.send = mock.AsyncMock()
        ctx.bot = SimpleNamespace(http_session=None)
        ctx.channel.permissions_for.return_value.embed_links = False
        await bot.percorso.callback(ctx, viaggio="Milano - Venezia")
        self.assertIn("**Da Milano a Venezia**", ctx.send.call_args.args[0])
