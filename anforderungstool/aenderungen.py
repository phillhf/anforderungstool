"""Was hat sich nach einer Rückfrage geändert? Lesbare Zeilen für den Verlauf, damit Genehmiger nicht selbst vergleichen müssen."""

from __future__ import annotations

from datetime import date

KURZ = 60  # längere Texte (z. B. Begründung) werden nur als „geändert“ gemeldet


def datum(wert: str | None) -> str:
    if not wert:
        return ""
    try:
        return date.fromisoformat(wert).strftime("%d.%m.%Y")
    except ValueError:
        return wert


def zahl(wert: float | None) -> str:
    if wert is None:
        return ""
    return f"{wert:g}".replace(".", ",")


def geld(wert: float | None) -> str:
    if wert is None:
        return ""
    return f"{wert:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def felder(alt: dict, neu: dict, namen: dict[str, str]) -> list[str]:
    zeilen = []
    for schluessel, name in namen.items():
        a, n = str(alt.get(schluessel) or ""), str(neu.get(schluessel) or "")
        if a == n:
            continue
        if len(a) > KURZ or len(n) > KURZ or "\n" in a or "\n" in n:
            zeilen.append(f"{name} geändert")
        else:
            zeilen.append(f"{name}: {a or '–'} → {n or '–'}")
    return zeilen


def mengen(alt: dict[str, list], neu: dict[str, list]) -> list[str]:
    """alt/neu: Name → [Menge, Einheit]"""
    zeilen = []
    for name, (menge, einheit) in neu.items():
        if name not in alt:
            zeilen.append(f"Neu: {zahl(menge)} {einheit} {name}")
        elif alt[name][0] != menge:
            zeilen.append(f"{name}: {zahl(alt[name][0])} → {zahl(menge)} {einheit}")
    for name in alt:
        if name not in neu:
            zeilen.append(f"Entfernt: {name}")
    return zeilen


def liste(alt: list[str], neu: list[str], name: str) -> list[str]:
    """z. B. angekreuzte Fachstellen oder Vergleichsangebote"""
    dazu = [x for x in neu if x not in alt]
    weg = [x for x in alt if x not in neu]
    zeilen = []
    if dazu:
        zeilen.append(f"{name} neu: {', '.join(dazu)}")
    if weg:
        zeilen.append(f"{name} entfernt: {', '.join(weg)}")
    return zeilen
