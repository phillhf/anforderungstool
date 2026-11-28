"""Budgets je Kostenstelle, Auswertungen (Ausnahmeanträge, Durchlaufzeiten) und Export als CSV für Excel.

Budget (Einstellung „budget_modus“: „hinweis“ oder „stopp“):
  Für jede Kostenstelle kann der Admin ein Budget je Kalenderjahr eintragen. Gezählt werden Katalog-Anforderungen
  und Ausnahmeanträge nach dem Jahr des Übermittelns:
    ausgegeben = erledigt (Katalog) bzw. geliefert/erledigt (Ausnahme)
    gebunden   = genehmigt, aber noch nicht erledigt bzw. freigegeben/bestellt
    beantragt  = noch in der Genehmigung oder Rückfrage
    frei       = Budget − ausgegeben − gebunden
  Bei „stopp“ ist die endgültige Genehmigung/Freigabe gesperrt, wenn die Summe nicht mehr ins freie Budget passt.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone

MODI = ("hinweis", "stopp")

_ANF = {"ausgegeben": ("erledigt",), "gebunden": ("genehmigt",), "beantragt": ("genehmigung", "rueckfrage")}
_AUS = {"ausgegeben": ("geliefert", "erledigt"), "gebunden": ("freigegeben", "bestellt"), "beantragt": ("pruefung", "rueckfrage")}


# --------------------------------------------------------------------------- Budget
def budget_modus(db) -> str:
    m = db.einstellung("budget_modus", "hinweis")
    return m if m in MODI else "hinweis"


def _jahr(zeit: str | None) -> int:
    return int((zeit or date.today().isoformat())[:4])


def budget_stand(db, kostenstelle_id: int | None, jahr: int) -> dict | None:
    """Stand des Budgets einer Kostenstelle in einem Jahr, oder None, wenn kein Budget eingetragen ist."""
    if kostenstelle_id is None:
        return None
    b = db.eins("SELECT betrag FROM kostenstelle_budgets WHERE kostenstelle_id = ? AND jahr = ?", (kostenstelle_id, jahr))
    if b is None:
        return None
    stand = {"jahr": jahr, "budget": b["betrag"]}
    for teil in ("ausgegeben", "gebunden", "beantragt"):
        summe = 0.0
        for tabelle, status in (("anforderungen", _ANF[teil]), ("ausnahmen", _AUS[teil])):
            summe += db.eins(f"""SELECT COALESCE(SUM(summe), 0) AS s FROM {tabelle}
                                  WHERE kostenstelle_id = ? AND status IN ({','.join('?' * len(status))})
                                    AND strftime('%Y', COALESCE(uebermittelt, erstellt)) = ?""",
                             (kostenstelle_id, *status, str(jahr)))["s"]
        stand[teil] = round(summe, 2)
    stand["frei"] = round(stand["budget"] - stand["ausgegeben"] - stand["gebunden"], 2)
    return stand


def budget_fuer(db, a: dict) -> dict | None:
    """Budgetstand für die Ansicht einer Anforderung bzw. eines Ausnahmeantrags, mit „frei danach“."""
    stand = budget_stand(db, a.get("kostenstelle_id"), _jahr(a.get("uebermittelt")))
    if stand is None:
        return None
    noch_offen = a["status"] in ("entwurf", "genehmigung", "rueckfrage", "pruefung")
    stand["frei_danach"] = round(stand["frei"] - a["summe"], 2) if noch_offen else None
    stand["modus"] = budget_modus(db)
    return stand


def budget_reicht(db, a: dict) -> tuple[bool, dict | None]:
    """Darf die Anforderung endgültig genehmigt werden? Nur im Modus „stopp“ kann das Nein sein."""
    stand = budget_stand(db, a.get("kostenstelle_id"), _jahr(a.get("uebermittelt")))
    if stand is None or budget_modus(db) != "stopp":
        return True, stand
    return stand["frei"] + 1e-9 >= a["summe"], stand


def budgets(db, jahr: int) -> list[dict]:
    zeilen = []
    for k in db.alle("SELECT id, nummer, bezeichnung, aktiv FROM kostenstellen ORDER BY nummer"):
        stand = budget_stand(db, k["id"], jahr)
        zeilen.append({**k, "aktiv": bool(k["aktiv"]), **(stand or {"jahr": jahr, "budget": None})})
    return zeilen


# --------------------------------------------------------------------------- Statistik Ausnahmeanträge
def ausnahme_statistik(db, von: str | None, bis: str | None, benutzer_id: int | None, kostenstelle_id: int | None) -> dict:
    bed, werte = ["a.uebermittelt IS NOT NULL"], []
    if von:
        bed.append("date(a.uebermittelt) >= ?")
        werte.append(von)
    if bis:
        bed.append("date(a.uebermittelt) <= ?")
        werte.append(bis)
    for spalte, wert in (("antragsteller_id", benutzer_id), ("kostenstelle_id", kostenstelle_id)):
        if wert is not None:
            bed.append(f"a.{spalte} = ?")
            werte.append(wert)
    frei = "('freigegeben', 'bestellt', 'geliefert', 'erledigt')"
    zeilen = db.alle(f"""
        SELECT s.id AS benutzer_id, s.anzeigename AS name,
               COUNT(*) AS anzahl, ROUND(SUM(a.summe), 2) AS summe,
               SUM(a.status IN {frei}) AS anzahl_genehmigt,
               ROUND(SUM(CASE WHEN a.status IN {frei} THEN a.summe ELSE 0 END), 2) AS summe_genehmigt,
               SUM(a.status = 'abgelehnt') AS anzahl_abgelehnt,
               ROUND(SUM(CASE WHEN a.status = 'abgelehnt' THEN a.summe ELSE 0 END), 2) AS summe_abgelehnt,
               SUM(a.status IN ('pruefung', 'rueckfrage')) AS anzahl_offen,
               ROUND(SUM(CASE WHEN a.status IN ('pruefung', 'rueckfrage') THEN a.summe ELSE 0 END), 2) AS summe_offen
          FROM ausnahmen a JOIN benutzer s ON s.id = a.antragsteller_id
         WHERE {' AND '.join(bed)}
         GROUP BY s.id ORDER BY summe DESC, s.anzeigename""", tuple(werte))
    gesamt = {k: round(sum(z[k] or 0 for z in zeilen), 2) for k in
              ("anzahl", "summe", "anzahl_genehmigt", "summe_genehmigt", "anzahl_abgelehnt", "summe_abgelehnt", "anzahl_offen", "summe_offen")}
    return {"zeilen": zeilen, "gesamt": gesamt}


# --------------------------------------------------------------------------- Durchlaufzeiten
def _zeit(text: str) -> datetime:
    return datetime.fromisoformat(text.replace(" ", "T")[:19])


def _tage(sekunden: float) -> float:
    return round(sekunden / 86400, 1)


def _gruppe(werte: list[float]) -> dict:
    return {"anzahl": len(werte), "schnitt": _tage(sum(werte) / len(werte)) if werte else None, "laengste": _tage(max(werte)) if werte else None}


def durchlaufzeiten(db, von: str | None, bis: str | None, jetzt: datetime | None = None) -> dict:
    """Wie lange liegen Anträge wo? Zeit in Tagen (Kalendertage), Rückfragen zählen nicht zur Station.

    Ausnahmeanträge je Station (Fachstelle bzw. „Vorgesetzte“), dazu gesamt bis Freigabe und Freigabe bis erledigt.
    Katalog-Anforderungen: Übermitteln bis Genehmigung, Genehmigung bis erledigt je Katalog.
    Gezählt werden Anträge, die im Zeitraum übermittelt wurden.
    """
    jetzt = jetzt or datetime.now(timezone.utc).replace(tzinfo=None)
    bed, werte = ["a.uebermittelt IS NOT NULL"], []
    if von:
        bed.append("date(a.uebermittelt) >= ?")
        werte.append(von)
    if bis:
        bed.append("date(a.uebermittelt) <= ?")
        werte.append(bis)
    reihenfolge = {r["name"]: r["reihenfolge"] for r in db.alle("SELECT name, reihenfolge FROM fachstellen")}
    fachstellen = set(reihenfolge)

    # Ausnahmeanträge: Verlauf abschreiten
    stationen: dict[str, list[float]] = {}
    offen: dict[str, list[float]] = {}
    bis_freigabe, bis_erledigt = [], []
    for a in db.alle(f"SELECT a.id, a.status, a.uebermittelt FROM ausnahmen a WHERE {' AND '.join(bed)}", tuple(werte)):
        beginn, station, freigabe = None, None, None
        for v in db.alle("SELECT zeit, aktion, station, weiter_an FROM ausnahme_verlauf WHERE ausnahme_id = ? ORDER BY id", (a["id"],)):
            t = _zeit(v["zeit"])
            if v["aktion"] in ("uebermittelt", "erneut_uebermittelt"):
                beginn, station = t, v["weiter_an"]
            elif v["aktion"] in ("freigegeben", "rueckfrage", "abgelehnt") and beginn is not None:
                name = v["station"] if v["station"] in fachstellen else "__vorgesetzte"
                stationen.setdefault(name, []).append((t - beginn).total_seconds())
                beginn, station = (t, v["weiter_an"]) if v["aktion"] == "freigegeben" and v["weiter_an"] else (None, None)
            elif v["aktion"] == "endgueltig_freigegeben":
                freigabe = t
                bis_freigabe.append((t - _zeit(a["uebermittelt"])).total_seconds())
            elif v["aktion"] == "erledigt" and freigabe is not None:
                bis_erledigt.append((t - freigabe).total_seconds())
        if a["status"] == "pruefung" and beginn is not None and station:
            name = station if station in fachstellen else "__vorgesetzte"
            offen.setdefault(name, []).append((jetzt - beginn).total_seconds())
    ausnahmen = []
    for name in sorted(set(stationen) | set(offen), key=lambda n: (n != "__vorgesetzte", reihenfolge.get(n, 0), n)):
        z = {"station": name, **_gruppe(stationen.get(name, []))}
        o = offen.get(name, [])
        z["offen"] = len(o)
        z["aeltester_offen"] = _tage(max(o)) if o else None
        ausnahmen.append(z)

    # Katalog-Anforderungen
    genehmigung, ausfuehrung = [], {}
    for a in db.alle(f"""SELECT a.id, a.uebermittelt, k.name AS katalog FROM anforderungen a JOIN kataloge k ON k.id = a.katalog_id
                          WHERE {' AND '.join(bed)}""", tuple(werte)):
        beginn, genehmigt = None, None
        for v in db.alle("SELECT zeit, aktion FROM verlauf WHERE anforderung_id = ? ORDER BY id", (a["id"],)):
            t = _zeit(v["zeit"])
            if v["aktion"] in ("uebermittelt", "erneut_uebermittelt"):
                beginn = t
            elif v["aktion"] in ("genehmigt", "selbst_genehmigt") and beginn is not None:
                genehmigung.append((t - beginn).total_seconds())
                genehmigt = t
            elif v["aktion"] == "rueckfrage":
                beginn = None
            elif v["aktion"] == "erledigt" and genehmigt is not None:
                ausfuehrung.setdefault(a["katalog"], []).append((t - genehmigt).total_seconds())
    return {
        "ausnahmen": ausnahmen,
        "ausnahmen_bis_freigabe": _gruppe(bis_freigabe),
        "ausnahmen_bis_erledigt": _gruppe(bis_erledigt),
        "katalog_genehmigung": _gruppe(genehmigung),
        "katalog_ausfuehrung": [{"katalog": k, **_gruppe(v)} for k, v in sorted(ausfuehrung.items())],
    }


# --------------------------------------------------------------------------- CSV
def csv_bytes(spalten: list[tuple[str, str]], zeilen: list[dict]) -> bytes:
    """CSV für Excel: Semikolon, Dezimalkomma, UTF-8 mit BOM. spalten = [(schlüssel, überschrift), …]"""
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    w.writerow([titel for _, titel in spalten])
    for z in zeilen:
        reihe = []
        for schluessel, _ in spalten:
            wert = z.get(schluessel)
            if isinstance(wert, bool):
                wert = "ja" if wert else "nein"
            elif isinstance(wert, float):
                wert = f"{wert:.2f}".replace(".", ",")
            elif wert is None:
                wert = ""
            reihe.append(wert)
        w.writerow(reihe)
    return ("﻿" + puffer.getvalue()).encode("utf-8")
