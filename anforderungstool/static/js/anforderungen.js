// Anforderungen: Listen (meine, genehmigen, ausführen, alle), Anlegen/Bearbeiten und Ansicht mit Verlauf

import {
  api, bestaetigen, datumText, fehlerMelden, formularDialog, geld, grenzeDeckt, h, heute, leeren, melden, nummer, seitMarke, statusMarke, t,
  terminMarke, wegAnzeige, wegBerechnen, zeitText, zustand,
} from "./basis.js";
import { budgetBox, druckKnopf, exportKnopf } from "./basis.js";
import { wartetBei } from "./start.js";

// ---------------------------------------------------------------- Listen
const FILTER = {
  meine: ["", "entwurf", "genehmigung", "rueckfrage", "genehmigt", "erledigt", "abgelehnt"],
  genehmigen: null,
  ausfuehren: ["genehmigt", "erledigt"],
  alle: ["", "genehmigung", "rueckfrage", "genehmigt", "erledigt", "abgelehnt"],
};

export async function zeigeListe(wurzel, ansicht) {
  const ich = zustand.ich;
  let status = FILTER[ansicht]?.[0] ?? "";
  // Genehmiger sehen offene Aufgaben und darunter, was sie schon entschieden haben
  let unteransicht = ansicht;

  const kopf = h(
    "div.seitenkopf",
    h("div", h("h1", t(`liste.titel.${ansicht}`)), h("p.untertitel", t(`liste.hilfe.${ansicht}`))),
    ansicht === "meine" && ich.kataloge.length ? h("a.knopf", { href: "#/anforderung/neu" }, t("liste.neu")) : null,
    ansicht === "ausfuehren" ? h("a.knopf.rand", { href: `#/ausfuehren/druck/${heute()}` }, `🖨 ${t("druck.knopf")}`) : null
  );
  const hinweis = ansicht === "meine" && !ich.kataloge.length ? h("div.info", t("liste.keine_kataloge")) : null;
  const reiter = h("div.reiter");
  const box = h("div.box");
  const exportHalter = h("div.export-zeile");
  leeren(wurzel, kopf, hinweis, reiter, box, exportHalter);

  function reiterAufbauen() {
    if (ansicht === "genehmigen") {
      leeren(reiter, [["genehmigen", t("liste.offen")], ["entschieden", t("liste.entschieden")]].map(([wert, text]) =>
        h("a", { href: "#", class: unteransicht === wert ? "aktiv" : "", onclick: (e) => { e.preventDefault(); unteransicht = wert; laden(); } }, text)));
      return;
    }
    leeren(reiter, FILTER[ansicht].map((s) =>
      h("a", { href: "#", class: status === s ? "aktiv" : "", onclick: (e) => { e.preventDefault(); status = s; laden(); } },
        s ? t(`status.${s}`) : t("liste.alle_status"))));
  }

  async function laden() {
    reiterAufbauen();
    leeren(exportHalter, exportKnopf(`anforderungen?ansicht=${unteransicht}${status && ansicht !== "genehmigen" ? `&status=${status}` : ""}`));
    let zeilen;
    try {
      zeilen = await api(`anforderungen?ansicht=${unteransicht}${status && ansicht !== "genehmigen" ? `&status=${status}` : ""}`);
    } catch (e) {
      fehlerMelden(e);
      return;
    }
    if (!zeilen.length) {
      leeren(box, h("p.leer", t(`liste.leer.${unteransicht}`)));
      return;
    }
    const mitAntragsteller = ansicht !== "meine";
    const offeneAufgabe = unteransicht === "genehmigen";
    leeren(
      box,
      h(
        "div.tabelle-rahmen",
        h(
          "table.tabelle",
          h("thead", h("tr",
            h("th", t("feld.nummer")), h("th", t("feld.anlass")), h("th.weg-schmal", t("feld.katalog")),
            mitAntragsteller ? h("th", t("feld.antragsteller")) : null,
            h("th.weg-schmal", t("feld.termin")), h("th.betrag", t("feld.summe")), h("th", t("feld.status")))),
          h("tbody", zeilen.map((z) =>
            h("tr.klickbar", { onclick: () => (location.hash = `#/anforderung/${z.id}`) },
              h("td", nummer(z.id)),
              h("td", z.anlass || h("span.gedimmt", t("liste.ohne_anlass")), z.vertretung ? h("span.marke-klein.gelb", t("liste.vertretung")) : null),
              h("td.weg-schmal", z.katalog),
              mitAntragsteller ? h("td", z.antragsteller) : null,
              h(ansicht === "ausfuehren" ? "td" : "td.weg-schmal", z.datum ? `${datumText(z.datum)}${z.uhrzeit ? `, ${z.uhrzeit}` : ""}` : "–",
                ansicht === "ausfuehren" && z.status === "genehmigt" ? terminMarke(z.datum) : null),
              h("td.betrag", geld(z.summe)),
              h("td.status-zelle",
                offeneAufgabe ? h("span.status.genehmigung", t(z.endgueltig ? "aktion.genehmigen" : "aktion.befuerworten")) : statusMarke(z.status),
                naechsterSchritt(z, unteransicht))
            )))
        )
      )
    );
  }
  await laden();
}

/** Zweite Zeile in der Statusspalte: bei wem es liegt und seit wann */
function naechsterSchritt(z, ansicht) {
  if (["erledigt", "abgelehnt"].includes(z.status)) return null;
  if (z.status === "entwurf") return h("small.schritt", t("liste.noch_uebermitteln"));
  if (ansicht === "genehmigen") return h("small.schritt", t("liste.wartet"), " ", seitMarke(z.seit));
  if (z.status === "genehmigt" && z.frage_von_name) {
    // Frage der Ausführenden an die Antragstellerin
    return h("small.schritt", ansicht === "meine" ? h("strong.dran", t("liste.frage_beantworten"))
      : h("span.dran", t("liste.frage_offen", { name: z.antragsteller })), " · ", seitMarke(z.seit));
  }
  const meinZug = ansicht === "meine" && z.status === "rueckfrage";
  return h("small.schritt", meinZug ? h("strong.dran", t("liste.du_bist_dran")) : wartetBei(z), " · ", seitMarke(z.seit));
}

// ---------------------------------------------------------------- Einzelne Anforderung
export async function zeigeAnforderung(wurzel, [id, modus]) {
  if (id === "neu") return zeigeEditor(wurzel, null);
  const a = await api(`anforderungen/${id}`);
  if (modus === "bearbeiten" && a.aktionen.includes("bearbeiten")) return zeigeEditor(wurzel, a);
  zeigeAnsicht(wurzel, a);
}

function kopfdaten(a) {
  const eintrag = (titel, wert) => h("div", h("dt", titel), h("dd", wert || "–"));
  return h(
    "dl.kopfdaten",
    eintrag(t("feld.anlass"), a.anlass),
    eintrag(t("feld.termin"), a.datum ? `${datumText(a.datum)}${a.uhrzeit ? `, ${a.uhrzeit}` : ""}` : ""),
    eintrag(t("feld.ort"), a.ort),
    eintrag(t("feld.katalog"), a.katalog),
    eintrag(t("feld.kostenstelle"), a.kostenstelle_nummer ? `${a.kostenstelle_nummer} ${a.kostenstelle_bezeichnung || ""}` : ""),
    eintrag(t("feld.antragsteller"), a.antragsteller),
    a.sachkonto ? eintrag(t("feld.sachkonto"), a.sachkonto) : null,
    a.bemerkung ? eintrag(t("feld.bemerkung"), a.bemerkung) : null
  );
}

function positionstabelle(positionen, summe) {
  return h(
    "div.tabelle-rahmen",
    h(
      "table.tabelle",
      h("thead", h("tr", h("th", t("feld.produkt")), h("th.betrag", t("feld.menge")), h("th.betrag", t("feld.preis")), h("th.betrag", t("feld.betrag")))),
      h("tbody", positionen.map((p) =>
        h("tr", h("td", p.name, p.artikelnummer ? h("small.gedimmt", ` · ${t("punchout.artikelnummer", { nr: p.artikelnummer })}`) : null),
          h("td.betrag", `${String(p.menge).replace(".", ",")} ${p.einheit}`), h("td.betrag", geld(p.preis)), h("td.betrag", geld(p.preis * p.menge))))),
      h("tfoot", h("tr", h("td", { colSpan: 3 }, t("feld.summe")), h("td.betrag", geld(summe))))
    )
  );
}

const FARBE = { uebermittelt: "blau", erneut_uebermittelt: "blau", selbst_genehmigt: "gruen", genehmigt: "gruen", befuerwortet: "gelb",
  rueckfrage: "gelb", abgelehnt: "rot", erledigt: "blau", frage: "gelb", antwort: "blau" };

/** „Was wurde geändert?“ nach einer Rückfrage – eine Zeile je Änderung */
export function aenderungenListe(text) {
  if (!text) return null;
  return h("div.aenderungen", h("small", t("verlauf.geaendert")), h("ul", text.split("\n").map((z) => h("li", z))));
}

function zeitleiste(a) {
  const punkte = a.verlauf.map((v) => {
    let titel = t(`verlauf.${v.aktion}`);
    if (v.weiter_an) titel += ` – ${t("verlauf.weiter_an", { name: v.weiter_an })}`;
    if (v.summe !== null && v.summe !== undefined && v.aktion.endsWith("uebermittelt")) titel += ` (${geld(v.summe)})`;
    const wer = v.im_namen_von ? t("verlauf.in_vertretung", { name: v.benutzer, fuer: v.im_namen_von }) : v.benutzer;
    return h(`li.${FARBE[v.aktion] || ""}`, h("strong", titel), h("small", `${wer} · ${zeitText(v.zeit)}`), v.notiz ? h("p.notiz", v.notiz) : null,
      aenderungenListe(v.aenderungen));
  });
  // offener nächster Schritt
  let offen = null;
  if (a.status === "genehmigung") offen = t("verlauf.wartet_auf", { name: a.bearbeiter });
  else if (a.status === "rueckfrage") offen = t("verlauf.wartet_antragsteller", { name: a.antragsteller });
  else if (a.status === "genehmigt" && a.frage_von_name) offen = t("verlauf.wartet_antwort", { name: a.antragsteller, von: a.frage_von_name });
  else if (a.status === "genehmigt") offen = t(a.ohne_ausfuehrende ? "verlauf.wartet_ausfuehrung_verwaltung" : "verlauf.wartet_ausfuehrung", { katalog: a.katalog });
  if (offen) {
    const zusatz = a.status === "genehmigung" && a.bearbeiter_vertretung?.length ? t("verlauf.vertretung_aktiv", { namen: a.bearbeiter_vertretung.join(", ") }) : null;
    const seit = a.verlauf.length ? a.verlauf[a.verlauf.length - 1].zeit : a.erstellt;
    punkte.push(h("li.jetzt", h("strong", offen), h("small", seitMarke(seit), zusatz ? ` · ${zusatz}` : "")));
  }
  // Was danach noch kommt: weitere Stellen der Genehmigungskette, dann die Ausführung
  if (a.status === "genehmigung") {
    const weg = wegBerechnen(a.kette, a.summe);
    for (const s of weg.stationen.slice(1)) {
      punkte.push(h("li.spaeter", h("span", t(s.endgueltig ? "verlauf.danach_endgueltig" : "verlauf.danach_befuerworten", { name: s.name }))));
    }
    if (!weg.erreichbar) punkte.push(h("li.spaeter.problem", h("span", t("verlauf.weg_endet"))));
    else punkte.push(h("li.spaeter", h("span", t(a.ohne_ausfuehrende ? "verlauf.danach_verwaltung" : "verlauf.danach_ausfuehrung", { katalog: a.katalog }))));
  } else if (a.status === "rueckfrage") {
    punkte.push(h("li.spaeter", h("span", t("verlauf.danach_neu"))));
  }
  if (!punkte.length) return h("p.leer", t("verlauf.leer"));
  return h("ol.zeitleiste", punkte);
}

function zeigeAnsicht(wurzel, a) {
  const aktionen = aktionsleiste(a, (neu) => zeigeAnsicht(wurzel, neu));
  const darfKopieren = zustand.ich.kataloge.some((k) => k.id === a.katalog_id);
  leeren(
    wurzel,
    h("div.seitenkopf",
      h("div", h("a.knopf-flach.nicht-drucken", { href: "javascript:history.back()" }, `← ${t("allgemein.zurueck")}`),
        h("h1", `${nummer(a.id)} · ${a.anlass || t("liste.ohne_anlass")} `, statusMarke(a.status)),
        h("p.nur-drucken.gedimmt", t("druck.gedruckt", { zeit: new Date().toLocaleString("de-DE") }))),
      h("div.knopfreihe.nicht-drucken",
        darfKopieren ? h("button.knopf-flach", { onclick: () => kopieren(`anforderungen/${a.id}/kopie`, (id) => `#/anforderung/${id}/bearbeiten`) },
          `⧉ ${t("kopie.knopf")}`) : null,
        druckKnopf())),
    aktionen,
    h("div.spalten",
      h("div", h("div.box", h("h2", t("anforderung.angaben")), kopfdaten(a)), h("div.box", h("h2", t("anforderung.positionen")), positionstabelle(a.positionen, a.summe)),
        budgetBox(a.budget, a.kostenstelle_nummer), notizBox(a, (neu) => zeigeAnsicht(wurzel, neu))),
      h("div.box", h("h2", t("anforderung.verlauf")), zeitleiste(a)))
  );
}

/**
 * Notiz an alle Beteiligten – z. B. „bitte ins Fach legen“ oder „nur teilweise geliefert“.
 * Die Ausführenden können damit auch eine Frage an die Antragstellerin stellen, ohne dass die Genehmigung verloren geht.
 */
function notizBox(a, neu) {
  if (!a.aktionen.includes("notiz")) return null;
  const ich = zustand.ich;
  const istAntragsteller = a.antragsteller_id === ich.id;
  const offeneFrage = a.status === "genehmigt" && a.frage_von_name;
  // Die Antwort auf eine offene Frage steht schon oben in der Aktionsleiste
  if (offeneFrage && istAntragsteller) return null;
  const feld = h("textarea", { rows: 3, maxLength: 2000, placeholder: t("anforderung.notiz_beispiel") });
  const senden = async (frage) => {
    if (!feld.value.trim()) {
      feld.classList.add("fehlt");
      feld.focus();
      return;
    }
    try {
      const r = await api(`anforderungen/${a.id}/notiz`, { methode: "POST", daten: { notiz: feld.value, frage } });
      zustand.zaehler?.();
      melden(t(frage ? "anforderung.erfolg.frage" : "anforderung.erfolg.notiz"));
      neu(r);
    } catch (e) {
      fehlerMelden(e);
    }
  };
  return h("div.box.nicht-drucken",
    h("h2", t("anforderung.notiz_titel")),
    h("p.hinweis", t(a.aktionen.includes("frage") ? "anforderung.notiz_hilfe_ausfuehrung" : "anforderung.notiz_hilfe", { name: a.antragsteller })),
    feld,
    h("div.knopfreihe", { style: { marginTop: "8px" } },
      h("button.knopf.rand", { onclick: () => senden(false) }, t("anforderung.notiz_senden")),
      a.aktionen.includes("frage") && !offeneFrage
        ? h("button.knopf.rand", { onclick: () => senden(true) }, t("anforderung.frage_senden", { name: a.antragsteller })) : null));
}

/** Neuen Entwurf als Kopie anlegen und gleich zum Bearbeiten öffnen */
export async function kopieren(pfad, ziel) {
  try {
    const { id } = await api(pfad, { methode: "POST" });
    melden(t("kopie.angelegt"));
    location.hash = ziel(id);
  } catch (e) {
    fehlerMelden(e);
  }
}

/** Kleiner Hinweis unter der Kostenstellen-Auswahl: wie viel Budget ist noch frei? */
export function budgetHinweis(select) {
  const el = h("small.budget-hinweis");
  const zeigen = async () => {
    leeren(el);
    if (!select.value) return;
    try {
      const { stand } = await api(`kostenstellen/${select.value}/budget`);
      if (stand) leeren(el, t("budget.kurz", { frei: geld(stand.frei), budget: geld(stand.budget), jahr: stand.jahr }));
      el.classList.toggle("negativ", !!stand && stand.frei < 0);
    } catch {}
  };
  select.addEventListener("change", zeigen);
  zeigen();
  return el;
}

function aktionsleiste(a, neu) {
  const k = a.aktionen;
  const ich = zustand.ich;
  const knoepfe = [];
  let text = null;
  const ausfuehren = async (pfad, daten) => {
    try {
      const ergebnis = await api(`anforderungen/${a.id}/${pfad}`, { methode: "POST", daten });
      zustand.zaehler?.();
      return ergebnis;
    } catch (e) {
      fehlerMelden(e);
      return null;
    }
  };
  if (k.includes("bearbeiten")) {
    if (a.status === "rueckfrage") text = t("anforderung.rueckfrage_text");
    else text = t("anforderung.entwurf_text");
    knoepfe.push(h("a.knopf.rand", { href: `#/anforderung/${a.id}/bearbeiten` }, t("aktion.bearbeiten")));
    knoepfe.push(h("button.knopf", { onclick: () => uebermittelnDialog(a).then((r) => r && neu(r)) }, t(a.status === "rueckfrage" ? "aktion.erneut_uebermitteln" : "aktion.uebermitteln")));
  }
  // Frage der Ausführenden: die Antragstellerin antwortet direkt hier
  if (a.status === "genehmigt" && a.frage_von_name && a.antragsteller_id === ich.id) {
    const frage = [...a.verlauf].reverse().find((v) => v.aktion === "frage");
    const antwort = h("textarea", { rows: 3, maxLength: 2000, placeholder: t("anforderung.antwort_beispiel") });
    return h("div.aktionsleiste.frage",
      h("div.frage-text",
        h("strong", t("anforderung.frage_von", { name: a.frage_von_name })),
        frage ? h("p.notiz", frage.notiz) : null,
        h("label.feld.pflicht", h("span", t("anforderung.deine_antwort", { name: a.frage_von_name })), antwort),
        h("div.knopfreihe",
          h("button.knopf", {
            onclick: async () => {
              if (!antwort.value.trim()) {
                antwort.classList.add("fehlt");
                antwort.focus();
                return;
              }
              const r = await ausfuehren("notiz", { notiz: antwort.value });
              if (r) {
                melden(t("anforderung.erfolg.antwort"));
                neu(r);
              }
            },
          }, t("anforderung.antwort_senden")),
          zurueckholenKnopf(a, ausfuehren, neu))));
  }
  if (a.status === "genehmigt" && a.frage_von_name && k.includes("erledigen")) {
    text = t("anforderung.frage_wartet", { name: a.antragsteller });
  }
  if (k.includes("zurueckholen")) {
    if (!text) text = t(`anforderung.zurueckholen_text.${a.status}`, { name: a.bearbeiter || "", katalog: a.katalog });
    knoepfe.push(zurueckholenKnopf(a, ausfuehren, neu));
  }
  if (k.includes("loeschen")) {
    knoepfe.push(h("button.knopf-flach.gefahr", {
      onclick: async () => {
        if (!(await bestaetigen(t("anforderung.loeschen_frage")))) return;
        try {
          await api(`anforderungen/${a.id}`, { methode: "DELETE" });
          location.hash = "#/anforderungen";
        } catch (e) {
          fehlerMelden(e);
        }
      },
    }, t("allgemein.loeschen")));
  }
  if (k.includes("genehmigen")) {
    const grenze = a.bearbeiter_grenze;
    const reicht = grenzeDeckt(grenze, a.summe);
    const naechste = (a.kette || [])[1];
    const weiterMoeglich = reicht || (naechste && naechste.aktiv !== false);
    text = [
      a.vertretung_fuer ? h("strong", `${t("anforderung.du_vertrittst", { name: a.vertretung_fuer })} `) : null,
      reicht ? t("anforderung.grenze_reicht", { grenze: grenze === null ? t("benutzer.unbegrenzt") : geld(grenze) })
        : weiterMoeglich ? t("anforderung.grenze_reicht_nicht", { grenze: geld(grenze), name: naechste.name })
        : h("span.fehlertext", t("anforderung.grenze_reicht_nicht_ende", { grenze: geld(grenze) })),
    ];
    const entscheiden = (aktion, pflicht) => {
      const name = aktion === "genehmigen" && !reicht ? t("aktion.befuerworten") : t(`aktion.${aktion}`);
      // Wer liest den Text? Das steht direkt am Feld.
      const art = aktion === "genehmigen" ? (reicht ? "genehmigen" : "befuerworten") : aktion;
      return formularDialog({
        titel: name,
        felder: [{ name: "notiz", label: t(`anforderung.dialog.${art}.label`, { name: a.antragsteller }), typ: "textfeld", pflicht,
          hilfe: t(`anforderung.dialog.${art}.hilfe`, { name: a.antragsteller }) }],
        speichernText: t(`anforderung.dialog.${art}.knopf`),
        speichern: async (w) => {
          if (pflicht && !w.notiz.trim()) throw new Error(t("fehler.notiz_fehlt"));
          return api(`anforderungen/${a.id}/entscheidung`, { methode: "POST", daten: { aktion, notiz: w.notiz } });
        },
      }).then((r) => {
        if (r && r.id) {
          zustand.zaehler?.();
          melden(t(`anforderung.erfolg.${aktion === "genehmigen" && r.status === "genehmigung" ? "befuerwortet" : aktion}`));
          neu(r);
        }
      });
    };
    if (weiterMoeglich) knoepfe.push(h("button.knopf.gruen", { onclick: () => entscheiden("genehmigen", false) }, reicht ? t("aktion.genehmigen") : t("aktion.befuerworten")));
    knoepfe.push(h("button.knopf.rand", { onclick: () => entscheiden("rueckfrage", true) }, t("aktion.rueckfrage")));
    knoepfe.push(h("button.knopf.gefahr", { onclick: () => entscheiden("ablehnen", true) }, t("aktion.ablehnen")));
  }
  if (k.includes("erledigen")) {
    text = t("anforderung.erledigen_text");
    knoepfe.push(h("button.knopf.gruen", {
      onclick: () => formularDialog({
        titel: t("aktion.erledigen"),
        felder: [{ name: "notiz", label: t("anforderung.dialog.erledigen.label", { name: a.antragsteller }), typ: "textfeld",
          hilfe: t("anforderung.dialog.erledigen.hilfe") }],
        speichernText: t("aktion.erledigen"),
        speichern: (w) => api(`anforderungen/${a.id}/erledigt`, { methode: "POST", daten: w }),
      }).then((r) => {
        if (r && r.id) {
          zustand.zaehler?.();
          melden(t("anforderung.erfolg.erledigt"));
          neu(r);
        }
      }),
    }, t("aktion.erledigen")));
  }
  if (!knoepfe.length && !text) return null;
  return h("div.aktionsleiste", text ? h("p", text) : null, knoepfe);
}

function zurueckholenKnopf(a, ausfuehren, neu) {
  return h("button.knopf-flach", {
    onclick: async () => {
      const r = await formularDialog({
        titel: t("aktion.zurueckholen"),
        felder: [{ typ: "element", name: "_info", lesen: () => null, element: h("p", t("anforderung.zurueckholen_frage")) },
          { name: "notiz", label: t("anforderung.dialog.zurueckholen.label"), typ: "textfeld" }],
        speichernText: t("aktion.zurueckholen"),
        speichern: (w) => api(`anforderungen/${a.id}/zurueckholen`, { methode: "POST", daten: { notiz: w.notiz || "" } }),
      });
      if (r && r.id) {
        zustand.zaehler?.();
        melden(t("anforderung.erfolg.zurueckgeholt"));
        location.hash = `#/anforderung/${a.id}/bearbeiten`;
      }
    },
  }, `↩ ${t("aktion.zurueckholen")}`);
}

/** antwort: aus dem Editor schon ausgefüllt – sonst fragt der Dialog danach (Pflicht nach einer Rückfrage) */
async function uebermittelnDialog(a, antwort = null) {
  const rueckfrage = a.status === "rueckfrage" ? [...a.verlauf].reverse().find((v) => v.aktion === "rueckfrage") : null;
  const fragender = rueckfrage ? rueckfrage.im_namen_von || rueckfrage.benutzer : "";
  const felder = rueckfrage && !antwort
    ? [{ name: "notiz", label: t("anforderung.deine_antwort", { name: fragender }), typ: "textfeld", pflicht: true }] : [];
  const ergebnis = await formularDialog({
    titel: t(a.status === "rueckfrage" ? "aktion.erneut_uebermitteln" : "aktion.uebermitteln"),
    felder: [{ typ: "element", name: "_info", lesen: () => null,
      element: h("div", h("p", t("anforderung.uebermitteln_frage", { summe: geld(a.summe) })), wegHinweis(a.summe)) }, ...felder],
    speichernText: t("aktion.uebermitteln"),
    speichern: (w) => {
      const notiz = antwort || w.notiz || "";
      if (rueckfrage && !notiz.trim()) throw new Error(t("fehler.antwort_fehlt"));
      return api(`anforderungen/${a.id}/uebermitteln`, { methode: "POST", daten: { notiz } });
    },
  });
  if (ergebnis && ergebnis.id) {
    zustand.zaehler?.();
    melden(t(ergebnis.status === "genehmigt" ? "anforderung.erfolg.selbst_genehmigt" : "anforderung.erfolg.uebermittelt"));
    return ergebnis;
  }
  return null;
}

/** Was passiert beim Übermitteln? Sofort genehmigt oder an wen es geht. */
function wegHinweis(summe) {
  const ich = zustand.ich;
  if (!summe) return null;
  if (grenzeDeckt(ich.grenze, summe)) return h("p.weg-hinweis.gut", t("editor.weg_selbst"));
  const weg = wegBerechnen(ich.kette, summe);
  if (!weg.erreichbar) return h("p.weg-hinweis.problem", t("editor.weg_keiner"));
  return h("p.weg-hinweis", t("editor.weg"), " ", wegAnzeige(weg));
}

// ---------------------------------------------------------------- Anlegen und Bearbeiten
async function zeigeEditor(wurzel, a) {
  const ich = zustand.ich;
  const kostenstellen = await api("kostenstellen");
  const kataloge = ich.kataloge;
  if (!kataloge.length) {
    leeren(wurzel, h("div.info", t("liste.keine_kataloge")));
    return;
  }
  let katalogId = a?.katalog_id ?? (kataloge.length === 1 ? kataloge[0].id : null);
  const mengen = new Map((a?.positionen || []).map((p) => [p.produkt_id, p.menge]));

  const feld = (name, el, pflicht = false, hilfe = null) =>
    h(`label.feld${pflicht ? ".pflicht" : ""}`, h("span", t(`feld.${name}`)), el, hilfe ? h("small", hilfe) : null);
  const eingaben = {
    anlass: h("input", { value: a?.anlass || "", maxLength: 200, placeholder: t("editor.anlass_beispiel") }),
    datum: h("input", { type: "date", value: a?.datum || "" }),
    uhrzeit: h("input", { type: "time", value: a?.uhrzeit || "" }),
    ort: h("input", { value: a?.ort || "", maxLength: 200, placeholder: t("editor.ort_beispiel") }),
    kostenstelle_id: h("select",
      h("option", { value: "" }, t("editor.bitte_waehlen")),
      kostenstellen.map((k) => h("option", { value: k.id, selected: k.id === (a ? a.kostenstelle_id : ich.kostenstelle_id) }, `${k.nummer} ${k.bezeichnung}`))),
    bemerkung: h("textarea", { maxLength: 2000, rows: 3, placeholder: t("editor.bemerkung_beispiel") }, a?.bemerkung || ""),
  };
  // Nach einer Rückfrage: die Antwort gehört direkt unter die Frage – nicht versteckt in den Übermitteln-Dialog
  const rueckfrage = a?.status === "rueckfrage" ? [...a.verlauf].reverse().find((v) => v.aktion === "rueckfrage") : null;
  const fragender = rueckfrage ? rueckfrage.im_namen_von || rueckfrage.benutzer : "";
  const antwortFeld = rueckfrage ? h("textarea", { rows: 3, maxLength: 2000, placeholder: t("anforderung.antwort_beispiel") }) : null;
  const katalogAuswahl = h("select", {
    onchange: async (e) => {
      if ((mengen.size || shopPositionen.length) && !(await bestaetigen(t("editor.katalog_wechseln"), t("editor.wechseln")))) {
        e.target.value = katalogId ?? "";
        return;
      }
      mengen.clear();
      shopPositionen = [];
      katalogId = e.target.value ? Number(e.target.value) : null;
      produkteLaden();
    },
  }, katalogId === null ? h("option", { value: "" }, t("editor.bitte_waehlen")) : null,
  kataloge.map((k) => h("option", { value: k.id, selected: k.id === katalogId }, k.name)));

  const produktBox = h("div");
  const summeEl = h("div.summe");
  const wegEl = h("div.weg-box");
  const fehlerEl = h("p.fehlertext", { hidden: true });
  let produkte = [];

  function summeZeigen() {
    let s = 0;
    if (istPunchout()) for (const p of shopPositionen) s += p.menge * p.preis;
    else for (const p of produkte) s += (mengen.get(p.id) || 0) * p.preis;
    s = Math.round(s * 100) / 100;
    summeEl.textContent = `${t("feld.summe")}: ${geld(s)}`;
    leeren(wegEl, wegHinweis(s));
  }

  // Punchout: Positionen aus dem Shop-Warenkorb (Menge änderbar, Artikel entfernbar, Preise fest)
  let shopPositionen = (a?.positionen || []).filter((p) => p.produkt_id === null).map((p) => ({ ...p }));
  const istPunchout = () => kataloge.find((k) => k.id === katalogId)?.art === "punchout";

  async function zumShop() {
    fehlerEl.hidden = true;
    try {
      const id = await speichern(); // Angaben nicht verlieren: erst als Entwurf sichern
      location.href = `api/punchout/${katalogId}/start?anforderung_id=${id}`;
    } catch (e) {
      fehlerEl.textContent = e.message;
      fehlerEl.hidden = false;
    }
  }

  function shopZeigen(k) {
    const name = k?.name || kataloge.find((x) => x.id === katalogId)?.name || "";
    if (!shopPositionen.length) {
      leeren(produktBox, h("div.punchout-start", h("p", t("punchout.editor_leer", { name })),
        h("button.knopf", { type: "button", onclick: zumShop }, `🛒 ${t("punchout.zum_shop", { name })}`)));
      summeZeigen();
      return;
    }
    leeren(produktBox,
      h("p.hinweis", t("punchout.editor_hilfe")),
      h("div.tabelle-rahmen", h("table.tabelle.auswahl",
        h("thead", h("tr", h("th", t("feld.produkt")), h("th.betrag", t("feld.preis")), h("th.betrag", t("feld.menge")), h("th.betrag", t("feld.betrag")), h("th"))),
        h("tbody", shopPositionen.map((p) => {
          const betrag = h("td.betrag", geld(p.menge * p.preis));
          return h("tr",
            h("td.produkt-name", p.name, p.artikelnummer ? h("small", t("punchout.artikelnummer", { nr: p.artikelnummer })) : null),
            h("td.betrag", `${geld(p.preis)} / ${p.einheit}`),
            h("td.betrag", h("input.menge", { type: "number", min: 0, step: "any", value: p.menge, oninput: (e) => {
              p.menge = Number(e.target.value.replace(",", ".")) || 0;
              betrag.textContent = geld(p.menge * p.preis);
              summeZeigen();
            } })),
            betrag,
            h("td.aktionen", h("button.knopf-flach.gefahr", { type: "button", title: t("allgemein.loeschen"), onclick: () => {
              shopPositionen = shopPositionen.filter((x) => x !== p);
              shopZeigen(k);
            } }, "✕")));
        })))),
      h("div.knopfreihe", { style: { marginTop: "10px" } },
        h("button.knopf.rand", { type: "button", onclick: zumShop }, `🛒 ${t("punchout.neu_einkaufen", { name })}`),
        h("small.gedimmt", t("punchout.neu_einkaufen_hilfe"))));
    summeZeigen();
  }

  async function produkteLaden() {
    if (!katalogId) {
      leeren(produktBox, h("p.leer", t("editor.erst_katalog")));
      summeEl.textContent = "";
      return;
    }
    if (istPunchout()) return shopZeigen(null);
    const k = await api(`kataloge/${katalogId}`);
    produkte = k.produkte.filter((p) => p.aktiv);
    if (!produkte.length) {
      leeren(produktBox, h("p.leer", t("editor.keine_produkte")));
      summeZeigen();
      return;
    }
    leeren(
      produktBox,
      k.beschreibung ? h("p.hinweis", k.beschreibung) : null,
      h("div.tabelle-rahmen", h("table.tabelle.auswahl",
        h("thead", h("tr", h("th", t("feld.produkt")), h("th.betrag", t("feld.preis")), h("th.betrag", t("feld.menge")), h("th.betrag", t("feld.betrag")))),
        h("tbody", produkte.map((p) => {
          const betrag = h("td.betrag", geld((mengen.get(p.id) || 0) * p.preis));
          const menge = h("input.menge", {
            type: "number", min: 0, step: "any", value: mengen.get(p.id) || "", placeholder: "0",
            oninput: (e) => {
              const m = Number(e.target.value.replace(",", ".")) || 0;
              if (m > 0) mengen.set(p.id, m);
              else mengen.delete(p.id);
              betrag.textContent = geld(m * p.preis);
              summeZeigen();
            },
          });
          return h("tr", h("td.produkt-name", p.name, p.beschreibung ? h("small", p.beschreibung) : null),
            h("td.betrag", `${geld(p.preis)} / ${p.einheit}`), h("td.betrag", menge), betrag);
        }))))
    );
    // Produkte, die es nicht mehr gibt, fallen aus der Anforderung
    for (const pid of [...mengen.keys()]) if (!produkte.some((p) => p.id === pid)) mengen.delete(pid);
    summeZeigen();
  }

  function daten() {
    return {
      katalog_id: katalogId,
      kostenstelle_id: eingaben.kostenstelle_id.value ? Number(eingaben.kostenstelle_id.value) : null,
      anlass: eingaben.anlass.value.trim(),
      datum: eingaben.datum.value || null,
      uhrzeit: eingaben.uhrzeit.value,
      ort: eingaben.ort.value.trim(),
      bemerkung: eingaben.bemerkung.value.trim(),
      positionen: istPunchout()
        ? shopPositionen.filter((p) => p.menge > 0).map((p) => ({ position_id: p.id, menge: p.menge }))
        : [...mengen].map(([produkt_id, menge]) => ({ produkt_id, menge })),
    };
  }

  async function speichern() {
    fehlerEl.hidden = true;
    const d = daten();
    if (!d.katalog_id) throw new Error(t("editor.erst_katalog"));
    if (a) {
      await api(`anforderungen/${a.id}`, { methode: "PUT", daten: d });
      return a.id;
    }
    const { id } = await api("anforderungen", { methode: "POST", daten: d });
    a = { id, status: "entwurf" };
    history.replaceState(null, "", `#/anforderung/${id}/bearbeiten`);
    return id;
  }

  function pflichtPruefen() {
    const d = daten();
    const fehlt = [];
    for (const [name, el] of [["anlass", eingaben.anlass], ["termin", eingaben.datum], ["ort", eingaben.ort], ["kostenstelle", eingaben.kostenstelle_id]]) {
      const leer = name === "kostenstelle" ? !d.kostenstelle_id : name === "termin" ? !d.datum : !d[name];
      el.classList.toggle("fehlt", leer);
      if (leer) fehlt.push(t(`feld.${name}`));
    }
    if (!d.positionen.length) fehlt.push(t("editor.mindestens_ein_produkt"));
    if (antwortFeld) {
      antwortFeld.classList.toggle("fehlt", !antwortFeld.value.trim());
      if (!antwortFeld.value.trim()) fehlt.unshift(t("editor.deine_antwort_kurz"));
    }
    return fehlt;
  }

  const knopfSpeichern = h("button.knopf.rand", {
    onclick: async () => {
      try {
        const id = await speichern();
        melden(t("editor.gespeichert"));
        location.hash = `#/anforderung/${id}`;
      } catch (e) {
        fehlerEl.textContent = e.message;
        fehlerEl.hidden = false;
      }
    },
  }, t("editor.entwurf_speichern"));
  const knopfUebermitteln = h("button.knopf", {
    onclick: async () => {
      const fehlt = pflichtPruefen();
      if (fehlt.length) {
        fehlerEl.textContent = t("editor.fehlt", { felder: fehlt.join(", ") });
        fehlerEl.hidden = false;
        return;
      }
      try {
        const id = await speichern();
        const aktuell = await api(`anforderungen/${id}`);
        const r = await uebermittelnDialog(aktuell, antwortFeld ? antwortFeld.value.trim() : null);
        if (r) location.hash = `#/anforderung/${id}`;
      } catch (e) {
        fehlerEl.textContent = e.message;
        fehlerEl.hidden = false;
      }
    },
  }, t(a?.status === "rueckfrage" ? "aktion.erneut_uebermitteln" : "aktion.uebermitteln"));

  leeren(
    wurzel,
    h("div.seitenkopf", h("h1", a ? `${nummer(a.id)} ${t("editor.bearbeiten")}` : t("editor.neu"))),
    rueckfrage ? h("div.warnung.rueckfrage-box",
      h("strong", t("editor.rueckfrage_von", { name: fragender })), h("p.notiz", rueckfrage.notiz),
      h("p.hinweis", t("editor.rueckfrage_hilfe", { name: fragender })),
      h("label.feld.pflicht", h("span", t("anforderung.deine_antwort", { name: fragender })), antwortFeld)) : null,
    h("div.box",
      h("h2", t("editor.schritt_katalog")),
      kataloge.length > 1 || !katalogId ? feld("katalog", katalogAuswahl, true) : h("p", h("strong", kataloge[0].name)),
      produktBox, summeEl, wegEl),
    h("div.box",
      h("h2", t("editor.schritt_angaben")),
      h("div.raster", feld("anlass", eingaben.anlass, true), feld("termin", eingaben.datum, true, t("editor.termin_hilfe")),
        feld("uhrzeit", eingaben.uhrzeit, false, t("editor.uhrzeit_hilfe")),
        feld("ort", eingaben.ort, true, t("editor.ort_hilfe")), h("div", feld("kostenstelle", eingaben.kostenstelle_id, true), budgetHinweis(eingaben.kostenstelle_id))),
      feld("bemerkung", eingaben.bemerkung, false, t("editor.bemerkung_hilfe"))),
    fehlerEl,
    h("div.knopfreihe", knopfUebermitteln, knopfSpeichern, h("a.knopf-flach", { href: a ? `#/anforderung/${a.id}` : "#/anforderungen" }, t("allgemein.abbrechen")))
  );
  await produkteLaden();
}

// ---------------------------------------------------------------- Tagesliste für die Ausführenden
export async function zeigeTagesliste(wurzel, tag) {
  tag = /^\d{4}-\d{2}-\d{2}$/.test(tag || "") ? tag : heute();
  const d = await api(`tagesliste?datum=${tag}`);
  const datum = h("input", { type: "date", value: tag, onchange: (e) => e.target.value && (location.hash = `#/ausfuehren/druck/${e.target.value}`) });
  const menge = (m) => String(m).replace(".", ",");
  leeren(
    wurzel,
    h("div.seitenkopf.nicht-drucken",
      h("div", h("a.knopf-flach", { href: "#/ausfuehren" }, `← ${t("allgemein.zurueck")}`), h("h1", t("druck.titel"))),
      h("div.knopfreihe", datum, h("button.knopf", { onclick: () => window.print() }, `🖨 ${t("druck.drucken")}`))),
    h("div.druckblatt",
      h("h1.nur-drucken", `${t("druck.titel")} – ${datumText(tag)}`),
      !d.anforderungen.length ? h("p.leer", t("druck.leer", { datum: datumText(tag) })) : [
        h("h2", t("druck.gesamt")),
        h("table.tabelle.druck-summen",
          h("thead", h("tr", h("th", t("feld.katalog")), h("th", t("feld.produkt")), h("th.betrag", t("feld.menge")))),
          h("tbody", d.summen.map((x) => h("tr", h("td", x.katalog), h("td", x.name), h("td.betrag", `${menge(x.menge)} ${x.einheit}`))))),
        h("h2", t("druck.einzeln", { n: d.anforderungen.length })),
        d.anforderungen.map((a) => h("section.druck-eintrag",
          h("div.druck-kopf",
            h("strong", `${a.uhrzeit || "–"} · ${a.ort || "–"}`),
            h("span", `${nummer(a.id)} · ${a.anlass}`),
            a.status === "erledigt" ? h("span.status.erledigt", t("status.erledigt")) : h("span.haken-feld", "☐")),
          h("div.druck-zeile", `${a.katalog} · ${t("feld.antragsteller")}: ${a.antragsteller} · ${t("feld.kostenstelle")}: ${a.kostenstelle_nummer || "–"}`),
          h("ul.druck-positionen", a.positionen.map((p) => h("li", `${menge(p.menge)} ${p.einheit} ${p.name}`))),
          a.bemerkung ? h("div.druck-zeile", `${t("feld.bemerkung")}: ${a.bemerkung}`) : null)),
      ])
  );
}
