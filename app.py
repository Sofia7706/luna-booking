import sys, os, sqlite3, secrets, re
from pathlib import Path
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
if sys.version_info[:2] == (3, 14) and sys.platform == "win32":
    sys.path.insert(0, str(ROOT / "lib"))
from flask import (
    Flask,
    request,
    g,
    session,
    redirect,
    render_template,
    abort,
    flash,
    url_for,
    Response,
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ["LUNA_SECRET"],
    DATABASE=os.getenv("LUNA_DB", str(ROOT / "luna.db")),
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=1000000,
    TRUSTED_HOSTS=["127.0.0.1", "localhost"],
)
MSK = ZoneInfo("Europe/Moscow")
statuses = {
    "ok": "Подтверждена",
    "done": "Выполнена",
    "cancel": "Отменена",
    "miss": "Неявка",
}


def now():
    return datetime.now(MSK)


def stamp(t):
    return t.isoformat(timespec="minutes")


def at(day, hour):
    return datetime.fromisoformat(day + "T" + hour).replace(tzinfo=MSK)


def db():
    if "conn" not in g:
        g.conn = sqlite3.connect(app.config["DATABASE"], timeout=10)
        g.conn.row_factory = sqlite3.Row
        g.conn.execute("PRAGMA foreign_keys=ON")
    return g.conn


@app.teardown_appcontext
def close(exc):
    if "conn" in g:
        g.conn.close()


def sql(q, *args):
    return db().execute(q, args)


def rows(q, *args):
    return sql(q, *args).fetchall()


def one(q, *args):
    return sql(q, *args).fetchone()


def init():
    db().executescript((ROOT / "schema.sql").read_text("utf8"))


def reserve(s, p, t, name, phone):
    token = secrets.token_urlsafe(32)
    sql(
        "INSERT INTO visit(sid,pid,start,finish,price,client,phone,token) VALUES(?,?,?,?,?,?,?,?)",
        s["id"],
        p,
        stamp(t),
        stamp(t + timedelta(minutes=s["minutes"])),
        s["price"],
        name,
        phone,
        token,
    )
    return token


def demo_profile(p, n):
    sql(
        "INSERT INTO profile VALUES(?,?,NULL)",
        p,
        [
            "8 лет практики · Классический массаж",
            "6 лет практики · Работа со спиной",
            "5 лет практики · Аромамассаж и уход за лицом",
        ][n],
    )
    sql(
        "INSERT INTO review(pid,stars,body) VALUES(?,?,?)",
        p,
        5,
        [
            "Анна подобрала комфортную интенсивность.",
            "Илья подробно объяснил, как снять напряжение после работы.",
            "Очень бережный уход. Вышла отдохнувшей.",
        ][n],
    )


def upgrade_demo():
    with db():
        if not one("SELECT 1 FROM settings WHERE key='demo'"):
            return
        sql("INSERT OR IGNORE INTO voucher VALUES('LUNA10','promo',10)")
        for n, name in enumerate(["Анна Соколова", "Илья Орлов", "Мира Лебедева"]):
            r = one(
                "SELECT id FROM person WHERE name=? AND id NOT IN (SELECT pid FROM profile)",
                name,
            )
            if r:
                demo_profile(r[0], n)


def seed():
    with db():
        sql("BEGIN IMMEDIATE")
        if one("SELECT 1 FROM settings WHERE key='demo'"):
            return
        sql("INSERT INTO settings VALUES('demo','1')")
        services = []
        for title, m, c in [
            ("Классический массаж", 60, 3200),
            ("Массаж спины", 30, 1900),
            ("Аромамассаж", 90, 4600),
            ("Массаж лица", 45, 2400),
        ]:
            i = sql(
                "INSERT INTO service(name,minutes,price) VALUES(?,?,?)",
                title,
                m,
                c * 100,
            ).lastrowid
            services.append(one("SELECT * FROM service WHERE id=?", i))
        sql("INSERT OR IGNORE INTO voucher VALUES('LUNA10','promo',10)")
        for n, name in enumerate(["Анна Соколова", "Илья Орлов", "Мира Лебедева"]):
            p = sql("INSERT INTO person(name,active) VALUES(?,1)", name).lastrowid
            demo_profile(p, n)
            for j in range(7):
                d = str(now().date() + timedelta(days=j))
                sql(
                    "INSERT INTO shift(pid,day,start,finish) VALUES(?,?,?,?)",
                    p,
                    d,
                    stamp(at(d, "10:00")),
                    stamp(at(d, "21:00")),
                )
                if j < 2:
                    for k in range(2):
                        reserve(
                            services[(j * 2 + k + n) % 4],
                            p,
                            at(d, f"{10 + n + 5 * k}:00"),
                            ["Алина", "Олег", "Дарья", "Роман"][j * 2 + k],
                            f"+7 000 000 00 {n}{j * 2 + k}",
                        )


def password():
    return one("SELECT value FROM settings WHERE key='password'")


@app.before_request
def guard():
    if request.endpoint == "static":
        return
    session.setdefault("csrf", secrets.token_hex(24))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400)
    if request.path.startswith("/admin"):
        h = password()
        if not h or session.get("admin") != h[0][-24:]:
            return redirect("/login")


@app.after_request
def headers(r):
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; form-action 'self'; base-uri 'none'",
        }
    )
    return r


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(413)
def invalid(e):
    return render_template(
        "message.html",
        title="Проверьте ссылку или обновите страницу",
        info="Данные не изменены.",
    ), e.code


def label(d):
    x = date.fromisoformat(d)
    return (
        f"{x.day} "
        + "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()[
            x.month - 1
        ]
    )


app.jinja_env.globals.update(
    label=label,
    statuses=statuses,
    money=lambda c: f"{c // 100:,}".replace(",", " ") + f",{c % 100:02} ₽",
    weekday=lambda d: "Пн Вт Ср Чт Пт Сб Вс".split()[date.fromisoformat(d).weekday()],
)


def slots(s, p=0, limit="", exclude=0):
    if not s:
        return {}
    current = now()
    occupied = {}
    for v in rows(
        "SELECT pid,start,finish FROM visit WHERE id!=? AND status!='cancel' AND finish>?",
        exclude,
        stamp(current),
    ):
        occupied.setdefault((v["pid"], v["start"][:10]), []).append(
            (v["start"], v["finish"])
        )
    result = {}
    for h in rows(
        "SELECT shift.* FROM shift JOIN person ON person.id=pid WHERE active AND day>=? AND (?=0 OR pid=?) ORDER BY start,pid",
        str(current.date()),
        p,
        p,
    ):
        t = datetime.fromisoformat(h["start"])
        while True:
            end = t + timedelta(minutes=s["minutes"])
            a, b = stamp(t), stamp(end)
            if b > h["finish"] or (limit and b[11:16] > limit):
                break
            if t > current and not any(
                a < y and b > x for x, y in occupied.get((h["pid"], h["day"]), [])
            ):
                result.setdefault(a, []).append(h["pid"])
            t += timedelta(minutes=30)
    return dict(sorted(result.items()))


def pick(seq, i):
    return next((r for r in seq if r["id"] == i), None)


@app.get("/")
def home():
    services = rows("SELECT * FROM service WHERE NOT archived ORDER BY id")
    people = rows("SELECT * FROM person WHERE active ORDER BY id")
    q = request.args
    s = pick(services, q.get("s", type=int)) or (services[0] if services else None)
    person = pick(people, q.get("p", type=int))
    p = person["id"] if person else 0
    limit = q.get("limit", "")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", limit):
        limit = ""
    free = slots(s, p, limit)
    first = next(iter(free), "")
    days = [
        r[0]
        for r in rows(
            "SELECT DISTINCT day FROM shift JOIN person ON person.id=pid WHERE active AND day>=? AND (?=0 OR pid=?) ORDER BY day",
            str(now().date()),
            p,
            p,
        )
    ]
    d = q.get("d")
    if d not in days:
        d = first[:10] or (days[0] if days else "")
    times = [x for x in free if x[:10] == d]
    t = q.get("t")
    if t not in times:
        t = ""
    chosen = pick(people, free[t][0]) if t else person
    finish = (
        (datetime.fromisoformat(t) + timedelta(minutes=s["minutes"])).strftime("%H:%M")
        if t
        else ""
    )
    pref = q.get("pref", "")
    target = {"morning": 9, "day": 14, "evening": 19}.get(pref)
    recommended = (
        sorted(
            free,
            key=lambda x: (abs(int(x[11:13]) * 60 + int(x[14:16]) - target * 60), x),
        )[:3]
        if target
        else []
    )

    def link(**params):
        args = dict(s=s["id"], p=p, d=d, limit=limit, pref=pref)
        args.update(params)
        return url_for("home", **args)

    return render_template(
        "home.html",
        services=services,
        people=people,
        s=s,
        p=p,
        chosen=chosen,
        days=days,
        d=d,
        times=times,
        t=t,
        finish=finish,
        limit=limit,
        first=first,
        link=link,
        pref=pref,
        recommended=recommended,
        available={a[:10] for a in free},
    )


def details(s, p, t):
    return dict(
        service=s["name"],
        person=p["name"],
        start=t,
        finish=stamp(datetime.fromisoformat(t) + timedelta(minutes=s["minutes"])),
        price=s["price"],
    )


@app.post("/book")
def book():
    f = request.form
    name, phone = f.get("client", "").strip(), f.get("phone", "").strip()
    t = f.get("t", "")
    with db():
        sql("BEGIN IMMEDIATE")
        s = one("SELECT * FROM service WHERE id=? AND NOT archived", f.get("s"))
        p = one("SELECT * FROM person WHERE id=? AND active", f.get("p"))
        if (
            not s
            or not p
            or t not in slots(s, p["id"])
            or str(s["price"]) != f.get("price")
            or str(s["minutes"]) != f.get("minutes")
        ):
            flash("Время занято или условия изменились. Выберите время заново.")
            return redirect("/")
        errors = {}
        if (
            not 2 <= len(name) <= 70
            or not all(c.isalpha() or c in " -'’" for c in name)
            or sum(c.isalpha() for c in name) < 2
        ):
            errors["client"] = "Укажите имя буквами, от 2 до 70 символов."
        if (
            not re.fullmatch(r"\+?[0-9 ()-]{10,24}", phone)
            or not 10 <= len(re.sub(r"\D", "", phone)) <= 15
        ):
            errors["phone"] = "Введите от 10 до 15 цифр номера телефона."
        code = f.get("code", "").strip().upper()
        deal = discount(s["price"], code)
        if code and not deal:
            errors["code"] = "Код недействителен или баланс исчерпан."
        if errors:
            return render_template(
                "contact.html", s=s, p=p, t=t, v=details(s, p, t), errors=errors
            ), 422
        token = reserve(s, p["id"], datetime.fromisoformat(t), name, phone)
        vid = one("SELECT id FROM visit WHERE token=?", token)[0]
        if deal:
            sql("UPDATE visit SET price=price-? WHERE id=?", deal, vid)
            if code != "LUNA10":
                sql("UPDATE voucher SET amount=amount-? WHERE code=?", deal, code)
        sql(
            "INSERT INTO benefit VALUES(?,?,?,?)",
            vid,
            code,
            deal,
            secrets.token_hex(7).upper(),
        )
        sql("INSERT INTO alerts(vid,pin) VALUES(?,?)", vid, secrets.token_urlsafe(18))
        sql(
            "DELETE FROM waiting WHERE sid=? AND (pid=0 OR pid=?) AND day=? AND early<=? AND late>=? AND phone=?",
            s["id"],
            p["id"],
            t[:10],
            t[11:16],
            t[11:16],
            phone,
        )
    session["receipt"] = token
    return redirect("/success")


@app.get("/contact")
def contact():
    q = request.args
    s = one("SELECT * FROM service WHERE id=? AND NOT archived", q.get("s"))
    p = one("SELECT * FROM person WHERE id=? AND active", q.get("p"))
    t = q.get("t", "")
    if not p or t not in slots(s, p["id"]):
        flash("Время уже недоступно. Выберите другое окно.")
        return redirect("/")
    return render_template("contact.html", s=s, p=p, t=t, v=details(s, p, t), errors={})


def receipt():
    v = one(
        """SELECT v.*,s.name service,p.name person FROM visit v JOIN person p ON p.id=v.pid
             JOIN service s ON s.id=v.sid WHERE token=? AND status='ok'""",
        session.get("receipt"),
    )
    if not v:
        abort(404)
    return v


@app.get("/success")
def success():
    v = receipt()
    return render_template(
        "success.html",
        v=v,
        perk=one("SELECT * FROM benefit JOIN alerts USING(vid) WHERE vid=?", v["id"]),
        bot=os.getenv("LUNA_BOT_NAME") if os.getenv("LUNA_BOT_TOKEN") else None,
    )


@app.get("/luna.ics")
def ics():
    v = receipt()

    def utc(t):
        return (
            datetime.fromisoformat(t)
            .astimezone(timezone.utc)
            .strftime("%Y%m%dT%H%M%SZ")
        )

    title = re.sub(r"[\r\n,;\\]", " ", v["service"])
    data = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Luna//RU",
        "BEGIN:VEVENT",
        f"UID:{v['id']}@luna.local",
        "DTSTAMP:" + utc(now().isoformat()),
        "DTSTART:" + utc(v["start"]),
        "DTEND:" + utc(v["finish"]),
        "SUMMARY:Luna — " + title,
        "BEGIN:VALARM",
        "TRIGGER:-PT1H",
        "ACTION:DISPLAY",
        "DESCRIPTION:Luna",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return Response(
        "\r\n".join(data),
        mimetype="text/calendar",
        headers={"Content-Disposition": "attachment; filename=luna.ics"},
    )


def change(i, status):
    changed = (
        sql("UPDATE visit SET status=? WHERE id=? AND status='ok'", status, i).rowcount
        if status in ("cancel", "done", "miss")
        else 0
    )
    if changed:
        b = one("SELECT * FROM benefit WHERE vid=?", i)
        if b and status == "cancel":
            sql(
                "UPDATE voucher SET amount=amount+? WHERE code=? AND kind!='promo'",
                b["spent"],
                b["code"],
            )
        if b and status == "done":
            sql(
                "INSERT INTO voucher SELECT ?,'bonus',price/20 FROM visit WHERE id=?",
                b["wallet"],
                i,
            )
    return changed


@app.route("/cancel/<token>", methods=["GET", "POST"])
def cancel(token):
    v = one("SELECT id,start FROM visit WHERE token=? AND status='ok'", token)
    if not v:
        return render_template(
            "message.html",
            title="Ссылка недействительна",
            info="Запись уже закрыта или ссылка неверна.",
        ), 404
    if request.method == "POST":
        with db():
            if not change(v["id"], "cancel"):
                abort(400)
        return render_template(
            "message.html",
            title="Запись отменена",
            info="Время снова доступно для записи.",
        )
    return render_template(
        "message.html",
        title="Отменить запись?",
        info=label(v["start"][:10]) + " в " + v["start"][11:16] + " МСК",
        cancel=True,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    h = password()
    if request.method == "POST":
        if h and check_password_hash(h[0], request.form.get("password", "")):
            session["admin"] = h[0][-24:]
            return redirect("/admin")
        flash("Неверный пароль.")
    return render_template("login.html", configured=h)


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/")


def valid_day(d):
    try:
        return date.fromisoformat(d).isoformat() == d
    except ValueError:
        return False


tabs = {
    "calendar": "Расписание",
    "service": "Услуги",
    "person": "Специалисты",
    "shift": "Рабочие часы",
}


@app.route("/admin", methods=["GET", "POST"])
def admin():
    q = request.args
    tab = q.get("tab", "calendar")
    if tab not in tabs:
        abort(404)
    day = q.get("day", str(now().date()))
    if not valid_day(day) or not "1900" <= day[:4] <= "2199":
        abort(400)
    err = {}
    if request.method == "POST":
        with db():
            sql("BEGIN IMMEDIATE")
            save(tab, err)
            if err:
                db().rollback()
        if not err:
            flash("Изменения сохранены")
            if tab == "shift" and not request.form.get("delete"):
                return redirect(url_for("admin", tab=tab, day=request.form["day"]))
            return redirect(
                url_for("admin", tab=tab, day=day)
                if tab != "calendar"
                else request.full_path
            )
    people = rows("SELECT * FROM person WHERE NOT archived ORDER BY id")
    services = rows("SELECT * FROM service WHERE NOT archived ORDER BY id")
    pid = q.get("pid", "")
    status = q.get("status", "")
    visits = rows(
        """SELECT v.*,s.name service,p.name person FROM visit v JOIN service s ON s.id=v.sid JOIN person p ON p.id=v.pid
      WHERE substr(v.start,1,10)=? AND (?='' OR v.pid=?) AND (?='' OR status=?) ORDER BY start""",
        day,
        pid,
        pid,
        status,
        status,
    )
    shifts = rows(
        "SELECT h.*,p.name FROM shift h JOIN person p ON p.id=h.pid WHERE day=? ORDER BY start",
        day,
    )
    data = {"service": services, "person": people, "shift": shifts, "calendar": visits}[
        tab
    ]
    edit = pick(data, q.get("edit", type=int)) if tab != "calendar" else None
    return render_template(
        "admin.html",
        tabs=tabs,
        tab=tab,
        day=day,
        people=people,
        data=data,
        edit=edit,
        err=err,
        total=sum(v["price"] for v in visits if v["status"] == "done"),
        count=sum(v["status"] == "ok" for v in visits),
    )


def save(tab, e):
    f = request.form
    i = f.get("id", "")
    if tab == "calendar":
        if not change(i, f.get("status")):
            e["main"] = "Этот переход статуса невозможен."
        return
    if i and not one("SELECT 1 FROM " + tab + " WHERE id=?", i):
        abort(400)
    if f.get("delete"):
        if tab == "shift":
            sql("DELETE FROM shift WHERE id=?", i)
        elif tab == "person":
            sql("UPDATE person SET active=0, archived=1 WHERE id=?", i)
        else:
            sql("UPDATE service SET archived=1 WHERE id=?", i)
        return
    name = f.get("name", "").strip()
    if tab != "shift" and (not 1 <= len(name) <= 70 or not name.isprintable()):
        e["name"] = "Введите название до 70 символов."
    if tab == "person":
        active = int("active" in f)
        if e:
            return
        if i:
            sql("UPDATE person SET name=?,active=? WHERE id=?", name, active, i)
        else:
            sql("INSERT INTO person(name,active) VALUES(?,?)", name, active)
    elif tab == "service":
        m = f.get("minutes", "")
        price = f.get("price", "").replace(",", ".")
        if not re.fullmatch("[0-9]{1,4}", m) or not 1 <= int(m) <= 1440:
            e["minutes"] = "От 1 до 1440 минут."
        if not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,2})?", price):
            e["price"] = "Например, 2500,50"
        if e:
            return
        a, _, b = price.partition(".")
        c = int(a) * 100 + int(b.ljust(2, "0"))
        if i:
            sql("UPDATE service SET name=?,minutes=?,price=? WHERE id=?", name, m, c, i)
        else:
            sql("INSERT INTO service(name,minutes,price) VALUES(?,?,?)", name, m, c)
    else:
        p, d, a, b = [f.get(k, "") for k in ("pid", "day", "a", "b")]
        if not one("SELECT 1 FROM person WHERE id=? AND NOT archived", p):
            e["pid"] = "Выберите специалиста."
        if not valid_day(d) or d < "2000-01-01" or d > "2100-12-31":
            e["day"] = "Выберите дату в 2000–2100 гг."
        if (
            not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", x) for x in (a, b))
            or a >= b
        ):
            e["b"] = "Конец должен быть позже начала."
        if e:
            return
        a, b = stamp(at(d, a)), stamp(at(d, b))
        if one(
            "SELECT 1 FROM shift WHERE pid=? AND id!=? AND start<? AND finish>?",
            p,
            i,
            b,
            a,
        ):
            e["b"] = "Интервал пересекается с другой сменой."
            return
        if i:
            sql(
                "UPDATE shift SET pid=?,day=?,start=?,finish=? WHERE id=?",
                p,
                d,
                a,
                b,
                i,
            )
        else:
            sql("INSERT INTO shift(pid,day,start,finish) VALUES(?,?,?,?)", p, d, a, b)


def discount(price, code):
    v = one("SELECT * FROM voucher WHERE code=?", code)
    if not v:
        return 0
    return (
        (price * v["amount"] + 50) // 100
        if v["kind"] == "promo"
        else min(price, v["amount"])
    )


@app.get("/quote")
def quote():
    s = one("SELECT price FROM service WHERE id=?", request.args.get("s"))
    if not s:
        abort(404)
    saving = discount(s[0], request.args.get("code", "").strip().upper())
    return {
        "total": app.jinja_env.globals["money"](s[0] - saving),
        "valid": bool(saving),
    }


@app.route("/move", methods=["GET", "POST"])
def move():
    with db():
        if request.method == "POST":
            sql("BEGIN IMMEDIATE")
        v = receipt()
        if v["start"] <= stamp(now()):
            abort(400)
        duration = datetime.fromisoformat(v["finish"]) - datetime.fromisoformat(
            v["start"]
        )
        options = slots(
            {"minutes": int(duration.total_seconds() / 60)}, v["pid"], exclude=v["id"]
        )
        options.pop(v["start"], None)
        if request.method == "POST":
            t = request.form.get("t")
            if t in options:
                sql(
                    "UPDATE visit SET start=?,finish=? WHERE id=?",
                    t,
                    stamp(datetime.fromisoformat(t) + duration),
                    v["id"],
                )
                sql("UPDATE alerts SET reminder=0,sent=NULL WHERE vid=?", v["id"])
                flash("Визит перенесён. Обновите событие в вашем календаре.")
                return redirect("/success")
            flash("Это время уже недоступно.")
    return render_template("extra.html", view="move", v=v, options=options)


@app.route("/team", methods=["GET", "POST"])
def team():
    eligible = one(
        "SELECT * FROM visit WHERE token=? AND status='done' AND id NOT IN (SELECT vid FROM review WHERE vid IS NOT NULL)",
        session.get("receipt"),
    )
    if request.method == "POST":
        stars = request.form.get("stars", type=int)
        body = request.form.get("body", "").strip()
        if not eligible or stars not in range(1, 6) or not 1 <= len(body) <= 300:
            abort(400)
        with db():
            sql(
                "INSERT OR IGNORE INTO review(pid,vid,stars,body) VALUES(?,?,?,?)",
                eligible["pid"],
                eligible["id"],
                stars,
                body,
            )
        return redirect("/team")
    people = rows(
        "SELECT p.*,bio,photo IS NOT NULL has_photo,(SELECT round(avg(stars),1) FROM review WHERE pid=p.id) rating FROM person p LEFT JOIN profile ON pid=p.id WHERE active"
    )
    return render_template(
        "extra.html",
        view="team",
        people=people,
        eligible=eligible,
        reviews=rows("SELECT * FROM review ORDER BY id DESC"),
    )


@app.get("/photo/<int:i>")
def photo(i):
    r = one(
        "SELECT photo FROM profile JOIN person ON pid=person.id WHERE pid=? AND active",
        i,
    )
    if not r or not r[0]:
        abort(404)
    return Response(
        r[0],
        mimetype="image/jpeg" if r[0][:2] == bytes([255, 216]) else "image/png",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@app.route("/wait", methods=["GET", "POST"])
def waitlist():
    s = one("SELECT * FROM service WHERE id=? AND NOT archived", request.args.get("s"))
    p = request.args.get("p", 0, type=int)
    if not s or (p and not one("SELECT 1 FROM person WHERE active AND id=?", p)):
        abort(400)
    today = str(now().date())
    if request.method == "POST":
        d, a, b, phone = [
            request.form.get(k, "").strip() for k in ("day", "early", "late", "phone")
        ]
        if (
            not valid_day(d)
            or d < today
            or not all(re.fullmatch("([01][0-9]|2[0-3]):[0-5][0-9]", x) for x in (a, b))
            or a > b
            or not re.fullmatch("[+0-9 ()-]{10,24}", phone)
            or not 10 <= len(re.sub("[^0-9]", "", phone)) <= 15
        ):
            flash("Проверьте дату, границы начала визита и телефон (10–15 цифр).")
        else:
            ticket = secrets.token_urlsafe(24)
            with db():
                sql(
                    "INSERT INTO waiting(sid,pid,day,early,late,phone,ticket) VALUES(?,?,?,?,?,?,?)",
                    s["id"],
                    p,
                    d,
                    a,
                    b,
                    phone,
                    ticket,
                )
            return redirect("/offer/" + ticket)
    return render_template(
        "extra.html", view="wait", s=s, today=today, day=request.args.get("d") or today
    )


def offer(w):
    s = one("SELECT * FROM service WHERE id=? AND NOT archived", w["sid"])
    return next(
        (
            t
            for t in slots(s, w["pid"])
            if t[:10] == w["day"] and w["early"] <= t[11:16] <= w["late"]
        ),
        None,
    )


@app.get("/offer/<ticket>")
def check_offer(ticket):
    w = one("SELECT * FROM waiting WHERE ticket=?", ticket)
    if not w:
        abort(404)
    return render_template("extra.html", view="offer", w=w, t=offer(w))


def week(day):
    return [str(date.fromisoformat(day) + timedelta(days=n)) for n in range(7)]


app.jinja_env.globals.update(week=week, today=lambda: str(now().date()))


@app.route("/admin/studio", methods=["GET", "POST"])
def studio():
    if request.method == "POST":
        with db():
            f = request.form
            if "gift" in f:
                amount = f.get("gift", type=int)
                if not amount or not 1 <= amount <= 100000:
                    abort(400)
                sql(
                    "INSERT INTO voucher VALUES(?,'gift',?)",
                    secrets.token_hex(7).upper(),
                    amount * 100,
                )
            elif "remove" in f:
                sql("DELETE FROM waiting WHERE id=?", f["remove"])
            else:
                pid = f.get("pid")
                if not one("SELECT 1 FROM person WHERE id=?", pid):
                    abort(400)
                image = request.files.get("photo")
                data = image.read() if image else None
                if data and (
                    len(data) > 900000
                    or not data.startswith(
                        (bytes([255, 216, 255]), bytes([137, 80, 78, 71]))
                    )
                ):
                    flash("Выберите PNG или JPEG размером до 900 КБ.")
                    return redirect("/admin/studio")
                sql(
                    "INSERT INTO profile VALUES(?,?,?) ON CONFLICT(pid) DO UPDATE SET bio=excluded.bio,photo=coalesce(excluded.photo,photo)",
                    pid,
                    f.get("bio", "")[:150],
                    data,
                )
        return redirect("/admin/studio")
    return render_template(
        "extra.html",
        view="studio",
        people=rows(
            "SELECT p.*,bio FROM person p LEFT JOIN profile ON pid=p.id WHERE NOT archived"
        ),
        waiting=rows(
            "SELECT w.*,s.name FROM waiting w JOIN service s ON sid=s.id ORDER BY w.day"
        ),
        offer=offer,
        codes=rows("SELECT * FROM voucher WHERE kind!='bonus' ORDER BY rowid DESC"),
    )


@app.get("/admin/stats")
def stats():
    d = request.args.get("day", str(now().date()))
    if not valid_day(d) or not "1900" <= d[:4] <= "2199":
        abort(400)
    days = week(d)
    sales = {x: 0 for x in days}
    booked = capacity = 0
    popularity = {}

    def minutes(r):
        return int(
            (
                datetime.fromisoformat(r["finish"]) - datetime.fromisoformat(r["start"])
            ).total_seconds()
            / 60
        )

    for h in rows("SELECT * FROM shift WHERE day BETWEEN ? AND ?", d, days[-1]):
        capacity += minutes(h)
    for v in rows(
        "SELECT v.*,s.name FROM visit v JOIN service s ON s.id=v.sid WHERE status!='cancel' AND substr(start,1,10) BETWEEN ? AND ?",
        d,
        days[-1],
    ):
        booked += minutes(v)
        popularity[v["name"]] = popularity.get(v["name"], 0) + 1
        if v["status"] == "done":
            sales[v["start"][:10]] += v["price"]
    return render_template(
        "extra.html",
        view="stats",
        d=d,
        sales=sales,
        top=max(1, max(sales.values())),
        pop=sorted(popularity.items(), key=lambda x: -x[1]),
        load=round(100 * booked / capacity, 2) if capacity else None,
        booked=booked,
        capacity=capacity,
    )
