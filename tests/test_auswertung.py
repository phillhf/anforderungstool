"""Budget je Kostenstelle, Vergleichsangebote, Kopieren, Durchlaufzeiten, Statistik der Ausnahmeanträge und CSV-Export."""

from __future__ import annotations

from datetime import date, datetime

from conftest import anforderung, anmelden
from test_ausnahmen import antrag, stellen  # noqa: F401  (Fixture)

from anforderungstool import auswertung

JAHR = date.today().year


def test_budget_stand_und_hinweis(app, admin, haus):
    ich, chef, koch = anmelden(app, "ich"), anmelden(app, "chef"), anmelden(app, "koch")
    assert admin.put(f"/api/kostenstellen/{haus['ks']}/budget", json={"jahr": JAHR, "betrag": 100}).status_code == 200
    a1 = anforderung(ich, haus, 40)  # 44 €
    ich.post(f"/api/anforderungen/{a1}/uebermitteln", json={})
    stand = ich.get(f"/api/kostenstellen/{haus['ks']}/budget").json()["stand"]
    assert stand == {"jahr": JAHR, "budget": 100, "ausgegeben": 0, "gebunden": 0, "beantragt": 44.0, "frei": 100}
    chef.post(f"/api/anforderungen/{a1}/entscheidung", json={"aktion": "genehmigen"})
    a2 = anforderung(ich, haus, 50)  # 55 € – passt nicht mehr ganz (frei 56)
    ich.post(f"/api/anforderungen/{a2}/uebermitteln", json={})
    b = chef.get(f"/api/anforderungen/{a2}").json()["budget"]
    assert b["gebunden"] == 44 and b["frei"] == 56 and b["frei_danach"] == 1 and b["modus"] == "hinweis"
    koch.post(f"/api/anforderungen/{a1}/erledigt", json={})
    assert ich.get(f"/api/kostenstellen/{haus['ks']}/budget").json()["stand"]["ausgegeben"] == 44
    # ohne Budget: nichts
    assert admin.put(f"/api/kostenstellen/{haus['ks']}/budget", json={"jahr": JAHR, "betrag": None}).status_code == 200
    assert chef.get(f"/api/anforderungen/{a2}").json()["budget"] is None


def test_budget_stopp_sperrt_endgueltige_genehmigung(app, admin, haus):
    ich, chef = anmelden(app, "ich"), anmelden(app, "chef")
    admin.put(f"/api/kostenstellen/{haus['ks']}/budget", json={"jahr": JAHR, "betrag": 50})
    admin.put("/api/einstellungen", json={"budget_modus": "stopp"})
    aid = anforderung(ich, haus, 50)  # 55 €
    ich.post(f"/api/anforderungen/{aid}/uebermitteln", json={})
    r = chef.post(f"/api/anforderungen/{aid}/entscheidung", json={"aktion": "genehmigen"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "budget_reicht_nicht"
    # Rückfrage und Ablehnen gehen weiter
    assert chef.post(f"/api/anforderungen/{aid}/entscheidung", json={"aktion": "rueckfrage", "notiz": "zu teuer"}).status_code == 200
    admin.put(f"/api/kostenstellen/{haus['ks']}/budget", json={"jahr": JAHR, "betrag": 500})
    ich.post(f"/api/anforderungen/{aid}/uebermitteln", json={"notiz": "Budget ist erhöht"})
    assert chef.post(f"/api/anforderungen/{aid}/entscheidung", json={"aktion": "genehmigen"}).json()["status"] == "genehmigt"


def test_budget_stopp_bei_ausnahme_an_letzter_station(app, admin, haus, stellen):
    ich, chef, boss = anmelden(app, "ich"), anmelden(app, "chef"), anmelden(app, "boss")
    admin.put(f"/api/kostenstellen/{haus['ks']}/budget", json={"jahr": JAHR, "betrag": 1000})
    admin.put("/api/einstellungen", json={"budget_modus": "stopp"})
    aid = antrag(ich, haus)  # 2.500 €
    ich.post(f"/api/ausnahmen/{aid}/uebermitteln", json={})
    chef.post(f"/api/ausnahmen/{aid}/entscheidung", json={"aktion": "freigeben"})
    assert boss.post(f"/api/ausnahmen/{aid}/entscheidung", json={"aktion": "freigeben"}).status_code == 200  # Einkauf: nicht die letzte
    r = boss.post(f"/api/ausnahmen/{aid}/entscheidung", json={"aktion": "freigeben"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "budget_reicht_nicht"


def test_angebote_regel(app, admin, haus, stellen):
    ich = anmelden(app, "ich")
    admin.put("/api/einstellungen", json={"angebote_ab": 1000, "angebote_anzahl": 2})
    aid = antrag(ich, haus, angebote=[{"lieferant": "Firma A", "betrag": 2500, "gewaehlt": True}])
    r = ich.post(f"/api/ausnahmen/{aid}/uebermitteln", json={})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "angebote_fehlen"
    a = ich.get(f"/api/ausnahmen/{aid}").json()
    assert a["angebote"] == [{"lieferant": "Firma A", "betrag": 2500, "bemerkung": "", "gewaehlt": True}]
    assert a["angebot_regel"] == {"ab": 1000, "anzahl": 2}
    from anforderungstool import ausnahme
    daten = {k: a[k] for k in ausnahme.FELDER}
    ich.put(f"/api/ausnahmen/{aid}", json={**daten, "angebote": a["angebote"], "angebot_verzicht": "Einziger Anbieter mit Zulassung"})
    assert ich.post(f"/api/ausnahmen/{aid}/uebermitteln", json={}).status_code == 200


def test_wunschtermin_bestellnummer_sachkonto(app, admin, haus, stellen):
    ich, chef, boss = anmelden(app, "ich"), anmelden(app, "chef"), anmelden(app, "boss")
    aid = antrag(ich, haus, wunschtermin="2026-12-20")
    ich.post(f"/api/ausnahmen/{aid}/uebermitteln", json={})
    for c in (chef, boss, boss):
        c.post(f"/api/ausnahmen/{aid}/entscheidung", json={"aktion": "freigeben"})
    a = boss.post(f"/api/ausnahmen/{aid}/status", json={"status": "bestellt", "bestellnummer": "B-77", "sachkonto": "6800"}).json()
    assert a["wunschtermin"] == "2026-12-20" and a["bestellnummer"] == "B-77" and a["sachkonto"] == "6800"
    # Sachkonto am Katalog
    k = admin.get(f"/api/kataloge/{haus['kat']}").json()
    admin.put(f"/api/kataloge/{haus['kat']}", json={"name": k["name"], "email": k["email"], "sachkonto": "6510"})
    aid2 = anforderung(ich, haus, 1)
    assert ich.get(f"/api/anforderungen/{aid2}").json()["sachkonto"] == "6510"


def test_kopieren(app, haus, stellen):
    ich, chef = anmelden(app, "ich"), anmelden(app, "chef")
    a1 = anforderung(ich, haus, 3, 2)
    k = ich.post(f"/api/anforderungen/{a1}/kopie").json()["id"]
    kopie = ich.get(f"/api/anforderungen/{k}").json()
    assert kopie["status"] == "entwurf" and kopie["datum"] is None and kopie["summe"] == 8.3
    assert [(p["name"], p["menge"]) for p in kopie["positionen"]] == [("Brötchen", 3), ("Würstchen", 2)]
    assert chef.post(f"/api/anforderungen/{a1}/kopie").status_code == 404  # sieht den Entwurf nicht
    x = antrag(ich, haus, [stellen["it"]], angebote=[{"lieferant": "A", "betrag": 1}])
    kx = ich.post(f"/api/ausnahmen/{x}/kopie").json()["id"]
    neu = ich.get(f"/api/ausnahmen/{kx}").json()
    assert neu["titel"] == "10 Bürostühle" and neu["auswahl"] == [stellen["it"]] and len(neu["angebote"]) == 1 and neu["status"] == "entwurf"


def test_statistik_ausnahmen(app, admin, haus, stellen):
    ich, chef = anmelden(app, "ich"), anmelden(app, "chef")
    for _ in range(2):
        aid = antrag(ich, haus)
        ich.post(f"/api/ausnahmen/{aid}/uebermitteln", json={})
    chef.post(f"/api/ausnahmen/{aid}/entscheidung", json={"aktion": "ablehnen", "notiz": "nein"})
    s = admin.get("/api/statistik/ausnahmen").json()
    assert s["gesamt"]["anzahl"] == 2 and s["gesamt"]["summe_abgelehnt"] == 2500 and s["gesamt"]["anzahl_offen"] == 1
    assert ich.get("/api/statistik/ausnahmen").status_code == 403


def test_durchlaufzeiten(app, admin, haus, stellen):
    db = app.state.db
    ich, chef, boss = anmelden(app, "ich"), anmelden(app, "chef"), anmelden(app, "boss")
    aid = antrag(ich, haus)
    ich.post(f"/api/ausnahmen/{aid}/uebermitteln", json={})
    chef.post(f"/api/ausnahmen/{aid}/entscheidung", json={"aktion": "freigeben"})
    # Zeiten festlegen: übermittelt Mo 8:00, Chef gibt Di 8:00 frei (1 Tag); Einkauf liegt seitdem
    ids = [r["id"] for r in db.alle("SELECT id FROM ausnahme_verlauf WHERE ausnahme_id = ? ORDER BY id", (aid,))]
    db.ausfuehren("UPDATE ausnahme_verlauf SET zeit = '2026-11-23 08:00:00' WHERE id = ?", (ids[0],))
    db.ausfuehren("UPDATE ausnahme_verlauf SET zeit = '2026-11-24 08:00:00' WHERE id = ?", (ids[1],))
    d = auswertung.durchlaufzeiten(db, None, None, jetzt=datetime(2026, 11, 27, 8))
    zeilen = {z["station"]: z for z in d["ausnahmen"]}
    assert zeilen["__vorgesetzte"]["anzahl"] == 1 and zeilen["__vorgesetzte"]["schnitt"] == 1.0
    assert zeilen["Einkauf"]["offen"] == 1 and zeilen["Einkauf"]["aeltester_offen"] == 3.0
    assert admin.get("/api/statistik/durchlauf").status_code == 200


def test_csv_export(app, admin, haus):
    ich = anmelden(app, "ich")
    aid = anforderung(ich, haus, 2)
    ich.post(f"/api/anforderungen/{aid}/uebermitteln", json={})
    r = admin.get("/api/export/anforderungen?ansicht=alle")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    text = r.content.decode("utf-8-sig")
    kopf, zeile = text.splitlines()[:2]
    assert kopf.startswith("Nr.;Status;Anlass") and "A-0001;In Genehmigung;Sommerfest" in zeile and ";2,20;" in zeile
    r = admin.get("/api/export/statistik?art=katalog")
    assert "Gesamt" in r.content.decode("utf-8-sig")
    assert admin.get(f"/api/export/budgets?jahr={JAHR}").status_code == 200
    assert ich.get("/api/export/statistik").status_code == 403
