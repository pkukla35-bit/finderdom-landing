"""
Lokalne serwisy ogłoszeniowe 5.12.2026 (zgłoszone przez użytkownika): lm.pl (Konin), gieldaplocka.pl (Płock), jaslo4u.pl (Jasło),
krakowlokalnie.pl (Kraków), portel.pl (Elbląg), jelonka.com (Jelenia Góra). Rejestrowane w scrape_portals przez register() — jak portals_extra.
jaslo4u.pl: z GitHub 403 (Cloudflare blokuje IP datacenter; lokalnie działa) — zostaje tylko w łańcuchu dziennym.
Pominięte: landomo.pl (agregator — dublowałby nasze źródła), ogloszenia.trojmiasto.pl (Cloudflare), tylkodzialki.pl i polskie-nieruchomosci.pl
(aplikacje JS bez list SSR), rzeszowiak.pl i ogloszenia.przemysl.pl (strony w ISO-8859-2 bez struktury kart — do zrobienia osobno).
Wspólne zasady: listy mieszane → rodzaj z tytułu/kategorii (`_prop`), transakcja z tytułu/kategorii (`_trans`); miejscowość domyślnie
miasto serwisu (loc0), nadpisywana lokalizacją z karty. Cena/metraż z karty lub z tytułu/opisu.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

sp = None


def _txt(x): return sp._txt(x)
def _money(x): return sp._money(x)


def _trans_of(blob: str) -> Optional[str]:
    b = blob.lower()
    if re.search(r"wynaj|do wynajęcia|na wynajem|dzierżaw|za miesiąc|/\s*mies|zł/mc|mam .* do wynaj", b): return "wynajem"
    if re.search(r"sprzeda|na sprzedaż|kupię|kupie", b): return "sprzedaz" if not re.search(r"kupię|kupie|poszukuj|szukam", b) else None
    return None


def _prop_of(blob: str, default: Optional[str] = None) -> Optional[str]:
    return sp._classify(blob.lower()) or default


def _area_of(blob: str) -> Optional[float]:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m²|m2|mkw\.?|m kw\.?|\bm\b(?!\w))", blob, re.I)
    if m:
        v = float(m.group(1).replace(",", "."))
        return v if 5 <= v <= 100000 else None
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:ar(?:y|ów)?\b)", blob, re.I)
    if m: return float(m.group(1).replace(",", ".")) * 100
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*ha\b", blob, re.I)
    return float(m.group(1).replace(",", ".")) * 10000 if m else None


def _rooms_of(blob: str) -> Optional[int]:
    m = re.search(r"(\d)\s*[- ]?pok", blob, re.I)
    return int(m.group(1)) if m else None


def _item(**kw) -> Dict[str, Any]:
    base = {"id": None, "url": None, "title": "", "price": None, "area": None, "rooms": None, "floor": None, "image": None,
            "district": None, "street": None, "loc0": None, "desc": "", "seller": None}
    base.update(kw); return base


# ───────────── lm.pl (Konin, Koło, Słupca, Turek) — /ogloszenia/lista/{domy,mieszkania,dzialki,lokale}?page=N, 10 kart/str. ─────────────
_LM_SEG = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki", "lokal": "inne-nieruchomosci"}


def url_lm(prop, trans, city, page):
    if trans != "sprzedaz": return None   # lista mieszana (sprzedaż+wynajem) — transakcja z tytułu; pobieramy raz
    return f"https://www.lm.pl/ogloszenia/lista/{_LM_SEG[prop]}" + (f"?page={page}" if page > 1 else "")


def parse_lm(html: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r'<div class="classifieds__one(?: promo)?" id="cla_(\d+)">(.*?)(?=<div class="classifieds__one(?: promo)?" id="cla_|</section>)', html, re.S):
        oid, c = m.group(1), m.group(2)
        u = re.search(r'href="(/ogloszenie/\d+/[^"]+)"', c); t = re.search(r"<h4><a[^>]*>(.*?)</a></h4>", c, re.S)
        if not (u and t): continue
        price = re.search(r"Cena:\s*([\d\s\xa0]+(?:[.,]\d+)?)\s*PLN", c); region = re.search(r"Region:\s*([^<]+?)\s*(?:<|Cena)", c)
        desc = re.search(r'classifieds__one__description"><a[^>]*>(.*?)</a>', c, re.S); img = re.search(r'<img src="(/media/ogloszenia_foto/[^"]+)"', c)
        title, d = _txt(t.group(1)), _txt(desc.group(1)) if desc else ""
        blob = f"{title} {d}"
        out.append(_item(id=oid, url="https://www.lm.pl" + u.group(1), title=title, price=_money(price.group(1)) if price else None,
                         area=_area_of(blob), rooms=_rooms_of(blob), image=("https://www.lm.pl" + img.group(1)) if img else None,
                         loc0=_txt(region.group(1)) if region else "Konin", desc=d, _trans=_trans_of(blob) or "sprzedaz"))
    return [o for o in out if not re.search(r"poszukuj|szukam|kupię", o["title"], re.I)]


# ───────────── gieldaplocka.pl (Płock) — plock_{mieszkania_2|domy_3|lokale_4|dzialki_6}_0.html, 30 kart, tylko str. 1 ─────────────
_GP_SEG = {"mieszkanie": "mieszkania_2", "dom": "domy_3", "lokal": "lokale_4", "dzialka": "dzialki_6"}


def url_gieldaplocka(prop, trans, city, page):
    if trans != "sprzedaz" or page > 1: return None
    return f"https://www.gieldaplocka.pl/plock_{_GP_SEG[prop]}_0.html"


def parse_gieldaplocka(html: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r'<div class="zdjecie-lista">(.*?)(?=<div class="zdjecie-lista">|<div id="stopka|</body>)', html, re.S):
        c = m.group(1)
        u = re.search(r'href="((?:mieszkanie|dom|lokal|dzialka)_(\d+)\.html)"', c)
        if not u: continue
        price = re.search(r'class="pri">\s*([^<]+?)\s*<', c); img = re.search(r'<img src="\./(photos/[^"]+)"', c)
        trans = re.search(r'class="fb">\s*(SPRZEDAM|WYNAJM[ĘE]|ZAMIENI[ĘE])', c, re.I)
        def field(label):
            f = re.search(label + r':</div>\s*<div class="flw wi150">\s*([^<]*?)\s*</div>', c)
            return _txt(f.group(1)) if f else None
        city, district, area, rooms = field("Miasto"), field("Dzielnica"), field("Powierzchnia") or field("Pow\. dzi[ał]+ki") or field("Pow\. [a-ząę]+"), field("Pokoje") or field("Liczba pokoi")
        area = area.replace("m²", "").replace("m&sup2;", "").strip() if area else None
        opis = re.search(r'<div class="opis wi250">\s*(.*?)\s*</div>', c, re.S); opis = _txt(opis.group(1)) if opis else ""
        kind = u.group(1).split("_")[0]
        title = " ".join(x for x in [{"mieszkanie": "Mieszkanie", "dom": "Dom", "lokal": "Lokal", "dzialka": "Działka"}[kind],
                                     f"{rooms} pok." if rooms and rooms.isdigit() else None, f"{area} m²" if area else None,
                                     "—" if (city or district) else None, city, district if district and district != "Inna" else None] if x)
        if len(title) < 16 and opis: title = opis[:80]
        out.append(_item(id=u.group(2), url="https://www.gieldaplocka.pl/" + u.group(1), title=title, price=_money(price.group(1)) if price else None,
                         area=_money(area) if area else None, rooms=int(rooms) if rooms and rooms.isdigit() else None,
                         image=("https://www.gieldaplocka.pl/" + img.group(1)) if img else None, district=district if district and district != "Inna" else None,
                         loc0=city or "Płock", desc=opis, _trans="wynajem" if trans and trans.group(1).upper().startswith("WYNAJ") else "sprzedaz"))
    return out


# ───────────── jaslo4u.pl (Jasło) — jedna mieszana kategoria nieruchomości, ?page=N, 60 kart; cena/pokoje/metraż/sprzedawca w karcie ─────────────
def url_jaslo4u(prop, trans, city, page):
    if prop != "mieszkanie" or trans != "sprzedaz": return None   # jedna lista dla wszystkiego — rodzaj i transakcja z karty
    return "https://ogloszenia.jaslo4u.pl/c/nieruchomosci-domy-mieszkania-dzialki" + (f"?page={page}" if page > 1 else "")


def parse_jaslo4u(html: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r'<h5><strong><a href="(/l/(\d+)/[^"]+)"[^>]*>(.*?)</a></strong></h5>(.*?)(?=<h5><strong>|</main>|$)', html, re.S):
        path, oid, t, c = m.groups()
        title = _txt(t)
        def nv(label):
            f = re.search(r'<div class="name text-break">' + label + r'</div><strong class="text-break">([^<]*)</strong>(?:<span[^>]*>([^<]*)</span>)?', c)
            return (_txt(f.group(1)), _txt(f.group(2) or "")) if f else (None, "")
        price, unit = nv("Cena"); rooms, _ = nv("Ilość pokoi"); area, _ = nv("Powierzchnia"); seller, _ = nv("Sprzedawca")
        loc = re.search(r'svg-location"></i>&nbsp;([^<]+)<', c)
        img = re.search(r'<img class="listing-list-img[^"]*" src="([^"]+)"', html[max(0, m.start() - 1500):m.start()])
        blob = f"{title} {unit}"
        prop = _prop_of(title)
        if not prop: continue
        out.append(_item(id=oid, url="https://ogloszenia.jaslo4u.pl" + path, title=title, price=_money(price) if price else None,
                         area=_money(area) if area else _area_of(title), rooms=int(rooms) if rooms and rooms.isdigit() else _rooms_of(title),
                         image=("https://ogloszenia.jaslo4u.pl" + img.group(1)) if img and img.group(1).startswith("/") else (img.group(1) if img else None),
                         loc0=_txt(loc.group(1)) if loc else "Jasło", seller="prywatna" if seller and "Bezpośrednio" in seller else ("posrednik" if seller else None),
                         _prop=prop, _trans="wynajem" if "miesiąc" in unit or _trans_of(title) == "wynajem" else "sprzedaz"))
    return [o for o in out if not re.search(r"kupię|poszukuj|szukam|zamieni", o["title"], re.I)]


# ───────────── krakowlokalnie.pl (Kraków) — /nieruchomosci/{mieszkania,domy}/{na-sprzedaz,do-wynajecia}[/N], dzialki-grunty, biura-lokale ─────────────
def url_krakowlokalnie(prop, trans, city, page):
    if prop in ("mieszkanie", "dom"):
        seg = ("mieszkania" if prop == "mieszkanie" else "domy") + ("/do-wynajecia" if trans == "wynajem" else "/na-sprzedaz")
    else:
        if trans != "sprzedaz": return None   # działki/lokale: lista mieszana — transakcja z tytułu
        seg = "dzialki-grunty" if prop == "dzialka" else "biura-lokale"
    return f"https://krakowlokalnie.pl/nieruchomosci/{seg}" + (f"/{page}" if page > 1 else "")


def parse_krakowlokalnie(html: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r'<div class="wl-offer-image">(.*?)<h3><a href="(https://krakowlokalnie\.pl/ogloszenie/[^"]+-(\d+)\.html)" class="offer-title">(.*?)</a></h3>(.*?)(?=<div class="wl-offer-image">|<nav|<ul class="pagination|$)', html, re.S):
        imgblk, u, oid, t, c = m.groups()
        img = re.search(r'src="([^"]+)"', imgblk); title = _txt(t)
        desc = re.search(r'<p class="offer-desc">(.*?)</p>', c, re.S); price = re.search(r'<p class="offer-price">([^<]*)</p>', c)
        city = re.search(r'offer-city">.*?</i>\s*([^<]+?)\s*<', c, re.S); cat = re.search(r'<li class="last"><strong>([^<]+)</strong>', c)
        d = _txt(desc.group(1)) if desc else ""; blob = f"{title} {d} {cat.group(1) if cat else ''}"
        src = img.group(1) if img and "brak-zdjecia" not in img.group(1) else None
        out.append(_item(id=oid, url=u, title=title, price=_money(price.group(1)) if price and _money(price.group(1)) else None,
                         area=_area_of(f"{title} {d}"), rooms=_rooms_of(f"{title} {d}"), image=src, loc0=_txt(city.group(1)) if city else "Kraków",
                         desc=d, _prop=_prop_of(blob), _trans=_trans_of(blob)))
    return [o for o in out if o["_prop"] and not re.search(r"kupię|poszukuj|szukam|zamieni", o["title"], re.I)]


# ───────────── portel.pl (Elbląg) — /ogloszenia/nieruchomosci/{lokale-mieszkalne,domy-mieszkalne,dzialki-grunty,lokale-i-budynki-uzytkowe}?strona=N ─────────────
_PT_SEG = {"mieszkanie": "lokale-mieszkalne", "dom": "domy-mieszkalne", "dzialka": "dzialki-grunty", "lokal": "lokale-i-budynki-uzytkowe"}


def url_portel(prop, trans, city, page):
    if trans != "sprzedaz": return None   # lista mieszana — „Sprzedam za…” / „Wynajmę za…” w karcie
    return f"https://www.portel.pl/ogloszenia/nieruchomosci/{_PT_SEG[prop]}" + (f"?strona={page}" if page > 1 else "")


def parse_portel(html: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r"<div id='o(\d+)' class='plat list'(.*?)(?=<div id='o\d+' class='plat list'|<div class='stopka|$)", html, re.S):
        oid, c = m.groups()
        u = re.search(r'href="(/ogloszenia/nieruchomosci/[^"]+/' + oid + ')"', c); h2 = re.search(r"<h2[^>]*>(.*?)</h2>", c, re.S)
        if not (u and h2): continue
        head = _txt(h2.group(1))   # „Lokale mieszkalne Sprzedam za 589 000 zł Ogł. nr 951041 z 3 grudnia”
        trans = "wynajem" if re.search(r"wynajm|do wynajęcia", head, re.I) else "sprzedaz" if re.search(r"sprzeda", head, re.I) else None
        price = re.search(r"za\s*([\d\s\xa0]+(?:[.,]\d+)?)\s*zł", head)
        img = re.search(r"<img class='imgcov' src='([^']+)' alt='([^']*)'", c)
        body = re.search(r"<div class='trcover'>(.*?)</div>\s*</div>", c, re.S)
        d = _txt(body.group(1)) if body else (_txt(img.group(2)) if img else "")
        title = re.sub(r"\s*\|.*$", "", d.split(" m²")[0])[:90] if d else head
        title = d[:90] if len(title) < 15 else title
        if re.search(r"kupię|poszukuj|szukam", title, re.I): continue
        out.append(_item(id=oid, url="https://www.portel.pl" + u.group(1), title=title, price=_money(price.group(1)) if price else None,
                         area=_area_of(d), rooms=_rooms_of(d), image=("https://www.portel.pl" + img.group(1)) if img and img.group(1).startswith("/") else None,
                         loc0="Elbląg", desc=d, _prop=_prop_of(title), _trans=trans or "sprzedaz"))
    return out


# ───────────── jelonka.com (Jelenia Góra) — /ogloszenia/?kategoria=nieruchomosci-{mieszkania,domy,dzialki-grunty,lokale}&page=N; cena tylko w detalu ─────────────
_JL_SEG = {"mieszkanie": "mieszkania", "dom": "domy", "dzialka": "dzialki-grunty", "lokal": "lokale"}


def url_jelonka(prop, trans, city, page):
    if trans != "sprzedaz" or prop != "mieszkanie": return None   # serwis ignoruje ?kategoria=… (zawsze ta sama lista mieszana) — jedna lista, rodzaj z tytułu
    return "https://jelonka.com/ogloszenia/?kategoria=nieruchomosci" + (f"&page={page}" if page > 1 else "")


def parse_jelonka(html: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r'<article class="classifieds-card([^"]*)">(.*?)</article>', html, re.S):
        cls, c = m.groups()
        u = re.search(r'href="(?:https://jelonka\.com)?(/ogloszenia/[a-z0-9-]+-(\d+)/)"', c); t = re.search(r"<h2>(.*?)</h2>", c, re.S)
        if not (u and t): continue
        cat = re.search(r'classifieds-card__list-category">([^<]+)<', c); desc = re.search(r'classifieds-card__list-description">(.*?)</p>', c, re.S)
        img = re.search(r'<img src="(https://[^"]+cloudfront[^"]+)"', c)
        title, d = _txt(t.group(1)), _txt(desc.group(1)) if desc else ""
        catx = _txt(cat.group(1)) if cat else ""
        if not re.search(r"nieruchom|mieszkan|dom|działk|lokal|sprzedam|wynaj", f"{catx} {title}", re.I): continue   # przypięte z innych kategorii
        if re.search(r"kupię|poszukuj|szukam|zamieni", f"{catx} {title}", re.I): continue
        loc = re.search(r"Lokalizacja:\s*(?:ul\.?\s*[^,]+,\s*)?([A-ZŁŚŻŹĆ][\wąęółśżźćń-]+(?: [A-ZŁŚŻŹĆ][\wąęółśżźćń-]+)?)", d)
        price = re.search(r"\b(\d{2,3}\s?\d{3}(?:\s?\d{3})?)\s*(?:zł|pln|$)", title + " " + d, re.I)
        if not price:   # cena tylko w detalu
            det = sp.fetch("https://jelonka.com" + u.group(1)) or ""
            pm = re.search(r'classifieds-detail__price">\s*([^<]+?)\s*<', det); lm_ = re.search(r'classifieds-detail__meta">\s*<span>([^<]+)</span>', det)
            price = pm; loc = loc or lm_
            if not img:
                im = re.search(r'(https://[^"]+cloudfront\.net/classifieds/listings/\d+/[^"]+)"', det); img = im
        blob = f"{catx} {title} {d}"
        out.append(_item(id=u.group(2), url="https://jelonka.com" + u.group(1), title=title, price=_money(price.group(1)) if price else None,
                         area=_area_of(f"{title} {d}"), rooms=_rooms_of(f"{title} {d}"), image=img.group(1) if img else None,
                         loc0=(_txt(loc.group(1)).strip() if loc else "Jelenia Góra"), desc=d, _prop=_prop_of(blob), _trans=_trans_of(blob) or "sprzedaz"))
    return [o for o in out if o["_prop"]]


LOCAL_PORTALS = {
    "lm": {"url": url_lm, "parse": parse_lm},
    "gieldaplocka": {"url": url_gieldaplocka, "parse": parse_gieldaplocka},
    "jaslo4u": {"url": url_jaslo4u, "parse": parse_jaslo4u},
    "krakowlokalnie": {"url": url_krakowlokalnie, "parse": parse_krakowlokalnie},
    "portel": {"url": url_portel, "parse": parse_portel},
    "jelonka": {"url": url_jelonka, "parse": parse_jelonka},
}
CFFI_HOSTS = ("lm.pl", "gieldaplocka.pl", "jaslo4u.pl", "krakowlokalnie.pl", "portel.pl", "jelonka.com")
NAMES = {"lm": "LM.pl", "gieldaplocka": "Giełda Płocka", "jaslo4u": "Jasło4u", "krakowlokalnie": "KrakówLokalnie", "portel": "portEl", "jelonka": "Jelonka"}


def register(scrape_portals_module) -> None:
    global sp
    sp = scrape_portals_module
    sp.PORTALS.update(LOCAL_PORTALS)
    sp.NATIONAL_LIST_PORTALS |= set(LOCAL_PORTALS)
    sp.PORTAL_CHAIN["domiporta"] += ["lm", "gieldaplocka", "jaslo4u"]
    sp.PORTAL_CHAIN["morizon"] += ["krakowlokalnie", "portel", "jelonka"]
