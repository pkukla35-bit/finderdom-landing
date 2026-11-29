"""
🌍 Foreign agencies — zagraniczne biura dodają oferty do /zagranica (28.11.2026). Rejestrowane z api/index.py przez register(app, ctx).

Konto biura: zwykły użytkownik (users) z polem foreign_agency = {company, country, website, phone, status: pending|approved|blocked}, lang="en",
account_type="personal" (bez NIP). Logowanie przez /api/auth/login. FREE_LIMIT=5 ofert (aktywne + oczekujące) za darmo; plan Stripe
"agency_abroad" (PLANS w index.py, 45 zł / 30 dni, tier=agency_abroad przez apply_payment) = bez limitu.
Oferty: kolekcja listings_foreign, source="agency", external_id="fa<ObjectId>", status pending|active|hidden|rejected.
Biuro pisze po angielsku → title/description = EN; title_pl/description_pl = tłumaczenie AI (przy zapisie). Publikacja po akceptacji admina.
Zdjęcia: kolekcja photos (data URL JPEG ≤ 1280 px) jak w wlasciciele.py, URL /api/photo/<id>.
"""
import base64
import io
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

FREE_LIMIT, MAX_PHOTOS = 5, 12          # 29.11: 5 ofert za darmo; plan agency_abroad (45 zł / 30 dni) = bez limitu
PLAN_TIER, PLAN_PRICE_PLN = "agency_abroad", 45
TYPES = ("mieszkanie", "dom", "dzialka", "lokal")
TYPE_EN = {"mieszkanie": "Apartment", "dom": "House / villa", "dzialka": "Land / plot", "lokal": "Commercial"}
TYPE_PL = {"mieszkanie": "Mieszkanie", "dom": "Dom", "dzialka": "Działka", "lokal": "Lokal"}
CURRENCIES = ("EUR", "USD", "GBP", "CHF", "AED", "TRY", "PLN")

# kod → (nazwa PL, nazwa EN, flaga). Cztery pierwsze = import automatyczny; reszta dostępna dla biur (zakładki na /zagranica pojawiają się same).
COUNTRIES: Dict[str, tuple] = {
    "ES": ("Hiszpania", "Spain", "🇪🇸"), "IT": ("Włochy", "Italy", "🇮🇹"), "US": ("USA", "USA", "🇺🇸"), "PT": ("Portugalia", "Portugal", "🇵🇹"),
    "GR": ("Grecja", "Greece", "🇬🇷"), "CY": ("Cypr", "Cyprus", "🇨🇾"), "HR": ("Chorwacja", "Croatia", "🇭🇷"), "TR": ("Turcja", "Turkey", "🇹🇷"),
    "AE": ("Dubaj / ZEA", "Dubai / UAE", "🇦🇪"), "FR": ("Francja", "France", "🇫🇷"), "DE": ("Niemcy", "Germany", "🇩🇪"), "AT": ("Austria", "Austria", "🇦🇹"),
    "CH": ("Szwajcaria", "Switzerland", "🇨🇭"), "GB": ("Wielka Brytania", "United Kingdom", "🇬🇧"), "IE": ("Irlandia", "Ireland", "🇮🇪"),
    "NL": ("Holandia", "Netherlands", "🇳🇱"), "BE": ("Belgia", "Belgium", "🇧🇪"), "CZ": ("Czechy", "Czechia", "🇨🇿"), "SK": ("Słowacja", "Slovakia", "🇸🇰"),
    "HU": ("Węgry", "Hungary", "🇭🇺"), "BG": ("Bułgaria", "Bulgaria", "🇧🇬"), "RO": ("Rumunia", "Romania", "🇷🇴"), "ME": ("Czarnogóra", "Montenegro", "🇲🇪"),
    "AL": ("Albania", "Albania", "🇦🇱"), "MT": ("Malta", "Malta", "🇲🇹"), "SE": ("Szwecja", "Sweden", "🇸🇪"), "NO": ("Norwegia", "Norway", "🇳🇴"),
    "DK": ("Dania", "Denmark", "🇩🇰"), "FI": ("Finlandia", "Finland", "🇫🇮"), "LT": ("Litwa", "Lithuania", "🇱🇹"), "LV": ("Łotwa", "Latvia", "🇱🇻"),
    "EE": ("Estonia", "Estonia", "🇪🇪"), "GE": ("Gruzja", "Georgia", "🇬🇪"), "TH": ("Tajlandia", "Thailand", "🇹🇭"), "ID": ("Indonezja (Bali)", "Indonesia (Bali)", "🇮🇩"),
    "MX": ("Meksyk", "Mexico", "🇲🇽"), "CA": ("Kanada", "Canada", "🇨🇦"), "BR": ("Brazylia", "Brazil", "🇧🇷"), "DO": ("Dominikana", "Dominican Republic", "🇩🇴"),
    "EG": ("Egipt", "Egypt", "🇪🇬"), "MA": ("Maroko", "Morocco", "🇲🇦"), "ZA": ("RPA", "South Africa", "🇿🇦"), "AU": ("Australia", "Australia", "🇦🇺"),
    "NZ": ("Nowa Zelandia", "New Zealand", "🇳🇿"), "PL": ("Polska", "Poland", "🇵🇱"),
}


class AgencyRegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=72)
    company: str = Field(min_length=2, max_length=120)
    country: str = Field(min_length=2, max_length=2)
    phone: str = Field(min_length=6, max_length=30)
    website: Optional[str] = Field(default=None, max_length=200)
    contact_name: Optional[str] = Field(default=None, max_length=80)


class AgencyListingIn(BaseModel):
    transaction: str = "sprzedaz"
    type: str = Field(min_length=3, max_length=12)
    title: str = Field(min_length=5, max_length=140)
    description: str = Field(default="", max_length=5000)
    price: float = Field(gt=0, lt=1_000_000_000)
    currency: str = "EUR"
    country: str = Field(min_length=2, max_length=2)
    city: str = Field(min_length=2, max_length=80)
    region: Optional[str] = Field(default=None, max_length=80)
    area_m2: Optional[float] = Field(default=None, gt=0, lt=1_000_000)
    plot_area_m2: Optional[float] = Field(default=None, gt=0, lt=100_000_000)
    rooms: Optional[int] = Field(default=None, ge=0, le=40)
    bedrooms: Optional[int] = Field(default=None, ge=0, le=30)
    bathrooms: Optional[int] = Field(default=None, ge=0, le=20)
    build_year: Optional[int] = Field(default=None, ge=1500, le=2035)
    url: Optional[str] = Field(default=None, max_length=300)   # link do oferty na stronie biura (opcjonalnie)


class PhotoIn(BaseModel):
    data_url: str


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def register(app, ctx: Dict[str, Any]) -> None:
    database, current_user, send_email, mail_layout = ctx["database"], ctx["current_user"], ctx["send_email"], ctx["mail_layout"]
    ADMIN_EMAILS, DOMAIN, logger, escape, httpx = ctx["ADMIN_EMAILS"], ctx["MAIL_PUBLIC_DOMAIN"], ctx["logger"], ctx["escape"], ctx["httpx"]
    require_admin, token_for, public_user, users_collection, clean_email, bcrypt = (
        ctx["require_admin"], ctx["token_for"], ctx["public_user"], ctx["users_collection"], ctx["clean_email"], ctx["bcrypt"])
    translate = ctx["translate"]   # async (text, target) -> Optional[str]
    effective_tier_async = ctx["effective_tier_async"]

    async def _limit(user: dict) -> Optional[int]:
        """None = bez limitu (opłacony plan agency_abroad), inaczej FREE_LIMIT."""
        return None if (await effective_tier_async(user)) == PLAN_TIER else FREE_LIMIT

    def _now():
        return datetime.now(timezone.utc)

    # ───────────────────────── kursy walut (NBP, cache 12 h w settings) ─────────────────────────
    async def _rates() -> Dict[str, float]:
        db = database()
        doc = await db.settings.find_one({"_id": "fx_rates"})
        at = (doc or {}).get("at")
        if isinstance(at, datetime) and at.tzinfo is None: at = at.replace(tzinfo=timezone.utc)   # Mongo oddaje naive UTC
        if doc and isinstance(at, datetime) and (_now() - at).total_seconds() < 12 * 3600:
            return doc["rates"]
        rates: Dict[str, float] = {"PLN": 1.0}
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                r = await client.get("https://api.nbp.pl/api/exchangerates/tables/a/?format=json")
                for row in r.json()[0]["rates"]:
                    rates[row["code"]] = float(row["mid"])
        except Exception as e:
            logger.warning("nbp rates: %s", str(e)[:100])
            rates.update((doc or {}).get("rates") or {"EUR": 4.3, "USD": 3.7, "GBP": 5.0, "CHF": 4.6, "AED": 1.0, "TRY": 0.09})
        await db.settings.update_one({"_id": "fx_rates"}, {"$set": {"rates": rates, "at": _now()}}, upsert=True)
        return rates

    # ───────────────────────── zdjęcia (jak wlasciciele.py) ─────────────────────────
    def _process_photo(data_url: str) -> str:
        from PIL import Image, ImageOps
        m = re.match(r"^data:image/(png|jpeg|jpg|webp|heic|heif);base64,(.+)$", data_url.strip(), re.S)
        if not m:
            raise HTTPException(400, "Photo must be JPG, PNG or WEBP")
        try:
            raw = base64.b64decode(m.group(2), validate=True)
        except Exception:
            raise HTTPException(400, "Could not read the photo")
        if len(raw) > 6_000_000:
            raise HTTPException(400, "Photo too large — max 6 MB")
        try:
            im = Image.open(io.BytesIO(raw)); im.load(); im = ImageOps.exif_transpose(im)
        except Exception:
            raise HTTPException(400, "File is not a valid image")
        im = im.convert("RGB"); im.thumbnail((1280, 1280))
        out = io.BytesIO(); im.save(out, format="JPEG", quality=82, optimize=True, progressive=True)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()

    # ───────────────────────── konto biura ─────────────────────────
    def _agency(user: dict) -> dict:
        fa = user.get("foreign_agency")
        if not fa:
            raise HTTPException(403, "This account is not a foreign agency account")
        if fa.get("status") == "blocked":
            raise HTTPException(403, "Agency account is blocked")
        return fa

    @app.post("/api/zagranica/agency/register", status_code=201)
    async def agency_register(body: AgencyRegisterIn):
        email = clean_email(body.email)
        country = body.country.upper()
        if country not in COUNTRIES:
            raise HTTPException(400, "Unknown country code")
        users = await users_collection()
        if await users.find_one({"email": email}, {"_id": 1}):
            raise HTTPException(409, "This e-mail is already registered — please log in")
        if len(body.password.encode("utf-8")) > 72:
            raise HTTPException(400, "Password too long (max 72 bytes)")
        now = _now()
        user = {
            "email": email, "password_hash": bcrypt.hashpw(body.password.encode("utf-8"), bcrypt.gensalt()).decode(),
            "account_type": "personal", "nip": None, "company_name": body.company.strip(), "tier": "free", "expires_at": None,
            "is_trial": False, "trial_started_at": None, "trial_ends_at": None, "subscription_status": "active", "payment_customer_id": None,
            "lang": "en",
            "foreign_agency": {"company": body.company.strip(), "country": country, "phone": body.phone.strip(), "website": (body.website or "").strip() or None,
                               "contact_name": (body.contact_name or "").strip() or None, "status": "pending", "created_at": now},
            "created_at": now, "updated_at": now,
        }
        try:
            res = await users.insert_one(user)
        except Exception as exc:
            if "duplicate key" in str(exc).lower():
                raise HTTPException(409, "This e-mail is already registered — please log in")
            raise
        user["_id"] = res.inserted_id
        try:
            await send_email(to=email, subject="Welcome to FinderDom.pl — your agency account",
                             html=mail_layout("Welcome to FinderDom.pl", f"Hi {escape(body.company)}, your agency account is ready. You can add up to {FREE_LIMIT} listings free of charge; unlimited listings cost PLN {PLAN_PRICE_PLN} / month.",
                                              ["Add listings in English — we translate them into Polish automatically", "Each listing is reviewed by our team before it goes live (usually within 24 h)",
                                               "Polish buyers see your listings at finderdom.pl/zagranica with prices in PLN"], "Add your first listing", f"{DOMAIN}/en/agency"))
            for adm in ADMIN_EMAILS:
                await send_email(to=adm, subject=f"🌍 Nowe biuro zagraniczne: {body.company} ({COUNTRIES[country][0]})",
                                 html=mail_layout("Nowe biuro zagraniczne", f"{escape(body.company)} — {COUNTRIES[country][2]} {COUNTRIES[country][0]}, {escape(email)}, tel. {escape(body.phone)}.",
                                                  [f"Strona: {escape(body.website or '—')}", f"Osoba: {escape(body.contact_name or '—')}"], "Panel admina → Nowości", f"{DOMAIN}/admin"))
        except Exception as e:
            logger.warning("agency register mail: %s", str(e)[:120])
        return {"token": token_for(user), "user": public_user(user), "agency": _pub_agency(user)}

    def _pub_agency(user: dict) -> dict:
        fa = dict(user.get("foreign_agency") or {})
        if isinstance(fa.get("created_at"), datetime): fa["created_at"] = _iso(fa["created_at"])
        c = COUNTRIES.get(fa.get("country") or "", ("", "", ""))
        fa["country_name_en"], fa["country_flag"] = c[1], c[2]
        return fa

    @app.get("/api/zagranica/agency/me")
    async def agency_me(user: dict = Depends(current_user)):
        fa = user.get("foreign_agency")
        if not fa:
            return {"agency": None}
        db = database(); uid = str(user["_id"])
        counts = {s: await db.listings_foreign.count_documents({"source": "agency", "owner_id": uid, "status": s}) for s in ("pending", "active", "hidden", "rejected")}
        lim = await _limit(user)
        exp = user.get("expires_at")
        return {"agency": _pub_agency(user), "counts": counts, "limit": lim, "free_limit": FREE_LIMIT, "email": user.get("email"),
                "plan": {"tier": PLAN_TIER, "active": lim is None, "price_pln": PLAN_PRICE_PLN, "expires_at": _iso(exp) if isinstance(exp, datetime) and lim is None else None},
                "countries": [{"code": k, "name_en": v[1], "name_pl": v[0], "flag": v[2]} for k, v in COUNTRIES.items()], "currencies": list(CURRENCIES)}

    @app.get("/api/zagranica/countries")
    async def countries_list():
        return {"countries": [{"code": k, "name_pl": v[0], "name_en": v[1], "flag": v[2]} for k, v in COUNTRIES.items()], "currencies": list(CURRENCIES)}

    # ───────────────────────── oferty biura ─────────────────────────
    def _public(doc: dict) -> dict:
        doc = dict(doc); doc.pop("_id", None); doc.pop("owner_id", None)
        for k in ("updated_at", "approved_at", "created_at"):
            if isinstance(doc.get(k), datetime): doc[k] = _iso(doc[k])
        return doc

    async def _mine(user: dict, ext_id: str) -> dict:
        doc = await database().listings_foreign.find_one({"external_id": ext_id, "source": "agency", "owner_id": str(user["_id"]), "status": {"$ne": "deleted"}})
        if not doc:
            raise HTTPException(404, "Listing not found")
        return doc

    async def _build(body: AgencyListingIn, user: dict, fa: dict) -> dict:
        t = body.type if body.type in TYPES else "mieszkanie"
        trans = "wynajem" if body.transaction == "wynajem" else "sprzedaz"
        country = body.country.upper()
        if country not in COUNTRIES:
            raise HTTPException(400, "Unknown country code")
        cur = body.currency.upper() if body.currency.upper() in CURRENCIES else "EUR"
        rates = await _rates()
        rate = rates.get(cur) or 1.0
        pln = round(body.price * rate)
        price_eur = round(pln / rates["EUR"]) if rates.get("EUR") else None
        price_usd = round(pln / rates["USD"]) if rates.get("USD") else None
        c = COUNTRIES[country]
        city = body.city.strip()
        title_pl = await translate(body.title.strip(), "pl") or body.title.strip()
        desc = body.description.strip()[:5000]
        desc_pl = (await translate(desc, "pl") or desc) if desc else ""
        return {
            "source": "agency", "status": "pending", "type": t, "transaction_type": trans, "country": country, "country_name": c[0], "country_name_en": c[1], "country_flag": c[2],
            "city": city, "region": (body.region or "").strip() or None, "location": ", ".join(x for x in [city, (body.region or "").strip(), c[0]] if x),
            "title": body.title.strip(), "title_pl": title_pl, "description": desc, "description_pl": desc_pl, "description_en": desc, "lang_orig": "en",
            "price": pln, "price_orig": float(body.price), "currency_orig": cur, "price_eur": price_eur, "price_usd": price_usd,
            "area_m2": body.area_m2, "plot_area_m2": body.plot_area_m2, "price_pm2": round(pln / body.area_m2) if body.area_m2 else None,
            "rooms": body.rooms, "bedrooms": body.bedrooms, "bathrooms": body.bathrooms, "build_year": body.build_year,
            "seller_type": "posrednik", "agency_name": fa.get("company"), "agency_phone": fa.get("phone"), "agency_email": user.get("email"),
            "agency_website": fa.get("website"), "agency_url": (body.url or "").strip() or None, "updated_at": _now(),
        }

    @app.post("/api/zagranica/agency/listings", status_code=201)
    async def agency_create(body: AgencyListingIn, user: dict = Depends(current_user)):
        fa = _agency(user); db = database(); uid = str(user["_id"])
        lim = await _limit(user)
        if lim is not None and await db.listings_foreign.count_documents({"source": "agency", "owner_id": uid, "status": {"$in": ["pending", "active"]}}) >= lim:
            raise HTTPException(402, f"Free plan allows {lim} active listings. Upgrade to unlimited listings for PLN {PLAN_PRICE_PLN} / month.")
        oid = ObjectId(); now = _now()
        doc = {**await _build(body, user, fa), "_id": oid, "external_id": f"fa{oid}", "owner_id": uid, "image": None, "images": [], "has_image": False,
               "added_at": _iso(now), "posted_at": _iso(now), "created_at": now}
        doc["url"] = f"{DOMAIN}/en/property?id=fa{oid}"
        await db.listings_foreign.insert_one(doc)
        try:
            for adm in ADMIN_EMAILS:
                await send_email(to=adm, subject=f"🌍 Oferta zagraniczna do akceptacji: {doc['title_pl'][:60]}",
                                 html=mail_layout("Nowa oferta biura zagranicznego", f"{escape(fa.get('company') or '')} ({doc['country_flag']} {doc['country_name']}) dodało ofertę: {escape(doc['title_pl'])} — {doc['price']:,} zł.".replace(",", " "),
                                                  [f"{escape(doc['location'])}", f"{TYPE_PL[t]} · {'wynajem' if doc['transaction_type']=='wynajem' else 'sprzedaż'}" if (t := doc['type']) else ""], "Akceptuj w panelu", f"{DOMAIN}/admin"))
        except Exception as e:
            logger.warning("agency listing mail: %s", str(e)[:120])
        return {"ok": True, "listing": _public(doc)}

    @app.get("/api/zagranica/agency/listings")
    async def agency_list(user: dict = Depends(current_user)):
        _agency(user)
        cur = database().listings_foreign.find({"source": "agency", "owner_id": str(user["_id"]), "status": {"$ne": "deleted"}}).sort("updated_at", -1)
        return {"items": [_public(d) async for d in cur]}

    @app.patch("/api/zagranica/agency/listings/{ext_id}")
    async def agency_update(ext_id: str, body: AgencyListingIn, user: dict = Depends(current_user)):
        fa = _agency(user); doc = await _mine(user, ext_id)
        upd = await _build(body, user, fa)
        upd["status"] = "pending" if doc.get("status") in ("active", "pending", "rejected") else doc.get("status")   # każda zmiana treści → ponowna akceptacja
        upd["url"] = doc.get("url")
        await database().listings_foreign.update_one({"_id": doc["_id"]}, {"$set": upd})
        return {"ok": True, "status": upd["status"]}

    @app.post("/api/zagranica/agency/listings/{ext_id}/status")
    async def agency_status(ext_id: str, action: str, user: dict = Depends(current_user)):
        """action: hide | show | delete"""
        _agency(user); doc = await _mine(user, ext_id); db = database()
        if action == "delete":   # soft delete — rekord i zdjęcia zostają (status=deleted), znika z list biura i z /zagranica
            await db.listings_foreign.update_one({"_id": doc["_id"]}, {"$set": {"status": "deleted", "updated_at": _now()}})
            return {"ok": True}
        if action == "hide":
            await db.listings_foreign.update_one({"_id": doc["_id"]}, {"$set": {"status": "hidden", "updated_at": _now()}})
            return {"ok": True, "status": "hidden"}
        if action == "show":
            lim = await _limit(user)
            if lim is not None and await db.listings_foreign.count_documents({"source": "agency", "owner_id": str(user["_id"]), "status": {"$in": ["pending", "active"]}}) >= lim:
                raise HTTPException(402, f"Free plan allows {lim} active listings. Upgrade to unlimited listings for PLN {PLAN_PRICE_PLN} / month.")
            st = "active" if doc.get("approved_at") else "pending"
            await db.listings_foreign.update_one({"_id": doc["_id"]}, {"$set": {"status": st, "updated_at": _now()}})
            return {"ok": True, "status": st}
        raise HTTPException(400, "Unknown action")

    @app.post("/api/zagranica/agency/listings/{ext_id}/photo", status_code=201)
    async def agency_photo(ext_id: str, body: PhotoIn, user: dict = Depends(current_user)):
        _agency(user); doc = await _mine(user, ext_id)
        if len(doc.get("images") or []) >= MAX_PHOTOS:
            raise HTTPException(400, f"Maximum {MAX_PHOTOS} photos")
        data = _process_photo(body.data_url)
        res = await database().photos.insert_one({"owner_id": str(user["_id"]), "listing_id": str(doc["_id"]), "data": data, "created_at": _now()})
        url = f"/api/photo/{res.inserted_id}"
        imgs = (doc.get("images") or []) + [url]
        await database().listings_foreign.update_one({"_id": doc["_id"]}, {"$set": {"images": imgs, "image": imgs[0], "has_image": True, "updated_at": _now()}})
        return {"ok": True, "url": url, "images": imgs}

    @app.delete("/api/zagranica/agency/listings/{ext_id}/photo")
    async def agency_photo_del(ext_id: str, url: str, user: dict = Depends(current_user)):
        _agency(user); doc = await _mine(user, ext_id)
        imgs = [u for u in (doc.get("images") or []) if u != url]
        try:
            await database().photos.delete_one({"_id": ObjectId(url.rsplit("/", 1)[-1]), "listing_id": str(doc["_id"])})
        except Exception:
            pass
        await database().listings_foreign.update_one({"_id": doc["_id"]}, {"$set": {"images": imgs, "image": imgs[0] if imgs else None, "has_image": bool(imgs)}})
        return {"ok": True, "images": imgs}

    # ───────────────────────── admin ─────────────────────────
    @app.get("/api/admin/zagranica/agencies")
    async def admin_agencies(_: dict = Depends(require_admin)):
        db = database(); users = await users_collection()
        ags = []
        async for u in users.find({"foreign_agency": {"$exists": True}}, {"email": 1, "foreign_agency": 1, "created_at": 1}).sort("created_at", -1).limit(100):
            uid = str(u["_id"])
            ags.append({"id": uid, "email": u.get("email"), **_pub_agency(u),
                        "listings": await db.listings_foreign.count_documents({"source": "agency", "owner_id": uid, "status": {"$in": ["pending", "active"]}})})
        items = []
        async for d in db.listings_foreign.find({"source": "agency", "status": {"$ne": "deleted"}}).sort("updated_at", -1).limit(150):
            p = _public(d); p["photos"] = len(d.get("images") or []); p["owner_id"] = d.get("owner_id"); items.append(p)
        return {"agencies": ags, "listings": items,
                "pending": await db.listings_foreign.count_documents({"source": "agency", "status": "pending"}),
                "active": await db.listings_foreign.count_documents({"source": "agency", "status": "active"})}

    @app.post("/api/admin/zagranica/listing/{ext_id}/{action}")
    async def admin_listing_action(ext_id: str, action: str, _: dict = Depends(require_admin)):
        """action: approve | reject | hide"""
        db = database(); doc = await db.listings_foreign.find_one({"external_id": ext_id, "source": "agency"})
        if not doc:
            raise HTTPException(404, "Listing not found")
        now = _now()
        if action == "approve":
            await db.listings_foreign.update_one({"_id": doc["_id"]}, {"$set": {"status": "active", "approved_at": now, "updated_at": now, "added_at": _iso(now)}, "$unset": {"is_stale": ""}})
            await (await users_collection()).update_one({"_id": ObjectId(doc["owner_id"]), "foreign_agency.status": "pending"}, {"$set": {"foreign_agency.status": "approved"}})
            subj, intro = "Your listing is live on FinderDom.pl", f"„{escape(doc['title'])}” has been approved and is now visible to Polish buyers."
        elif action == "reject":
            await db.listings_foreign.update_one({"_id": doc["_id"]}, {"$set": {"status": "rejected", "updated_at": now}})
            subj, intro = "Your listing needs changes", f"„{escape(doc['title'])}” was not approved. Please check the photos, price and description and edit the listing — it will be reviewed again."
        elif action == "hide":
            await db.listings_foreign.update_one({"_id": doc["_id"]}, {"$set": {"status": "hidden", "updated_at": now}})
            return {"ok": True}
        else:
            raise HTTPException(400, "Unknown action")
        try:
            if doc.get("agency_email"):
                await send_email(to=doc["agency_email"], subject=subj, html=mail_layout(subj, intro, [f"{escape(doc.get('location') or '')}", f"{doc.get('price_orig'):,.0f} {doc.get('currency_orig')}"], "Open my listings", f"{DOMAIN}/en/agency"))
        except Exception as e:
            logger.warning("agency approve mail: %s", str(e)[:120])
        return {"ok": True, "status": action}

    @app.post("/api/admin/zagranica/agency/{uid}/{action}")
    async def admin_agency_action(uid: str, action: str, _: dict = Depends(require_admin)):
        """action: approve | block"""
        if action not in ("approve", "block"):
            raise HTTPException(400, "Unknown action")
        st = "approved" if action == "approve" else "blocked"
        r = await (await users_collection()).update_one({"_id": ObjectId(uid), "foreign_agency": {"$exists": True}}, {"$set": {"foreign_agency.status": st}})
        if not r.matched_count:
            raise HTTPException(404, "Agency not found")
        if st == "blocked":
            await database().listings_foreign.update_many({"source": "agency", "owner_id": uid}, {"$set": {"status": "hidden"}})
        return {"ok": True, "status": st}
