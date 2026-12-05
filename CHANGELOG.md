# Änderungen

## [0.7.1] – 05.12.2026

Wartung: aktuelle Versionen der mitgelieferten Bibliotheken (u. a. FastAPI 0.165, Uvicorn 0.55). An der Bedienung ändert sich nichts.

## [0.7.0] – 30.11.2026

Klarer, wer wo was einträgt – nach einer genauen Durchsicht der Bedienung aus Sicht jeder Rolle.

- **Rückfragen:** Die Antwort schreibt man jetzt direkt unter die Frage, und sie ist Pflicht. Der Genehmiger sieht auf seiner Übersicht „zurück nach Rückfrage“, die Antwort und **was geändert wurde** (z. B. „Brötchen belegt: 20 → 10 Stück“). Die Änderungen stehen auch im Verlauf. Gilt ebenso für Ausnahmeanträge.
- **Notizen bei Anforderungen:** Alle Beteiligten können eine Notiz schreiben, z. B. „nur teilweise geliefert“. Alle anderen bekommen eine E-Mail (abschaltbar unter *Einstellungen → E-Mail*).
- **Frage der Ausführenden:** Die Küche oder andere Ausführende können der Antragstellerin eine Frage stellen, ohne dass die Genehmigung verloren geht. Die Frage steht bei ihr ganz oben auf der Übersicht, sie antwortet mit einem Klick.
- **Zurückholen:** Wer sich vertan hat, holt die eigene Anforderung als Entwurf zurück, solange sie noch nicht erledigt ist. Wer gerade dran war, bekommt eine E-Mail.
- **Kataloge ohne Ausführende:** Genehmigte Anforderungen daraus meldet jetzt die Verwaltung erledigt. Bisher blieben sie für immer offen. Der Admin bekommt auf der Übersicht einen Hinweis.
- **Beschriftungen:** In jedem Dialog steht, wer den Text liest („Deine Frage an Anna Antrag“, „Rückfrage senden“). „Datum“ heißt jetzt „Termin“, mit Hilfetexten zu Termin, Ort und Bemerkung. Auf der Übersicht steht, wann man eine Anforderung und wann einen Ausnahmeantrag stellt. „als Carl Chef“ heißt jetzt „als Vorgesetzte(r)“ bzw. „für Fachstelle Einkauf“.
- **Ausnahmeanträge:** Die Liste öffnet den Reiter, in dem gerade Arbeit liegt. Der Einkauf sieht auf der Übersicht „Bestellt – Lieferung offen“. Am Feld „Lieferant“ steht ein Hinweis auf die Vergleichsangebote.
- Die Ausführenden sehen das Budget der Kostenstelle nicht mehr. Die Benutzerliste zeigt, wer in welcher Fachstelle ist.

## [0.6.0] – 30.11.2026

Besser bedienbar auf dem **Handy** und auf **Laptops mit geringer Auflösung**.

- **Handy:** Tabellen werden zu Karten. Jede Zeile ist ein Block, jeder Wert steht mit seiner Überschrift davor, nichts muss mehr seitlich gewischt werden. Die Produktauswahl ist kompakt: links Name und Preis, rechts das Mengenfeld.
- **Touch:** Größere Knöpfe und Felder. Eingabefelder haben 16 px Schrift, damit das iPhone beim Antippen nicht hineinzoomt.
- Am Menüknopf ☰ steht die Zahl der offenen Aufgaben. Das Menü lässt sich auf niedrigen Bildschirmen scrollen.
- **Kleine Laptops** (z. B. 1366 × 768 mit 125 % Skalierung): Menüpunkte, die nicht mehr in die Leiste passen, wandern in **„Mehr ▾“**. Die Zähler der versteckten Punkte stehen am Knopf, damit keine Aufgabe übersehen wird. Bisher wurden sie einfach abgeschnitten.
- **Dialoge:** „Speichern“ und „Abbrechen“ bleiben unten sichtbar, auch wenn der Dialog höher ist als der Bildschirm.
- Meldungen unten auf dem Handy über die ganze Breite; Kacheln der Übersicht passen auch auf sehr schmale Handys.

## [0.5.0] – 29.11.2026

Neu: **Punchout-Kataloge** – einkaufen direkt im Shop eines Lieferanten.

- Ein Katalog kann jetzt ein **Punchout-Shop** sein. Unterstützt werden **OCI** (Open Catalog Interface, in Deutschland am verbreitetsten) und **cXML**. Zugangsdaten, Zusatzfelder (z. B. Kundennummer) bzw. cXML-Identitäten und Shared Secret trägt der Admin am Katalog ein.
- In der Anforderung führt **„Zum Shop“** in den Shop des Lieferanten. Nach dem Einkauf kommt der Warenkorb mit Artikelnummern und Preisen als Entwurf zurück. Was schon eingetragen war (Anlass, Termin …), bleibt erhalten.
- Mengen lassen sich danach noch ändern und Artikel entfernen. Die Preise kommen fest aus dem Shop. „Neu im Shop einkaufen“ ersetzt den Warenkorb.
- Danach läuft die gewohnte Genehmigungskette mit Freigabegrenzen, Budget, Erledigt-Meldung und E-Mails (mit Artikelnummern).
- Die Rücksprung-Adresse gilt nur einmal und nur wenige Stunden. Übernommen werden nur Euro-Preise.
- Zum Ausprobieren ohne echten Lieferanten: `werkzeuge/testshop.py` (OCI und cXML).

## [0.4.0] – 28.11.2026

Neu nach dem Vergleich mit anderer Einkaufssoftware.

- **Budget je Kostenstelle und Jahr:** Der Admin trägt es unter *Kostenstellen* ein. Genehmiger sehen bei jeder Anforderung und jedem Ausnahmeantrag Budget, Ausgegeben, Gebunden, Beantragt, Frei und was danach noch frei ist. Antragsteller sehen bei der Auswahl der Kostenstelle, wie viel noch frei ist. In den Einstellungen wählbar: nur Hinweis, oder die endgültige Genehmigung sperren, wenn das Budget nicht reicht.
- **Vergleichsangebote** beim Ausnahmeantrag: Lieferant, Betrag, Bemerkung, das gewählte und das günstigste sind markiert. Regel in den Einstellungen: ab einem Betrag eine Mindestzahl Angebote, sonst muss man begründen, warum es weniger sind.
- **„Gewünscht bis“** beim Ausnahmeantrag, sichtbar in der Bestellliste mit „heute“, „morgen“ und „Termin vorbei“.
- **Durchlaufzeiten** unter *Statistik*: wie lange Ausnahmeanträge im Schnitt bei welcher Station liegen, wie viele dort gerade warten und seit wann (Engpass markiert). Dazu die Zeiten bis zur Freigabe bzw. Genehmigung und bis erledigt.
- **Statistik für Ausnahmeanträge** und eine **Budget-Übersicht** aller Kostenstellen.
- **Kopieren:** Jede Anforderung und jeder Ausnahmeantrag lässt sich als neuer Entwurf kopieren.
- **Drucken / PDF:** Die Ansicht einer Anforderung bzw. eines Antrags mit dem ganzen Verlauf lässt sich drucken oder als PDF speichern, ohne Menü und Knöpfe, mit Druckdatum.
- **Excel-Export (CSV)** aller Listen, der Statistiken und der Budgets.
- **Sachkonto/Kostenart:** am Katalog sowie am Ausnahmeantrag. Der Einkauf trägt es beim Bestellen ein, zusammen mit der Bestellnummer.

## [0.3.0] – 27.11.2026

Neu: **Ausnahmeanträge** für alles, was in keinem Katalog steht, zum Beispiel Bürostühle, Glasabfallbehälter oder ein medizinisches Gerät. Jeder sieht jederzeit den ganzen Weg und wo der Antrag gerade liegt.

- **Antrag stellen:** Was, Beschreibung, Bereich, Kostenstelle, Menge und Preis (die Summe rechnet das Tool), laufende Kosten, Lieferant, Begründung, Wirtschaftlichkeit und Anhänge (PDF, Office, Bilder, E-Mails, bis 20 MB je Datei). Jeder darf einen Antrag stellen.
- **Fachstellen** wie Einkauf, IT, Team ISM oder Medizintechnik legt der Admin selbst an, mit Mitgliedern und einer festen Reihenfolge. Eine Fachstelle ist *immer* beteiligt oder *bei Bedarf*. Fachstellen „bei Bedarf“ kreuzt der Antragsteller an, mit einem Hinweis, wann sie dazugehören.
- **Weg:** Zuerst prüft der eigene Vorgesetzte, danach die Fachstellen nacheinander. Der Betrag spielt keine Rolle. Den Weg sieht man schon beim Ausfüllen.
- **Jede Station** kann freigeben, eine Rückfrage stellen, ablehnen oder eine weitere Fachstelle dazuholen. Nach einer Rückfrage geht es bei der Stelle weiter, die gefragt hat. Die bisherigen Freigaben bleiben bestehen.
- **Nach der Freigabe** meldet der Einkauf (oder die festgelegte Fachstelle) *bestellt*, *geliefert* und *erledigt*, jeweils mit Notiz, zum Beispiel der Bestellnummer.
- **Weg des Antrags** in der Ansicht: erledigte Stationen mit Person und Zeitpunkt, die aktuelle markiert, die kommenden grau, bis „erledigt“. Auf dem Handy steht der Weg ganz oben.
- Ausnahmeanträge erscheinen in der Übersicht (Rückfragen, zu prüfen, zu bestellen, Entwürfe, laufend), mit E-Mails, Erinnerungen, Vertretung und Zahl im Browser-Tab.
- Sichtbar ist ein Antrag nur für die Beteiligten: Antragsteller, Vorgesetzter, Mitglieder der beteiligten Fachstellen samt Vertretung, Einkauf ab der Freigabe und Admins.
- Die tägliche Sicherung nimmt die Anhänge mit (Ordner `sicherungennhaenge`).

## [0.2.0] – 27.11.2026

Jeder sieht sofort, was er tun kann und tun muss.

- **Übersicht als Startseite:** Kacheln nur für das, was die Person betrifft: Rückfragen an sie (mit der Frage im Wortlaut), zu genehmigen, auszuführen, nicht übermittelte Entwürfe und die eigenen laufenden Anforderungen. Ist nichts zu tun, steht das dort.
- **Vorher sehen, was ein Klick bewirkt:** Beim Genehmigen steht, ob endgültig genehmigt wird oder an wen die Anforderung weitergeht. Beim Anfordern zeigt das Tool schon während der Eingabe den Genehmigungsweg, zum Beispiel „Carl Chef → Dr. Berta Boss“.
- **Verlauf mit Ausblick:** Unter dem aktuellen Schritt stehen die noch folgenden Stellen bis zur Ausführung.
- **Wartet bei / seit:** In allen Listen steht, bei wem eine Anforderung liegt und seit wann. Ab drei Tagen ist das hervorgehoben.
- **Hinweise statt leerer Seiten,** zum Beispiel wenn kein Vorgesetzter eingetragen ist oder E-Mails nicht verschickt werden konnten.
- **Vertretung als Leiste oben:** „Du vertrittst gerade …“ beziehungsweise „Du wirst gerade vertreten von …“.
- **Erinnerungs-E-Mails** nach einstellbar vielen Werktagen (Standard 3), wahlweise mit Kopie an den Vorgesetzten des Genehmigers.
- **Zahl offener Aufgaben im Browser-Tab,** zum Beispiel „(3) Anforderungstool“.
- **Tagesliste zum Drucken** für die Ausführenden: alle Anforderungen eines Tages mit Produkten und einer Gesamtmenge je Produkt. Die Liste „Ausführen“ ist nach Termin sortiert und markiert „heute“, „morgen“ und „Termin vorbei“.
- **Update aus dem Tool:** Unter *Einstellungen → Update* wird die neue Version geladen, geprüft und installiert. Vorher legt das Tool eine Sicherung an. Admins sehen eine neue Version auch im Menü.

## [0.1.0] – 27.11.2026

Erste Fassung.

- Anforderungen aus Katalogen mit Preisen, Anlass, Termin, Ort, Kostenstelle und Bemerkung. Ein Entwurf lässt sich speichern.
- Genehmigungskette über Vorgesetzte und Freigabegrenzen, mit Befürwortung, Ablehnung, Rückfrage und Selbstgenehmigung.
- Vertretung mit Zeitraum, im Verlauf sichtbar.
- Ausführende melden genehmigte Anforderungen als erledigt.
- Kataloge mit Zuordnung: anfordern, pflegen, ausführen.
- Kostenstellen, Benutzer mit Hierarchie-Ansicht und Hinweisen auf Lücken.
- E-Mail-Versand über SMTP mit Warteschlange, Wiederholung und Ereignis-Schaltern.
- Anmeldung über eigene Konten oder Active Directory.
- Statistik, tägliche Sicherung, Einrichtungsliste für Admins.
