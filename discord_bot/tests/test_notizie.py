import unittest
from types import SimpleNamespace
from unittest import mock

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

import bot
import notizie

KINGDOMS = """<select id="royaume"><option value="2" selected="selected">Sacrum
Romanorum Imperium Nationis GermanicÃ¦</option><option value="4">Corona de
AragÃ³n</option><option value="7">Kingdom of Denmark</option><option value="20">
Serenissima Repubblica di Venezia</option></select>
<select id="comtes"><option value="99">Altro</option></select>"""
PROVINCES = {
    "2": [(33, "Ducato di Milano"), (54, "Ducato di Modena"), (102, "ville franche")],
    "4": [(25, "Reino de Aragón"), (104, "ciudad franca")],
    "7": [(38, "Kongeriget Danmark")],
    "20": [(82, "Serenissima Repubblica di Venezia")],
}


def article(number, title="Tizio è stato eletto sindaco"):
    return (
        f'<div class="titre_depeche" id="depeche_titre{number}"><a href="x"></a><b>'
        f'<span class="heure">20/12/1474</span> <span>{title}</span></b></div>'
        f'<div class="texte_depeche"><p><span>Testo</span></p></div>'
    )


class NamesTest(unittest.TestCase):
    def setUp(self):
        self.places = notizie.parse_kingdoms(KINGDOMS.partition("</select>")[0])
        for kingdom, items in PROVINCES.items():
            xml = "".join(
                f"<comte><id>{i}</id><intitule><![CDATA[{n}]]></intitule></comte>"
                for i, n in items
            )
            self.places += notizie.parse_provinces(xml, kingdom)

    def find(self, name):
        return [(p.kingdom, p.province) for p in notizie.find_places(self.places, name)]

    def test_names(self):
        for name, expected in {
            "Ducato di Milano": [("2", "33")],
            "  ducato DI milano ": [("2", "33")],
            "Milano": [("2", "33")],
            "reino de aragon": [("4", "25")],
            "Sacro Romano Impero": [("2", "-1")],
            "Venezia": [("20", "-1")],
            "Serenissima Repubblica di Venezia": [("20", "-1")],
            "provincia Venezia": [("20", "82")],
            "provincia di nulla": [],
            "ducato": [("2", "33"), ("2", "54")],
            "Atlantide": [],
            "!!!": [],
            "ville franche": [],
        }.items():
            with self.subTest(name):
                self.assertEqual(self.find(name), expected)

    def test_text(self):
        self.assertEqual(notizie.clean("Corona de AragÃ³n"), "Corona de Aragón")
        self.assertEqual(notizie.clean("Österreich"), "Österreich")
        self.assertEqual(notizie.clean("Sanca&#287;&#305;"), "Sancağı")
        self.assertEqual(
            notizie.similar_names(self.places, "ducato di milno")[0],
            "Ducato di Milano",
        )

    def test_articles(self):
        found = notizie.parse_articles(article(1) + article(2, ""))
        self.assertEqual([a.id for a in found], ["1", "2"])
        self.assertEqual(found[1].title, "(senza titolo)")
        self.assertEqual(notizie.parse_articles(" \n"), [])
        with self.assertRaises(notizie.PressError):
            notizie.parse_articles("<p>Manutenzione</p>")

    def test_limits(self):
        place = self.places[0]
        articles = [
            notizie.Article("1" * 6, "20/12/1474", "[a_*" * 100) for _ in range(10)
        ]
        embed = bot.format_articles(place, articles, self.places)
        self.assertLessEqual(len(embed.description), 4096)
        self.assertLessEqual(len(bot.articles_as_text(place, articles)), 2000)


class SiteTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.numbers = list(range(112, 100, -1))
        self.broken = False
        app = web.Application()
        app.router.add_post("/Include/contenu_aap.php", self.kingdoms)
        app.router.add_get("/Include/WebservicesDGR.php", self.provinces)
        app.router.add_get("/Include/ajoutDepeche.php", self.articles)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        for name, value in (("BASE_URL", str(server.make_url("/"))), ("_cache", (0.0, ()))):
            patch = mock.patch.object(notizie, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        # I cookie degli indirizzi IP sono accettati solo dalle sessioni "unsafe".
        jar = mock.patch.object(
            aiohttp.client, "CookieJar", lambda **k: aiohttp.CookieJar(unsafe=True)
        )
        jar.start()
        self.addCleanup(jar.stop)
        self.session = aiohttp.ClientSession()
        self.addAsyncCleanup(self.session.close)

    async def kingdoms(self, request):
        if self.broken:
            raise web.HTTPServiceUnavailable()
        return web.Response(text=KINGDOMS)

    async def provinces(self, request):
        items = PROVINCES[request.query["royaumeid"]]
        xml = "".join(f"<id>{i}</id><intitule>{n}</intitule>" for i, n in items)
        return web.Response(body=xml.encode(), content_type="text/xml")

    async def articles(self, request):
        """Come il sito: la posizione nell'elenco è legata al cookie."""
        first = request.query["initialiser"] == "1"
        start = 0 if first else int(request.cookies.get("start", 0))
        page = self.numbers[start : start + 5]
        response = web.Response(text="".join(article(n) for n in page) or "\n")
        response.set_cookie("start", str(start + 5))
        return response

    async def test_ten_latest(self):
        text, embed = await bot.news_reply(self.session, "Milano")
        self.assertEqual(embed.title, "Notizie: Ducato di Milano")
        self.assertEqual(len(embed.description.splitlines()), 10)
        self.assertIn("id_depeche=112)", embed.description.splitlines()[0])
        self.assertIn("id_depeche=103>", text)
        self.assertIsNone(embed.footer.text)
        self.assertFalse(self.session.closed or self.session.connector.closed)

    async def test_few_or_none(self):
        self.numbers = [3, 2, 1]
        _, embed = await bot.news_reply(self.session, "Milano")
        self.assertEqual(len(embed.description.splitlines()), 3)
        self.numbers = []
        _, embed = await bot.news_reply(self.session, "Venezia")
        self.assertEqual(embed.description, "Nessun articolo pubblicato.")

    async def test_unclear_names(self):
        for name, expected in {
            "": "- Corona de Aragón",
            "ducato": "- Ducato di Modena",
            "ducato di milno": "- Ducato di Milano",
            "xyz": "Scrivi `.notizie`",
        }.items():
            with self.subTest(name):
                text, embed = await bot.news_reply(self.session, name)
                self.assertIsNone(embed)
                self.assertIn(expected, text)

    async def test_site_down(self):
        self.broken = True
        with self.assertLogs(level="WARNING"):
            text, embed = await bot.news_reply(self.session, "Milano")
        self.assertIsNone(embed)
        self.assertIn("Riprova più tardi", text)

    async def test_command_without_embeds(self):
        ctx = mock.MagicMock()
        ctx.send = mock.AsyncMock()
        ctx.bot = SimpleNamespace(http_session=self.session)
        ctx.channel.permissions_for.return_value.embed_links = False
        await bot.notizie.callback(ctx, luogo="Milano")
        self.assertIn("**Notizie: Ducato di Milano**", ctx.send.call_args.args[0])
