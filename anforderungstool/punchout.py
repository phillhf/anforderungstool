"""Punchout-Kataloge: Einkaufen im Shop eines Lieferanten, Warenkorb kommt als Anforderung zurück.

Unterstützt werden die beiden üblichen Standards:

OCI (Open Catalog Interface, SAP) – in Deutschland am verbreitetsten
  1. Der Browser schickt ein Formular an die Shop-Adresse: USERNAME, PASSWORD, HOOK_URL, ~OkCode=ADDI, ~TARGET=_top
     sowie frei einstellbare Zusatzfelder.
  2. Nach dem Einkauf schickt der Shop den Warenkorb per Formular an HOOK_URL:
     NEW_ITEM-DESCRIPTION[n], NEW_ITEM-QUANTITY[n], NEW_ITEM-UNIT[n], NEW_ITEM-PRICE[n], NEW_ITEM-PRICEUNIT[n],
     NEW_ITEM-CURRENCY[n], NEW_ITEM-VENDORMAT[n] …

cXML
  1. Das Tool schickt einen PunchOutSetupRequest (XML) an den Shop und bekommt die Adresse der Startseite zurück,
     auf die der Browser weitergeleitet wird.
  2. Der Shop schickt eine PunchOutOrderMessage an BrowserFormPost (Formularfeld cxml-urlencoded oder cxml-base64).

Die Rücksprung-Adresse enthält ein einmaliges Zeichen (Token). Darüber wird der Warenkorb der richtigen Person und
Anforderung zugeordnet – das Sitzungs-Cookie kommt bei einem Formular von einer fremden Seite nicht mit.
Aus dem Warenkorb wird ein Entwurf (bzw. ein bestehender Entwurf bekommt den neuen Warenkorb). Die Preise aus dem
Shop bleiben fest; danach läuft die normale Genehmigungskette des Katalogs.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import secrets
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import parse_qsl

from .ablauf import BEARBEITBAR, AblaufFehler, benutzer

PROTOKOLLE = ("oci", "cxml")
GUELTIG_STUNDEN = 4
MAX_ARTIKEL = 500
STANDARD = {
    "protokoll": "oci", "url": "", "methode": "post", "benutzer": "", "passwort": "", "parameter": "",
    # cXML
    "from_domain": "NetworkID", "from_identity": "", "to_domain": "NetworkID", "to_identity": "",
    "sender_domain": "NetworkID", "sender_identity": "", "shared_secret": "",
}


class PunchoutFehler(Exception):
    def __init__(self, code: str, **extra):
        super().__init__(code)
        self.code = code
        self.extra = extra


# --------------------------------------------------------------------------- Einstellungen am Katalog
def konfiguration(katalog: dict) -> dict:
    try:
        roh = json.loads(katalog.get("punchout") or "{}")
    except ValueError:
        roh = {}
    return {**STANDARD, **{k: v for k, v in roh.items() if k in STANDARD}}


def fuer_anzeige(cfg: dict) -> dict:
    """Ohne Passwort und Shared Secret – nur, ob sie gesetzt sind."""
    d = {k: v for k, v in cfg.items() if k not in ("passwort", "shared_secret")}
    d["passwort_gesetzt"] = bool(cfg["passwort"])
    d["secret_gesetzt"] = bool(cfg["shared_secret"])
    return d


def zusatzfelder(cfg: dict) -> dict[str, str]:
    """„name=wert“ je Zeile (z. B. Kundennummer oder Sprache, wie vom Lieferanten vorgegeben)."""
    felder = {}
    for zeile in (cfg.get("parameter") or "").splitlines():
        if "=" in zeile:
            k, v = zeile.split("=", 1)
            if k.strip():
                felder[k.strip()] = v.strip()
    return felder


# --------------------------------------------------------------------------- Sitzungen (einmalige Rücksprung-Adresse)
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sitzung_anlegen(db, benutzer_id: int, katalog_id: int, anforderung_id: int | None) -> str:
    db.ausfuehren("DELETE FROM punchout_sitzungen WHERE erstellt < datetime('now', ?)", (f"-{GUELTIG_STUNDEN} hours",))
    token = secrets.token_urlsafe(32)
    db.ausfuehren("INSERT INTO punchout_sitzungen (token_hash, benutzer_id, katalog_id, anforderung_id) VALUES (?, ?, ?, ?)",
                  (_hash(token), benutzer_id, katalog_id, anforderung_id))
    return token


def sitzung_einloesen(db, token: str) -> dict:
    """Gilt genau einmal und nur wenige Stunden."""
    with db.transaktion():
        s = db.eins(f"""SELECT * FROM punchout_sitzungen WHERE token_hash = ?
                         AND erstellt >= datetime('now', '-{GUELTIG_STUNDEN} hours')""", (_hash(token or ""),))
        db.ausfuehren("DELETE FROM punchout_sitzungen WHERE token_hash = ?", (_hash(token or ""),))
    if s is None:
        raise PunchoutFehler("punchout_sitzung_ungueltig")
    return s


# --------------------------------------------------------------------------- Start
def oci_felder(cfg: dict, hook_url: str) -> dict[str, str]:
    return {"USERNAME": cfg["benutzer"], "PASSWORD": cfg["passwort"], "HOOK_URL": hook_url,
            "~OkCode": "ADDI", "~TARGET": "_top", "~CALLER": "CTLG", "returntarget": "_top", **zusatzfelder(cfg)}


def weiterleitung_html(ziel: str, felder: dict[str, str], methode: str = "post", titel: str = "") -> str:
    """Seite, die sich sofort selbst an den Shop schickt (mit Knopf, falls JavaScript aus ist)."""
    eingaben = "\n".join(f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">' for k, v in felder.items())
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>{html.escape(titel or 'Weiter zum Shop')}</title>
<style>body{{font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:90vh;color:#1d2430}}</style></head>
<body><form id="f" method="{'get' if methode == 'get' else 'post'}" action="{html.escape(ziel)}">{eingaben}
<p>Weiter zum Shop {html.escape(titel)} …</p><noscript><button type="submit">Weiter</button></noscript></form>
<script>document.getElementById("f").submit();</script></body></html>"""


def cxml_setup_request(cfg: dict, hook_url: str, buyer_cookie: str, person: dict) -> str:
    zeit = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = f"{zeit}.{secrets.randbelow(10**9)}@anforderungstool"
    e = html.escape
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE cXML SYSTEM "http://xml.cxml.org/schemas/cXML/1.2.014/cXML.dtd">
<cXML payloadID="{e(payload)}" timestamp="{zeit}" xml:lang="de-DE">
  <Header>
    <From><Credential domain="{e(cfg['from_domain'])}"><Identity>{e(cfg['from_identity'])}</Identity></Credential></From>
    <To><Credential domain="{e(cfg['to_domain'])}"><Identity>{e(cfg['to_identity'])}</Identity></Credential></To>
    <Sender><Credential domain="{e(cfg['sender_domain'])}"><Identity>{e(cfg['sender_identity'] or cfg['from_identity'])}</Identity>
      <SharedSecret>{e(cfg['shared_secret'])}</SharedSecret></Credential><UserAgent>Anforderungstool</UserAgent></Sender>
  </Header>
  <Request>
    <PunchOutSetupRequest operation="create">
      <BuyerCookie>{e(buyer_cookie)}</BuyerCookie>
      <Extrinsic name="UserEmail">{e(person.get('email') or '')}</Extrinsic>
      <Extrinsic name="UniqueName">{e(person.get('benutzername') or '')}</Extrinsic>
      <BrowserFormPost><URL>{e(hook_url)}</URL></BrowserFormPost>
    </PunchOutSetupRequest>
  </Request>
</cXML>"""


def _http_post(url: str, daten: bytes) -> bytes:
    req = urllib.request.Request(url, data=daten, headers={"Content-Type": "text/xml; charset=utf-8", "User-Agent": "Anforderungstool"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(2_000_000)


def cxml_startseite(cfg: dict, hook_url: str, buyer_cookie: str, person: dict, senden=None) -> str:
    """Schickt den Setup-Request an den Shop und liefert die Adresse der Startseite."""
    try:
        antwort = (senden or _http_post)(cfg["url"], cxml_setup_request(cfg, hook_url, buyer_cookie, person).encode("utf-8"))
    except Exception as ex:
        raise PunchoutFehler("punchout_shop_fehler", text=str(ex)[:200])
    try:
        wurzel = ET.fromstring(_ohne_doctype(antwort))
    except ET.ParseError:
        raise PunchoutFehler("punchout_shop_fehler", text="keine gültige cXML-Antwort")
    status = wurzel.find(".//Status")
    if status is not None and status.get("code", "200") not in ("200", "201"):
        raise PunchoutFehler("punchout_shop_fehler", text=f"{status.get('code')} {status.get('text', '')}".strip())
    url = wurzel.findtext(".//StartPage/URL")
    if not url or not re.match(r"^https?://", url.strip()):
        raise PunchoutFehler("punchout_shop_fehler", text="keine Startseite in der Antwort")
    return url.strip()


def _ohne_doctype(daten: bytes | str) -> bytes:
    """DOCTYPE entfernen – externe Definitionen werden ohnehin nicht geladen."""
    if isinstance(daten, str):
        daten = daten.encode("utf-8")
    return re.sub(rb"<!DOCTYPE[^>\[]*(\[[^\]]*\])?>", b"", daten, count=1)


# --------------------------------------------------------------------------- Rückgabe des Warenkorbs
def _zahl(text: str | None) -> float:
    """„1.234,50“, „1234.50“, „1,5“ → float"""
    t = (text or "").strip().replace(" ", "")
    if not t:
        return 0.0
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    else:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return 0.0


def formular_lesen(body: bytes, content_type: str, query: str = "") -> dict[str, str]:
    """Formularfelder aus dem Body (urlencoded) oder der Adresse; Zeichensatz UTF-8 oder ISO-8859-1."""
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    kodierung = m.group(1) if m else "utf-8"
    felder = {}
    for quelle in (query, body):
        if not quelle:
            continue
        if isinstance(quelle, bytes):
            try:
                text = quelle.decode(kodierung)
            except (UnicodeDecodeError, LookupError):
                text = quelle.decode("latin-1")
        else:
            text = quelle
        felder.update(parse_qsl(text, keep_blank_values=True, encoding=kodierung if kodierung.lower() != "utf-8" else "utf-8",
                                errors="replace"))
    return felder


def oci_auswerten(felder: dict[str, str]) -> list[dict]:
    """NEW_ITEM-…[n] → Artikel. Preis je PRICEUNIT Einheiten wird auf den Preis je Einheit umgerechnet."""
    nummern = sorted({int(m.group(1)) for k in felder if (m := re.match(r"^NEW_ITEM-[A-Z_]+\[(\d+)\]$", k, re.I))})
    artikel = []
    for n in nummern[:MAX_ARTIKEL]:
        def f(name: str) -> str:
            return (felder.get(f"NEW_ITEM-{name}[{n}]") or felder.get(f"new_item-{name.lower()}[{n}]") or "").strip()

        name = f("DESCRIPTION")
        menge = _zahl(f("QUANTITY"))
        if not name or menge <= 0:
            continue
        preiseinheit = _zahl(f("PRICEUNIT")) or 1
        artikel.append({
            "name": name[:200], "menge": menge, "einheit": (f("UNIT") or "Stück")[:40],
            "preis": round(_zahl(f("PRICE")) / preiseinheit, 4), "waehrung": f("CURRENCY").upper() or "EUR",
            "artikelnummer": (f("VENDORMAT") or f("MATNR") or f("EXT_PRODUCT_ID"))[:60],
        })
    return artikel


def cxml_auswerten(felder: dict[str, str], roh: bytes = b"") -> list[dict]:
    """PunchOutOrderMessage aus cxml-urlencoded / cxml-base64 oder direkt aus dem Body."""
    xml_text = None
    for k, v in felder.items():
        if k.lower() == "cxml-urlencoded":
            xml_text = v.encode("utf-8")
        elif k.lower() == "cxml-base64":
            try:
                xml_text = base64.b64decode(v)
            except ValueError:
                raise PunchoutFehler("punchout_warenkorb_ungueltig")
    if xml_text is None and roh.lstrip().startswith(b"<"):
        xml_text = roh
    if not xml_text:
        raise PunchoutFehler("punchout_warenkorb_ungueltig")
    try:
        wurzel = ET.fromstring(_ohne_doctype(xml_text))
    except ET.ParseError:
        raise PunchoutFehler("punchout_warenkorb_ungueltig")
    artikel = []
    for item in wurzel.iter("ItemIn"):
        menge = _zahl(item.get("quantity"))
        detail = item.find("ItemDetail")
        if detail is None or menge <= 0:
            continue
        geld = detail.find("UnitPrice/Money")
        name = " ".join((detail.findtext("Description") or "").split())
        if not name:
            continue
        artikel.append({
            "name": name[:200], "menge": menge, "einheit": (detail.findtext("UnitOfMeasure") or "Stück").strip()[:40],
            "preis": round(_zahl(geld.text if geld is not None else "0"), 4),
            "waehrung": (geld.get("currency") if geld is not None else "EUR") or "EUR",
            "artikelnummer": (item.findtext("ItemID/SupplierPartID") or "").strip()[:60],
        })
        if len(artikel) >= MAX_ARTIKEL:
            break
    return artikel


def warenkorb_lesen(felder: dict[str, str], roh: bytes = b"") -> list[dict]:
    if any(k.lower() in ("cxml-urlencoded", "cxml-base64") for k in felder) or (not felder and roh.lstrip().startswith(b"<")):
        artikel = cxml_auswerten(felder, roh)
    else:
        artikel = oci_auswerten(felder)
    if not artikel:
        raise PunchoutFehler("punchout_warenkorb_leer")
    fremd = {a["waehrung"] for a in artikel} - {"EUR"}
    if fremd:
        raise PunchoutFehler("punchout_waehrung", waehrung=", ".join(sorted(fremd)))
    return artikel


def warenkorb_uebernehmen(db, sitzung: dict, artikel: list[dict]) -> int:
    """Legt einen Entwurf an bzw. ersetzt die Positionen des Entwurfs, aus dem der Einkauf gestartet wurde."""
    person = benutzer(db, sitzung["benutzer_id"])
    if person is None or not person["aktiv"]:
        raise PunchoutFehler("punchout_sitzung_ungueltig")
    if not db.eins("""SELECT 1 FROM katalog_zuordnung z JOIN kataloge k ON k.id = z.katalog_id
                       WHERE z.katalog_id = ? AND z.benutzer_id = ? AND z.rolle = 'nutzer' AND k.aktiv = 1""",
                   (sitzung["katalog_id"], person["id"])):
        raise AblaufFehler(403, "katalog_nicht_erlaubt")
    summe = round(sum(a["preis"] * a["menge"] for a in artikel), 2)
    aid = sitzung["anforderung_id"]
    with db.transaktion():
        if aid is not None:
            a = db.eins("SELECT antragsteller_id, status, katalog_id FROM anforderungen WHERE id = ?", (aid,))
            if a is None or a["antragsteller_id"] != person["id"] or a["status"] not in BEARBEITBAR:
                aid = None  # Entwurf gibt es nicht mehr: neuen anlegen
            else:
                db.ausfuehren("UPDATE anforderungen SET katalog_id = ?, summe = ? WHERE id = ?", (sitzung["katalog_id"], summe, aid))
                db.ausfuehren("DELETE FROM positionen WHERE anforderung_id = ?", (aid,))
        if aid is None:
            aid = db.ausfuehren("INSERT INTO anforderungen (antragsteller_id, katalog_id, kostenstelle_id, summe) VALUES (?, ?, ?, ?)",
                                (person["id"], sitzung["katalog_id"], person["kostenstelle_id"], summe))
        for x in artikel:
            db.ausfuehren("""INSERT INTO positionen (anforderung_id, produkt_id, name, einheit, preis, menge, artikelnummer)
                             VALUES (?, NULL, ?, ?, ?, ?, ?)""", (aid, x["name"], x["einheit"], x["preis"], x["menge"], x["artikelnummer"]))
    return aid


def fehlerseite(text: str, zurueck: str = "/") -> str:
    return f"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Punchout</title>
<style>body{{font-family:system-ui,sans-serif;max-width:560px;margin:10vh auto;padding:0 16px;color:#1d2430}}
.box{{border:1px solid #f5d48a;background:#fff8e6;border-radius:8px;padding:16px}}</style></head>
<body><div class="box"><h2>Warenkorb konnte nicht übernommen werden</h2><p>{html.escape(text)}</p>
<p><a href="{html.escape(zurueck)}">Zurück zum Anforderungstool</a></p></div></body></html>"""
