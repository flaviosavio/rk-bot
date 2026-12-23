"""
A simulated game server for the tests.

FakeGame plugs into a urllib opener in place of the network, so the tests go
through the real request code without ever contacting the game.
The pages are reconstructed from what the bot looks for, not copied from the game.
"""
import io
from email.message import Message
from urllib.parse import parse_qs
from urllib.request import HTTPHandler, build_opener
from urllib.response import addinfourl

import gameurls

NO_FIELD = '<a href="Action.php?action=17">Buy</a>'
CORN_DAY_1 = ('<img src="champ2_1.gif"> Day 1 / 14 Quality : 80%'
              '<input name="carac" value="3"><input name="actionChamp" value="4">'
              '<input name="embauche" value="Hire">')


def script(*texts):
    """Returns the javascript in which the game keeps the text of its panels."""
    lines = []
    for i, text in enumerate(texts):
        lines.append("textePage[%d] = new Array();" % i)
        lines.append("textePage[%d]['Texte'] = '%s';" % (i, text))
    return "<script>" + "\n".join(lines) + "</script>"


def inventory(money, items):
    html = '12 / 50 <div id="Item10">%s pounds</div>' % money
    html += '<div class="inventaire_contenu_01_nbre">-</div>'
    html += '<div class="inventaire_contenu_01_descriptif">-</div>' * 2
    for name, count in items.items():
        html += '<div class="inventaire_contenu_01_nbre">%d</div>' % count
        html += '<div class="inventaire_contenu_01_descriptif">%s</div>' % name
    return html


class FakeGame(HTTPHandler):
    """
    Serves the pages in `pages` and records the requests in `requests`,
    as tuples (path, fields). `fields` is None if the request was not a POST.
    """

    def __init__(self):
        super().__init__()
        self.requests = []
        self.pages = {}
        self.activity = "None"
        self.remaining = ""
        self.hunger = "you are not hungry."
        self.money = "110,35"
        self.items = {"Bread": 2, "Bags of corn": 3}
        self.home_money = "250,40"
        self.home_items = {"Bags of corn": 5}
        self.fields = [NO_FIELD, NO_FIELD]
        self.level = 1
        self.strength = 13
        self.on_request = None

    def opener(self):
        return build_opener(self)

    def posts(self):
        return [(path, fields) for path, fields in self.requests if fields is not None]

    def character_page(self):
        stats = [("Strength", self.strength), ("Intelligence", 17), ("Charisma", 4), ("Reputation points", 6)]
        rows = ["<td>Level %d</td>" % self.level, "<td>Happy</td>", "<td></td>"]
        rows += ["<td></td><td>%s</td><td>%d</td>" % stat for stat in stats]
        return (script("<ul><li>Name</li><li>Hunger : %s</li><li>Health : you are fit</li></ul>" % self.hunger,
                       inventory(self.money, self.items),
                       '<li><a href="#">Hello</a> from Ren\xe9</li><li>No more mail</li>')
                + '<div class="elementActivite">Activity : %s</div>' % self.activity
                + '<div class="tempsRestant">%s</div>' % self.remaining
                + "<table>" + "".join('<tr class="tr_perso">%s</tr>' % row for row in rows) + "</table>")

    def home_page(self):
        return script("", inventory(self.home_money, self.home_items), *self.fields)

    def http_open(self, req):
        url = req.full_url
        path = url[len(gameurls.game_url):]
        fields = None
        if req.data is not None:
            fields = {k: v[0] for k, v in parse_qs(req.data.decode("ascii")).items()}
        self.requests.append((path, fields))
        if self.on_request:
            self.on_request(path, fields)

        if url == gameurls.my_url:
            page = self.character_page()
        elif url == gameurls.myhome_url:
            page = self.home_page()
        else:
            page = self.pages.get(url, "")
        response = addinfourl(io.BytesIO(page.encode("windows-1252")), Message(), url, 200)
        response.msg = "OK"
        return response
