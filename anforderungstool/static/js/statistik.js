// Statistik: Katalog-Anforderungen, Ausnahmeanträge, Durchlaufzeiten (wo hängt es?) und Budgets je Kostenstelle

import { api, darf, exportKnopf, fehlerMelden, geld, h, heute, leeren, t } from "./basis.js";

const REITER = ["katalog", "ausnahmen", "durchlauf", "budgets"];

export async function zeigeStatistik(wurzel, [reiter = "katalog"]) {
  if (!REITER.includes(reiter)) reiter = "katalog";
  const filter = await api("statistik/filter");
  const jahr = heute().slice(0, 4);
  const von = h("input", { type: "date", value: `${jahr}-01-01` });
  const bis = h("input", { type: "date", value: heute() });
  const auswahl = (liste, text) => h("select", h("option", { value: "" }, t("statistik.alle")), liste.map((x) => h("option", { value: x.id }, text(x))));
  const person = auswahl(filter.benutzer, (b) => b.anzeigename);
  const katalog = auswahl(filter.kataloge, (k) => k.name);
  const ks = auswahl(filter.kostenstellen, (k) => `${k.nummer} ${k.bezeichnung}`);
  const budgetJahr = h("input", { type: "number", min: 2000, max: 2200, value: jahr, style: { width: "110px" } });
  const ergebnis = h("div");
  const feld = (name, el) => h("label.feld", h("span", t(`statistik.${name}`)), el);

  const filterFelder = {
    katalog: [feld("von", von), feld("bis", bis), feld("person", person), feld("katalog", katalog), feld("kostenstelle", ks)],
    ausnahmen: [feld("von", von), feld("bis", bis), feld("person", person), feld("kostenstelle", ks)],
    durchlauf: [feld("von", von), feld("bis", bis)],
    budgets: [feld("jahr", budgetJahr)],
  }[reiter];

  function parameter() {
    const p = new URLSearchParams();
    if (von.value) p.set("von", von.value);
    if (bis.value) p.set("bis", bis.value);
    if (reiter !== "durchlauf" && person.value) p.set("benutzer_id", person.value);
    if (reiter === "katalog" && katalog.value) p.set("katalog_id", katalog.value);
    if (reiter !== "durchlauf" && ks.value) p.set("kostenstelle_id", ks.value);
    return p;
  }

  async function laden() {
    try {
      if (reiter === "katalog") summenTabelle(await api(`statistik?${parameter()}`), `statistik?art=katalog&${parameter()}`, "statistik.hilfe");
      else if (reiter === "ausnahmen") summenTabelle(await api(`statistik/ausnahmen?${parameter()}`), `statistik?art=ausnahmen&${parameter()}`, "statistik.hilfe_ausnahmen");
      else if (reiter === "durchlauf") durchlauf(await api(`statistik/durchlauf?${parameter()}`));
      else budgets(await api(`budgets?jahr=${budgetJahr.value}`));
    } catch (e) {
      fehlerMelden(e);
    }
  }

  function summenTabelle(s, exportPfad, hilfe) {
    if (!s.zeilen.length) return leeren(ergebnis, h("div.box", h("p.leer", t("statistik.leer"))));
    const paar = (anzahl, summe) => [h("td.betrag", anzahl || 0), h("td.betrag", geld(summe || 0))];
    leeren(ergebnis, h("div.box", h("div.tabelle-rahmen", h("table.tabelle",
      h("thead",
        h("tr", h("th"), h("th.betrag", { colSpan: 2 }, t("statistik.gesamt")), h("th.betrag", { colSpan: 2 }, t(reiter === "ausnahmen" ? "statistik.freigegeben" : "statistik.genehmigt")),
          h("th.betrag", { colSpan: 2 }, t("statistik.abgelehnt")), h("th.betrag", { colSpan: 2 }, t("statistik.offen"))),
        h("tr", h("th", t("feld.antragsteller")), [1, 2, 3, 4].map(() => [h("th.betrag", t("statistik.anzahl")), h("th.betrag", t("statistik.summe"))]))),
      h("tbody", s.zeilen.map((z) => h("tr", h("td", z.name), paar(z.anzahl, z.summe), paar(z.anzahl_genehmigt, z.summe_genehmigt),
        paar(z.anzahl_abgelehnt, z.summe_abgelehnt), paar(z.anzahl_offen, z.summe_offen)))),
      h("tfoot", h("tr", h("td", t("statistik.summe_alle")), paar(s.gesamt.anzahl, s.gesamt.summe), paar(s.gesamt.anzahl_genehmigt, s.gesamt.summe_genehmigt),
        paar(s.gesamt.anzahl_abgelehnt, s.gesamt.summe_abgelehnt), paar(s.gesamt.anzahl_offen, s.gesamt.summe_offen)))
    )), h("p.hinweis", t(hilfe)), exportKnopf(exportPfad)));
  }

  function durchlauf(d) {
    const tage = (x) => (x === null || x === undefined ? "–" : x === 0 ? t("statistik.unter_tag") : t("statistik.tage", { n: String(x).replace(".", ",") }));
    const stationName = (s) => (s === "__vorgesetzte" ? t("statistik.vorgesetzte") : s);
    const langsamste = Math.max(0, ...d.ausnahmen.map((z) => z.schnitt || 0));
    leeren(ergebnis,
      h("div.box", h("h2", t("statistik.durchlauf_ausnahmen")), h("p.hinweis", t("statistik.durchlauf_hilfe")),
        !d.ausnahmen.length ? h("p.leer", t("statistik.leer")) : h("div.tabelle-rahmen", h("table.tabelle",
          h("thead", h("tr", h("th", t("statistik.station")), h("th.betrag", t("statistik.geprueft")), h("th.betrag", t("statistik.schnitt")),
            h("th.betrag", t("statistik.laengste")), h("th.betrag", t("statistik.liegen_jetzt")), h("th.betrag", t("statistik.aeltester")))),
          h("tbody", d.ausnahmen.map((z) => h("tr",
            h("td", stationName(z.station), z.schnitt && z.schnitt === langsamste && d.ausnahmen.length > 1 ? h("span.marke-klein.gelb", t("statistik.engpass")) : null),
            h("td.betrag", z.anzahl), h("td.betrag", tage(z.schnitt)), h("td.betrag", tage(z.laengste)),
            h("td.betrag", z.offen || "–"), h("td.betrag", z.aeltester_offen !== null ? h(z.aeltester_offen >= 3 ? "strong.negativ" : "span", tage(z.aeltester_offen)) : "–")))))),
        h("dl.kopfdaten",
          h("div", h("dt", t("statistik.bis_freigabe")), h("dd", tage(d.ausnahmen_bis_freigabe.schnitt), h("small.gedimmt", ` (${d.ausnahmen_bis_freigabe.anzahl})`))),
          h("div", h("dt", t("statistik.bis_erledigt")), h("dd", tage(d.ausnahmen_bis_erledigt.schnitt), h("small.gedimmt", ` (${d.ausnahmen_bis_erledigt.anzahl})`))))),
      h("div.box", h("h2", t("statistik.durchlauf_katalog")),
        h("dl.kopfdaten", h("div", h("dt", t("statistik.bis_genehmigung")),
          h("dd", tage(d.katalog_genehmigung.schnitt), h("small.gedimmt", ` (${d.katalog_genehmigung.anzahl})`)))),
        d.katalog_ausfuehrung.length ? h("table.tabelle",
          h("thead", h("tr", h("th", t("feld.katalog")), h("th.betrag", t("statistik.erledigt_anzahl")), h("th.betrag", t("statistik.schnitt_ausfuehrung")))),
          h("tbody", d.katalog_ausfuehrung.map((z) => h("tr", h("td", z.katalog), h("td.betrag", z.anzahl), h("td.betrag", tage(z.schnitt)))))) : null));
  }

  function budgets(zeilen) {
    const mitBudget = zeilen.filter((z) => z.budget !== null);
    leeren(ergebnis, h("div.box",
      !mitBudget.length ? h("p.leer", t("statistik.keine_budgets")) : h("div.tabelle-rahmen", h("table.tabelle",
        h("thead", h("tr", h("th", t("feld.kostenstelle")), h("th.betrag", t("budget.budget")), h("th.betrag", t("budget.ausgegeben")),
          h("th.betrag", t("budget.gebunden")), h("th.betrag", t("budget.beantragt")), h("th.betrag", t("budget.frei")), h("th", t("statistik.verbraucht")))),
        h("tbody", mitBudget.map((z) => {
          const anteil = z.budget > 0 ? Math.round(((z.ausgegeben + z.gebunden) / z.budget) * 100) : 0;
          return h("tr", h("td", `${z.nummer} ${z.bezeichnung}`), h("td.betrag", geld(z.budget)), h("td.betrag", geld(z.ausgegeben)),
            h("td.betrag", geld(z.gebunden)), h("td.betrag", geld(z.beantragt)), h(`td.betrag${z.frei < 0 ? ".negativ" : ""}`, geld(z.frei)),
            h("td", h("div.balken", h(`div.balken-fuellung${anteil > 100 ? ".voll" : anteil > 85 ? ".knapp" : ""}`, { style: { width: `${Math.min(anteil, 100)}%` } })),
              h("small.gedimmt", ` ${anteil} %`)));
        })))),
      h("p.hinweis", t("budget.hilfe"), darf("verwalten") ? [" ", h("a", { href: "#/kostenstellen" }, t("statistik.budget_pflegen"))] : null),
      exportKnopf(`budgets?jahr=${budgetJahr.value}`)));
  }

  for (const el of [von, bis, person, katalog, ks, budgetJahr]) el.addEventListener("change", laden);
  leeren(
    wurzel,
    h("div.seitenkopf", h("h1", t("statistik.titel"))),
    h("div.reiter", REITER.map((r) => h("a", { href: `#/statistik/${r}`, class: r === reiter ? "aktiv" : "" }, t(`statistik.reiter.${r}`)))),
    h("div.box", h("div.raster", filterFelder)),
    ergebnis
  );
  await laden();
}
