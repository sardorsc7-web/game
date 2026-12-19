#!/usr/bin/env python3
"""Battle Zone: Telegram Mini App serveri + boti.

Faqat Python standart kutubxonasi kerak (pip install shart emas).

Vazifalari:
  1. public/ papkasidagi o'yinni (HTML) tarqatadi
  2. /api/op orqali oddiy hujjat bazasi (SQLite) beradi: onlayn raqib, do'st taklifi,
     reyting jadvali, chat va "onlayn" ko'rsatkichi shu bazada ishlaydi
  3. Telegram initData imzosini tekshiradi (foydalanuvchini soxtalashtirib bo'lmaydi)
  4. Telegram botni (long polling) ishga tushiradi: /start -> "O'ynash" tugmasi
"""
import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import engine
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent
PUBLIC = ROOT / "public"


def load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")   # https://sizning-domen.uz
if PUBLIC_URL and not PUBLIC_URL.startswith("http"):
    PUBLIC_URL = "https://" + PUBLIC_URL                     # https:// unutilsa o'zi qo'shiladi
BOT_USERNAME = os.environ.get("BOT_USERNAME", "").lstrip("@")
APP_SHORT = os.environ.get("APP_SHORT_NAME", "")            # ixtiyoriy (BotFather /newapp)
PORT = int(os.environ.get("PORT", "8080"))
DB_PATH = os.environ.get("DB_PATH", str(ROOT / "battlezone.sqlite"))
MOVE_MS = int(os.environ.get("MOVE_SECONDS", "60")) * 1000        # har bir yurish uchun vaqt
DEV = os.environ.get("DEV") == "1"                          # faqat lokal sinov uchun!

# ------------------------------------------------------------------ baza
def open_db():
    """Baza ochilmasa (masalan /data papkasi yo'q) server yiqilmaydi: vaqtinchalik joyga o'tadi."""
    global DB_PATH
    try:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        return c
    except Exception as e:
        print("DB_PATH ochilmadi (%s), vaqtinchalik baza ishlatiladi: %s" % (DB_PATH, e))
        DB_PATH = str(ROOT / "battlezone.sqlite")
        c = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        return c


DB = open_db()
print("Baza:", DB_PATH)
DB.execute("CREATE TABLE IF NOT EXISTS docs(col TEXT, id TEXT, data TEXT, PRIMARY KEY(col,id))")
DB.execute("CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT, seen REAL)")
DB.execute("CREATE TABLE IF NOT EXISTS ulang(id TEXT PRIMARY KEY, lang TEXT)")
DB.execute("CREATE TABLE IF NOT EXISTS uprof(id TEXT PRIMARY KEY, name TEXT, av BLOB, avt INTEGER DEFAULT 0)")
LOCK = threading.RLock()
LANGS = ("uz", "ru", "en")


def get_lang(uid):
    r = DB.execute("SELECT lang FROM ulang WHERE id=?", (str(uid),)).fetchone()
    return r[0] if r and r[0] in LANGS else None


def set_lang(uid, lang):
    if lang in LANGS:
        with LOCK:
            DB.execute("INSERT OR REPLACE INTO ulang(id,lang) VALUES(?,?)", (str(uid), lang))

NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,32}$")


def db_get(col, id_):
    r = DB.execute("SELECT data FROM docs WHERE col=? AND id=?", (col, id_)).fetchone()
    return json.loads(r[0]) if r else None


def db_put(col, id_, data):
    DB.execute("INSERT OR REPLACE INTO docs(col,id,data) VALUES(?,?,?)", (col, id_, json.dumps(data, ensure_ascii=False)))


def db_del(col, id_):
    DB.execute("DELETE FROM docs WHERE col=? AND id=?", (col, id_))


def db_query(col, where, order, limit):
    sql, args = "SELECT id,data FROM docs WHERE col=?", [col]
    for f, op, v in where:
        if op != "==" or not NAME_RE.match(f):
            raise ValueError("bad where")
        sql += f" AND json_extract(data,'$.{f}') IS ?"
        args.append(v)
    if order:
        f, d = order
        if not NAME_RE.match(f):
            raise ValueError("bad order")
        sql += f" ORDER BY json_extract(data,'$.{f}') {'DESC' if d == 'desc' else 'ASC'}"
    sql += " LIMIT ?"
    args.append(max(1, min(int(limit or 200), 500)))
    return [{"id": i, "data": json.loads(d)} for i, d in DB.execute(sql, args).fetchall()]


# ------------------------------------------------------------------ Telegram auth
def verify_init_data(init_data):
    """Telegram Mini App initData imzosini tekshiradi. (id, ism) qaytaradi yoki None."""
    if not BOT_TOKEN or not init_data:
        return None
    try:
        pairs = urllib.parse.parse_qsl(init_data, keep_blank_values=True)
        d = dict(pairs)
        got = d.pop("hash", "")
        check = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got):
            return None
        if time.time() - int(d.get("auth_date", "0")) > 86400:
            return None
        u = json.loads(d["user"])
        name = (u.get("first_name") or u.get("username") or "Player")[:24]
        return str(u["id"]), name
    except Exception:
        return None


def auth(headers):
    u = verify_init_data(headers.get("X-Init-Data", ""))
    if u is None and DEV and headers.get("X-Dev-User"):
        n = re.sub(r"[^A-Za-z0-9_]", "", headers["X-Dev-User"])[:20] or "dev"
        u = ("dev_" + n, n.capitalize())
    if u:
        with LOCK:
            r = DB.execute("SELECT name FROM uprof WHERE id=? AND name IS NOT NULL", (u[0],)).fetchone()
            if r and r[0]:
                u = (u[0], r[0])                 # foydalanuvchi o'zi tanlagan ism Telegram ismidan ustun
            DB.execute("INSERT OR REPLACE INTO users(id,name,seen) VALUES(?,?,?)", (u[0], u[1], time.time()))
    return u


# ------------------------------------------------------------------ qoidalar
def allowed(op, me, col, id_, data, old):
    """Kim nimani yoza oladi."""
    if col in ("pr", "lb"):
        return op == "get" or id_ == me
    if col == "q":
        if op == "get" or id_ == me:
            return True
        # boshqa o'yinchi faqat "g" (o'yin raqami) ni yozishi mumkin (juftlashtirish)
        return op == "update" and set(data or {}) <= {"g"}
    if col == "games":
        return id_ is not None      # qoidalar game_op() ichida; ro'yxat so'rovi taqiqlangan
    m = re.fullmatch(r"games/([A-Za-z0-9]+)/chat", col)
    if m:
        g = db_get("games", m.group(1))
        return bool(g) and me in g.get("p", [])
    return False


def clean_len(data):
    return len(json.dumps(data)) < 100000


# ------------------------------------------------------------------ amallar

# ------------------------------------------------------------------ o'yin mantiqi
class RateLimit(Exception):
    pass


def now_ms():
    return int(time.time() * 1000)


def color_of(g, uid):
    p = g.get("p") or []
    if p and p[0] == uid:
        return 1
    if len(p) > 1 and p[1] == uid:
        return -1
    return 0


def finish_game(g, res, why):
    g["st"], g["res"], g["why"], g["do"], g["ov"] = "over", res, why, None, now_ms()


def check_timeout(gid, g):
    """Vaqti o'tgan bo'lsa, yurish navbatidagi o'yinchi yutqazadi."""
    if g and g.get("st") == "on" and g.get("dl") and now_ms() > g["dl"]:
        turn = 1 if len(g["mv"]) % 2 == 0 else -1
        finish_game(g, -turn, "time")
        db_put("games", gid, g)
        return True
    return False


def game_create(uid, data):
    k = data.get("k")
    st = data.get("st")
    p = [x if isinstance(x, str) else None for x in list(data.get("p") or [])[:2]]
    if k not in ("chess", "shashka") or len(p) != 2 or uid not in p or st not in ("on", "open"):
        raise PermissionError
    if st == "on" and None in p:
        raise PermissionError
    if st == "open" and not (p[0] == uid and p[1] is None):
        raise PermissionError
    t = now_ms()
    return {"k": k, "p": p, "mv": [], "st": st, "res": None, "why": None, "do": None,
            "dl": t + MOVE_MS if st == "on" else None, "ct": t}


def game_update(gid, uid, g, data):
    t = now_ms()
    c = color_of(g, uid)
    if c == 0:                                           # do'st taklifiga qo'shilish
        if g["st"] == "open" and len(g["p"]) > 1 and g["p"][1] is None and g["p"][0] != uid:
            g["p"][1], g["st"], g["dl"] = uid, "on", t + MOVE_MS
            return g
        raise PermissionError
    if g["st"] == "over":                                # revanj
        if "rq" in data and data["rq"] in (c, None):
            g["rq"] = data["rq"]
        if not g.get("nx") and isinstance(data.get("nx"), str) and re.fullmatch(r"g[A-Za-z0-9]{3,30}", data["nx"]):
            g["nx"] = data["nx"]
        return g
    if g["st"] != "on":
        raise PermissionError
    if check_timeout(gid, g):                            # vaqt o'tib ketgan: harakat bekor
        return g
    if "mv" in data:                                     # yurish
        new = data["mv"]
        old = g["mv"]
        if not isinstance(new, list) or len(new) != len(old) + 1 or not isinstance(new[-1], dict):
            raise PermissionError
        if c != (1 if len(old) % 2 == 0 else -1):
            raise PermissionError
        game = engine.replay(g["k"], old)
        if game is None:
            raise PermissionError
        m = game.find(new[-1].get("from"), new[-1].get("path"), new[-1].get("promo"))
        if m is None:
            raise PermissionError
        game.push(m)
        g["mv"] = old + [m]
        g["do"] = None
        if game.over:
            finish_game(g, game.res, game.why)
        else:
            g["dl"] = t + MOVE_MS
        return g
    if data.get("st") == "over":                         # taslim yoki durangni qabul qilish
        if data.get("res") == -c:
            finish_game(g, -c, "resign")
        elif data.get("res") == 0 and g.get("do") == -c:
            finish_game(g, 0, "draw")
        else:
            raise PermissionError
        return g
    if "do" in data:                                     # durang taklifi / rad etish
        if data["do"] not in (c, None):
            raise PermissionError
        g["do"] = data["do"]
        return g
    raise PermissionError


def game_op(op, uid, gid, data, old):
    """games/{gid} hujjati ustidagi barcha amallar. Yangi hujjatni qaytaradi (yoki None: o'chirish)."""
    if op == "set":
        if old is not None:
            raise PermissionError
        return game_create(uid, data or {})
    if old is None:
        raise KeyError
    if op == "update":
        return game_update(gid, uid, old, data or {})
    if op == "delete":
        if color_of(old, uid) == 0:
            raise PermissionError
        return None
    raise PermissionError


RATE = {}


def rate_ok(uid):
    t = time.time()
    n, last = RATE.get(uid, (30.0, t))
    n = min(30.0, n + (t - last) * 12)                   # sekundiga 12 ta so'rov, 30 ta zaxira
    if n < 1:
        RATE[uid] = (n, t)
        return False
    RATE[uid] = (n - 1, t)
    return True


def clean_name(v):
    v = re.sub(r"[\x00-\x1f\x7f<>&\"]", "", str(v))
    return re.sub(r"\s+", " ", v).strip()[:20]


def set_profile(uid, body):
    """Ism va rasm (galereyadan). Rasm brauzerda 160x160 JPEG ga kichraytirilib keladi."""
    nm = body.get("name")
    av = body.get("avatar")
    blob = None
    if av:
        pre = "data:image/jpeg;base64,"
        if not isinstance(av, str) or not av.startswith(pre) or len(av) > 90000:
            raise ValueError("bad image")
        try:
            blob = base64.b64decode(av[len(pre):], validate=True)
        except Exception:
            raise ValueError("bad image")
        if len(blob) > 60000 or not blob.startswith(b"\xff\xd8\xff"):
            raise ValueError("bad image")
    with LOCK:
        DB.execute("INSERT OR IGNORE INTO uprof(id) VALUES(?)", (uid,))
        if nm is not None:
            nm = clean_name(nm)
            if not nm:
                raise ValueError("bad name")
            DB.execute("UPDATE uprof SET name=? WHERE id=?", (nm, uid))
            DB.execute("UPDATE users SET name=? WHERE id=?", (nm, uid))
        if blob is not None:
            DB.execute("UPDATE uprof SET av=?, avt=? WHERE id=?", (blob, now_ms(), uid))
        elif body.get("rm"):
            DB.execute("UPDATE uprof SET av=NULL, avt=0 WHERE id=?", (uid,))
        r = DB.execute("SELECT name, av IS NOT NULL, avt FROM uprof WHERE id=?", (uid,)).fetchone()
    return {"name": r[0], "av": (r[2] or 1) if r[1] else 0}


CHAT_LAST = {}

def handle_op(me, body):
    op = body.get("op")
    name = me[1]
    uid = me[0]
    if op == "me":
        r = DB.execute("SELECT avt FROM uprof WHERE id=? AND av IS NOT NULL", (uid,)).fetchone()
        return {"id": uid, "name": name, "lang": get_lang(uid), "av": (r[0] or 1) if r else 0}
    if op == "setprofile":
        return set_profile(uid, body)
    if op == "setlang":
        set_lang(uid, body.get("lang"))
        return {}
    if op == "active":
        with LOCK:
            r = DB.execute("SELECT docs.id FROM docs, json_each(docs.data,'$.p') j WHERE docs.col='games' "
                           "AND json_extract(docs.data,'$.st')='on' AND j.value=? ORDER BY json_extract(docs.data,'$.ct') DESC", (uid,)).fetchall()
            for (gid,) in r:
                g = db_get("games", gid)
                if g and not check_timeout(gid, g):
                    return {"g": gid}
        return {"g": None}
    if op == "profiles":
        ids = [str(i) for i in (body.get("ids") or [])][:20]
        out = {}
        for i in ids:
            r = DB.execute("SELECT name FROM users WHERE id=?", (i,)).fetchone()
            if r:
                out[i] = {"name": r[0]}
        return out
    if op == "query":
        col = body.get("col", "")
        if not allowed("get", uid, col, None, None, None):
            raise PermissionError
        return {"docs": db_query(col, body.get("where") or [], body.get("orderBy"), body.get("limit"))}

    path = [s for s in str(body.get("path", "")).split("/") if s]
    data = body.get("data")
    if op == "add":
        col = "/".join(path)
        id_ = os.urandom(8).hex()
        path = path + [id_]
        op = "set"
    if len(path) < 2 or len(path) % 2:
        raise ValueError("bad path")
    col, id_ = "/".join(path[:-1]), path[-1]
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", id_):
        raise ValueError("bad id")
    if data is not None and (not isinstance(data, dict) or not clean_len(data)):
        raise ValueError("bad data")

    with LOCK:
        old = db_get(col, id_)
        if col == "games":
            if op == "get":
                if old is not None:
                    check_timeout(id_, old)
                return {"exists": old is not None, "data": old}
            if op not in ("set", "update", "delete"):
                raise ValueError("bad op")
            new = game_op(op, uid, id_, data, old)
            if new is None:
                db_del("games", id_)
                for (cid,) in DB.execute("SELECT id FROM docs WHERE col=?", (f"games/{id_}/chat",)).fetchall():
                    db_del(f"games/{id_}/chat", cid)
            else:
                db_put("games", id_, new)
            return {"id": id_}
        if op == "get":
            if not allowed("get", uid, col, id_, None, old):
                raise PermissionError
            return {"exists": old is not None, "data": old}
        if not allowed(op, uid, col, id_, data, old):
            raise PermissionError
        if op == "set":
            data = dict(data or {})
            if col == "lb":
                data["n"] = name                      # ism faqat Telegramdan
                for f in ("rc", "rs"):
                    data[f] = max(0, min(int(data.get(f, 1000)), 4000))
            if re.fullmatch(r"games/[A-Za-z0-9]+/chat", col):
                key = (uid, col)
                if time.time() - CHAT_LAST.get(key, 0) < 0.7:
                    raise RateLimit
                CHAT_LAST[key] = time.time()
                data = {"u": uid, "x": str(data.get("x", ""))[:200], "t": int(time.time() * 1000)}
            db_put(col, id_, data)
            return {"id": id_}
        if op == "update":
            if old is None:
                raise KeyError
            old.update(data or {})
            db_put(col, id_, old)
            return {}
        if op == "delete":
            db_del(col, id_)
            return {}
    raise ValueError("bad op")


def sweeper():
    """Har 3 soniyada vaqti o'tgan o'yinlarni tugatadi (o'yinchi ilovani yopib ketgan bo'lsa ham)."""
    while True:
        time.sleep(3)
        try:
            with LOCK:
                for gid, d in DB.execute("SELECT id,data FROM docs WHERE col='games' AND json_extract(data,'$.st')='on' "
                                         "AND json_extract(data,'$.dl')<?", (now_ms(),)).fetchall():
                    check_timeout(gid, json.loads(d))
        except Exception as e:  # noqa
            print("sweeper:", e)


def janitor():
    """Eskirgan navbat, 'onlayn', ochiq va tugagan o'yinlarni tozalaydi."""
    while True:
        time.sleep(120)
        try:
            now = now_ms()
            with LOCK:
                for col, ttl in (("q", 5 * 60e3), ("pr", 10 * 60e3)):
                    for i, d in DB.execute("SELECT id,data FROM docs WHERE col=?", (col,)).fetchall():
                        if now - (json.loads(d).get("t") or 0) > ttl:
                            db_del(col, i)
                for i, d in DB.execute("SELECT id,data FROM docs WHERE col='games'").fetchall():
                    g = json.loads(d)
                    born = g.get("ct") or 0
                    dead = (g.get("st") == "open" and now - born > 3600e3) or \
                           (g.get("st") == "over" and now - (g.get("ov") or born) > 6 * 3600e3) or \
                           now - born > 3 * 24 * 3600e3
                    if dead:
                        db_del("games", i)
                        for (cid,) in DB.execute("SELECT id FROM docs WHERE col=?", (f"games/{i}/chat",)).fetchall():
                            db_del(f"games/{i}/chat", cid)
        except Exception as e:  # noqa
            print("janitor:", e)


# ------------------------------------------------------------------ HTTP
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "BattleZone"

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if "Cache-Control" not in (extra or {}):
            self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p == "/api/config":
            return self.send(200, {"bot": BOT_USERNAME, "app": APP_SHORT, "dev": DEV, "move": MOVE_MS})
        if p == "/healthz":
            return self.send(200, {"ok": True})
        m = re.fullmatch(r"/av/([A-Za-z0-9_]{1,40})", p)
        if m:
            with LOCK:
                r = DB.execute("SELECT av FROM uprof WHERE id=? AND av IS NOT NULL", (m.group(1),)).fetchone()
            if r and r[0]:
                return self.send(200, bytes(r[0]), "image/jpeg", {"Cache-Control": "public, max-age=120"})
            return self.send(404, b"", "text/plain")
        if p == "/":
            p = "/index.html"
        f = (PUBLIC / p.lstrip("/")).resolve()
        if PUBLIC.resolve() not in f.parents or not f.is_file():
            return self.send(404, {"error": "not found"})
        ct = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ct.startswith("text/") or ct.endswith("javascript"):
            ct += "; charset=utf-8"
        self.send(200, f.read_bytes(), ct)

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/api/op":
            return self.send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 131072:
            return self.send(413, {"error": "too large"})
        me = auth(self.headers)
        if not me:
            self.rfile.read(n)
            return self.send(401, {"error": "auth"})
        if not rate_ok(me[0]):
            self.rfile.read(n)
            return self.send(429, {"error": "slow down"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            res = handle_op(me, body)
            res["_t"] = now_ms()
            self.send(200, res)
        except RateLimit:
            self.send(429, {"error": "slow down"})
        except PermissionError:
            self.send(403, {"error": "denied"})
        except KeyError:
            self.send(404, {"error": "not-found"})
        except Exception as e:
            self.send(400, {"error": str(e)[:100]})


# ------------------------------------------------------------------ bot
LANG_BTN = {"uz": "🇺🇿 O'zbekcha", "ru": "🇷🇺 Русский", "en": "🇬🇧 English"}
PICK_TXT = "🌐 Tilni tanlang\nВыберите язык\nChoose your language"

TXT = {
    "uz": {
        "welcome": "⚔️ <b>Battle Zone</b>\n\nShashka va shaxmat jang maydoniga xush kelibsiz!\n\n"
                   "♟ Rus shashkasi va klassik shaxmat\n🌍 Onlayn raqiblar bilan duellar\n"
                   "🤝 Do'stingizni bir bosishda taklif qiling\n🏆 Reyting jadvalida birinchi bo'ling\n"
                   "⏱ Har bir yurish uchun {move}\n\nTayyormisiz? Boshlang 👇",
        "invite": "⚔️ <b>Do'stingiz sizni o'yinga taklif qildi!</b>\n\nTugmani bosing va jangni boshlang 👇",
        "play": "🎮 O'ynash", "join": "⚔️ Taklifga qo'shilish", "share": "🤝 Do'stlarga ulashish", "lang": "🌐 Til",
        "share_text": "Battle Zone: shashka va shaxmat jangi. Men bilan o'ynashga qo'shiling!",
        "cmd_start": "O'yinni boshlash", "cmd_lang": "Tilni o'zgartirish",
        "desc": "⚔️ Battle Zone: shashka va shaxmat jang maydoni. Onlayn raqiblar, do'stlar bilan duellar va reyting jadvali. Boshlash uchun START bosing!",
        "short": "Shashka va shaxmat: onlayn duellar, reyting, do'stlar bilan jang ⚔️",
        "move": ("%d daqiqa", "%d soniya"),
    },
    "ru": {
        "welcome": "⚔️ <b>Battle Zone</b>\n\nДобро пожаловать на арену шашек и шахмат!\n\n"
                   "♟ Русские шашки и классические шахматы\n🌍 Дуэли с онлайн-соперниками\n"
                   "🤝 Позовите друга одним нажатием\n🏆 Станьте первым в рейтинге\n"
                   "⏱ На каждый ход: {move}\n\nГотовы? Начинайте 👇",
        "invite": "⚔️ <b>Друг приглашает вас сыграть!</b>\n\nНажмите кнопку и начните бой 👇",
        "play": "🎮 Играть", "join": "⚔️ Принять вызов", "share": "🤝 Позвать друзей", "lang": "🌐 Язык",
        "share_text": "Battle Zone: шашки и шахматы. Присоединяйтесь, сыграем!",
        "cmd_start": "Начать игру", "cmd_lang": "Сменить язык",
        "desc": "⚔️ Battle Zone: арена шашек и шахмат. Онлайн-соперники, дуэли с друзьями и таблица рейтинга. Нажмите START, чтобы начать!",
        "short": "Шашки и шахматы: онлайн-дуэли, рейтинг, бои с друзьями ⚔️",
        "move": ("%d мин", "%d сек"),
    },
    "en": {
        "welcome": "⚔️ <b>Battle Zone</b>\n\nWelcome to the draughts and chess arena!\n\n"
                   "♟ Russian draughts and classic chess\n🌍 Duels with online opponents\n"
                   "🤝 Invite a friend in one tap\n🏆 Climb to the top of the ranking\n"
                   "⏱ {move} per move\n\nReady? Let's go 👇",
        "invite": "⚔️ <b>A friend invited you to play!</b>\n\nTap the button and start the battle 👇",
        "play": "🎮 Play", "join": "⚔️ Join the game", "share": "🤝 Invite friends", "lang": "🌐 Language",
        "share_text": "Battle Zone: draughts and chess. Join me for a game!",
        "cmd_start": "Start the game", "cmd_lang": "Change language",
        "desc": "⚔️ Battle Zone: the draughts and chess arena. Online opponents, duels with friends and a ranking board. Press START to begin!",
        "short": "Draughts & chess: online duels, ranking, battles with friends ⚔️",
        "move": ("%d min", "%d sec"),
    },
}


def move_txt(l):
    sec = max(1, MOVE_MS // 1000)
    a, b = TXT[l]["move"]
    return a % (sec // 60) if sec % 60 == 0 else b % sec


def tg(method, **params):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
        data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=65) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            detail = ""
        raise RuntimeError(f"{method}: HTTP {e.code} {detail}")


def tg_safe(method, **params):
    try:
        return tg(method, **params)
    except Exception as e:
        print("bot:", e)
        return None


def app_url(l, arg=""):
    return f"{PUBLIC_URL}/?lang={l}" + (f"#{arg}" if arg else "")


def kb_pick(arg=""):
    sfx = (":" + arg) if arg else ""
    return {"inline_keyboard": [[{"text": LANG_BTN[l], "callback_data": f"lg:{l}{sfx}"}] for l in LANGS]}


def kb_main(l, arg=""):
    t = TXT[l]
    rows = [[{"text": t["join"] if arg else t["play"], "web_app": {"url": app_url(l, arg)}}]]
    if BOT_USERNAME:
        share = "https://t.me/share/url?" + urllib.parse.urlencode(
            {"url": f"https://t.me/{BOT_USERNAME}", "text": t["share_text"]}, quote_via=urllib.parse.quote)
        rows.append([{"text": t["share"], "url": share}])
    rows.append([{"text": t["lang"], "callback_data": "pick"}])
    return {"inline_keyboard": rows}


def show(chat_id, text, kb, edit_mid=None):
    """Xabarni tahrirlaydi (bo'lmasa yangisini yuboradi)."""
    if edit_mid:
        if tg_safe("editMessageText", chat_id=chat_id, message_id=edit_mid, text=text,
                   parse_mode="HTML", reply_markup=kb):
            return
    tg_safe("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML", reply_markup=kb)


def show_welcome(chat_id, l, arg="", edit_mid=None):
    t = TXT[l]
    text = t["invite"] if arg else t["welcome"].format(move=move_txt(l))
    show(chat_id, text, kb_main(l, arg), edit_mid)


def handle_update(u):
    cq = u.get("callback_query")
    if cq:
        tg_safe("answerCallbackQuery", callback_query_id=cq.get("id"))
        msg = cq.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        mid = msg.get("message_id")
        data = cq.get("data") or ""
        uid = (cq.get("from") or {}).get("id")
        if not chat_id or not uid:
            return
        if data == "pick":
            show(chat_id, PICK_TXT, kb_pick(), mid)
            return
        m = re.fullmatch(r"lg:(uz|ru|en)(?::(j-[A-Za-z0-9]{1,40}))?", data)
        if m:
            l, arg = m.group(1), m.group(2) or ""
            set_lang(uid, l)
            tg_safe("setChatMenuButton", chat_id=chat_id,
                    menu_button={"type": "web_app", "text": "⚔️ Battle Zone", "web_app": {"url": app_url(l)}})
            show_welcome(chat_id, l, arg, mid)
        return

    m = u.get("message")
    if not m or (m.get("chat") or {}).get("type") != "private" or not m.get("from"):
        return
    chat_id, uid = m["chat"]["id"], m["from"]["id"]
    text = m.get("text") or ""
    arg = ""
    if text.startswith("/start") and " " in text:
        a = text.split(" ", 1)[1].strip()
        if re.fullmatch(r"j-[A-Za-z0-9]{1,40}", a):
            arg = a
    if text.startswith("/lang"):
        show(chat_id, PICK_TXT, kb_pick())
        return
    l = get_lang(uid)
    if not l:                                   # birinchi marta: avval til tanlanadi
        show(chat_id, PICK_TXT, kb_pick(arg))
        return
    show_welcome(chat_id, l, arg)


def bot_setup():
    tg_safe("deleteWebhook")
    tg_safe("setChatMenuButton", menu_button={"type": "web_app", "text": "⚔️ Battle Zone", "web_app": {"url": PUBLIC_URL}})
    for l in LANGS + ("",):
        t = TXT[l or "en"]
        extra = {"language_code": l} if l else {}
        tg_safe("setMyCommands", commands=[{"command": "start", "description": t["cmd_start"]},
                                           {"command": "lang", "description": t["cmd_lang"]}], **extra)
        tg_safe("setMyDescription", description=t["desc"], **extra)
        tg_safe("setMyShortDescription", short_description=t["short"], **extra)
    print("Bot ishga tushdi.")


def bot_loop():
    if not (BOT_TOKEN and PUBLIC_URL):
        print("BOT_TOKEN yoki PUBLIC_URL yo'q: bot o'chiq, faqat veb-server ishlayapti.")
        return
    bot_setup()
    offset, fails = 0, 0
    while True:                                  # hech qachon to'xtamaydi
        try:
            ups = tg("getUpdates", offset=offset, timeout=50,
                     allowed_updates=["message", "callback_query"]).get("result", [])
            fails = 0
            for u in ups:
                offset = u["update_id"] + 1
                try:
                    handle_update(u)
                except Exception as e:
                    print("update:", e)
        except Exception as e:
            fails += 1
            if "409" in str(e):
                print("bot: 409 Conflict. Shu BOT_TOKEN bilan boshqa joyda ham bot ishlayapti "
                      "(kompyuter, boshqa server yoki eski deploy). Uni to'xtating yoki BotFather'da /revoke qiling.")
                time.sleep(20)
            else:
                print("bot:", e)
                time.sleep(min(30, 2 * fails))


if __name__ == "__main__":
    threading.Thread(target=janitor, daemon=True).start()
    threading.Thread(target=sweeper, daemon=True).start()
    threading.Thread(target=bot_loop, daemon=True).start()
    print(f"Server: http://0.0.0.0:{PORT}  (DEV={'on' if DEV else 'off'})")
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    srv.daemon_threads = True
    srv.serve_forever()
