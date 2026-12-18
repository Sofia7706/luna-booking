"""Optional private Telegram subscriptions. No names or phone numbers leave Luna."""

import os, json, time, urllib.request
from app import app, db, rows, sql, now, stamp, timedelta, statuses


def api(method, **params):
    url = "https://api.telegram.org/bot" + os.environ["LUNA_BOT_TOKEN"] + "/" + method
    with urllib.request.urlopen(
        url, json.dumps(params).encode(), timeout=15
    ) as response:
        return json.load(response)["result"]


def tick(offset):
    for update in api("getUpdates", offset=offset, timeout=4):
        offset = update["update_id"] + 1
        msg = update.get("message", {})
        if msg.get("chat", {}).get("type") != "private":
            continue
        text = msg.get("text", "")
        chat = str(msg["chat"]["id"])
        with db():
            if text.startswith("/start "):
                sql(
                    "UPDATE alerts SET chat=? WHERE pin=? AND chat IS NULL",
                    chat,
                    text[7:],
                )
            elif text == "/stop":
                sql("UPDATE alerts SET chat=NULL WHERE chat=?", chat)
    for v in rows(
        "SELECT a.*,v.start,v.status FROM alerts a JOIN visit v ON v.id=a.vid WHERE chat IS NOT NULL"
    ):
        state = v["start"] + v["status"]
        due = v["status"] == "ok" and stamp(now()) < v["start"] <= stamp(
            now() + timedelta(hours=1)
        )
        if v["sent"] == state and (v["reminder"] or not due):
            continue
        title = "Скоро визит" if due else "Запись · " + statuses[v["status"]]
        try:
            api(
                "sendMessage",
                chat_id=v["chat"],
                text=f"Luna · {title}\n{v['start'][:10]} в {v['start'][11:16]} МСК\n/stop — отключить",
            )
        except OSError:
            continue
        with db():
            sql(
                "UPDATE alerts SET sent=?, reminder=? WHERE vid=?",
                state,
                int(due),
                v["vid"],
            )
    return offset


def worker():
    offset = 0
    while True:
        try:
            with app.app_context():
                offset = tick(offset)
        except Exception:
            print("Telegram недоступен. Повтор через 15 секунд.")
        time.sleep(15)
