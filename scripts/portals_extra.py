"""
Nowe portale 1.12.2026 (zgłoszone przez użytkownika): nporta.pl, houser.pl, kazo.pl, komercyjne.pl, netdomy.pl, syndykaukcje.pl, nieruchomosci.kruk.eu.
Pominięte: licytacje.komornik.pl (Nuxt, lista przez API za WAF — blokada IP po kilku żądaniach; licytacje komornicze są w listaprzetargow i kruk).
Rejestrowane w scrape_portals.PORTALS (import na końcu scrape_portals.py). Format kart jak w pozostałych parserach:
id, url, title, price, area, rooms, image, district, loc0 (miejscowość), desc, seller, _prop/_trans (gdy lista mieszana).

Pominięte celowo: oferty-dom.pl / 5ive.pl (lista wymaga tokena sesji JS „region” z func.php), dobryadres.pl (lista pusta bez JS,
RSS z kwietnia), dillo.pl (lista ładowana POST-em do wylistuj-ogloszenia.php — do rozpoznania), rynekpierwotny.pl (Cloudflare,
inwestycje deweloperskie — inny model danych niż ogłoszenie).
"""
import json, re
from typing import Any, Dict, List, Optional

sp = None   # moduł scrape_portals — wstrzykiwany w register() (import zwrotny przy uruchomieniu scrape_portals jako __main__ dawał cykl)


def _txt(x): return sp._txt(x)
def _money(x): return sp._money(x)


def _tags_trans(blob: str) -> Optional[str]:
    b = blob.lower()
    if re.search(r"wynaj|do wynajęcia|na wynajem|dzierżaw", b): return "wynajem"
    if re.search(r"sprzeda", b): return "sprzedaz"
    return None


# ───────────── nporta.pl — SSR, 20 kart/str., ?sort=newest, category 1/3/12/5, transaction_type SELL/RENT ─────────────
_NP_CAT = {"mieszkanie": "1", "dom": "3", "dzialka": "12", "lokal": "5"}


def url_nporta(prop, trans, city, page):
    tt = "RENT" if trans == "wynajem" else "SELL"
    return f"https://nporta.pl/ogloszenia?category={_NP_CAT[prop]}&transaction_type={tt}&sort=newest&view=list&limit=20&page={page}"


def parse_nporta(html: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r'<article class="v4-card[^"]*" data-map-offer="(\d+)">(.*?)</article>', html, re.S):
        oid, c = m.group(1), m.group(2)
        u = re.search(r'href="(https://nporta\.pl/\d+-[^"#]+)"', c); t = re.search(r"<h3><a[^>]*>(.*?)</a></h3>", c, re.S)
        img = re.search(r'<img src="([^"]+)"', c); loc = re.findall(r'v4-location[^>]*>.*?<a[^>]*>([^<]+)</a>', c, re.S)
        price = re.search(r'v4-price">([^<]+)<', c); area = re.search(r'Pow\. użytkowa</dt>.*?<span>([^<]+)</span>', c, re.S)
        rooms = re.search(r'Liczba pokoi</dt>.*?<span>\s*(\d+)', c, re.S); floor = re.search(r'Piętro[^<]*</dt>.*?<span>\s*(-?\d+)', c, re.S)
        if not (u and t): continue
        src = img.group(1) if img else None
        if src and not src.startswith("http"): src = "https://nporta.pl/" + src.lstrip("/")
        out.append({"id": oid, "url": u.group(1), "title": _txt(t.group(1)), "price": _money(price.group(1)) if price else None,
                    "area": _money(area.group(1)) if area else None, "rooms": int(rooms.group(1)) if rooms else None,
                    "floor": int(floor.group(1)) if floor else None, "image": src if src and "no_image" not in src else None,
                    "district": None, "street": None, "loc0": _txt(loc[0]) if loc else None, "desc": "", "seller": None})
    return out


# ───────────── houser.pl — ItemList JSON-LD (RealEstateListing) + karta Tailwind; 10/str., ?page=N ─────────────
_HS_SEG = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki", "lokal": "lokale-uslugowe"}


_HS_PROP = {v: k for k, v in _HS_SEG.items()}


def url_houser(prop, trans, city, page):
    if prop != "mieszkanie": return None   # /sprzedaz i /do-wynajecia to listy wszystkich typów (rodzaj z URL oferty) — jedno pobranie na transakcję
    return f"https://houser.pl/{'do-wynajecia' if trans == 'wynajem' else 'sprzedaz'}" + (f"?page={page}" if page > 1 else "")


def parse_houser(html: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            d = json.loads(m.group(1))
        except Exception:
            continue
        if d.get("@type") != "ItemList": continue
        for el in d.get("itemListElement") or []:
            it = el.get("item") or {}
            u = it.get("url") or ""
            mid = re.search(r"-([a-z0-9]{4,})$", u)
            if not u or not mid: continue
            path = u.replace("https://houser.pl", "")
            i = html.find(f'href="{path}"'); win = html[i:i + 6000] if i >= 0 else ""
            city = re.search(r'class="truncate uppercase">([^<]+)<', win)
            specs = [_txt(x) for x in re.findall(r'leading-none truncate[^>]*>([^<]+)<', win)] or [_txt(x) for x in re.findall(r'text-\[13px\] font-medium[^>]*>([^<]+)<', win)]
            area = next((_money(s) for s in specs if "m²" in s or "m2" in s), None)
            rooms = next((int(re.search(r"\d+", s).group()) for s in specs if re.search(r"pok", s) and re.search(r"\d+", s)), None)
            seg = u.split("/")[3] if u.count("/") >= 4 else ""
            if seg not in _HS_PROP: continue
            out.append({"id": mid.group(1), "url": u, "title": _txt(it.get("name") or ""), "price": sp._num((it.get("offers") or {}).get("price")), "_prop": _HS_PROP[seg],
                        "area": area, "rooms": rooms, "floor": None, "image": it.get("image"), "district": None, "street": None,
                        "loc0": _txt(city.group(1)).title() if city else None, "desc": "", "seller": None})
    return out


# ───────────── kazo.pl — listy per miasto (/mieszkania/{slug}?sort=newest), 20+ kart, sprzedaż+wynajem razem (tag na karcie) ─────────────
_KZ_SEG = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki", "lokal": "lokale-uzytkowe"}
_KZ_SLUG = {"krakow": "krakow_krakow", "lodz": "lodz_lodz", "poznan": "poznan_poznan", "szczecin": "szczecin_szczecin", "gdynia": "gdynia_gdynia",
            "gdansk": "gdansk", "bydgoszcz": "bydgoszcz", "torun": "torun_torun", "rzeszow": "rzeszow_rzeszow", "olsztyn": "olsztyn_olsztyn",
            "opole": "opole_opole", "kielce": "kielce_kielce", "lublin": "lublin_lublin", "bialystok": "bialystok_bialystok", "katowice": "katowice"}
_kz_rot = {"i": 0}


def url_kazo(prop, trans, city, page):
    if trans == "wynajem": return None   # lista mieszana — jedno pobranie daje sprzedaż i wynajem (_trans z tagu karty)
    slug = sp.city_slug(city)
    if slug in ("polska", city.get("voi")):   # pętla minutowa / tryb regionów: rotacja po 20 miastach
        c = sp.CITIES[_kz_rot["i"] % len(sp.CITIES)]; _kz_rot["i"] += 1; slug = sp.city_slug(c)
    slug = _KZ_SLUG.get(slug, slug)
    return f"https://kazo.pl/{_KZ_SEG[prop]}/{slug}?sort=newest" + (f"&page={page}" if page > 1 else "")


def parse_kazo(html: str) -> List[Dict[str, Any]]:
    out = []
    html = re.sub(r"<svg.*?</svg>", "", html, flags=re.S)
    for c in re.split(r'<li class="listingCard result', html)[1:]:
        u = re.search(r'href="(https://kazo\.pl/[a-z0-9-]+,(\d+))"', c); t = re.search(r'listingCardTitle">\s*<a[^>]*>(.*?)</a>', c, re.S)
        if not (u and t): continue
        imgs = re.findall(r'data-lazy="(https://st-kazo\.pl/images/[^"]+)"', c)
        price = re.search(r'estate_price">([^<]+)<', c); area = re.search(r'listingCardStatValue area">([^<]+)<', c)
        loc = re.search(r'listingCardLocation[^>]*>.*?</i>\s*([^<]+?)\s*(?:<span|</p>)', c, re.S)
        dist = re.search(r'listingCardLocation.*?<a[^>]*>\s*([^<]+?)\s*</a>', c, re.S)
        tags = [_txt(x) for x in re.findall(r'listingCardTag">([^<]+)<', c)]
        rooms = next((int(re.search(r"\d+", x).group()) for x in tags if re.search(r"\d+\s*pok", x)), 1 if "kawalerka" in tags else None)
        desc = re.search(r'estate_description">(.*?)</p>', c, re.S)
        out.append({"id": u.group(2), "url": u.group(1), "title": _txt(t.group(1)), "price": _money(price.group(1)) if price else None,
                    "area": _money(area.group(1).replace("<sup>2</sup>", "")) if area else None, "rooms": rooms, "floor": None,
                    "image": imgs[0] if imgs else None, "images": imgs[:20], "district": _txt(dist.group(1)) if dist else None, "street": None,
                    "loc0": _txt(loc.group(1)) if loc else None, "desc": _txt(desc.group(1)) if desc else "", "seller": None,
                    "_trans": _tags_trans(" ".join(tags)) or "sprzedaz"})
    return out


# ───────────── komercyjne.pl (grupa Morizon-Gratka, jak domy.pl) — tylko lokale; lista ogólnopolska, sort po dacie ─────────────
def url_komercyjne(prop, trans, city, page):
    if prop != "lokal": return None
    tr = "&ps%5Btransaction%5D=2" if trans == "wynajem" else "&ps%5Btransaction%5D=1"
    return f"https://komercyjne.pl/lokale---pl?ps%5Bsort_order%5D=date&ps%5Bsort_asc%5D=0&limit=25&page={page}{tr}"


def parse_komercyjne(html: str) -> List[Dict[str, Any]]:
    out = []
    for c in re.split(r'class="propertyBox(?![A-Za-z])', html)[1:]:
        c = c[:8000]
        u = re.search(r'href="(https://komercyjne\.pl/[a-z0-9_-]+,,(\d+))"', c)
        if not u: continue
        loc = re.search(r'<a class="property_link"[^>]*>([^<]+)</a>', c); price = re.search(r'<span class="price">\s*<b>\s*([^<]+?)\s*</b>', c, re.S)
        area = re.search(r'<span class="area"><strong>([^<]+)</strong>', c); typ = re.search(r'<span class="type">\s*<strong>\s*([^<]+?)\s*</strong>', c, re.S)
        img = re.search(r'<img[^>]+src="(http[^"]+/thumbnail\.jpg)"', c); desc = re.search(r'<div class="description">\s*(.*?)\s*</div>', c, re.S)
        parts = [p.strip() for p in (_txt(loc.group(1)) if loc else "").split(",")]
        if len(parts) > 1 and parts[0].islower(): parts = parts[1:]   # „mikołowski, Mikołów” → powiat na początku
        t = _txt(typ.group(1)) if typ else "Lokal"
        out.append({"id": u.group(2), "url": u.group(1), "title": f"{t} — {parts[0]}" if parts and parts[0] else t, "price": _money(price.group(1)) if price else None,
                    "area": _money(area.group(1)) if area else None, "rooms": None, "floor": None, "image": img.group(1) if img else None,
                    "district": parts[1] if len(parts) > 1 else None, "street": parts[2] if len(parts) > 2 else None, "loc0": parts[0] if parts else None,
                    "desc": _txt(desc.group(1)) if desc else "", "seller": "posrednik", "_trans": _tags_trans(t) or None})
    return out


# ───────────── netdomy.pl (WordPress, real-estate-manager) — /oferty/{kat}-na-{sprzedaz|wynajem}/page/N ─────────────
_ND_SEG = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki", "lokal": "lokale"}


def url_netdomy(prop, trans, city, page):
    if not (prop == "dom" and trans == "sprzedaz"): return None   # serwis ma tylko kategorię „domy na sprzedaż”
    return f"https://netdomy.pl/oferty/{_ND_SEG[prop]}-na-{'wynajem' if trans == 'wynajem' else 'sprzedaz'}/" + (f"page/{page}/" if page > 1 else "")


def parse_netdomy(html: str) -> List[Dict[str, Any]]:
    out = []
    html = re.sub(r"<svg.*?</svg>", "", html, flags=re.S)
    for m in re.finditer(r'<article class="[^"]*ndf-property-card[^"]*" aria-labelledby="ndf-property-title-(\d+)-\d+">(.*?)</article>', html, re.S):
        oid, c = m.group(1), m.group(2)
        u = re.search(r'href="(https://netdomy\.pl/nieruchomosci/[^"]+)"', c); t = re.search(r'ndf-card-title">(.*?)</h2>', c, re.S)
        if not (u and t): continue
        img = re.search(r'<img[^>]+src="([^"]+)"', c); loc = re.search(r'ndf-card-location"><span>([^<]+)</span>', c)
        price = re.search(r'rem-price-amount">([\d\s\xa0]+)', c)
        det = {_txt(k).lower(): _txt(v) for k, v in re.findall(r'<li title="[^"]*">\s*<span><small>([^<]+)</small><strong>([^<]+)</strong>', c)}
        area = next((_money(v) for k, v in det.items() if k.startswith("powierzchnia")), None)
        plot = det.get("działka"); rooms = det.get("pokoje")
        parts = [p.strip() for p in (_txt(loc.group(1)) if loc else "").split("·")]
        it = {"id": oid, "url": u.group(1), "title": _txt(t.group(1)), "price": _money(price.group(1)) if price else None, "area": area,
              "rooms": int(re.search(r"\d+", rooms).group()) if rooms and re.search(r"\d+", rooms) else None, "floor": None,
              "image": img.group(1) if img else None, "district": parts[1] if len(parts) > 1 else None, "street": None,
              "loc0": parts[0] if parts and parts[0] else None, "desc": "", "seller": None}
        if plot and _money(plot): it["plot_area_m2"] = _money(plot)
        out.append(it)
    return out


# ───────────── syndykaukcje.pl (WordPress/Listivo) — sprzedaż przez syndyków; SSR, 36 kart, kategorie /nieruchomosci/ i /dzialki-i-grunty/ ─────────────
# Lista kategorii nie ma paginacji (strona 2 → 404) i sortuje od najnowszych → tylko 1. strona (pętla minutowa dobiera nowe na bieżąco).
# Kategoria „nieruchomości” jest mieszana (mieszkania, domy, lokale, udziały) — rodzaj z tytułu/opisu (_prop). Dotyczy tylko sprzedaży.
def url_syndykaukcje(prop, trans, city, page):
    if trans != "sprzedaz" or page > 1 or prop not in ("dom", "dzialka"): return None   # dom → lista „nieruchomości” (mieszane), dzialka → „działki i grunty”
    return "https://syndykaukcje.pl/lista-ogloszen/" + ("dzialki-i-grunty/" if prop == "dzialka" else "nieruchomosci/")


def _sa_prop(blob: str, default: str) -> str:
    b = blob.lower()
    if re.search(r"\b(lokal(?:u|e)? mieszkaln|mieszkani|kawalerk|apartament)", b): return "mieszkanie"
    if re.search(r"\b(dom(?:u|em|ów|y)?\b|budynek mieszkaln|bliźniak|segment|zabudowan[aey]? (?:domem|budynkiem mieszkalnym))", b): return "dom"
    if re.search(r"\b(działk|dzialk|grunt|nieruchomość gruntowa niezabudowana|rol[ny]|orn[ay]|las\b|leśn)", b): return "dzialka"
    if re.search(r"\b(lokal(?:u|e)? (?:użytkow|usługow|handlow|biurow)|hal[aąię]|magazyn|biur|pawilon|kamienic|hotel|pensjonat|obiekt|zakład|nieruchomość komercyjn)", b): return "lokal"
    return default


def _sa_price(s: str) -> Optional[float]:
    d = re.sub(r"[^\d]", "", (s or "").split(",")[0])   # „1.182.000 zł” / „90.400 zł” — kropki tysięczne
    return float(d) if d else None


def _sa_area(blob: str) -> Optional[float]:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m²|m2|mkw\.?|m kw\.?)", blob, re.I)
    if m: return float(m.group(1).replace(",", "."))
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*ha\b", blob, re.I)
    return float(m.group(1).replace(",", ".")) * 10000 if m else None


def parse_syndykaukcje(html: str) -> List[Dict[str, Any]]:
    out = []
    html = re.sub(r"<svg.*?</svg>", "", html, flags=re.S)
    for c in re.split(r'<a class="listivo-listing-card-row-v2', html)[1:]:
        u = re.search(r'href="(https://syndykaukcje\.pl/ogloszenia/[^"]+)"', c); mid = re.search(r':model-id="(\d+)"', c)
        t = re.search(r'listivo-listing-card-row-v2__name[^>]*>(.*?)</h3>', c, re.S)
        if not (u and mid and t): continue
        cat = re.search(r'listivo-listing-card-row-v2__category">\s*([^<]+?)\s*<', c)
        addr = re.search(r'listivo-listing-card-address-selector">\s*([^<]+?)\s*<', c)
        desc = re.search(r'listivo-listing-card-description-selector">(.*?)</div>', c, re.S)
        price = re.search(r'listivo-listing-card-value-selector">\s*([^<]+?)\s*<', c)
        img = re.search(r'data-srcset="(https://syndykaukcje\.pl/wp-content/uploads/[^"\s]+)', c)
        title, d = _txt(t.group(1)), _txt(desc.group(1)) if desc else ""
        d = re.sub(r"\s*\[&hellip;\]\s*$|\s*\[…\]\s*$|\s*…\s*$", "", d)
        parts = [p.strip() for p in _txt(addr.group(1)).split(",") if p.strip()] if addr else []
        loc0 = parts[0] if parts and not re.search(r"pol(?:and|ska)|voivodeship|województwo", parts[0], re.I) else None
        if not loc0:   # 1/3 kart bez adresu → miejscowość z tytułu: „… – Trzebnica, ul. Polna”, „Lokal mieszkalny Łódź ul. …”, „… w Radomiu przy ul.”
            mt = re.search(r"[–—-]\s*([A-ZŁŚŻŹĆĄĘÓŃ][\wąęółśżźćń]+(?: [A-ZŁŚŻŹĆĄĘÓŃ][\wąęółśżźćń]+)?)\s*(?:,|$| ul\.)", title) or \
                 re.search(r"\b([A-ZŁŚŻŹĆĄĘÓŃ][\wąęółśżźćń]{2,}(?: [A-ZŁŚŻŹĆĄĘÓŃ][\wąęółśżźćń]+)?)\s+(?:ul\.|przy ul\.|al\.)", title)
            if mt and mt.group(1) not in ("Syndyk", "Sprzedam", "Lokal", "Dom", "Mieszkanie", "Udział"): loc0 = mt.group(1)
        default = "dzialka" if cat and "dzia" in cat.group(1).lower() else "dom"
        blob = f"{title} {d}"
        out.append({"id": mid.group(1), "url": u.group(1), "title": title if "syndyk" in title.lower() else f"Syndyk: {title}",
                    "price": _sa_price(price.group(1)) if price else None, "area": _sa_area(blob), "rooms": None, "floor": None,
                    "image": img.group(1).replace("-360x320.", "-720x640.") if img else None, "district": None, "street": None, "loc0": loc0,
                    "desc": d, "seller": "przetarg", "auction_kind": "syndyk", "_prop": _sa_prop(blob, default), "_trans": "sprzedaz"})
    return out


# ───────────── nieruchomosci.kruk.eu (WordPress, SSR) — licytacje komornicze, przetargi syndyków i nieruchomości własne KRUK; 25 kart/str. ─────────────
_KR_SEG = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki", "lokal": "lokale-uzytkowe"}


def url_kruk(prop, trans, city, page):
    if trans != "sprzedaz": return None
    return f"https://nieruchomosci.kruk.eu/{_KR_SEG[prop]}/" + (f"page/{page}/" if page > 1 else "")


def parse_kruk(html: str) -> List[Dict[str, Any]]:
    out = []
    html = re.sub(r"<svg.*?</svg>", "", html, flags=re.S)
    for c in re.split(r'<div class="apartments__item', html)[1:]:
        u = re.search(r'<a href="(https://nieruchomosci\.kruk\.eu/oferta/([^"/]+)/?)" class="link-absolute">', c)
        t = re.search(r"<h3>(.*?)</h3>", c, re.S)
        if not (u and t): continue
        img = re.search(r"background-image:url\(([^)]+)\)", c)
        loc = re.search(r'map\.svg">\s*</div>\s*<div[^>]*>\s*<strong>\s*([^<]+?)\s*</strong>', c, re.S)
        area = re.search(r'Group-10\.svg">\s*</div>\s*<div[^>]*>\s*<strong>([^<]+)</strong>\s*m<sup>2</sup>', c, re.S)
        plot = re.search(r"działka:\s*<strong>([^<]+)</strong>", c)
        rooms = re.search(r"<strong>(\d+)</strong>\s*pok", c)
        dl = re.search(r"licytacja:\s*</span>\s*<strong>(\d{2})\.(\d{2})\.(\d{4})</strong>", c)
        price = re.search(r'apartments__price[^>]*>\s*([\d\s\xa0]+(?:,\d+)?)', c)
        title = _txt(t.group(1))
        parts = [p.strip() for p in (_txt(loc.group(1)) if loc else "").split(",") if p.strip()]
        # „Mickiewicza, Kutno, łódzkie” / „Strażacka, Poniszowice, gliwicki, śląskie” / „Kutno, łódzkie” — miejscowość = przedostatni element bez „-ski” (powiat)
        voi_like = lambda p: p.islower()
        core = [p for p in parts if not voi_like(p)]
        street = core[0] if len(core) > 1 else None
        loc0 = core[-1] if core else None
        kind = "syndyk" if re.search(r"syndyk", title, re.I) else "licytacja" if dl or re.search(r"licytacj", title, re.I) else None
        it = {"id": u.group(2), "url": u.group(1), "title": title, "price": _money(price.group(1)) if price else None,
              "area": _money(area.group(1)) if area else None, "rooms": int(rooms.group(1)) if rooms else None, "floor": None,
              "image": img.group(1).strip("'\"") if img and "uploads/" in img.group(1) else None, "district": None, "street": street, "loc0": loc0,
              "desc": "", "seller": "przetarg" if kind else "posrednik", "agency": None if kind else "KRUK Nieruchomości"}
        tp = re.match(r"\s*(?:udział [\d/]+\s*[:–-]?\s*)?(mieszkani|lokal mieszkaln|dom\b|działk|lokal|grunt)", title, re.I)   # KRUK trzyma „Mieszkanie – X” w kategorii domy
        if tp:
            w = tp.group(1).lower()
            it["_prop"] = "mieszkanie" if w.startswith(("mieszkani", "lokal mieszkaln")) else "dom" if w == "dom" else "dzialka" if w.startswith(("działk", "grunt")) else "lokal"
        if kind: it["auction_kind"] = kind
        if dl: it["auction_deadline"] = f"{dl.group(3)}-{dl.group(2)}-{dl.group(1)}"
        if plot and _money(plot.group(1)): it["plot_area_m2"] = _money(plot.group(1))
        out.append(it)
    return out


EXTRA_PORTALS = {
    "kruk": {"url": url_kruk, "parse": parse_kruk},
    "syndykaukcje": {"url": url_syndykaukcje, "parse": parse_syndykaukcje},
    "nporta": {"url": url_nporta, "parse": parse_nporta},
    "houser": {"url": url_houser, "parse": parse_houser},
    "kazo": {"url": url_kazo, "parse": parse_kazo},
    "komercyjne": {"url": url_komercyjne, "parse": parse_komercyjne},
    "netdomy": {"url": url_netdomy, "parse": parse_netdomy},
}
CFFI_HOSTS = ("nporta.pl", "houser.pl", "kazo.pl", "komercyjne.pl", "netdomy.pl", "syndykaukcje.pl", "kruk.eu")


def register(scrape_portals_module) -> None:
    global sp
    sp = scrape_portals_module
    sp.PORTALS.update(EXTRA_PORTALS)
    sp.NATIONAL_LIST_PORTALS |= {"nporta", "houser", "komercyjne", "netdomy", "syndykaukcje", "kruk"}
    sp.PORTAL_CHAIN["morizon"] += ["nporta", "houser"]
    sp.PORTAL_CHAIN["domiporta"] += ["kazo", "netdomy"]
    sp.PORTAL_CHAIN["gratka"] += ["komercyjne", "syndykaukcje", "kruk"]
