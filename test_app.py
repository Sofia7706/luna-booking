import os, secrets, tempfile, unittest, threading
from concurrent.futures import ThreadPoolExecutor

os.environ["LUNA_SECRET"] = secrets.token_hex(32)
import app as a


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        a.app.config.update(TESTING=True, DATABASE=tmp.name + "/test.db")
        with a.app.app_context():
            a.init()
            a.seed()
            self.day = str(a.now().date() + a.timedelta(days=3))
            self.start = a.stamp(a.at(self.day, "10:00"))
        self.c = self.client()

    def client(self):
        c = a.app.test_client()
        c.get("/")
        with c.session_transaction() as s:
            s["csrf"] = "test"
        return c

    def book(self, c, **kwargs):
        data = dict(
            csrf="test",
            client="Тест",
            phone="70000000000",
            s=1,
            p=1,
            t=self.start,
            minutes=60,
            price=320000,
        )
        data.update(kwargs)
        return c.post("/book", data=data)


class Luna(Base):
    def test_seed(self):
        with a.app.app_context():
            a.seed()
            self.assertEqual(
                [
                    a.one("SELECT count(*) FROM " + x)[0]
                    for x in ("service", "person", "shift", "visit")
                ],
                [4, 3, 21, 12],
            )

    def test_race(self):
        gate = threading.Barrier(2)

        def run(_):
            c = self.client()
            gate.wait()
            return self.book(c).location

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(run, range(2)), ["/", "/success"])
        with a.app.app_context():
            self.assertEqual(
                a.one("SELECT count(*) FROM visit WHERE start=?", self.start)[0], 1
            )

    def test_snapshot_and_restart(self):
        self.assertEqual(self.book(self.c).location, "/success")
        self.assertIn(b"VALARM", self.c.get("/luna.ics").data)
        with a.app.app_context():
            with a.db():
                a.sql("UPDATE service SET price=1,minutes=30 WHERE id=1")
        with a.app.app_context():
            a.init()
            v = a.one("SELECT * FROM visit WHERE start=?", self.start)
            self.assertEqual((v["price"], v["finish"][11:16]), (320000, "11:00"))
            free = a.slots(a.one("SELECT * FROM service WHERE id=1"), 1)
            self.assertNotIn(self.start.replace("10:00", "10:30"), free)
            self.assertIn(self.start.replace("10:00", "11:00"), free)

    def test_cancel(self):
        self.book(self.c)
        with self.c.session_transaction() as s:
            url = "/cancel/" + s["receipt"]
        self.assertEqual(self.c.post(url + "x", data={"csrf": "test"}).status_code, 404)
        self.assertEqual(self.book(self.c).location, "/")
        self.assertEqual(self.c.post(url, data={"csrf": "test"}).status_code, 200)
        self.assertEqual(self.book(self.c).location, "/success")
        self.assertEqual(self.c.get(url).status_code, 404)

    def test_validation(self):
        self.assertEqual(self.book(self.c, phone="12").status_code, 422)
        self.assertEqual(self.book(self.c, csrf="bad").status_code, 400)
        for t in (
            "2020-01-01T10:00+03:00",
            self.start.replace("10:00", "20:30"),
            self.start.replace("10:00", "10:10"),
        ):
            self.assertEqual(self.book(self.c, t=t).location, "/")
        with a.app.app_context():
            self.assertEqual(a.one("SELECT count(*) FROM visit")[0], 12)
            self.assertEqual(
                a.app.jinja_env.globals["money"](120000000), "1 200 000,00 ₽"
            )
            free = a.slots(a.one("SELECT * FROM service WHERE id=1"), 1, "11:00")
            self.assertIn(self.start, free)
            self.assertNotIn(self.start.replace("10:00", "10:30"), free)

    def test_admin(self):
        self.assertEqual(self.c.get("/admin").location, "/login")
        pw = secrets.token_hex(10)
        with a.app.app_context():
            with a.db():
                a.sql(
                    "INSERT INTO settings VALUES('password',?)",
                    a.generate_password_hash(pw),
                )
        self.assertEqual(
            self.c.post("/login", data=dict(csrf="test", password=pw)).location,
            "/admin",
        )
        for tab in a.tabs:
            self.assertEqual(
                self.c.get("/admin?tab=" + tab + "&edit=1").status_code, 200
            )
            self.assertEqual(self.c.get("/admin?tab=" + tab).status_code, 200)
        self.c.post(
            "/admin?tab=service",
            data=dict(csrf="test", id=1, name="Пример", price="1,09", minutes=45),
        )
        for i, status in enumerate(("done", "miss", "cancel"), 1):
            self.c.post("/admin", data=dict(csrf="test", id=i, status=status))
            with a.app.app_context():
                self.assertEqual(
                    a.one("SELECT status FROM visit WHERE id=?", i)[0], status
                )
                self.assertFalse(a.change(i, "done"))
        with a.app.app_context():
            self.assertEqual(a.one("SELECT price FROM service WHERE id=1")[0], 109)


if __name__ == "__main__":
    unittest.main()
