import test_app
from unittest.mock import patch
import app as a
import telegram_bot


class Features(test_app.Base):
    def admin(self):
        with a.app.app_context():
            with a.db():
                a.sql(
                    "INSERT INTO settings VALUES('password',?)",
                    a.generate_password_hash("unit-test"),
                )
        self.c.post("/login", data=dict(csrf="test", password="unit-test"))

    def test_screens(self):
        self.admin()
        for path in [
            "/admin/stats",
            "/admin/studio",
            "/team",
            "/?pref=evening",
            "/wait?s=1",
            "/quote?s=1&code=LUNA10",
        ]:
            self.assertEqual(self.c.get(path).status_code, 200)
        self.assertEqual(
            self.c.get("/quote?s=1&code=LUNA10").json["total"], "2 880,00 ₽"
        )

    def test_voucher(self):
        self.admin()
        self.c.post("/admin/studio", data=dict(csrf="test", gift=500))
        with a.app.app_context():
            code = a.one("SELECT code FROM voucher WHERE kind='gift'")[0]
        self.book(self.c, code=code)
        with a.app.app_context():
            v = a.one("SELECT * FROM visit WHERE start=?", self.start)
            self.assertEqual(v["price"], 270000)
            with a.db():
                a.change(v["id"], "cancel")
            self.assertEqual(a.discount(320000, code), 50000)

    def test_wait_move(self):
        self.book(self.c)
        offer = self.c.post(
            "/wait?s=1&p=1",
            data=dict(
                csrf="test",
                day=self.day,
                phone="70000000000",
                early="10:00",
                late="10:00",
            ),
        ).location
        self.assertIn("Вы в листе", self.c.get(offer).text)
        self.assertEqual(self.c.get("/move").status_code, 200)
        busy = self.start.replace("10:00", "12:00")
        self.book(self.client(), t=busy)
        self.assertEqual(
            self.c.post("/move", data=dict(csrf="test", t=busy)).status_code, 200
        )
        self.assertIn("Вы в листе", self.c.get(offer).text)
        self.assertEqual(
            self.c.post(
                "/move", data=dict(csrf="test", t=self.start.replace("10:00", "11:00"))
            ).location,
            "/success",
        )
        self.assertIn("Есть свободное", self.c.get(offer).text)

    def test_review_bonus(self):
        self.book(self.c, code="LUNA10")
        with a.app.app_context():
            v = a.one("SELECT * FROM benefit")
            with a.db():
                a.change(v["vid"], "done")
            self.assertEqual(a.discount(320000, v["wallet"]), 14400)
        self.c.post("/team", data=dict(csrf="test", stars=4, body="Очень хорошо"))
        self.assertIn("Очень хорошо", self.c.get("/team").text)

    def test_telegram(self):
        self.book(self.c)
        with a.app.app_context(), patch.object(telegram_bot, "api") as api:
            pin = a.one("SELECT pin FROM alerts")[0]
            api.side_effect = [
                [
                    dict(
                        update_id=1,
                        message=dict(
                            chat=dict(type="private", id=55), text="/start " + pin
                        ),
                    )
                ],
                {},
                [],
            ]
            telegram_bot.tick(0)
            telegram_bot.tick(2)
            self.assertEqual(api.call_count, 3)
            self.assertEqual(api.call_args_list[1].kwargs["chat_id"], "55")
