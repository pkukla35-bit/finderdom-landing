"""
⏱️ PĘTLA MINUTOWA — nowe oferty co 1 minutę ze wszystkich portali (1.12.2026, decyzja użytkownika).

Jak to działa (bez zmian w plikach workflow — token GitHub nie ma scope `workflow`):
  • Odpalamy istniejący workflow `scrape-portals.yml` z inputs {portal: morizon, city: minute-loop, max_pages: 1, regions: 1}.
    Matryca daje 5 jobów (combo) dla portalu morizon — każdy job to jeden SHARD pętli (scrape_portals._run_with_chain
    widzi `--city minute-loop` i oddaje sterowanie tutaj). Pozostałe 15 jobów matrycy są pomijane przez `if:` w workflow.
  • Każdy shard co 60 s pobiera 1. stronę list „od najnowszych” (ogólnopolskich) przydzielonych mu portali i robi upsert.
    Nowe oferty dostają `first_seen_at` (alerty e-mail) i od razu galerię (gallery.enrich_galleries, tylko nowe).
  • Tylko tryb bezpośredni — bez ScrapingBee/Apify (Otodom zablokowany → ta minuta pominięta).
  • Okno 6:00–23:00 PL, 7 dni w tygodniu. Job trwa ≤ 85 min (timeout workflow 90) — lider (shard 0) po 82 min odpala następny run.
    Backstop: backend (_minute_loop_backstop w _scheduler_tick) i fresh_sweep.dispatch_all wznawiają pętlę, gdy puls
    (settings._id="minute_loop".last_tick_at) jest starszy niż 4 min w oknie.
  • Po każdej turze z nowymi ofertami lider pinguje /api/cron/alerts-tick → e-maile alertów w ciągu ~1 min.
"""
import json, logging, os, threading, time, urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from pymongo import UpdateOne

log = logging.getLogger("minute")
PL = ZoneInfo("Europe/Warsaw")
WINDOW_PL = (6, 23)            # 6:00–22:59 PL
TICK_S = 60
JOB_BUDGET_S = 85 * 60         # timeout jobu 90 min
DISPATCH_AT_S = 82 * 60        # lider odpala następny run
WORKFLOW = "scrape-portals.yml"
INPUTS = {"portal": "morizon", "city": "minute-loop", "max_pages": "1", "regions": "1"}
SITE = os.environ.get("FINDERDOM_SITE") or "https://www.finderdom.pl"
POLSKA = {"name": "Polska", "slug": "polska", "voi": "polska"}
COMBOS = [("mieszkanie", "sprzedaz"), ("dom", "sprzedaz"), ("mieszkanie", "wynajem"),            # co minutę
          ("dzialka", "sprzedaz"), ("lokal", "sprzedaz"), ("dom", "wynajem"), ("dzialka", "wynajem"), ("lokal", "wynajem")]  # co 3 min
EVERY_TICK = {("mieszkanie", "sprzedaz"), ("dom", "sprzedaz"), ("mieszkanie", "wynajem")}
SHARD_ORDER = [("mieszkanie", "sprzedaz"), ("dom", "sprzedaz"), ("dzialka", "sprzedaz"), ("mieszkanie", "wynajem"), ("dom", "wynajem")]
# przydział portali do shardów (zbalansowany liczbą żądań / wolnością portalu). Workflow ma max-parallel: 4 → 4 shardy pracują,
# 5. job matrycy („dom wynajem”) kończy się od razu. Shard 3 dodatkowo w wątku w tle liczy duplikaty nowych ofert (compute_duplicates
# --follow), żeby karty na /szukaj łączyły się w ciągu minuty od importu, a nie po dziennym jobie o 13:00.
SHARDS = [
    ["otodom", "listaprzetargow", "syndykaukcje", "kruk", "krosno24", "szybko", "okolica", "nporta", "komercyjne"],
    ["olx", "tarnowiak", "odwlasciciela", "mojelokum", "krn", "lento", "houser", "lm", "gieldaplocka"],
    ["nol", "gethome", "domplace", "klikmapa", "homeportal", "domy", "allegrolokalnie", "kazo", "jaslo4u", "portel"],
    ["morizon", "gratka", "domiporta", "adresowo", "sprzedajemy", "portalenieruchomosci", "netdomy", "krakowlokalnie"],
    [],
]
SLOW = {"domy": 2.0, "krn": 2.5, "okolica": 1.5, "allegrolokalnie": 1.0, "lento": 1.0, "sprzedajemy": 1.0}   # pauza między combo
EVERY_N = {"kazo": 5, "allegrolokalnie": 5}
_FAILS: Dict[str, int] = {}   # kolejne porażki pobrania per portal (eskalacja pauzy)
_TICK_NO = 0   # numer bieżącego ticka (ustawia run_shard) — do okresowych zadań w tick_portal   # 4.12: HTTP 429 przy odpytywaniu co minutę (13 błędów/85 min, 0 nowych) → co 5 minut


def in_window(now: Optional[datetime] = None) -> bool:
    h = (now or datetime.now(PL)).hour
    return WINDOW_PL[0] <= h < WINDOW_PL[1]


# ───────────────────────── adaptery źródeł ─────────────────────────
def _national_url_portals(sp, portal: str, prop: str, trans: str) -> Optional[str]:
    """Lista ogólnopolska „od najnowszych”, strona 1. Cztery portale regionalne mają osobne adresy (POLSKA w url_* daje zły slug)."""
    if portal == "morizon":
        seg = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki", "lokal": "komercyjne"}[prop]
        return f"https://www.morizon.pl/{'do-wynajecia/' if trans == 'wynajem' else ''}{seg}/najnowsze/"
    if portal == "gratka":
        seg = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki-grunty", "lokal": "lokale-uzytkowe"}[prop]
        return f"https://gratka.pl/nieruchomosci/{seg}{'/wynajem' if trans == 'wynajem' else ''}?sort=newest"
    if portal == "domiporta":
        seg = {"mieszkanie": "mieszkanie", "dom": "dom", "dzialka": "dzialke", "lokal": "lokal-uzytkowy"}[prop]
        return f"https://www.domiporta.pl/{seg}/{'wynajme' if trans == 'wynajem' else 'sprzedam'}?SortingOrder=InsertionDate"
    if portal == "odwlasciciela":
        seg = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki"}.get(prop)
        return f"https://odwlasciciela.pl/{seg}/{trans}.html" if seg else None
    return sp.PORTALS[portal]["url"](prop, trans, POLSKA, 1)


def _upsert(coll, source: str, docs: List[Dict[str, Any]], ph_fn, wph_fn, now_iso: str, keep_images: bool = False) -> Dict[str, Any]:
    """Upsert jak w importerach: $set + $setOnInsert(added_at, posted_at, first_seen_at, images z listy) + zdjęcie stale."""
    if not docs:
        return {"new": 0, "upd": 0, "ids": []}
    ids = [d["external_id"] for d in docs]
    known = {x["external_id"] for x in coll.find({"source": source, "external_id": {"$in": ids}}, {"external_id": 1})}
    ph = ph_fn(coll, source, docs)
    ops = []
    for d in docs:
        on_insert: Dict[str, Any] = {"first_seen_at": now_iso}
        if keep_images:                                   # otodom/olx/nol: dokument jak w ich importerach ($set z posted_at; added_at tylko przy wstawieniu)
            if "added_at" not in d: on_insert["added_at"] = d.get("posted_at") or d.get("last_seen_at") or now_iso
        else:                                             # scrape_portals: posted_at i zdjęcie z listy tylko przy wstawieniu (nie nadpisujemy galerii)
            posted = d.pop("posted_at", None)
            on_insert.update({"added_at": posted or d.get("last_seen_at") or now_iso, "posted_at": posted})
            imgs = d.pop("images", None) or []
            if len(imgs) > 1: d["images"] = imgs
            else: on_insert["images"] = imgs
        ops.append(UpdateOne({"source": source, "external_id": d["external_id"]},
                             wph_fn({"$set": d, "$setOnInsert": on_insert, "$unset": {"is_stale": "", "stale_since": "", "stale_reason": ""}},
                                    ph.get(d["external_id"])), upsert=True))
    r = coll.bulk_write(ops, ordered=False)
    return {"new": r.upserted_count, "upd": r.modified_count, "ids": [i for i in ids if i not in known]}


_COOLDOWN: Dict[str, float] = {}   # portal → do kiedy (ts) pomijamy po nieudanym pobraniu (403/timeout) — zamiast dobijać się co minutę


def tick_portal(sp, coll, portal: str, combos: List[tuple], now_iso: str) -> Dict[str, Any]:
    out = {"new": 0, "upd": 0, "req": 0, "err": 0}
    if _COOLDOWN.get(portal, 0) > time.time():
        return {**out, "skipped": "cooldown"}
    P = sp.PORTALS[portal]
    for prop, trans in combos:
        u = _national_url_portals(sp, portal, prop, trans)
        if not u: continue
        try:
            html = sp.fetch(u); out["req"] += 1
            if html is None:
                _FAILS[portal] = _FAILS.get(portal, 0) + 1; out["err"] += 1
                pause = 300 if _FAILS[portal] < 3 else 3600   # 7.12: listaprzetargow za Cloudflare (403 ×3 = 100 s czekania co 5 min) → po 3 porażkach pauza godzinę
                _COOLDOWN[portal] = time.time() + pause
                log.warning("  %s: brak HTML (%s/%s) — %d. porażka z rzędu, pauza %d min", portal, prop, trans, _FAILS[portal], pause // 60); break
            _FAILS[portal] = 0
            items = P["parse"](html)
            docs = [d for d in (sp.normalize(portal, it, "Polska", prop, trans) for it in items) if d.get("price")]
            r = _upsert(coll, portal, docs, sp.price_history_ops, sp.with_price_history, now_iso)
            out["new"] += r["new"]; out["upd"] += r["upd"]
        except Exception as e:
            out["err"] += 1; log.warning("  %s %s/%s: %s", portal, prop, trans, str(e)[:120])
        time.sleep(SLOW.get(portal, 0.4))
    # 4.12: galerie — nowe + zaległe. Wcześniej limit = liczba nowych → gdy fetch padł (403/429) albo w ticku weszło >15 ofert, starsze
    #       czekały na dzienny job (okolica „Komfortowy dom”: import 09:05, galeria 16:31). Teraz +5 zapasu, a co 10. tick sprzątamy zaległe.
    if out["new"] or _TICK_NO % 10 == 0:
        try:
            from gallery import enrich_galleries
            enrich_galleries(coll, portal, log, limit=min(out["new"] + 5, 25) if out["new"] else 8)
        except Exception as e:
            log.warning("  galerie %s: %s", portal, str(e)[:80])
    return out


def tick_otodom(coll, combos: List[tuple], now_iso: str) -> Dict[str, Any]:
    import scrape_otodom as so
    out = {"new": 0, "upd": 0, "req": 0, "err": 0}
    if so.DIRECT_STATE.get("blocked_streak", 0) >= 3 and time.time() - so.DIRECT_STATE.get("_blocked_at", 0) < 600:
        return {**out, "skipped": "blocked"}   # 403 ×3 → 10 min przerwy zamiast dobijania się co minutę
    for prop, trans in combos:
        so.TRANSACTION = trans
        u = f"https://www.otodom.pl/pl/wyniki/{trans}/{so.PROPERTY_SLUGS[prop]}/cala-polska?limit=72&page=1&by=LATEST&direction=DESC"
        try:
            html = so.fetch_direct(u); out["req"] += 1
            if not html:
                if so.DIRECT_STATE.get("blocked_streak", 0) >= 3: so.DIRECT_STATE["_blocked_at"] = time.time(); break
                continue
            docs = [d for d in (so.normalize(it, "Polska", prop) for it in so.parse_listings(html)) if d]
            r = _upsert(coll, "otodom", docs, so.price_history_ops, so.with_price_history, now_iso, keep_images=True)
            out["new"] += r["new"]; out["upd"] += r["upd"]
        except Exception as e:
            out["err"] += 1; log.warning("  otodom %s/%s: %s", prop, trans, str(e)[:120])
        time.sleep(0.8)
    return out


def tick_olx(coll, combos: List[tuple], now_iso: str) -> Dict[str, Any]:
    import scrape_olx as sx
    out = {"new": 0, "upd": 0, "req": 0, "err": 0}
    for prop, trans in combos:
        try:
            for page in (1, 2, 3):   # OLX: ~50/str.; gdy 1. strona prawie cała nowa (po przerwie) — doczytaj do 3 stron
                html = sx.fetch(sx.list_url(prop, trans, "polska", page)); out["req"] += 1
                ads = sx.parse_list(html) if html else []
                docs = [d for d in (sx.normalize(ad, "Polska", prop, trans) for ad in ads) if d and d["price"]]
                r = _upsert(coll, "olx", docs, sx.price_history_ops, sx.with_price_history, now_iso, keep_images=True)
                out["new"] += r["new"]; out["upd"] += r["upd"]
                if not ads or r["new"] < 0.5 * len(ads): break
                time.sleep(1.0)
        except Exception as e:
            out["err"] += 1; log.warning("  olx %s/%s: %s", prop, trans, str(e)[:120])
        time.sleep(0.8)
    return out


def tick_nol(coll, combos: List[tuple], now_iso: str) -> Dict[str, Any]:
    import scrape_nol as sn
    out = {"new": 0, "upd": 0, "req": 0, "err": 0}
    for prop, trans in combos:
        try:
            html = sn.fetch(sn.list_url(prop, trans, "Polska", 1)); out["req"] += 1
            items = sn.parse_list(html) if html else []
            if not items: continue
            known = {x["external_id"] for x in coll.find({"source": "nol", "external_id": {"$in": [it["id"] for it in items]}}, {"external_id": 1})}
            docs = []
            for it in items:
                det: Dict[str, Any] = {}
                if it["id"] not in known:            # szczegóły (telefon, opis, galeria) tylko dla nowych — max ~40/min
                    dh = sn.fetch(it["url"]); out["req"] += 1
                    if dh:
                        det = sn.parse_detail(dh)
                        if det.get("archived"): continue
                    time.sleep(0.3)
                docs.append(sn.normalize(it, det, "Polska", prop, trans))
            r = _upsert(coll, "nol", docs, sn.price_history_ops, sn.with_price_history, now_iso, keep_images=True)
            out["new"] += r["new"]; out["upd"] += r["upd"]
        except Exception as e:
            out["err"] += 1; log.warning("  nol %s/%s: %s", prop, trans, str(e)[:120])
        time.sleep(0.6)
    return out


# ───────────────────────── GitHub / backend ─────────────────────────
def _gh(tok: str, path: str, method: str = "GET", body=None):
    repo = os.environ.get("GITHUB_REPOSITORY") or "pkukla35-bit/finderdom-landing"
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}{path}", method=method,
                                 headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "User-Agent": "finderdom-minute"},
                                 data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, json.loads(r.read() or b"{}")


def dispatch_next(db, reason: str) -> Optional[int]:
    """Odpala kolejny run pętli (workflow_dispatch). Zapisuje last_dispatch_at — backstopy nie zdublują runu przez 6 min."""
    from fresh_sweep import github_token
    tok = github_token(db)
    if not tok:
        log.warning("minute: brak tokena GitHub — pętla nie ruszy dalej"); return None
    try:
        st, _ = _gh(tok, f"/actions/workflows/{WORKFLOW}/dispatches", "POST", {"ref": "main", "inputs": INPUTS})
    except Exception as e:
        log.warning("minute: dispatch failed: %s", str(e)[:100]); st = None
    db.settings.update_one({"_id": "minute_loop"}, {"$set": {"last_dispatch_at": datetime.now(timezone.utc).isoformat(), "dispatch_reason": reason, "dispatch_status": st},
                                                    "$push": {"dispatch_log": {"$each": [datetime.now(timezone.utc).isoformat()], "$slice": -60}}}, upsert=True)   # health_check odróżnia runy pętli od importów
    log.info("minute: dispatch next run (%s) → %s", reason, st)
    return st


def backstop_dispatch(db, who: str) -> Optional[int]:
    """Wznowienie pętli, gdy puls starszy niż 4 min (i ostatni dispatch > 6 min temu) w oknie 6–23 PL. Wołane z fresh_sweep i backendu."""
    if not in_window():
        return None
    st = db.settings.find_one({"_id": "minute_loop"}) or {}
    now = datetime.now(timezone.utc)
    def age(k):
        v = st.get(k)
        return (now - datetime.fromisoformat(v)).total_seconds() if v else 1e9
    if age("last_tick_at") < 240 or age("last_dispatch_at") < 360:
        return None
    if age("last_dispatch_at") < 1800 and (st.get("shard_0_started_at") or "") < (st.get("last_dispatch_at") or ""):
        return None   # zamówiony run jeszcze w kolejce GitHub — nie dokładamy kolejnych
    return dispatch_next(db, f"backstop:{who}")


def _ping_alerts() -> None:
    try:
        req = urllib.request.Request(f"{SITE}/api/cron/alerts-tick", method="POST", headers={"User-Agent": "finderdom-minute"})
        with urllib.request.urlopen(req, timeout=25) as r:
            log.info("  alerts-tick → %s", r.status)
    except Exception as e:
        log.warning("  alerts-tick failed: %s", str(e)[:80])


# ───────────────────────── pętla sharda ─────────────────────────
def run_shard(prop: str, trans: str) -> None:
    import scrape_portals as sp
    shard = SHARD_ORDER.index((prop, trans)) if (prop, trans) in SHARD_ORDER else 0
    sources = SHARDS[shard]
    leader = shard == 0
    db = sp.get_mongo(); coll = db["listings"]
    started = time.time()
    log.info("═══ MINUTE LOOP shard %d (%s) leader=%s sources=%s okno %d–%d PL ═══", shard, f"{prop}/{trans}", leader, sources, *WINDOW_PL)
    if not sources:
        log.info("minute: shard bez portali — kończę"); return
    if not in_window():
        log.info("minute: poza oknem (%s PL) — kończę bez pętli", datetime.now(PL).strftime("%H:%M")); return
    db.settings.update_one({"_id": "minute_loop"}, {"$set": {f"shard_{shard}_started_at": datetime.now(timezone.utc).isoformat(), "sources": {str(i): s for i, s in enumerate(SHARDS)}}}, upsert=True)
    if shard == 3:   # duplikaty nowych ofert na bieżąco — wątek w tle (I/O Mongo), kończy się razem z jobem
        import compute_duplicates
        threading.Thread(target=compute_duplicates.run, kwargs={"minutes": JOB_BUDGET_S // 60 - 2, "threads": 4, "follow": True}, daemon=True).start()
        log.info("minute: shard 3 → w tle compute_duplicates --follow (%d min)", JOB_BUDGET_S // 60 - 2)
    global _TICK_NO
    n = 0; dispatched = False
    while True:
        n += 1; _TICK_NO = n
        t0 = time.time(); now_iso = datetime.now(timezone.utc).isoformat()
        combos = [c for c in COMBOS if c in EVERY_TICK or n % 3 == 1]
        results: Dict[str, Dict[str, Any]] = {}

        def worker(src):
            try:
                if src in EVERY_N and n % EVERY_N[src] != 0:
                    results[src] = {"skipped": "every_n"}; return
                if src == "otodom": results[src] = tick_otodom(coll, combos, now_iso)
                elif src == "olx": results[src] = tick_olx(coll, combos, now_iso)
                elif src == "nol": results[src] = tick_nol(coll, combos, now_iso)
                else: results[src] = tick_portal(sp, coll, src, combos, now_iso)
            except Exception as e:
                results[src] = {"error": str(e)[:120]}
        threads = [threading.Thread(target=worker, args=(s,), daemon=True) for s in sources]
        for t in threads: t.start()
        for t in threads: t.join(timeout=170)
        new_total = sum(r.get("new", 0) for r in results.values())
        took = time.time() - t0
        log.info("tick %d (%.0fs, %d combo): new=%d · %s", n, took, len(combos), new_total,
                 " ".join(f"{s}:{r.get('new', 0)}/{r.get('upd', 0)}{'!' if r.get('err') or r.get('error') else ''}" for s, r in results.items()))
        try:
            db.settings.update_one({"_id": "minute_loop"}, {"$set": {"last_tick_at": datetime.now(timezone.utc).isoformat(), f"shard_{shard}": {"tick": n, "took_s": round(took), "new": new_total, "results": results, "at": now_iso}},
                                                           "$inc": {"new_total": new_total, f"new_today_{datetime.now(PL).strftime('%Y%m%d')}": new_total}}, upsert=True)
        except Exception as e:
            log.warning("minute: puls nie zapisany: %s", str(e)[:80])
        if leader and new_total:
            _ping_alerts()
        elapsed = time.time() - started
        if leader and not dispatched and elapsed >= DISPATCH_AT_S and in_window():
            dispatch_next(db, f"chain shard0 tick {n}"); dispatched = True
        if elapsed >= JOB_BUDGET_S:
            log.info("minute: budżet jobu wyczerpany (%.0f min) — koniec, następny run już zamówiony=%s", elapsed / 60, dispatched); break
        if not in_window():
            log.info("minute: koniec okna (%s PL) — pętla gaśnie do %d:00", datetime.now(PL).strftime("%H:%M"), WINDOW_PL[0]); break
        time.sleep(max(0.0, TICK_S - (time.time() - t0)))


def run_from_argv(argv: List[str]) -> None:
    prop = argv[argv.index("--property") + 1] if "--property" in argv else "mieszkanie"
    trans = argv[argv.index("--transaction") + 1] if "--transaction" in argv else "sprzedaz"
    run_shard(prop, trans)
