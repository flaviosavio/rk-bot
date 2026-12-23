import io
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import activity
import gameurls
import market
import resources
import townhall
import travel
import university
import webpage
from character import Character
from diet import MinCostDiet
from fake_game import CORN_DAY_1, FakeGame, script

TRANSFER = "Action.php?action=69"


def market_page(*sales):
    """`sales` are tuples (item code, price in cents, quantity)"""
    html = "<td></td>" * 6
    for code, price, quantity in sales:
        html += "<td></td>" * 3 + "<td>%d</td><td></td>" % quantity
        html += '<td><form><input value="0"><input value="%d"><input value="%d"></form></td>' % (price, code)
    return script(html, "")


class BotTest(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch("time.sleep"),
                      mock.patch.object(Character, "is_server_under_maint", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)
        self.game = FakeGame()
        self.logger = io.StringIO()

    def character(self):
        char = Character("tester", "secret", self.game.opener(), self.logger)
        self.login = self.game.requests[0]
        self.game.requests.clear()
        return char

    def work_starts_on(self, prefix, activity_text="You are working for the province"):
        def on_request(path, fields):
            if path.startswith(prefix):
                self.game.activity = activity_text
                self.game.remaining = "1:30"
        self.game.on_request = on_request


class CharacterTest(BotTest):
    def test_login_and_refresh(self):
        char = self.character()
        self.assertEqual(self.login, ("ConnexionKC.php", {"login": "Tester", "password": "secret"}))
        self.assertEqual((char.hunger, char.health, char.activity, char.activity_remaining), (0, 6, "none", 0))
        self.assertEqual((char.level, char.mood, char.strength, char.intelligence, char.charisma, char.reputation),
                         (1, "Happy", 13, 17, 4, 6))
        self.assertEqual((char.money, char.load, char.maxload), (110.35, 12, 50))
        self.assertEqual((char.inventory[50], char.inventory[52]), (2, 3))
        self.assertEqual((char.home.money, char.home.inventory[52]), (250.4, 5))

    def test_wrong_password_stops_the_thread(self):
        with mock.patch("character.loginfail_url", gameurls.loginform_url):
            with self.assertRaises(SystemExit):
                self.character()
        self.assertIn("Wrong password", self.logger.getvalue())

    def test_remaining_time_without_a_clock_is_whole_minutes(self):
        self.game.activity = "Fishing"
        with mock.patch.object(Character, "get_seconds_till_reset", return_value=3659):
            char = self.character()
        self.assertEqual(str(char.activity_remaining), "60")

    def test_visit_retries_after_an_error(self):
        char = self.character()
        failures = [OSError("no network")]

        def on_request(path, fields):
            if failures:
                raise failures.pop()
        self.game.on_request = on_request
        char.visit(gameurls.town_url)
        self.assertEqual(len(self.game.requests), 2)
        self.assertIn("ERROR OPENING URL", self.logger.getvalue())

    def test_show_inbox(self):
        self.character().show_inbox()
        self.assertIn("Hello [from Ren]\nNo more mail\n", self.logger.getvalue())

    def test_sell(self):
        self.character().sell("bread", 6.35, 2)
        self.assertEqual(self.game.posts(), [("Action.php?action=10&type=50&IDParametre=0", {
            "centimes": "35", "submit": "OK", "prix": "6", "quantite": "2", "destination": "vendreMarche"})])

    def test_refused_donation_to_province_is_logged(self):
        self.game.pages[gameurls.donate_to_province_url] = '<div class="pseudopopup">Refused</div>'
        self.character().donate_to_province(10)
        self.assertEqual(self.game.posts()[0][1], {"somme": "10"})
        self.assertIn("Refused", self.logger.getvalue())


class TransferTest(BotTest):
    def amounts(self):
        return [fields["quantite"] for path, fields in self.game.posts() if path.startswith(TRANSFER)]

    def test_all_money_to_home(self):
        self.character().transfer_to_home("money", -1)
        self.assertEqual(self.amounts(), ["100", "10.35"])

    def test_all_money_from_home(self):
        self.character().home.transfer_to_char("money", -1)
        self.assertEqual(self.amounts(), ["100", "100", "50.4"])

    def test_items(self):
        char = self.character()
        char.transfer_to_home("corn", 2)
        char.home.transfer_to_char("corn", 4)
        self.assertEqual(self.amounts(), ["2", "4"])

    def test_more_items_than_coins(self):
        self.game.money = self.game.home_money = "1,50"
        char = self.character()
        char.transfer_to_home("corn", 3)
        char.home.transfer_to_char("corn", 4)
        self.assertEqual(self.amounts(), ["3", "4"])

    def test_more_than_available(self):
        char = self.character()
        for transfer in (char.transfer_to_home, char.home.transfer_to_char):
            for item in ("corn", "money"):
                with self.assertRaises(ValueError):
                    transfer(item, 1000)
        self.assertEqual(self.amounts(), [])


class MarketTest(BotTest):
    def setUp(self):
        super().setUp()
        self.game.pages[gameurls.market_url] = market_page((50, 600, 1), (50, 650, 4), (52, 300, 9))

    def test_sales_and_cost(self):
        char = self.character()
        self.assertEqual(market.get_market_sales(char, "bread"), [(50, 600, 1), (50, 650, 4)])
        self.assertEqual(market.get_cost(char, "bread", 3), 1900)
        self.assertEqual(market.get_cost(char, "corn", 10), -1)

    def test_buy_only_what_the_money_allows(self):
        self.game.money = "20,00"
        market.buy(self.character(), "bread", quantity=5, block=False)
        baskets = [(f["prix"], f["quantite"]) for path, f in self.game.posts() if path.endswith("=29")]
        self.assertEqual(baskets, [("600", "1"), ("650", "2")])
        self.assertEqual(self.game.posts()[-1], ("Action.php?action=11", {}))

    def test_diet_eats_from_the_inventory(self):
        self.game.hunger = "you\\'re very hungry"
        char = self.character()
        self.assertEqual(char.hunger, 2)
        self.assertEqual(MinCostDiet(char, ["bread", "corn"]).eat(), 0)
        self.assertIn(("Action.php?action=6&type=50&IDParametre=0", None), self.game.requests)


class ActivityTest(BotTest):
    def test_apply_for_the_best_paid_job(self):
        job = ('<a href="#">%s</a> requires a worker to harvest corn. Wages : %s '
               'you have the profile for the job. <input value="%d">')
        jobs = script("", "", "") + "".join(
            "textePage[2][%d]['Texte'] = '%s';" % (i, job % values)
            for i, values in enumerate([("Anna", "15,50", 71), ("Bruno", "18,25", 72)]))
        self.game.pages[gameurls.townhall_url] = jobs
        self.work_starts_on("Action.php?action=13")
        char = self.character()
        self.assertEqual([(j.employer, j.wage, j.description) for j in townhall.get_jobs(char)],
                         [("Anna", 15.5, "harvest corn"), ("Bruno", 18.25, "harvest corn")])
        self.assertTrue(activity.apply_for_job(char))
        self.assertEqual(self.game.posts(), [("Action.php?action=13", {"IDOffre": "72"})])
        self.assertEqual(char.activity_remaining, 90)

    def test_work_in_mine(self):
        self.game.pages[gameurls.outskirts_url] = script(
            "", '<form action="Action.php?action=25&t=mine&n=47"></form>', "")
        self.work_starts_on("Action.php?action=25")
        self.assertTrue(activity.work_in_mine(self.character(), 2))
        self.assertEqual(self.game.posts(), [("Action.php?action=25&t=mine&n=47", {"duree": "2"})])

    def test_harvest_uses_whole_coordinates(self):
        self.game.strength = 14
        self.game.pages[gameurls.resource_url] = script("Yield 40 % Moves 1/2")
        char = self.character()
        self.assertEqual([str(resources.set_Y_coordinate(char, r)) for r in ("lake", "orchard", "forest")],
                         ["6", "0", "2"])
        self.work_starts_on("Action.php?action=50", "Fishing")
        self.assertTrue(activity.harvester(char, "lake"))
        self.assertIn(("Action.php?action=50&x=0&y=6", None), self.game.requests)

    def test_moves_when_the_page_does_not_say_them(self):
        char = self.character()
        self.assertEqual([str(resources.get_max_moves(char, r)) for r in ("lake", "orchard", "forest")],
                         ["5", "7", "2"])

    def test_attend_lessons(self):
        self.game.level = 2
        self.game.pages[gameurls.province_url] = (
            "textePage[2][1][8]['Texte'] = '<a>Carla</a> Teaching : Currency<br>\nFree places : 3 Total 12,50';")
        self.work_starts_on("Action.php?action=79", "Studying")
        char = self.character()
        room, = university.get_classrooms(char)
        self.assertEqual((room.ID, room.teacher, room.subject, room.free_places, room.fee),
                         (8, "Carla", "currency", 3, 1250))
        self.assertTrue(activity.attend_lessons(char, "Currency"))
        self.assertEqual(self.game.posts(), [("Action.php?action=79&type=3&id=8", {})])

    def test_next_hop(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(ROOT)
        self.game.pages[gameurls.outskirts_url] = "".join(
            "textePage[0][%d]['Texte'] = '';" % node for node in (48, 325, 217))
        self.assertEqual(travel.get_next_hop(self.character(), 215), 48)


class FieldTest(BotTest):
    def test_hire_on_a_corn_field(self):
        self.game.fields[0] = CORN_DAY_1
        field = self.character().field1
        self.assertEqual((field.type, field.day, field.quality, field.hiring), ("corn", 1, 80, False))
        field.hire(stat=5, wage=20)
        self.assertEqual(self.game.posts(), [("Action.php?action=18&champ=0", {
            "actionChamp": "4", "carac": "3", "embauche": "Hire", "salaire": "20", "qualification": "5"})])


class ReadPageTest(unittest.TestCase):
    def test_utf8_and_windows_1252(self):
        for encoding in ("utf-8", "windows-1252"):
            self.assertEqual(webpage.read_page(io.BytesIO("Ren\xe9".encode(encoding))), "Ren\xe9")


if __name__ == "__main__":
    unittest.main()
