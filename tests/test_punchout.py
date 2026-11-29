"""Punchout-Kataloge: OCI und cXML, Rückgabe des Warenkorbs, Genehmigung mit festen Shop-Preisen."""

from __future__ import annotations

import re
from urllib.parse import urlencode

import pytest
from conftest import anmelden

from anforderungstool import punchout


@pytest.fixture
def shop(app, admin, haus):
    """Punchout-Katalog „Bürobedarf-Shop“ (OCI), ich darf daraus anfordern, koch führt aus."""
    r = admin.post("/api/kataloge", json={"name": "Bürobedarf-Shop", "email": "einkauf@example.org", "art": "punchout",
                                          "punchout": {"protokoll": "oci", "url": "https://shop.example.org/oci", "benutzer": "klinik",
                                                       "passwort": "geheim", "parameter": "KUNDENNR=4711\nSPRACHE=de"}})
    assert r.status_code == 200, r.text
    kid = r.json()["id"]
    admin.put(f"/api/kataloge/{kid}/zuordnung", json={"nutzer": [haus["ich"]], "ausfuehrender": [haus["koch"]]})
    return kid


def _hook(antwort_text: str) -> str:
    m = re.search(r'name="HOOK_URL" value="([^"]+)"', antwort_text)
    assert m, antwort_text
    return m.group(1).replace("&amp;", "&")


OCI_KORB = {
    "NEW_ITEM-DESCRIPTION[1]": "Bürostuhl ergonomisch", "NEW_ITEM-QUANTITY[1]": "2", "NEW_ITEM-UNIT[1]": "ST",
    "NEW_ITEM-PRICE[1]": "289,00", "NEW_ITEM-PRICEUNIT[1]": "1", "NEW_ITEM-CURRENCY[1]": "EUR", "NEW_ITEM-VENDORMAT[1]": "BS-100",
    "NEW_ITEM-DESCRIPTION[2]": "Kopierpapier", "NEW_ITEM-QUANTITY[2]": "10", "NEW_ITEM-UNIT[2]": "PAK",
    "NEW_ITEM-PRICE[2]": "47.90", "NEW_ITEM-PRICEUNIT[2]": "10", "NEW_ITEM-CURRENCY[2]": "EUR",
}


def test_oci_auswerten():
    a = punchout.oci_auswerten(OCI_KORB)
    assert a[0] == {"name": "Bürostuhl ergonomisch", "menge": 2, "einheit": "ST", "preis": 289.0, "waehrung": "EUR", "artikelnummer": "BS-100"}
    assert a[1]["preis"] == 4.79  # 47,90 je 10 Packungen
    assert punchout._zahl("1.234,50") == 1234.5 and punchout._zahl("1,234.50") == 1234.5


def test_cxml_auswerten():
    xml = """<?xml version="1.0"?><!DOCTYPE cXML SYSTEM "http://xml.cxml.org/schemas/cXML/1.2.014/cXML.dtd"><cXML><Message><PunchOutOrderMessage>
      <ItemIn quantity="3"><ItemID><SupplierPartID>TL-20</SupplierPartID></ItemID><ItemDetail><UnitPrice><Money currency="EUR">49.90</Money></UnitPrice>
      <Description xml:lang="de">Tischleuchte LED</Description><UnitOfMeasure>EA</UnitOfMeasure></ItemDetail></ItemIn></PunchOutOrderMessage></Message></cXML>"""
    a = punchout.warenkorb_lesen({"cxml-urlencoded": xml})
    assert a == [{"name": "Tischleuchte LED", "menge": 3, "einheit": "EA", "preis": 49.9, "waehrung": "EUR", "artikelnummer": "TL-20"}]
    with pytest.raises(punchout.PunchoutFehler):
        punchout.warenkorb_lesen({"cxml-urlencoded": xml.replace("EUR", "USD")})


def test_oci_durchlauf(app, admin, haus, shop):
    ich, chef, koch = anmelden(app, "ich"), anmelden(app, "chef"), anmelden(app, "koch")
    # Admin sieht die Einstellungen, aber nicht das Passwort
    k = admin.get(f"/api/kataloge/{shop}").json()
    assert k["art"] == "punchout" and k["punchout"]["benutzer"] == "klinik" and "passwort" not in k["punchout"] and k["punchout"]["passwort_gesetzt"]
    # Start: Formular an den Shop mit Zugangsdaten, Zusatzfeldern und Rücksprung-Adresse
    r = ich.get(f"/api/punchout/{shop}/start")
    assert r.status_code == 200 and 'action="https://shop.example.org/oci"' in r.text
    assert 'name="USERNAME" value="klinik"' in r.text and 'name="KUNDENNR" value="4711"' in r.text and "~OkCode" in r.text
    hook = _hook(r.text)
    # Rückgabe kommt ohne Cookie vom Shop
    from fastapi.testclient import TestClient
    shopseite = TestClient(app)
    r = shopseite.post(hook.split("testserver", 1)[1], content=urlencode(OCI_KORB, encoding="latin-1").encode("ascii"),
                       headers={"Content-Type": "application/x-www-form-urlencoded; charset=ISO-8859-1"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    aid = int(re.search(r"/anforderung/(\d+)/bearbeiten", r.headers["location"]).group(1))
    a = ich.get(f"/api/anforderungen/{aid}").json()
    assert a["status"] == "entwurf" and a["katalog_art"] == "punchout" and a["summe"] == 625.9
    assert [(p["name"], p["menge"], p["artikelnummer"]) for p in a["positionen"]] == [("Bürostuhl ergonomisch", 2, "BS-100"), ("Kopierpapier", 10, "")]
    # Rücksprung gilt nur einmal
    assert shopseite.post(hook.split("testserver", 1)[1], content=urlencode(OCI_KORB).encode()).status_code == 400
    # Menge ändern und einen Artikel entfernen; erfundene Positionen werden ignoriert
    pos = a["positionen"]
    ich.put(f"/api/anforderungen/{aid}", json={"katalog_id": shop, "kostenstelle_id": haus["ks"], "anlass": "Büro Station 3", "datum": "2026-12-15",
                                                 "ort": "Station 3", "positionen": [{"position_id": pos[0]["id"], "menge": 1},
                                                                                    {"position_id": 99999, "menge": 5}]})
    a = ich.get(f"/api/anforderungen/{aid}").json()
    assert [(p["name"], p["menge"], p["preis"]) for p in a["positionen"]] == [("Bürostuhl ergonomisch", 1, 289.0)] and a["summe"] == 289
    # Übermitteln: Shop-Preise bleiben, normale Kette (ich → chef, 289 € > 100 € → boss)
    a = ich.post(f"/api/anforderungen/{aid}/uebermitteln", json={}).json()
    assert a["status"] == "genehmigung" and a["summe"] == 289 and a["bearbeiter"] == "Chef"
    chef.post(f"/api/anforderungen/{aid}/entscheidung", json={"aktion": "genehmigen"})
    anmelden(app, "boss").post(f"/api/anforderungen/{aid}/entscheidung", json={"aktion": "genehmigen"})
    assert koch.post(f"/api/anforderungen/{aid}/erledigt", json={}).json()["status"] == "erledigt"
    mails = app.state.db.alle("SELECT text FROM mails WHERE an = 'einkauf@example.org'")
    assert mails and "Art.-Nr. BS-100" in mails[-1]["text"]


def test_warenkorb_in_bestehenden_entwurf(app, haus, shop):
    ich = anmelden(app, "ich")
    aid = ich.post("/api/anforderungen", json={"katalog_id": shop, "kostenstelle_id": haus["ks"], "anlass": "Vorher gespeichert"}).json()["id"]
    hook = _hook(ich.get(f"/api/punchout/{shop}/start?anforderung_id={aid}").text)
    r = ich.post(hook.split("testserver", 1)[1], data=OCI_KORB, follow_redirects=False)
    assert r.headers["location"].endswith(f"/anforderung/{aid}/bearbeiten")
    a = ich.get(f"/api/anforderungen/{aid}").json()
    assert a["anlass"] == "Vorher gespeichert" and len(a["positionen"]) == 2
    # Kopieren nimmt den Warenkorb mit
    k = ich.post(f"/api/anforderungen/{aid}/kopie").json()["id"]
    assert len(ich.get(f"/api/anforderungen/{k}").json()["positionen"]) == 2


def test_nur_zugewiesene_nutzer(app, haus, shop):
    chef = anmelden(app, "chef")
    assert chef.get(f"/api/punchout/{shop}/start").status_code == 403


def test_cxml_start(app, admin, haus):
    gesendet = {}

    def senden(url, daten):
        gesendet["url"], gesendet["xml"] = url, daten.decode()
        return b'<?xml version="1.0"?><cXML><Response><Status code="200" text="OK"/><PunchOutSetupResponse><StartPage>' \
               b'<URL>https://shop.example.org/start/abc</URL></StartPage></PunchOutSetupResponse></Response></cXML>'

    app.state.punchout_senden = senden
    kid = admin.post("/api/kataloge", json={"name": "cXML-Shop", "art": "punchout", "punchout": {
        "protokoll": "cxml", "url": "https://shop.example.org/cxml", "from_identity": "KLINIK", "to_identity": "SHOP", "shared_secret": "s3cr3t"}}).json()["id"]
    admin.put(f"/api/kataloge/{kid}/zuordnung", json={"nutzer": [haus["ich"]]})
    ich = anmelden(app, "ich")
    r = ich.get(f"/api/punchout/{kid}/start", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "https://shop.example.org/start/abc"
    assert "<SharedSecret>s3cr3t</SharedSecret>" in gesendet["xml"] and "/api/punchout/rueckgabe/" in gesendet["xml"]
    hook = re.search(r"<BrowserFormPost><URL>(.*?)</URL>", gesendet["xml"]).group(1)
    xml = ('<cXML><Message><PunchOutOrderMessage><ItemIn quantity="1"><ItemID><SupplierPartID>MO-24</SupplierPartID></ItemID>'
           '<ItemDetail><UnitPrice><Money currency="EUR">159.00</Money></UnitPrice><Description>Monitor 24 Zoll</Description>'
           '<UnitOfMeasure>EA</UnitOfMeasure></ItemDetail></ItemIn></PunchOutOrderMessage></Message></cXML>')
    r = ich.post(hook.split("testserver", 1)[1], data={"cxml-urlencoded": xml}, follow_redirects=False)
    assert r.status_code == 303
    # Shop lehnt ab
    app.state.punchout_senden = lambda url, daten: b'<cXML><Response><Status code="401" text="Unauthorized"/></Response></cXML>'
    r = ich.get(f"/api/punchout/{kid}/start", follow_redirects=False)
    assert r.status_code == 502 and "Unauthorized" in r.text
