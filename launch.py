import os, secrets, sys, webbrowser, threading, getpass
from pathlib import Path

os.chdir(Path(__file__).parent)
os.environ.setdefault("LUNA_SECRET", secrets.token_hex(32))
from app import upgrade_demo, app, db, init, seed, generate_password_hash
from werkzeug.serving import make_server

with app.app_context():
    fresh = not Path(app.config["DATABASE"]).exists()
    init()
    upgrade_demo()
    mode = sys.argv[1] if len(sys.argv) > 1 else "run"
    if mode == "demo" or (mode in ("run", "password") and fresh):
        seed()
    if (
        mode == "run"
        and not db().execute("SELECT 1 FROM settings WHERE key='password'").fetchone()
    ):
        initial = secrets.token_urlsafe(9)
        db().execute(
            "INSERT INTO settings VALUES('password',?)",
            (generate_password_hash(initial),),
        )
        db().commit()
        print("Первый запуск. Сохраните пароль администратора —", initial, flush=True)
    if mode == "password":
        pwd = getpass.getpass(
            "Новый пароль администратора (от 8 символов, ввод скрыт): "
        )
        if len(pwd) < 8 or pwd != getpass.getpass("Повторите пароль: "):
            sys.exit("Пароли не совпадают или пароль слишком короткий.")
        db().execute(
            "INSERT OR REPLACE INTO settings VALUES('password',?)",
            (generate_password_hash(pwd),),
        )
        db().commit()
        print("Пароль сохранён.")
        sys.exit()
    if mode != "run":
        sys.exit()
import logging

logging.getLogger("werkzeug").setLevel(logging.ERROR)
url = "http://127.0.0.1:5134/"
server = make_server("127.0.0.1", 5134, app, threaded=True)
if os.getenv("LUNA_BOT_TOKEN") and os.getenv("LUNA_BOT_NAME"):
    from telegram_bot import worker

    threading.Thread(target=worker, daemon=True).start()
print("Luna •", url, "   Для остановки нажмите Ctrl+C")
if not os.getenv("LUNA_HEADLESS"):
    threading.Timer(0.4, webbrowser.open, args=[url]).start()
server.serve_forever()
