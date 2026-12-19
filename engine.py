"""Shashka (rus) va shaxmat dvigateli. public/index.html dagi JS dvigatelning aniq nusxasi.
Server har bir yurishni shu yerda tekshiradi. Natija: 1 oq yutdi, -1 qora yutdi, 0 durang."""

D4 = [(-1, -1), (-1, 1), (1, -1), (1, 1)]
KN = [(-2, -1), (-2, 1), (-1, -2), (-1, 2), (1, -2), (1, 2), (2, -1), (2, 1)]
D8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
RT = {60: "KQ", 56: "Q", 63: "K", 4: "kq", 0: "q", 7: "k"}


def inb(r, c):
    return 0 <= r < 8 and 0 <= c < 8


def sgn(x):
    return (x > 0) - (x < 0)


# ----------------------------------------------------------------- shashka
def new_board():
    b = [0] * 64
    for i in range(64):
        r, c = i >> 3, i & 7
        if (r + c) % 2:
            if r < 3:
                b[i] = -1
            if r > 4:
                b[i] = 1
    return b


def caps(b, r, c, s, king, taken, path):
    res = []
    for dr, dc in D4:
        rr, cc = r + dr, c + dc
        if king:
            while inb(rr, cc) and b[rr * 8 + cc] == 0:
                rr += dr
                cc += dc
        if not inb(rr, cc):
            continue
        m = rr * 8 + cc
        p = b[m]
        if not p or sgn(p) == s or m in taken:
            continue
        lands = []
        lr, lc = rr + dr, cc + dc
        while inb(lr, lc) and b[lr * 8 + lc] == 0:
            lands.append((lr, lc))
            if not king:
                break
            lr += dr
            lc += dc
        cont, stop, t2 = [], [], taken + [m]
        for a, c2 in lands:
            k2 = king or (a == 0 if s == 1 else a == 7)
            np_ = path + [a * 8 + c2]
            sub = caps(b, a, c2, s, k2, t2, np_)
            if sub:
                cont.extend(sub)
            else:
                stop.append({"path": np_, "taken": t2})
        res.extend(cont if cont else stop)
    return res


def legal_d(b, s):
    out = []
    for i in range(64):
        p = b[i]
        if not p or sgn(p) != s:
            continue
        b[i] = 0
        for m in caps(b, i >> 3, i & 7, s, abs(p) == 2, [], [i]):
            out.append({"from": i, "path": m["path"][1:], "taken": m["taken"]})
        b[i] = p
    if out:
        return out
    for i in range(64):
        p = b[i]
        if not p or sgn(p) != s:
            continue
        k = abs(p) == 2
        for dr, dc in D4:
            if not k and dr != -s:
                continue
            r, c = (i >> 3) + dr, (i & 7) + dc
            while inb(r, c) and b[r * 8 + c] == 0:
                out.append({"from": i, "path": [r * 8 + c], "taken": []})
                if not k:
                    break
                r += dr
                c += dc
    return out


def apply_d(b, m, s):
    nb = b[:]
    p = nb[m["from"]]
    nb[m["from"]] = 0
    for x in m["taken"]:
        nb[x] = 0
    to = m["path"][-1]
    if abs(p) == 1 and ((to >> 3) == 0 if s == 1 else (to >> 3) == 7):
        p = 2 * s
    nb[to] = p
    return nb


# ----------------------------------------------------------------- shaxmat
def side(p):
    return "" if not p else ("w" if p == p.upper() else "b")


def att(b, i, by):
    r, c = i >> 3, i & 7
    w = by == "w"
    pr = r + (1 if w else -1)
    for dc in (-1, 1):
        if inb(pr, c + dc) and b[pr * 8 + c + dc] == ("P" if w else "p"):
            return True
    for dr, dc in KN:
        rr, cc = r + dr, c + dc
        if inb(rr, cc) and b[rr * 8 + cc] == ("N" if w else "n"):
            return True
    for dr, dc in D8:
        rr, cc, f = r + dr, c + dc, True
        while inb(rr, cc):
            p = b[rr * 8 + cc]
            if p:
                if side(p) == by:
                    u = p.lower()
                    dg = dr != 0 and dc != 0
                    if u == "q" or (dg and u == "b") or (not dg and u == "r") or (f and u == "k"):
                        return True
                break
            rr += dr
            cc += dc
            f = False
    return False


def gen(S, s):
    out = []
    b = S["b"]
    o = "b" if s == "w" else "w"

    def add(f, t, pr=None):
        m = {"from": f, "path": [t], "taken": []}
        if pr:
            m["promo"] = pr
        out.append(m)

    def add_p(f, t):
        if (t >> 3) in (0, 7):
            for x in "qrbn":
                add(f, t, x)
        else:
            add(f, t)

    for i in range(64):
        p = b[i]
        if not p or side(p) != s:
            continue
        u = p.lower()
        r, c = i >> 3, i & 7
        if u == "p":
            d = -1 if s == "w" else 1
            f = (r + d) * 8 + c
            if inb(r + d, c) and not b[f]:
                add_p(i, f)
                if r == (6 if s == "w" else 1) and not b[f + d * 8]:
                    add(i, f + d * 8)
            for dc in (-1, 1):
                if not inb(r + d, c + dc):
                    continue
                q = (r + d) * 8 + c + dc
                if (b[q] and side(b[q]) != s) or q == S["ep"]:
                    add_p(i, q)
        elif u in ("n", "k"):
            for dr, dc in (KN if u == "n" else D8):
                rr, cc = r + dr, c + dc
                if inb(rr, cc) and side(b[rr * 8 + cc]) != s:
                    add(i, rr * 8 + cc)
            if u == "k" and i == (60 if s == "w" else 4) and not att(b, i, o):
                K, Q, R = ("K", "Q", "R") if s == "w" else ("k", "q", "r")
                if K in S["ca"] and not b[i + 1] and not b[i + 2] and b[i + 3] == R and not att(b, i + 1, o):
                    add(i, i + 2)
                if Q in S["ca"] and not b[i - 1] and not b[i - 2] and not b[i - 3] and b[i - 4] == R and not att(b, i - 1, o):
                    add(i, i - 2)
        else:
            for dr, dc in D8:
                dg = dr != 0 and dc != 0
                if (u == "b" and not dg) or (u == "r" and dg):
                    continue
                rr, cc = r + dr, c + dc
                while inb(rr, cc):
                    q = rr * 8 + cc
                    if not b[q]:
                        add(i, q)
                    else:
                        if side(b[q]) != s:
                            add(i, q)
                        break
                    rr += dr
                    cc += dc
    return out


def make(S, m):
    b = S["b"][:]
    p = b[m["from"]]
    u = p.lower()
    to = m["path"][0]
    w = p == p.upper()
    ep = -1
    if u == "p":
        if to == S["ep"] and (m["from"] & 7) != (to & 7) and not b[to]:
            b[to + (8 if w else -8)] = ""
        if abs(to - m["from"]) == 16:
            ep = (m["from"] + to) // 2
    if u == "k" and abs(to - m["from"]) == 2:
        if (to & 7) == 6:
            b[to - 1] = b[to + 1]
            b[to + 1] = ""
        else:
            b[to + 1] = b[to - 2]
            b[to - 2] = ""
    b[to] = p
    b[m["from"]] = ""
    if u == "p" and (to >> 3) in (0, 7):
        pr = m.get("promo") or "q"
        b[to] = pr.upper() if w else pr
    ca = S["ca"]
    for q in (m["from"], to):
        ca = "".join(x for x in ca if x not in RT.get(q, ""))
    return {"b": b, "turn": "b" if S["turn"] == "w" else "w", "ca": ca, "ep": ep}


def king_at(b, s):
    return b.index("K" if s == "w" else "k")


def in_chk(S, s):
    return att(S["b"], king_at(S["b"], s), "b" if s == "w" else "w")


def legal_c(S, s):
    return [m for m in gen(S, s) if not in_chk(make(S, m), s)]


def insufficient(b):
    o = []
    for i, p in enumerate(b):
        if p and p.lower() != "k":
            o.append((p.lower(), ((i >> 3) + (i & 7)) % 2))
    if not o:
        return True
    if len(o) == 1:
        return o[0][0] in ("n", "b")
    return all(x[0] == "b" and x[1] == o[0][1] for x in o)


def pkey(S):
    return "|".join(S["b"]) + S["turn"] + S["ca"] + str(S["ep"])


# ----------------------------------------------------------------- partiya
class Game:
    def __init__(self, kind):
        self.kind = kind
        self.noprog = 0
        self.over = False
        self.res = None
        self.why = None
        self.rep = {}
        if kind == "chess":
            b = list("rnbqkbnr" + "p" * 8) + [""] * 32 + list("P" * 8 + "RNBQKBNR")
            self.S = {"b": b, "turn": "w", "ca": "KQkq", "ep": -1}
            self.rep[pkey(self.S)] = 1
        else:
            self.b = new_board()
            self.turn = 1

    def to_move(self):
        if self.kind == "chess":
            return 1 if self.S["turn"] == "w" else -1
        return self.turn

    def moves(self):
        if self.kind == "chess":
            return legal_c(self.S, self.S["turn"])
        return legal_d(self.b, self.turn)

    def find(self, frm, path, promo=None):
        if not isinstance(path, list) or not path or not all(isinstance(x, int) and not isinstance(x, bool) for x in path):
            return None
        if not isinstance(frm, int) or isinstance(frm, bool):
            return None
        for m in self.moves():
            if m["from"] == frm and m["path"] == path and (m.get("promo") or None) == (promo or None):
                return m
        return None

    def push(self, m):
        if self.kind == "chess":
            b = self.S["b"]
            to = m["path"][0]
            prog = b[m["from"]].lower() == "p" or bool(b[to])
            self.S = make(self.S, m)
            s = self.S["turn"]
            mv = legal_c(self.S, s)
            ck = in_chk(self.S, s)
            self.noprog = 0 if prog else self.noprog + 1
            k = pkey(self.S)
            self.rep[k] = self.rep.get(k, 0) + 1
            sd = 1 if s == "w" else -1
            if not mv:
                self.over, self.res, self.why = True, (-sd if ck else 0), ("mate" if ck else "stale")
            elif insufficient(self.S["b"]) or self.noprog >= 100 or self.rep[k] >= 3:
                self.over, self.res, self.why = True, 0, "rule"
        else:
            prog = len(m["taken"]) > 0 or abs(self.b[m["from"]]) == 1
            self.b = apply_d(self.b, m, self.turn)
            self.turn = -self.turn
            self.noprog = 0 if prog else self.noprog + 1
            if not legal_d(self.b, self.turn):
                self.over, self.res, self.why = True, -self.turn, "mate"
            elif self.noprog >= 30:
                self.over, self.res, self.why = True, 0, "rule"


def replay(kind, mvl):
    """Eski yurishlarni boshidan o'ynab, holatni qaytaradi. Noqonuniy yurish topilsa None."""
    g = Game(kind)
    for m in mvl:
        mm = g.find(m.get("from"), m.get("path"), m.get("promo"))
        if mm is None or g.over:
            return None
        g.push(mm)
    return g
