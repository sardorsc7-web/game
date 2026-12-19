/* Battle Zone: Telegram Mini App ko'prigi.
   O'yin kodi `claude.use("db")` / `claude.use("user")` ni chaqiradi. Bu fayl shu ikkisini
   o'zimizning server (/api/op) ustiga quradi, shuning uchun o'yin kodi deyarli o'zgarmagan. */
(function () {
  const WA = window.Telegram && Telegram.WebApp;
  if (WA) {
    try { WA.ready(); WA.expand(); WA.setHeaderColor && WA.setHeaderColor("#0b1a36"); WA.setBackgroundColor && WA.setBackgroundColor("#0b1a36"); } catch (e) {}
  }
  const INIT = (WA && WA.initData) || "";
  const DEV = new URLSearchParams(location.search).get("dev") || "";
  const CFG = { bot: "", app: "", dev: false };
  let OFF = 0;   // server soati bilan farq (soat hamma uchun bir xil bo'lishi uchun)

  async function api(body) {
    if (!INIT && !DEV) { const e = new Error("no-auth"); e.status = 401; throw e; }
    const h = { "Content-Type": "application/json" };
    if (INIT) h["X-Init-Data"] = INIT; else h["X-Dev-User"] = DEV;
    const r = await fetch("/api/op", { method: "POST", headers: h, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(j.error || r.status); e.status = r.status; throw e; }
    if (j && j._t) { OFF = j._t - Date.now(); delete j._t; }
    return j;
  }

  /* --- onSnapshot o'rniga: serverni muntazam so'rab, o'zgarsa callback chaqiramiz --- */
  const LIVE = new Set();
  const kick = () => LIVE.forEach(o => o.poll());
  function listen(fetchFn, cb, err, ms) {
    let last = null, stop = false, busy = false, tm;
    const poll = async () => {
      if (stop || busy) return;
      busy = true;
      try {
        const v = await fetchFn();
        if (stop) return;
        const s = JSON.stringify(v);
        if (s !== last) { last = s; cb(v); }
      } catch (e) {
        if (!stop && err && (e.status === 403 || e.status === 401)) err(e);
      } finally { busy = false; }
    };
    const o = { poll };
    LIVE.add(o);
    (function loop() {
      if (stop) return;
      poll().finally(() => { if (!stop) tm = setTimeout(loop, document.hidden ? ms * 4 : ms); });
    })();
    return () => { stop = true; clearTimeout(tm); LIVE.delete(o); };
  }
  const every = col => (col === "pr" || col === "lb") ? 5000 : /\/chat$/.test(col) ? 1500 : col === "q" ? 2000 : 800;

  const docSnap = (id, r) => ({ id, exists: !!r.exists, data: () => r.data });
  const qSnap = r => { const docs = r.docs.map(d => ({ id: d.id, exists: true, data: () => d.data })); return { docs, size: docs.length, empty: !docs.length }; };

  function docRef(path) {
    const id = path.split("/").pop();
    const write = async (op, data) => { const r = await api({ op, path, data }); kick(); return r; };
    return {
      id, path,
      get: async () => docSnap(id, await api({ op: "get", path })),
      set: d => write("set", d),
      update: d => write("update", d),
      delete: () => write("delete"),
      onSnapshot: (cb, err) => listen(() => api({ op: "get", path }), r => cb(docSnap(id, r)), err, every(path.split("/").slice(0, -1).join("/")) )
    };
  }
  function query(col, where, ord, lim) {
    const body = () => ({ op: "query", col, where, orderBy: ord, limit: lim });
    return {
      where: (f, o, v) => query(col, [...where, [f, o, v]], ord, lim),
      orderBy: (f, d) => query(col, where, [f, d || "asc"], lim),
      limit: n => query(col, where, ord, n),
      get: async () => qSnap(await api(body())),
      onSnapshot: (cb, err) => listen(() => api(body()), r => cb(qSnap(r)), err, every(col))
    };
  }
  const db = {
    active: () => api({ op: "active" }),
    doc: docRef,
    collection: col => Object.assign(query(col, [], null, 200), {
      doc: id => docRef(col + "/" + id),
      add: async d => { const r = await api({ op: "add", path: col, data: d }); kick(); return { id: r.id }; }
    })
  };

  let meP = null;
  const me = () => meP || (meP = api({ op: "me" }).catch(e => { meP = null; throw e; }));
  const user = {
    id: async () => (await me()).id,
    me: async () => await me(),
    profiles: ids => api({ op: "profiles", ids }),
    setProfile: async p => { const r = await api({ op: "setprofile", name: p.name, avatar: p.avatar || null, rm: !!p.rm }); meP = null; kick(); return r; }
  };

  window.claude = { use: async n => n === "db" ? db : n === "user" ? user : null };

  /* --- do'st taklifi havolasi --- */
  let MUTE = false;
  try { MUTE = localStorage.getItem("bz_mute") === "1"; } catch (e) {}
  let AC = null;
  function beep(f, d, v) {
    try {
      AC = AC || new (window.AudioContext || window.webkitAudioContext)();
      const o = AC.createOscillator(), g = AC.createGain(), t = AC.currentTime;
      o.type = "triangle"; o.frequency.value = f; o.connect(g); g.connect(AC.destination);
      g.gain.setValueAtTime(v || 0.08, t); g.gain.exponentialRampToValueAtTime(0.0001, t + d);
      o.start(t); o.stop(t + d);
    } catch (e) {}
  }
  const HF = WA && WA.HapticFeedback;

  window.BZ = {
    now: () => Date.now() + OFF,
    kick,
    muted: () => MUTE,
    mute() { MUTE = !MUTE; try { localStorage.setItem("bz_mute", MUTE ? "1" : "0"); } catch (e) {} return MUTE; },
    snd(k) {
      if (MUTE) return;
      if (k === "move") beep(520, 0.09);
      else if (k === "cap") { beep(300, 0.12, 0.1); }
      else if (k === "end") { beep(440, 0.15); setTimeout(() => beep(660, 0.25), 150); }
    },
    hap(k) {
      try {
        if (!HF) return;
        if (k === "move") HF.impactOccurred("light");
        else HF.notificationOccurred(k);          // success | warning | error
      } catch (e) {}
    },
    confirm(on) {   // o'yin paytida tasodifan yopib yuborishdan ogohlantirish
      try { if (WA) on ? WA.enableClosingConfirmation() : WA.disableClosingConfirmation(); } catch (e) {}
    },
    botLink() { return CFG.bot ? (CFG.app ? `https://t.me/${CFG.bot}/${CFG.app}` : `https://t.me/${CFG.bot}`) : location.origin; },
    share(text) {
      const url = "https://t.me/share/url?url=" + encodeURIComponent(BZ.botLink()) + "&text=" + encodeURIComponent(text);
      try { if (WA && WA.openTelegramLink) return WA.openTelegramLink(url); } catch (e) {}
      window.open(url, "_blank");
    },
    setLang(l) { api({ op: "setlang", lang: l }).catch(() => {}); },
    lang() {
      const c = ((WA && WA.initDataUnsafe && WA.initDataUnsafe.user && WA.initDataUnsafe.user.language_code) || navigator.language || "").slice(0, 2).toLowerCase();
      return c === "uz" ? "uz" : ["ru", "be", "kk", "ky", "uk", "tg"].includes(c) ? "ru" : "en";
    },
    cfg: async () => { try { Object.assign(CFG, await (await fetch("/api/config")).json()); } catch (e) {} },
    inviteLink(gid) {
      if (CFG.bot) return CFG.app ? `https://t.me/${CFG.bot}/${CFG.app}?startapp=j-${gid}` : `https://t.me/${CFG.bot}?start=j-${gid}`;
      return location.origin + "/#j-" + gid;
    },
    joinId() {
      const sp = (WA && WA.initDataUnsafe && WA.initDataUnsafe.start_param) || "";
      const s = /^j-/.test(sp) ? sp : (location.hash.indexOf("#j-") === 0 ? location.hash.slice(1) : "");
      return s ? s.slice(2) : "";
    }
  };
})();
