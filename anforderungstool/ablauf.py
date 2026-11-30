"""Anforderungen und Genehmigungskette.

Regeln (siehe KONZEPT.md):
- Deckt die eigene Freigabegrenze des Antragstellers die Summe, ist die Anforderung sofort genehmigt.
- Sonst geht sie an seinen Vorgesetzten. Ein Ja innerhalb der Grenze des Genehmigers genehmigt endgültig,
  darüber gilt es als Befürwortung, und die Anforderung geht automatisch an dessen Vorgesetzten.
- Ablehnen beendet den Vorgang. Rückfrage schickt sie an den Antragsteller zurück; nach dem erneuten
  Übermitteln beginnt die Kette von vorn.
- Eine Vertretung entscheidet im Namen des Vertretenen mit dessen Grenze; der Verlauf zeigt beides.
- Nach der Genehmigung meldet ein Ausführender des Katalogs „erledigt“.

Grenze NULL = unbegrenzt.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from . import aenderungen, mail

STATUS = ("entwurf", "genehmigung", "rueckfrage", "genehmigt", "erledigt", "abgelehnt")
BEARBEITBAR = ("entwurf", "rueckfrage")
ZURUECKHOLBAR = ("genehmigung", "rueckfrage", "genehmigt")  # die Antragstellerin holt die Anforderung als Entwurf zurück


class AblaufFehler(Exception):
    def __init__(self, status: int, code: str, **extra):
        super().__init__(code)
        self.status = status
        self.code = code
        self.extra = extra


def heute() -> str:
    return date.today().isoformat()


def grenze_deckt(grenze: float | None, summe: float) -> bool:
    return grenze is None or summe <= grenze + 1e-9


def betrag(wert: float) -> str:
    return f"{wert:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


# --------------------------------------------------------------------------- Personen
def benutzer(db, benutzer_id: int | None) -> dict | None:
    if benutzer_id is None:
        return None
    return db.eins("SELECT id, benutzername, anzeigename, email, aktiv, vorgesetzter_id, grenze, kostenstelle_id "
                   "FROM benutzer WHERE id = ?", (benutzer_id,))


def vertreter_von(db, benutzer_id: int, tag: str | None = None) -> list[dict]:
    """Wer vertritt diese Person heute?"""
    tag = tag or heute()
    return db.alle("""SELECT b.id, b.anzeigename, b.email FROM vertretungen v JOIN benutzer b ON b.id = v.vertreter_id
                       WHERE v.benutzer_id = ? AND v.von <= ? AND v.bis >= ? AND b.aktiv = 1""", (benutzer_id, tag, tag))


def vertretene(db, vertreter_id: int, tag: str | None = None) -> list[int]:
    """Für wen darf diese Person heute entscheiden?"""
    tag = tag or heute()
    return [r["benutzer_id"] for r in db.alle(
        "SELECT benutzer_id FROM vertretungen WHERE vertreter_id = ? AND von <= ? AND bis >= ?", (vertreter_id, tag, tag))]


def kette_pruefen(db, benutzer_id: int, vorgesetzter_id: int | None) -> None:
    """Verhindert Kreise in der Hierarchie (A über B über A)."""
    if vorgesetzter_id is None:
        return
    gesehen = set()
    aktuell = vorgesetzter_id
    while aktuell is not None:
        if aktuell == benutzer_id:
            raise AblaufFehler(400, "hierarchie_kreis")
        if aktuell in gesehen:
            break
        gesehen.add(aktuell)
        row = db.eins("SELECT vorgesetzter_id FROM benutzer WHERE id = ?", (aktuell,))
        if row is None:
            raise AblaufFehler(400, "benutzer_unbekannt")
        aktuell = row["vorgesetzter_id"]


def kette_nach_oben(db, benutzer_id: int) -> list[dict]:
    """Vorgesetzte einer Person der Reihe nach (für die Anzeige des Genehmigungswegs).

    Endet bei der obersten Stelle oder bei einem deaktivierten Vorgesetzten (der dann mit aktiv = False dabei ist).
    """
    kette, gesehen = [], {benutzer_id}
    person = benutzer(db, benutzer_id)
    while person and person["vorgesetzter_id"] is not None and person["vorgesetzter_id"] not in gesehen:
        person = benutzer(db, person["vorgesetzter_id"])
        if person is None:
            break
        gesehen.add(person["id"])
        kette.append({"id": person["id"], "name": person["anzeigename"], "grenze": person["grenze"], "aktiv": bool(person["aktiv"])})
        if not person["aktiv"]:
            break
    return kette


def vertretungen_heute(db, benutzer_id: int, tag: str | None = None) -> dict:
    """Für die Hinweisleiste: Wen vertrete ich gerade, wer vertritt mich gerade?"""
    tag = tag or heute()
    ich_vertrete = db.alle("""SELECT b.anzeigename AS name, v.bis FROM vertretungen v JOIN benutzer b ON b.id = v.benutzer_id
                               WHERE v.vertreter_id = ? AND v.von <= ? AND v.bis >= ? ORDER BY b.anzeigename""", (benutzer_id, tag, tag))
    vertreten_durch = db.alle("""SELECT b.anzeigename AS name, v.bis FROM vertretungen v JOIN benutzer b ON b.id = v.vertreter_id
                                  WHERE v.benutzer_id = ? AND v.von <= ? AND v.bis >= ? AND b.aktiv = 1 ORDER BY b.anzeigename""",
                              (benutzer_id, tag, tag))
    return {"ich_vertrete": ich_vertrete, "vertreten_durch": vertreten_durch}


def hierarchie_hinweise(db) -> list[dict]:
    """Warnungen für den Admin: Wo kann eine Anforderung nicht enden?"""
    hinweise = []
    # nur Personen, bei denen eine Anforderung landen kann: wer selbst anfordern darf oder Vorgesetzter ist
    for b in db.alle("""SELECT id, anzeigename, grenze, email, vorgesetzter_id FROM benutzer b WHERE aktiv = 1
                         AND (EXISTS (SELECT 1 FROM katalog_zuordnung z WHERE z.benutzer_id = b.id AND z.rolle = 'nutzer')
                              OR EXISTS (SELECT 1 FROM benutzer u WHERE u.vorgesetzter_id = b.id AND u.aktiv = 1))
                       ORDER BY anzeigename"""):
        if b["vorgesetzter_id"] is None and b["grenze"] is not None:
            hinweise.append({"code": "spitze_begrenzt", "benutzer_id": b["id"], "name": b["anzeigename"], "grenze": b["grenze"]})
    vorgesetzte = db.alle("""SELECT DISTINCT v.id, v.anzeigename, v.aktiv, v.email FROM benutzer b
                              JOIN benutzer v ON v.id = b.vorgesetzter_id WHERE b.aktiv = 1""")
    for v in vorgesetzte:
        if not v["aktiv"]:
            hinweise.append({"code": "vorgesetzter_inaktiv", "benutzer_id": v["id"], "name": v["anzeigename"]})
        elif not v["email"]:
            hinweise.append({"code": "vorgesetzter_ohne_email", "benutzer_id": v["id"], "name": v["anzeigename"]})
    return hinweise


# --------------------------------------------------------------------------- Kataloge
def kataloge_fuer(db, benutzer_id: int, rolle: str) -> list[int]:
    return [r["katalog_id"] for r in db.alle(
        "SELECT z.katalog_id FROM katalog_zuordnung z JOIN kataloge k ON k.id = z.katalog_id "
        "WHERE z.benutzer_id = ? AND z.rolle = ? AND k.aktiv = 1", (benutzer_id, rolle))]


def ausfuehrende(db, katalog_id: int) -> list[dict]:
    return db.alle("""SELECT b.id, b.anzeigename, b.email FROM katalog_zuordnung z JOIN benutzer b ON b.id = z.benutzer_id
                       WHERE z.katalog_id = ? AND z.rolle = 'ausfuehrender' AND b.aktiv = 1""", (katalog_id,))


def kataloge_ohne_ausfuehrende(db) -> list[int]:
    return [r["id"] for r in db.alle("""SELECT k.id FROM kataloge k WHERE NOT EXISTS (
                                          SELECT 1 FROM katalog_zuordnung z JOIN benutzer b ON b.id = z.benutzer_id
                                           WHERE z.katalog_id = k.id AND z.rolle = 'ausfuehrender' AND b.aktiv = 1)""")]


def kataloge_zum_ausfuehren(db, ich: dict) -> list[int]:
    """Kataloge, deren genehmigte Anforderungen ich als erledigt melden darf.
    Hat ein Katalog niemanden für die Ausführung, übernimmt das die Verwaltung – sonst bliebe die Anforderung für immer offen."""
    kat = kataloge_fuer(db, ich["id"], "ausfuehrender")
    if "verwalten" in ich["rechte"]:
        kat = sorted(set(kat) | set(kataloge_ohne_ausfuehrende(db)))
    return kat


def darf_ausfuehren(db, a: dict, ich: dict) -> bool:
    return a["katalog_id"] in kataloge_zum_ausfuehren(db, ich)


# --------------------------------------------------------------------------- Lesen
def laden(db, anforderung_id: int) -> dict:
    a = db.eins("""SELECT a.*, k.name AS katalog, k.sachkonto, k.art AS katalog_art, ks.nummer AS kostenstelle_nummer, ks.bezeichnung AS kostenstelle_bezeichnung,
                          s.anzeigename AS antragsteller, g.anzeigename AS bearbeiter
                     FROM anforderungen a
                     JOIN kataloge k ON k.id = a.katalog_id
                     JOIN benutzer s ON s.id = a.antragsteller_id
                     LEFT JOIN kostenstellen ks ON ks.id = a.kostenstelle_id
                     LEFT JOIN benutzer g ON g.id = a.bearbeiter_id
                    WHERE a.id = ?""", (anforderung_id,))
    if a is None:
        raise AblaufFehler(404, "nicht_gefunden")
    a["positionen"] = db.alle("SELECT id, produkt_id, name, einheit, preis, menge, artikelnummer FROM positionen WHERE anforderung_id = ? ORDER BY id",
                              (anforderung_id,))
    a["ohne_ausfuehrende"] = not ausfuehrende(db, a["katalog_id"])
    a["frage_von_name"] = (benutzer(db, a["frage_von"]) or {}).get("anzeigename") if a["frage_von"] else None
    a["verlauf"] = db.alle("""SELECT v.id, v.zeit, v.aktion, v.notiz, v.summe, v.aenderungen,
                                     b.anzeigename AS benutzer, n.anzeigename AS im_namen_von, w.anzeigename AS weiter_an
                                FROM verlauf v
                                LEFT JOIN benutzer b ON b.id = v.benutzer_id
                                LEFT JOIN benutzer n ON n.id = v.im_namen_von
                                LEFT JOIN benutzer w ON w.id = v.weiter_an
                               WHERE v.anforderung_id = ? ORDER BY v.id""", (anforderung_id,))
    return a


def darf_sehen(db, a: dict, ich: dict) -> bool:
    if "verwalten" in ich["rechte"] or a["antragsteller_id"] == ich["id"]:
        return True
    if a["bearbeiter_id"] is not None and (a["bearbeiter_id"] == ich["id"] or a["bearbeiter_id"] in vertretene(db, ich["id"])):
        return True
    if db.eins("SELECT 1 FROM verlauf WHERE anforderung_id = ? AND (benutzer_id = ? OR im_namen_von = ?)", (a["id"], ich["id"], ich["id"])):
        return True
    if a["status"] in ("genehmigt", "erledigt") and darf_ausfuehren(db, a, ich):
        return True
    return False


def budget_sichtbar(db, a: dict, ich: dict) -> bool:
    """Das Budget der Kostenstelle sehen Antragsteller, Genehmiger und Verwaltung – nicht die Ausführenden (z. B. die Küche)."""
    if a["antragsteller_id"] == ich["id"] or {"verwalten", "statistik"} & set(ich["rechte"]):
        return True
    if entscheider(db, a, ich) is not None:
        return True
    return bool(db.eins("""SELECT 1 FROM verlauf WHERE anforderung_id = ? AND (benutzer_id = ? OR im_namen_von = ?)
                            AND aktion IN ('genehmigt', 'befuerwortet', 'abgelehnt', 'rueckfrage')""", (a["id"], ich["id"], ich["id"])))


def moegliche_aktionen(db, a: dict, ich: dict) -> list[str]:
    aktionen = []
    if a["antragsteller_id"] == ich["id"] and a["status"] in BEARBEITBAR:
        aktionen += ["bearbeiten", "uebermitteln"]
        if a["status"] == "entwurf":
            aktionen.append("loeschen")
    if a["antragsteller_id"] == ich["id"] and a["status"] in ZURUECKHOLBAR:
        aktionen.append("zurueckholen")
    if a["status"] == "genehmigung" and entscheider(db, a, ich) is not None:
        aktionen += ["genehmigen", "ablehnen", "rueckfrage"]
    if a["status"] == "genehmigt" and darf_ausfuehren(db, a, ich):
        aktionen += ["erledigen", "frage"]
    if a["status"] != "entwurf":
        aktionen.append("notiz")
    return aktionen


def entscheider(db, a: dict, ich: dict) -> dict | None:
    """Darf ich bei dieser Anforderung entscheiden? → {"im_namen_von": id | None} oder None."""
    if a["status"] != "genehmigung" or a["bearbeiter_id"] is None:
        return None
    if a["bearbeiter_id"] == ich["id"]:
        return {"im_namen_von": None}
    if a["bearbeiter_id"] in vertretene(db, ich["id"]):
        return {"im_namen_von": a["bearbeiter_id"]}
    return None


# --------------------------------------------------------------------------- Bearbeiten
def speichern(db, ich: dict, daten: dict, anforderung_id: int | None = None) -> int:
    """Legt einen Entwurf an oder ändert einen Entwurf / eine Anforderung in Rückfrage."""
    katalog_id = daten["katalog_id"]
    if katalog_id not in kataloge_fuer(db, ich["id"], "nutzer"):
        raise AblaufFehler(403, "katalog_nicht_erlaubt")
    ks = daten.get("kostenstelle_id")
    if ks is not None and not db.eins("SELECT 1 FROM kostenstellen WHERE id = ? AND aktiv = 1", (ks,)):
        raise AblaufFehler(400, "kostenstelle_unbekannt")
    positionen = []
    if ist_punchout(db, katalog_id):
        # Punchout: Artikel und Preise kommen nur aus dem Shop. Hier lassen sich Mengen ändern und Artikel entfernen.
        bisher = {r["id"]: r for r in db.alle("SELECT * FROM positionen WHERE anforderung_id = ?", (anforderung_id or 0,))}
        for p in daten.get("positionen", []):
            alt = bisher.get(p.get("position_id"))
            if alt is not None and p["menge"] > 0 and alt["produkt_id"] is None:
                positionen.append(({"id": None, "name": alt["name"], "einheit": alt["einheit"], "preis": alt["preis"],
                                    "artikelnummer": alt["artikelnummer"]}, p["menge"]))
    else:
        for p in daten.get("positionen", []):
            if p["menge"] <= 0 or p.get("produkt_id") is None:
                continue
            produkt = db.eins("SELECT * FROM produkte WHERE id = ? AND katalog_id = ?", (p["produkt_id"], katalog_id))
            if produkt is None or not produkt["aktiv"]:
                raise AblaufFehler(400, "produkt_nicht_verfuegbar", produkt_id=p["produkt_id"])
            positionen.append(({**produkt, "artikelnummer": ""}, p["menge"]))
    summe = round(sum(pr["preis"] * m for pr, m in positionen), 2)
    felder = (katalog_id, ks, daten.get("anlass", ""), daten.get("datum"), daten.get("uhrzeit", ""),
              daten.get("ort", ""), daten.get("bemerkung", ""), summe)
    with db.transaktion():
        if anforderung_id is None:
            anforderung_id = db.ausfuehren(
                """INSERT INTO anforderungen (katalog_id, kostenstelle_id, anlass, datum, uhrzeit, ort, bemerkung, summe, antragsteller_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (*felder, ich["id"]))
        else:
            a = db.eins("SELECT antragsteller_id, status FROM anforderungen WHERE id = ?", (anforderung_id,))
            if a is None or a["antragsteller_id"] != ich["id"]:
                raise AblaufFehler(404, "nicht_gefunden")
            if a["status"] not in BEARBEITBAR:
                raise AblaufFehler(409, "nicht_bearbeitbar")
            db.ausfuehren("""UPDATE anforderungen SET katalog_id = ?, kostenstelle_id = ?, anlass = ?, datum = ?, uhrzeit = ?,
                             ort = ?, bemerkung = ?, summe = ? WHERE id = ?""", (*felder, anforderung_id))
            db.ausfuehren("DELETE FROM positionen WHERE anforderung_id = ?", (anforderung_id,))
        for produkt, menge in positionen:
            db.ausfuehren("""INSERT INTO positionen (anforderung_id, produkt_id, name, einheit, preis, menge, artikelnummer)
                             VALUES (?, ?, ?, ?, ?, ?, ?)""",
                          (anforderung_id, produkt["id"], produkt["name"], produkt["einheit"], produkt["preis"], menge, produkt["artikelnummer"]))
    return anforderung_id


def ist_punchout(db, katalog_id: int) -> bool:
    k = db.eins("SELECT art FROM kataloge WHERE id = ?", (katalog_id,))
    return bool(k) and k["art"] == "punchout"


def loeschen(db, ich: dict, anforderung_id: int) -> None:
    a = db.eins("SELECT antragsteller_id, status FROM anforderungen WHERE id = ?", (anforderung_id,))
    if a is None or a["antragsteller_id"] != ich["id"]:
        raise AblaufFehler(404, "nicht_gefunden")
    if a["status"] != "entwurf":
        raise AblaufFehler(409, "nicht_bearbeitbar")
    db.ausfuehren("DELETE FROM anforderungen WHERE id = ?", (anforderung_id,))


def _verlauf(db, anforderung_id: int, benutzer_id: int | None, aktion: str, notiz: str = "",
             im_namen_von: int | None = None, weiter_an: int | None = None, summe: float | None = None, aenderungen: str = "") -> None:
    db.ausfuehren("""INSERT INTO verlauf (anforderung_id, benutzer_id, im_namen_von, aktion, notiz, weiter_an, summe, aenderungen)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                  (anforderung_id, benutzer_id, im_namen_von, aktion, notiz, weiter_an, summe, aenderungen))


def _stand(db, anforderung_id: int) -> dict:
    """Was die Genehmiger gesehen haben – zum Vergleich, wenn die Anforderung nach einer Rückfrage zurückkommt."""
    a = laden(db, anforderung_id)
    ks = f"{a['kostenstelle_nummer'] or ''} {a['kostenstelle_bezeichnung'] or ''}".strip()
    return {
        "felder": {"katalog": a["katalog"], "kostenstelle": ks, "anlass": a["anlass"] or "", "datum": aenderungen.datum(a["datum"]),
                   "uhrzeit": a["uhrzeit"] or "", "ort": a["ort"] or "", "bemerkung": a["bemerkung"] or ""},
        "mengen": {p["name"]: [p["menge"], p["einheit"]] for p in a["positionen"]},
    }


_FELDNAMEN = {"katalog": "Katalog", "kostenstelle": "Kostenstelle", "anlass": "Anlass", "datum": "Termin", "uhrzeit": "Uhrzeit",
              "ort": "Ort", "bemerkung": "Bemerkung"}


def uebermitteln(db, ich: dict, anforderung_id: int, notiz: str = "") -> dict:
    """Übermittelt einen Entwurf oder eine Anforderung nach Rückfrage. Die Kette beginnt von vorn."""
    a = db.eins("SELECT * FROM anforderungen WHERE id = ?", (anforderung_id,))
    notiz = (notiz or "").strip()
    if a is not None and a["status"] == "rueckfrage" and not notiz:
        raise AblaufFehler(400, "antwort_fehlt")
    if a is None or a["antragsteller_id"] != ich["id"]:
        raise AblaufFehler(404, "nicht_gefunden")
    if a["status"] not in BEARBEITBAR:
        raise AblaufFehler(409, "nicht_bearbeitbar")
    if a["katalog_id"] not in kataloge_fuer(db, ich["id"], "nutzer"):
        raise AblaufFehler(403, "katalog_nicht_erlaubt")
    fehlt = [f for f in ("anlass", "datum", "ort") if not (a[f] or "").strip()]
    if a["kostenstelle_id"] is None:
        fehlt.append("kostenstelle")
    if fehlt:
        raise AblaufFehler(400, "angaben_fehlen", felder=fehlt)
    with db.transaktion():
        # Preise beim Übermitteln festhalten
        summe = 0.0
        positionen = db.alle("SELECT * FROM positionen WHERE anforderung_id = ?", (anforderung_id,))
        if not positionen:
            raise AblaufFehler(400, "keine_positionen")
        punchout = ist_punchout(db, a["katalog_id"])
        for p in positionen:
            if punchout:  # Preise aus dem Shop bleiben, wie sie übernommen wurden
                summe += p["preis"] * p["menge"]
                continue
            produkt = db.eins("SELECT * FROM produkte WHERE id = ? AND katalog_id = ?", (p["produkt_id"], a["katalog_id"]))
            if produkt is None or not produkt["aktiv"]:
                raise AblaufFehler(400, "produkt_nicht_verfuegbar", produkt_id=p["produkt_id"], name=p["name"])
            db.ausfuehren("UPDATE positionen SET name = ?, einheit = ?, preis = ? WHERE id = ?",
                          (produkt["name"], produkt["einheit"], produkt["preis"], p["id"]))
            summe += produkt["preis"] * p["menge"]
        summe = round(summe, 2)
        antragsteller = benutzer(db, ich["id"])
        erneut = a["status"] == "rueckfrage"
        geaendert = ""
        if erneut and a["stand_rueckfrage"]:
            alt = json.loads(a["stand_rueckfrage"])
            neu = _stand(db, anforderung_id)
            geaendert = "\n".join(aenderungen.felder(alt["felder"], neu["felder"], _FELDNAMEN)
                                  + aenderungen.mengen(alt["mengen"], neu["mengen"]))
        if grenze_deckt(antragsteller["grenze"], summe):
            _budget_pruefen(db, a, summe)
            db.ausfuehren("""UPDATE anforderungen SET summe = ?, status = 'genehmigt', bearbeiter_id = NULL,
                             uebermittelt = datetime('now') WHERE id = ?""", (summe, anforderung_id))
            _verlauf(db, anforderung_id, ich["id"], "erneut_uebermittelt" if erneut else "uebermittelt", notiz, summe=summe, aenderungen=geaendert)
            _verlauf(db, anforderung_id, ich["id"], "selbst_genehmigt")
            naechster = None
        else:
            naechster = _naechster(db, antragsteller)
            db.ausfuehren("""UPDATE anforderungen SET summe = ?, status = 'genehmigung', bearbeiter_id = ?,
                             uebermittelt = datetime('now') WHERE id = ?""", (summe, naechster["id"], anforderung_id))
            _verlauf(db, anforderung_id, ich["id"], "erneut_uebermittelt" if erneut else "uebermittelt", notiz,
                     weiter_an=naechster["id"], summe=summe, aenderungen=geaendert)
        db.ausfuehren("UPDATE anforderungen SET stand_rueckfrage = NULL WHERE id = ?", (anforderung_id,))
    if naechster is None:
        _benachrichtigen_genehmigt(db, anforderung_id)
    else:
        _benachrichtigen_aufgabe(db, anforderung_id, naechster)
    return laden(db, anforderung_id)


def _budget_pruefen(db, a: dict, summe: float) -> None:
    """Im Budget-Modus „stopp“: endgültige Genehmigung nur, wenn die Summe noch ins freie Budget der Kostenstelle passt."""
    from .auswertung import budget_reicht

    ok, stand = budget_reicht(db, {**a, "summe": summe})
    if not ok:
        raise AblaufFehler(409, "budget_reicht_nicht", frei=betrag(stand["frei"]), summe=betrag(summe), jahr=stand["jahr"])


def kopieren(db, ich: dict, anforderung_id: int) -> int:
    """Neuer Entwurf mit Katalog, Angaben und Produkten einer bestehenden Anforderung (ohne Datum)."""
    a = laden(db, anforderung_id)
    if a["katalog_id"] not in kataloge_fuer(db, ich["id"], "nutzer"):
        raise AblaufFehler(403, "katalog_nicht_erlaubt")
    aktive = {r["id"] for r in db.alle("SELECT id FROM produkte WHERE katalog_id = ? AND aktiv = 1", (a["katalog_id"],))}
    if ist_punchout(db, a["katalog_id"]):
        # Warenkorb aus dem Shop mitnehmen (mit den damaligen Preisen); neu einkaufen geht im Entwurf
        neu = speichern(db, ich, {"katalog_id": a["katalog_id"], "kostenstelle_id": a["kostenstelle_id"], "anlass": a["anlass"], "datum": None,
                                  "uhrzeit": a["uhrzeit"], "ort": a["ort"], "bemerkung": a["bemerkung"], "positionen": []})
        with db.transaktion():
            for p in a["positionen"]:
                db.ausfuehren("""INSERT INTO positionen (anforderung_id, produkt_id, name, einheit, preis, menge, artikelnummer)
                                 VALUES (?, NULL, ?, ?, ?, ?, ?)""", (neu, p["name"], p["einheit"], p["preis"], p["menge"], p["artikelnummer"]))
            db.ausfuehren("UPDATE anforderungen SET summe = ? WHERE id = ?", (a["summe"], neu))
        return neu
    return speichern(db, ich, {
        "katalog_id": a["katalog_id"], "kostenstelle_id": a["kostenstelle_id"], "anlass": a["anlass"], "datum": None,
        "uhrzeit": a["uhrzeit"], "ort": a["ort"], "bemerkung": a["bemerkung"],
        "positionen": [{"produkt_id": p["produkt_id"], "menge": p["menge"]} for p in a["positionen"] if p["produkt_id"] in aktive],
    })


def _naechster(db, person: dict) -> dict:
    """Vorgesetzter einer Person – mit Fehler, wenn die Kette hier endet."""
    if person["vorgesetzter_id"] is None:
        raise AblaufFehler(409, "kein_vorgesetzter", name=person["anzeigename"])
    v = benutzer(db, person["vorgesetzter_id"])
    if v is None or not v["aktiv"]:
        raise AblaufFehler(409, "vorgesetzter_inaktiv", name=person["anzeigename"])
    return v


def entscheiden(db, ich: dict, anforderung_id: int, aktion: str, notiz: str = "") -> dict:
    a = db.eins("SELECT * FROM anforderungen WHERE id = ?", (anforderung_id,))
    if a is None:
        raise AblaufFehler(404, "nicht_gefunden")
    recht = entscheider(db, a, ich)
    if recht is None:
        raise AblaufFehler(403, "nicht_zustaendig")
    notiz = (notiz or "").strip()
    if aktion in ("ablehnen", "rueckfrage") and not notiz:
        raise AblaufFehler(400, "notiz_fehlt")
    zustaendig = benutzer(db, a["bearbeiter_id"])  # in dessen Namen wird entschieden (bei Vertretung nicht ich)
    im_namen = recht["im_namen_von"]
    naechster = None
    with db.transaktion():
        if aktion == "ablehnen":
            db.ausfuehren("UPDATE anforderungen SET status = 'abgelehnt', bearbeiter_id = NULL, abgeschlossen = datetime('now') WHERE id = ?",
                          (anforderung_id,))
            _verlauf(db, anforderung_id, ich["id"], "abgelehnt", notiz, im_namen_von=im_namen)
        elif aktion == "rueckfrage":
            db.ausfuehren("UPDATE anforderungen SET status = 'rueckfrage', bearbeiter_id = NULL, stand_rueckfrage = ? WHERE id = ?",
                          (json.dumps(_stand(db, anforderung_id), ensure_ascii=False), anforderung_id))
            _verlauf(db, anforderung_id, ich["id"], "rueckfrage", notiz, im_namen_von=im_namen)
        elif aktion == "genehmigen":
            if grenze_deckt(zustaendig["grenze"], a["summe"]):
                _budget_pruefen(db, a, a["summe"])
                db.ausfuehren("UPDATE anforderungen SET status = 'genehmigt', bearbeiter_id = NULL WHERE id = ?", (anforderung_id,))
                _verlauf(db, anforderung_id, ich["id"], "genehmigt", notiz, im_namen_von=im_namen)
            else:
                naechster = _naechster(db, zustaendig)
                db.ausfuehren("UPDATE anforderungen SET bearbeiter_id = ? WHERE id = ?", (naechster["id"], anforderung_id))
                _verlauf(db, anforderung_id, ich["id"], "befuerwortet", notiz, im_namen_von=im_namen, weiter_an=naechster["id"])
        else:
            raise AblaufFehler(400, "aktion_unbekannt")
    if aktion == "genehmigen" and naechster is not None:
        _benachrichtigen_aufgabe(db, anforderung_id, naechster)
    elif aktion == "genehmigen":
        _benachrichtigen_antragsteller(db, anforderung_id, "genehmigt", notiz)
        _benachrichtigen_genehmigt(db, anforderung_id)
    else:
        _benachrichtigen_antragsteller(db, anforderung_id, "abgelehnt" if aktion == "ablehnen" else "rueckfrage", notiz)
    return laden(db, anforderung_id)


def erledigen(db, ich: dict, anforderung_id: int, notiz: str = "") -> dict:
    a = db.eins("SELECT * FROM anforderungen WHERE id = ?", (anforderung_id,))
    if a is None:
        raise AblaufFehler(404, "nicht_gefunden")
    if not darf_ausfuehren(db, a, ich):
        raise AblaufFehler(403, "nicht_zustaendig")
    if a["status"] != "genehmigt":
        raise AblaufFehler(409, "nicht_genehmigt")
    with db.transaktion():
        db.ausfuehren("UPDATE anforderungen SET status = 'erledigt', frage_von = NULL, abgeschlossen = datetime('now') WHERE id = ?",
                      (anforderung_id,))
        _verlauf(db, anforderung_id, ich["id"], "erledigt", (notiz or "").strip())
    _benachrichtigen_antragsteller(db, anforderung_id, "erledigt", notiz)
    return laden(db, anforderung_id)


def notiz_hinzufuegen(db, ich: dict, anforderung_id: int, notiz: str, frage: bool = False) -> dict:
    """Notiz für alle Beteiligten. Die Ausführenden können damit auch eine Frage an die Antragstellerin stellen
    (die Anforderung bleibt genehmigt); deren nächste Notiz ist dann die Antwort."""
    a = laden(db, anforderung_id)
    if not darf_sehen(db, a, ich):
        raise AblaufFehler(404, "nicht_gefunden")
    if a["status"] == "entwurf":
        raise AblaufFehler(409, "nicht_bearbeitbar")
    notiz = (notiz or "").strip()
    if not notiz:
        raise AblaufFehler(400, "notiz_fehlt")
    if frage:
        if a["status"] != "genehmigt" or not darf_ausfuehren(db, a, ich):
            raise AblaufFehler(403, "nicht_zustaendig")
        aktion = "frage"
    elif a["frage_von"] and a["antragsteller_id"] == ich["id"]:
        aktion = "antwort"
    else:
        aktion = "notiz"
    with db.transaktion():
        _verlauf(db, anforderung_id, ich["id"], aktion, notiz)
        if aktion == "frage":
            db.ausfuehren("UPDATE anforderungen SET frage_von = ? WHERE id = ?", (ich["id"], anforderung_id))
        elif aktion == "antwort":
            db.ausfuehren("UPDATE anforderungen SET frage_von = NULL WHERE id = ?", (anforderung_id,))
    _benachrichtigen_beteiligte(db, anforderung_id, ich, aktion, notiz)
    return laden(db, anforderung_id)


def zurueckholen(db, ich: dict, anforderung_id: int, notiz: str = "") -> dict:
    """Die Antragstellerin holt ihre Anforderung als Entwurf zurück – zum Ändern oder Löschen.
    Danach muss sie neu übermittelt und neu genehmigt werden."""
    a = laden(db, anforderung_id)
    if a["antragsteller_id"] != ich["id"]:
        raise AblaufFehler(404, "nicht_gefunden")
    if a["status"] not in ZURUECKHOLBAR:
        raise AblaufFehler(409, "nicht_zurueckholbar")
    notiz = (notiz or "").strip()
    with db.transaktion():
        db.ausfuehren("""UPDATE anforderungen SET status = 'entwurf', bearbeiter_id = NULL, frage_von = NULL, stand_rueckfrage = NULL,
                         uebermittelt = NULL WHERE id = ?""", (anforderung_id,))
        _verlauf(db, anforderung_id, ich["id"], "zurueckgeholt", notiz)
    # Wer gerade dran war, soll wissen, dass er nichts mehr tun muss
    empfaenger = []
    if a["status"] == "genehmigung" and a["bearbeiter_id"]:
        g = benutzer(db, a["bearbeiter_id"])
        empfaenger = [g["email"], *[v["email"] for v in vertreter_von(db, g["id"])]]
    elif a["status"] == "genehmigt":
        katalog = db.eins("SELECT email FROM kataloge WHERE id = ?", (a["katalog_id"],))
        empfaenger = [katalog["email"], *[p["email"] for p in ausfuehrende(db, a["katalog_id"])]]
    empfaenger = [e for e in empfaenger if e]
    if empfaenger and _ereignis_an(db, "entscheidung"):
        mail.einreihen(db, empfaenger, f"Zurückgezogen: Anforderung Nr. {a['id']} – {a['anlass']}",
                       _text(db, a, f"Guten Tag,\n\n{a['antragsteller']} hat diese Anforderung zurückgezogen. Sie müssen nichts mehr tun.", notiz))
    return laden(db, anforderung_id)


# --------------------------------------------------------------------------- Listen
def liste(db, ich: dict, ansicht: str, status: str | None = None) -> list[dict]:
    basis = """SELECT a.id, a.status, a.summe, a.anlass, a.datum, a.uhrzeit, a.ort, a.erstellt, a.uebermittelt, a.bearbeiter_id,
                      k.name AS katalog, k.sachkonto, s.anzeigename AS antragsteller, g.anzeigename AS bearbeiter,
                      ks.nummer AS kostenstelle_nummer, ks.bezeichnung AS kostenstelle_bezeichnung,
                      COALESCE((SELECT MAX(v.zeit) FROM verlauf v WHERE v.anforderung_id = a.id), a.erstellt) AS seit,
                      a.frage_von, f.anzeigename AS frage_von_name,
                      lv.aktion AS letzte_aktion, lv.notiz AS letzte_notiz, lv.aenderungen AS letzte_aenderungen
                 FROM anforderungen a
                 LEFT JOIN benutzer f ON f.id = a.frage_von
                 LEFT JOIN verlauf lv ON lv.id = (SELECT MAX(x.id) FROM verlauf x WHERE x.anforderung_id = a.id)
                 JOIN kataloge k ON k.id = a.katalog_id
                 JOIN benutzer s ON s.id = a.antragsteller_id
                 LEFT JOIN kostenstellen ks ON ks.id = a.kostenstelle_id
                 LEFT JOIN benutzer g ON g.id = a.bearbeiter_id"""
    bedingungen, werte = [], []
    if ansicht == "meine":
        bedingungen.append("a.antragsteller_id = ?")
        werte.append(ich["id"])
    elif ansicht == "genehmigen":
        ids = [ich["id"], *vertretene(db, ich["id"])]
        bedingungen.append(f"a.status = 'genehmigung' AND a.bearbeiter_id IN ({','.join('?' * len(ids))})")
        werte += ids
    elif ansicht == "ausfuehren":
        kat = kataloge_zum_ausfuehren(db, ich)
        if not kat:
            return []
        bedingungen.append(f"a.katalog_id IN ({','.join('?' * len(kat))}) AND a.status IN ('genehmigt', 'erledigt')")
        werte += kat
    elif ansicht == "entschieden":
        bedingungen.append("a.id IN (SELECT anforderung_id FROM verlauf WHERE (benutzer_id = ? OR im_namen_von = ?) "
                           "AND aktion IN ('genehmigt', 'befuerwortet', 'abgelehnt', 'rueckfrage'))")
        werte += [ich["id"], ich["id"]]
    elif ansicht == "alle":
        if "verwalten" not in ich["rechte"]:
            raise AblaufFehler(403, "keine_berechtigung")
        bedingungen.append("a.status != 'entwurf'")
    else:
        raise AblaufFehler(400, "ansicht_unbekannt")
    if status:
        bedingungen.append("a.status = ?")
        werte.append(status)
    if ansicht == "ausfuehren" and status == "genehmigt":
        reihenfolge = "a.datum IS NULL, a.datum, a.uhrzeit, a.id"  # was zuerst geliefert werden muss, steht oben
    elif ansicht == "genehmigen":
        reihenfolge = "seit, a.id"  # was am längsten wartet, steht oben
    else:
        reihenfolge = "COALESCE(a.uebermittelt, a.erstellt) DESC, a.id DESC"
    sql = basis + " WHERE " + " AND ".join(bedingungen) + f" ORDER BY {reihenfolge} LIMIT 500"
    zeilen = db.alle(sql, tuple(werte))
    if ansicht == "genehmigen":
        vertreten = set(vertretene(db, ich["id"]))
        grenzen: dict[int, float | None] = {}
        for z in zeilen:
            z["vertretung"] = z["bearbeiter_id"] in vertreten
            if z["bearbeiter_id"] not in grenzen:
                grenzen[z["bearbeiter_id"]] = benutzer(db, z["bearbeiter_id"])["grenze"]
            z["endgueltig"] = grenze_deckt(grenzen[z["bearbeiter_id"]], z["summe"])  # Genehmigen oder nur Befürworten?
    return zeilen


def offene_zahlen(db, ich: dict) -> dict:
    ids = [ich["id"], *vertretene(db, ich["id"])]
    genehmigen = db.eins(f"SELECT COUNT(*) AS n FROM anforderungen WHERE status = 'genehmigung' AND bearbeiter_id IN ({','.join('?' * len(ids))})",
                         tuple(ids))["n"]
    kat = kataloge_zum_ausfuehren(db, ich)
    ausfuehren = 0
    if kat:
        ausfuehren = db.eins(f"SELECT COUNT(*) AS n FROM anforderungen WHERE status = 'genehmigt' AND katalog_id IN ({','.join('?' * len(kat))})",
                             tuple(kat))["n"]
    rueckfragen = db.eins("""SELECT COUNT(*) AS n FROM anforderungen
                              WHERE antragsteller_id = ? AND (status = 'rueckfrage' OR (status = 'genehmigt' AND frage_von IS NOT NULL))""",
                          (ich["id"],))["n"]
    return {"genehmigen": genehmigen, "ausfuehren": ausfuehren, "rueckfragen": rueckfragen}


def aufgaben(db, ich: dict) -> dict:
    """Alles für die Startseite: Was muss ich tun, was läuft bei mir?"""
    rueckfragen = db.alle("""
        SELECT a.id, a.status, a.anlass, a.summe, a.datum, a.uhrzeit, k.name AS katalog,
               v.notiz, b.anzeigename AS von, n.anzeigename AS im_namen_von, v.zeit AS seit
          FROM anforderungen a
          JOIN kataloge k ON k.id = a.katalog_id
          LEFT JOIN verlauf v ON v.id = (SELECT MAX(id) FROM verlauf WHERE anforderung_id = a.id AND aktion IN ('rueckfrage', 'frage'))
          LEFT JOIN benutzer b ON b.id = v.benutzer_id
          LEFT JOIN benutzer n ON n.id = v.im_namen_von
         WHERE a.antragsteller_id = ? AND (a.status = 'rueckfrage' OR (a.status = 'genehmigt' AND a.frage_von IS NOT NULL))
         ORDER BY v.zeit""", (ich["id"],))
    for r in rueckfragen:  # „frage“ = Frage der Ausführenden: beantworten in der Ansicht, nicht im Editor
        r["art"] = "rueckfrage" if r.pop("status") == "rueckfrage" else "frage"
    ausfuehren = liste(db, ich, "ausfuehren", "genehmigt") if kataloge_zum_ausfuehren(db, ich) else []
    eigene = liste(db, ich, "meine")
    return {
        "rueckfragen": rueckfragen,
        "genehmigen": liste(db, ich, "genehmigen"),
        "ausfuehren": ausfuehren,
        "entwuerfe": [z for z in eigene if z["status"] == "entwurf"],
        "laufend": [z for z in eigene if z["status"] in ("genehmigung", "genehmigt")],
    }


def tagesliste(db, ich: dict, tag: str) -> dict:
    """Druckliste für die Ausführenden: genehmigte und erledigte Anforderungen eines Tages mit allen Produkten."""
    if "verwalten" in ich["rechte"]:
        kat = [r["id"] for r in db.alle("SELECT id FROM kataloge")]
    else:
        kat = kataloge_zum_ausfuehren(db, ich)
    if not kat:
        raise AblaufFehler(403, "keine_berechtigung")
    ids = [r["id"] for r in db.alle(
        f"""SELECT id FROM anforderungen WHERE datum = ? AND status IN ('genehmigt', 'erledigt')
             AND katalog_id IN ({','.join('?' * len(kat))}) ORDER BY uhrzeit = '', uhrzeit, id""", (tag, *kat))]
    eintraege = [laden(db, i) for i in ids]
    summen: dict[tuple, dict] = {}
    for a in eintraege:
        for p in a["positionen"]:
            e = summen.setdefault((a["katalog"], p["name"], p["einheit"]),
                                  {"katalog": a["katalog"], "name": p["name"], "einheit": p["einheit"], "menge": 0})
            e["menge"] += p["menge"]
    return {"datum": tag, "anforderungen": eintraege, "summen": sorted(summen.values(), key=lambda e: (e["katalog"], e["name"]))}


# --------------------------------------------------------------------------- Erinnerungen
STANDARD_ERINNERUNG_TAGE = 3


def werktage_zwischen(von: date, bis: date) -> int:
    """Anzahl der Werktage (Mo–Fr) nach „von“ bis einschließlich „bis“."""
    n, tag = 0, von
    while tag < bis:
        tag += timedelta(days=1)
        if tag.weekday() < 5:
            n += 1
    return n


def erinnern(db, heute_: date | None = None) -> int:
    """Erinnert an Anforderungen, die seit einigen Werktagen unbearbeitet liegen. Gibt die Zahl der Erinnerungen zurück.

    In Genehmigung → Genehmiger und seine Vertretung, wahlweise mit Kopie an dessen Vorgesetzten.
    Rückfrage      → Antragsteller.
    Tut sich weiter nichts, folgt nach derselben Zahl Werktage die nächste Erinnerung.
    """
    tage = int(db.einstellung("erinnerung_tage", STANDARD_ERINNERUNG_TAGE) or 0)
    heute_ = heute_ or date.today()
    if tage <= 0 or heute_.weekday() >= 5:
        return 0
    anzahl = 0
    for r in db.alle("""SELECT a.id, a.status, a.bearbeiter_id, a.antragsteller_id, a.erinnert,
                               (SELECT MAX(zeit) FROM verlauf v WHERE v.anforderung_id = a.id) AS seit
                          FROM anforderungen a WHERE a.status IN ('genehmigung', 'rueckfrage')"""):
        if not r["seit"]:
            continue
        bezug = max(r["seit"], r["erinnert"] or "")
        # Zeitstempel sind UTC; für das Zählen der Werktage reicht das Datum
        if werktage_zwischen(date.fromisoformat(bezug[:10]), heute_) < tage:
            continue
        seit_tagen = werktage_zwischen(date.fromisoformat(r["seit"][:10]), heute_)
        a = laden(db, r["id"])
        if r["status"] == "genehmigung":
            person = benutzer(db, r["bearbeiter_id"])
            betreff = f"Erinnerung: Anforderung Nr. {a['id']} wartet auf Ihre Entscheidung – {a['anlass']}"
            mail.einreihen(db, person["email"], betreff, _text(
                db, a, f"Hallo {person['anzeigename']},\n\ndiese Anforderung wartet seit {seit_tagen} Werktagen auf Ihre Entscheidung."))
            for v in vertreter_von(db, person["id"]):
                mail.einreihen(db, v["email"], betreff, _text(
                    db, a, f"Hallo {v['anzeigename']},\n\ndiese Anforderung wartet seit {seit_tagen} Werktagen auf die Entscheidung "
                           f"von {person['anzeigename']}. Sie sind derzeit als Vertretung eingetragen."))
            oben = benutzer(db, person["vorgesetzter_id"]) if db.einstellung("erinnerung_vorgesetzter", False) else None
            if oben and oben["aktiv"]:
                mail.einreihen(db, oben["email"], f"Zur Information: Anforderung Nr. {a['id']} wartet bei {person['anzeigename']}", _text(
                    db, a, f"Hallo {oben['anzeigename']},\n\nzur Information: Diese Anforderung wartet seit {seit_tagen} Werktagen "
                           f"auf die Entscheidung von {person['anzeigename']}."))
        else:
            person = benutzer(db, r["antragsteller_id"])
            mail.einreihen(db, person["email"], f"Erinnerung: Rückfrage zu Ihrer Anforderung Nr. {a['id']} – {a['anlass']}", _text(
                db, a, f"Hallo {person['anzeigename']},\n\nzu Ihrer Anforderung gibt es seit {seit_tagen} Werktagen eine Rückfrage. "
                       "Bitte ändern oder ergänzen Sie sie und übermitteln Sie sie erneut."))
        db.ausfuehren("UPDATE anforderungen SET erinnert = datetime('now') WHERE id = ?", (r["id"],))
        anzahl += 1
    return anzahl


# --------------------------------------------------------------------------- Statistik
def statistik(db, von: str | None, bis: str | None, benutzer_id: int | None, katalog_id: int | None,
              kostenstelle_id: int | None) -> dict:
    """Wer hat wie viel angefordert? Gezählt wird ab dem Übermitteln (Entwürfe nicht)."""
    bed, werte = ["a.uebermittelt IS NOT NULL", "a.status != 'entwurf'"], []
    if von:
        bed.append("date(a.uebermittelt) >= ?")
        werte.append(von)
    if bis:
        bed.append("date(a.uebermittelt) <= ?")
        werte.append(bis)
    for spalte, wert in (("antragsteller_id", benutzer_id), ("katalog_id", katalog_id), ("kostenstelle_id", kostenstelle_id)):
        if wert is not None:
            bed.append(f"a.{spalte} = ?")
            werte.append(wert)
    zeilen = db.alle(f"""
        SELECT s.id AS benutzer_id, s.anzeigename AS name,
               COUNT(*) AS anzahl, ROUND(SUM(a.summe), 2) AS summe,
               SUM(a.status IN ('genehmigt', 'erledigt')) AS anzahl_genehmigt,
               ROUND(SUM(CASE WHEN a.status IN ('genehmigt', 'erledigt') THEN a.summe ELSE 0 END), 2) AS summe_genehmigt,
               SUM(a.status = 'abgelehnt') AS anzahl_abgelehnt,
               ROUND(SUM(CASE WHEN a.status = 'abgelehnt' THEN a.summe ELSE 0 END), 2) AS summe_abgelehnt,
               SUM(a.status IN ('genehmigung', 'rueckfrage')) AS anzahl_offen,
               ROUND(SUM(CASE WHEN a.status IN ('genehmigung', 'rueckfrage') THEN a.summe ELSE 0 END), 2) AS summe_offen
          FROM anforderungen a JOIN benutzer s ON s.id = a.antragsteller_id
         WHERE {' AND '.join(bed)}
         GROUP BY s.id ORDER BY summe DESC, s.anzeigename""", tuple(werte))
    gesamt = {k: round(sum(z[k] or 0 for z in zeilen), 2) for k in
              ("anzahl", "summe", "anzahl_genehmigt", "summe_genehmigt", "anzahl_abgelehnt", "summe_abgelehnt", "anzahl_offen", "summe_offen")}
    return {"zeilen": zeilen, "gesamt": gesamt}


# --------------------------------------------------------------------------- E-Mails
def _ereignis_an(db, name: str) -> bool:
    return bool((db.einstellung("mail_ereignisse", {}) or {}).get(name, True))


def _link(db, anforderung_id: int) -> str:
    adresse = (db.einstellung("adresse", "") or "").rstrip("/")
    return f"{adresse}/#/anforderung/{anforderung_id}" if adresse else ""


def _zusammenfassung(a: dict) -> str:
    zeilen = [
        f"Anforderung Nr. {a['id']}: {a['anlass']}",
        f"Katalog: {a['katalog']}",
        f"Antragsteller: {a['antragsteller']}",
        f"Wann: {a['datum'] or '–'} {a['uhrzeit'] or ''}".rstrip(),
        f"Wo: {a['ort'] or '–'}",
        f"Kostenstelle: {a['kostenstelle_nummer'] or '–'} {a['kostenstelle_bezeichnung'] or ''}".rstrip(),
        "",
    ]
    for p in a["positionen"]:
        menge = f"{p['menge']:g}".replace(".", ",")
        nr = f" (Art.-Nr. {p['artikelnummer']})" if p.get("artikelnummer") else ""
        zeilen.append(f"  {menge} {p['einheit']} {p['name']}{nr} à {betrag(p['preis'])} = {betrag(p['preis'] * p['menge'])}")
    zeilen.append(f"Summe: {betrag(a['summe'])}")
    if a["bemerkung"]:
        zeilen += ["", f"Bemerkung: {a['bemerkung']}"]
    return "\n".join(zeilen)


def _text(db, a: dict, einleitung: str, notiz: str = "") -> str:
    teile = [einleitung, ""]
    if notiz:
        teile += [f"Notiz: {notiz}", ""]
    teile.append(_zusammenfassung(a))
    link = _link(db, a["id"])
    if link:
        teile += ["", f"Zur Anforderung: {link}"]
    return "\n".join(teile)


def _benachrichtigen_aufgabe(db, anforderung_id: int, person: dict) -> None:
    if not _ereignis_an(db, "neue_aufgabe"):
        return
    a = laden(db, anforderung_id)
    betreff = f"Bitte genehmigen: Anforderung Nr. {a['id']} – {a['anlass']} ({betrag(a['summe'])})"
    mail.einreihen(db, person["email"], betreff, _text(db, a, f"Hallo {person['anzeigename']},\n\neine Anforderung wartet auf Ihre Entscheidung."))
    for v in vertreter_von(db, person["id"]):
        mail.einreihen(db, v["email"], betreff, _text(
            db, a, f"Hallo {v['anzeigename']},\n\neine Anforderung wartet auf die Entscheidung von {person['anzeigename']}. "
                   "Sie sind derzeit als Vertretung eingetragen."))


def _benachrichtigen_antragsteller(db, anforderung_id: int, was: str, notiz: str = "") -> None:
    if not _ereignis_an(db, "erledigt" if was == "erledigt" else "entscheidung"):
        return
    a = laden(db, anforderung_id)
    person = benutzer(db, a["antragsteller_id"])
    titel = {"genehmigt": "genehmigt", "abgelehnt": "abgelehnt", "rueckfrage": "Rückfrage", "erledigt": "erledigt"}[was]
    einleitung = {
        "genehmigt": "Ihre Anforderung wurde genehmigt.",
        "abgelehnt": "Ihre Anforderung wurde abgelehnt.",
        "rueckfrage": "Zu Ihrer Anforderung gibt es eine Rückfrage. Bitte ergänzen oder ändern Sie sie und übermitteln Sie sie erneut.",
        "erledigt": "Ihre Anforderung wurde ausgeführt und als erledigt gemeldet.",
    }[was]
    mail.einreihen(db, person["email"], f"Anforderung Nr. {a['id']} {titel}: {a['anlass']}",
                   _text(db, a, f"Hallo {person['anzeigename']},\n\n{einleitung}", (notiz or "").strip()))


def _benachrichtigen_beteiligte(db, anforderung_id: int, ich: dict, aktion: str, notiz: str) -> None:
    """Notiz, Frage oder Antwort: an alle, die mit der Anforderung zu tun haben – außer an mich selbst."""
    if not _ereignis_an(db, "notiz"):
        return
    a = laden(db, anforderung_id)
    ids = {a["antragsteller_id"], a["bearbeiter_id"], a["frage_von"]}
    ids |= {r["benutzer_id"] for r in db.alle("SELECT DISTINCT benutzer_id FROM verlauf WHERE anforderung_id = ?", (anforderung_id,))}
    if a["status"] in ("genehmigt", "erledigt"):
        ids |= {p["id"] for p in ausfuehrende(db, a["katalog_id"])}
    ids.discard(None)
    ids.discard(ich["id"])
    einleitung = {
        "frage": f"{ich['anzeigename']} hat eine Frage zu dieser Anforderung. Bitte antworten Sie im Anforderungstool.",
        "antwort": f"{ich['anzeigename']} hat auf Ihre Frage geantwortet.",
        "notiz": f"{ich['anzeigename']} hat eine Notiz zu dieser Anforderung geschrieben.",
    }[aktion]
    titel = {"frage": "Frage", "antwort": "Antwort", "notiz": "Notiz"}[aktion]
    for bid in ids:
        p = benutzer(db, bid)
        if p and p["aktiv"] and p["email"]:
            mail.einreihen(db, p["email"], f"{titel} zu Anforderung Nr. {a['id']}: {a['anlass']}",
                           _text(db, a, f"Hallo {p['anzeigename']},\n\n{einleitung}", notiz))


def _benachrichtigen_genehmigt(db, anforderung_id: int) -> None:
    if not _ereignis_an(db, "genehmigt"):
        return
    a = laden(db, anforderung_id)
    katalog = db.eins("SELECT email FROM kataloge WHERE id = ?", (a["katalog_id"],))
    an = [katalog["email"], *[p["email"] for p in ausfuehrende(db, a["katalog_id"])]]
    mail.einreihen(db, an, f"Genehmigte Anforderung Nr. {a['id']}: {a['anlass']} am {a['datum'] or '–'}",
                   _text(db, a, "Guten Tag,\n\ndiese Anforderung ist genehmigt und kann ausgeführt werden. "
                                "Bitte melden Sie sie nach der Ausführung im Anforderungstool als erledigt."))
