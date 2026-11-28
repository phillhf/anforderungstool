// Kostenstellen: Nummer, Bezeichnung und Budget je Jahr (dieses und nächstes Jahr)

import { api, bestaetigen, fehlerMelden, formularDialog, geld, h, heute, leeren, t } from "./basis.js";

export async function zeigeKostenstellen(wurzel) {
  const jahr = Number(heute().slice(0, 4));
  const [liste, diesesJahr, naechstesJahr] = await Promise.all([api("kostenstellen"), api(`budgets?jahr=${jahr}`), api(`budgets?jahr=${jahr + 1}`)]);
  const budget = new Map(diesesJahr.map((b) => [b.id, b]));
  const budgetNaechstes = new Map(naechstesJahr.map((b) => [b.id, b.budget]));
  const neu = () => zeigeKostenstellen(wurzel);

  const dialog = (k) => formularDialog({
    titel: k ? t("kostenstelle.bearbeiten") : t("kostenstelle.neu"),
    felder: [
      { name: "nummer", label: t("kostenstelle.nummer"), wert: k?.nummer, pflicht: true, attr: { maxLength: 40 } },
      { name: "bezeichnung", label: t("kostenstelle.bezeichnung"), wert: k?.bezeichnung, attr: { maxLength: 200 } },
      { name: "aktiv", label: t("kostenstelle.aktiv"), typ: "haken", wert: k ? !!k.aktiv : true },
      { typ: "ueberschrift", label: t("budget.ueberschrift") },
      { name: "budget", label: t("budget.feld", { jahr }), typ: "number", wert: k ? budget.get(k.id)?.budget ?? "" : "", attr: { min: 0, step: "0.01" },
        hilfe: t("budget.feld_hilfe") },
      { name: "budget_naechstes", label: t("budget.feld", { jahr: jahr + 1 }), typ: "number", wert: k ? budgetNaechstes.get(k.id) ?? "" : "",
        attr: { min: 0, step: "0.01" } },
    ],
    speichern: async (w) => {
      const daten = { nummer: w.nummer, bezeichnung: w.bezeichnung, aktiv: w.aktiv };
      const id = k ? (await api(`kostenstellen/${k.id}`, { methode: "PUT", daten }), k.id) : (await api("kostenstellen", { methode: "POST", daten })).id;
      await api(`kostenstellen/${id}/budget`, { methode: "PUT", daten: { jahr, betrag: w.budget } });
      await api(`kostenstellen/${id}/budget`, { methode: "PUT", daten: { jahr: jahr + 1, betrag: w.budget_naechstes } });
      return true;
    },
  }).then((r) => r && neu());

  const budgetZelle = (k) => {
    const b = budget.get(k.id);
    if (!b || b.budget === null) return h("td.betrag.gedimmt", "–");
    return h("td.betrag", geld(b.budget), h(`small${b.frei < 0 ? ".negativ" : ".gedimmt"}`, { style: { display: "block" } }, t("budget.frei_kurz", { frei: geld(b.frei) })));
  };

  leeren(
    wurzel,
    h("div.seitenkopf", h("h1", t("kostenstelle.titel")), h("button.knopf", { onclick: () => dialog(null) }, t("kostenstelle.neu"))),
    h("div.box",
      h("p.hinweis", t("kostenstelle.hilfe"), " ", t("budget.kostenstelle_hilfe")),
      !liste.length ? h("p.leer", t("kostenstelle.leer")) : h("table.tabelle",
        h("thead", h("tr", h("th", t("kostenstelle.nummer")), h("th", t("kostenstelle.bezeichnung")), h("th.betrag", t("budget.feld", { jahr })), h("th"))),
        h("tbody", liste.map((k) => h(`tr${k.aktiv ? "" : ".inaktiv"}`,
          h("td", k.nummer, k.aktiv ? null : h("span.marke-klein.grau", t("allgemein.inaktiv"))),
          h("td", k.bezeichnung),
          budgetZelle(k),
          h("td.aktionen",
            h("button.knopf-flach", { onclick: () => dialog(k) }, t("allgemein.bearbeiten")),
            h("button.knopf-flach.gefahr", {
              onclick: async () => {
                if (!(await bestaetigen(t("kostenstelle.loeschen_frage", { nummer: k.nummer })))) return;
                try {
                  await api(`kostenstellen/${k.id}`, { methode: "DELETE" });
                  neu();
                } catch (e) {
                  fehlerMelden(e);
                }
              },
            }, t("allgemein.loeschen"))))))))
  );
}
