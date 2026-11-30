"""Bedienbarkeit: Notizen und Fragen bei Anforderungen, Zurückholen, Ausführung ohne Ausführende, Budget nur für Beteiligte."""

from __future__ import annotations

from datetime import date

from conftest import anforderung, anmelden


def genehmigt(app, haus, menge=50):
    ich, chef = anmelden(app, "ich"), anmelden(app, "chef")
    aid = anforderung(ich, haus, menge)
    ich.post(f"/api/anforderungen/{aid}/uebermitteln", json={})
    assert chef.post(f"/api/anforderungen/{aid}/entscheidung", json={"aktion": "genehmigen"}).json()["status"] == "genehmigt"
    return aid


def test_frage_der_ausfuehrenden_und_antwort(app, admin, haus):
    ich, koch, chef = anmelden(app, "ich"), anmelden(app, "koch"), anmelden(app, "chef")
    admin.put(f"/api/kostenstellen/{haus['ks']}/budget", json={"jahr": date.today().year, "betrag": 1000})
    aid = genehmigt(app, haus)
    a = koch.get(f"/api/anforderungen/{aid}").json()
    assert {"erledigen", "frage", "notiz"} <= set(a["aktionen"])
    assert a["budget"] is None  # die Küche sieht kein Budget
    assert chef.get(f"/api/anforderungen/{aid}").json()["budget"] is not None
    assert ich.post(f"/api/anforderungen/{aid}/notiz", json={"notiz": "x", "frage": True}).status_code == 403  # nur Ausführende fragen
    a = koch.post(f"/api/anforderungen/{aid}/notiz", json={"notiz": "Brötchen aus – geht auch Laugengebäck?", "frage": True}).json()
    assert a["status"] == "genehmigt" and a["frage_von_name"] == "Koch" and a["verlauf"][-1]["aktion"] == "frage"
    assert ich.get("/api/offen").json()["rueckfragen"] == 1
    r = ich.get("/api/aufgaben").json()["rueckfragen"]
    assert r[0]["art"] == "frage" and r[0]["von"] == "Koch" and "Laugengebäck" in r[0]["notiz"]
    assert any(m["an"] == "ich@example.org" and "Frage" in m["betreff"] for m in app.state.db.alle("SELECT an, betreff FROM mails"))
    # Die Liste der Küche zeigt die offene Frage
    assert koch.get("/api/anforderungen?ansicht=ausfuehren").json()[0]["frage_von_name"] == "Koch"
    # Antwort der Antragstellerin schließt die Frage
    a = ich.post(f"/api/anforderungen/{aid}/notiz", json={"notiz": "Ja, gern."}).json()
    assert a["verlauf"][-1]["aktion"] == "antwort" and a["frage_von"] is None
    assert ich.get("/api/offen").json()["rueckfragen"] == 0
    assert any(m["an"] == "koch@example.org" and "Antwort" in m["betreff"] for m in app.state.db.alle("SELECT an, betreff FROM mails"))
    # leere Notiz geht nicht, Entwurf hat keine Notizen
    assert ich.post(f"/api/anforderungen/{aid}/notiz", json={"notiz": "  "}).status_code == 400
    entwurf = anforderung(ich, haus, 1)
    assert ich.post(f"/api/anforderungen/{entwurf}/notiz", json={"notiz": "x"}).status_code == 409


def test_zurueckholen(app, haus):
    ich, chef = anmelden(app, "ich"), anmelden(app, "chef")
    aid = anforderung(ich, haus, 50)
    ich.post(f"/api/anforderungen/{aid}/uebermitteln", json={})
    assert "zurueckholen" in ich.get(f"/api/anforderungen/{aid}").json()["aktionen"]
    assert chef.post(f"/api/anforderungen/{aid}/zurueckholen", json={}).status_code == 404  # nur die Antragstellerin
    a = ich.post(f"/api/anforderungen/{aid}/zurueckholen", json={"notiz": "Termin verschoben"}).json()
    assert a["status"] == "entwurf" and a["bearbeiter_id"] is None and a["verlauf"][-1]["aktion"] == "zurueckgeholt"
    assert "loeschen" in ich.get(f"/api/anforderungen/{aid}").json()["aktionen"]
    assert chef.get("/api/anforderungen?ansicht=genehmigen").json() == []
    assert any(m["an"] == "chef@example.org" and "Zurückgezogen" in m["betreff"] for m in app.state.db.alle("SELECT an, betreff FROM mails"))
    # erneut übermitteln: normal, ohne Antwortpflicht
    assert ich.post(f"/api/anforderungen/{aid}/uebermitteln", json={}).json()["status"] == "genehmigung"
    # auch nach der Genehmigung noch möglich, aber nicht nach „erledigt“
    chef.post(f"/api/anforderungen/{aid}/entscheidung", json={"aktion": "genehmigen"})
    assert ich.post(f"/api/anforderungen/{aid}/zurueckholen", json={}).json()["status"] == "entwurf"
    aid2 = genehmigt(app, haus)
    anmelden(app, "koch").post(f"/api/anforderungen/{aid2}/erledigt", json={})
    assert ich.post(f"/api/anforderungen/{aid2}/zurueckholen", json={}).status_code == 409


def test_verwaltung_fuehrt_aus_wenn_niemand_eingetragen(app, admin, haus):
    admin.put(f"/api/kataloge/{haus['kat']}/zuordnung", json={"nutzer": [haus["ich"]], "ausfuehrender": []})
    aid = genehmigt(app, haus)
    a = admin.get(f"/api/anforderungen/{aid}").json()
    assert a["ohne_ausfuehrende"] is True and "erledigen" in a["aktionen"]
    assert admin.get("/api/aufgaben").json()["verwaltung"]["ohne_ausfuehrende"] == ["Cafeteria"]
    assert [z["id"] for z in admin.get("/api/aufgaben").json()["ausfuehren"]] == [aid]
    assert admin.post(f"/api/anforderungen/{aid}/erledigt", json={}).json()["status"] == "erledigt"
    # mit Ausführenden bleibt es bei ihnen
    admin.put(f"/api/kataloge/{haus['kat']}/zuordnung", json={"nutzer": [haus["ich"]], "ausfuehrender": [haus["koch"]]})
    aid = genehmigt(app, haus)
    assert "erledigen" not in admin.get(f"/api/anforderungen/{aid}").json()["aktionen"]
    assert admin.get("/api/aufgaben").json()["verwaltung"]["ohne_ausfuehrende"] == []


def test_benutzerliste_zeigt_fachstellen(app, admin, haus):
    admin.post("/api/fachstellen", json={"name": "Einkauf", "art": "immer", "reihenfolge": 10, "mitglieder": [haus["boss"]]})
    b = {z["benutzername"]: z for z in admin.get("/api/benutzer").json()}
    assert b["boss"]["fachstellen"] == ["Einkauf"] and b["ich"]["fachstellen"] == []
