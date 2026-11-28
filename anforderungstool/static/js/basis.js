// Gemeinsame Helfer: Übersetzung, Server-Anfragen, DOM-Aufbau, Dialoge, Meldungen.

// ---------------------------------------------------------------- Übersetzung
let texte = {};
export let sprache = "de";

export async function spracheLaden(code) {
  const r = await fetch(`i18n/${code}.json`, { cache: "no-cache" });
  if (!r.ok && code !== "de") return spracheLaden("de");
  texte = await r.json();
  sprache = code;
  document.documentElement.lang = code;
}

/** t(schlüssel, {name: "x"}) – fehlende Schlüssel werden sichtbar angezeigt. */
export function t(schluessel, werte = {}) {
  let v = schluessel.split(".").reduce((o, k) => (o && typeof o === "object" ? o[k] : undefined), texte);
  if (v === undefined) return `⟨${schluessel}⟩`;
  if (typeof v !== "string") return v;
  return v.replace(/\{(\w+)\}/g, (_, k) => (werte[k] ?? `{${k}}`));
}

/** Setzt Texte für alle Elemente mit data-i18n unterhalb von wurzel. */
export function uebersetzen(wurzel = document) {
  wurzel.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
}

export function zahl(wert, stellen = 1) {
  return new Intl.NumberFormat(sprache, { maximumFractionDigits: stellen }).format(wert);
}

const GELD = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" });
export function geld(wert) {
  return wert === null || wert === undefined ? "–" : GELD.format(wert);
}

/** "2026-12-10" → "Do, 10.12.2026" */
export function datumText(iso) {
  if (!iso) return "–";
  const d = new Date(iso.slice(0, 10) + "T00:00:00");
  return `${t("wochentag")[d.getDay()]}, ${d.toLocaleDateString("de-DE")}`;
}

/** Zeitstempel aus der Datenbank (UTC, "2026-11-27 13:05:00") → Ortszeit "27.11.2026, 14:05" */
export function zeitText(utc) {
  if (!utc) return "–";
  const d = new Date(utc.replace(" ", "T") + "Z");
  return d.toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function heute() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Status als farbige Marke */
export function statusMarke(status) {
  return h(`span.status.${status}`, t(`status.${status}`));
}

/** Anforderungsnummer, z. B. "A-0042" */
export function nummer(id) {
  return `A-${String(id).padStart(4, "0")}`;
}

/** Ganze Tage zwischen einem UTC-Zeitstempel der Datenbank und heute (nach Ortsdatum) */
export function tageSeit(utc) {
  if (!utc) return 0;
  const d = new Date(utc.replace(" ", "T") + "Z");
  const tag = (x) => Date.UTC(x.getFullYear(), x.getMonth(), x.getDate());
  return Math.max(0, Math.round((tag(new Date()) - tag(d)) / 86400000));
}

/** "seit heute", "seit gestern", "seit 4 Tagen" – ab 3 Tagen hervorgehoben */
export function seitMarke(utc) {
  const n = tageSeit(utc);
  const text = n === 0 ? t("zeit.seit_heute") : n === 1 ? t("zeit.seit_gestern") : t("zeit.seit_tagen", { n });
  return h(n >= 3 ? "span.seit.alt" : "span.seit", { title: zeitText(utc) }, text);
}

/** Abstand eines Liefertermins zu heute in Tagen (negativ = vorbei) */
export function tageBis(iso) {
  if (!iso) return null;
  const [j, m, d] = iso.slice(0, 10).split("-").map(Number);
  const jetzt = new Date();
  return Math.round((Date.UTC(j, m - 1, d) - Date.UTC(jetzt.getFullYear(), jetzt.getMonth(), jetzt.getDate())) / 86400000);
}

/** Marke „überfällig“, „heute“, „morgen“ für Liefertermine */
export function terminMarke(iso) {
  const n = tageBis(iso);
  if (n === null || n > 1) return null;
  if (n < 0) return h("span.marke-klein.rot", t("zeit.ueberfaellig"));
  return h(n === 0 ? "span.marke-klein.gelb" : "span.marke-klein", t(n === 0 ? "zeit.heute" : "zeit.morgen"));
}

export function grenzeDeckt(grenze, summe) {
  return grenze === null || grenze === undefined || summe <= grenze + 1e-9;
}

/**
 * Genehmigungsweg für eine Summe: die Personen der Kette bis zur ersten, deren Freigabegrenze reicht.
 * kette = [{name, grenze, aktiv}, …] (zuerst die erste Stelle). erreichbar = false, wenn niemand genehmigen kann.
 */
export function wegBerechnen(kette, summe) {
  const stationen = [];
  for (const p of kette || []) {
    if (p.aktiv === false) return { stationen, erreichbar: false };
    const endgueltig = grenzeDeckt(p.grenze, summe);
    stationen.push({ ...p, endgueltig });
    if (endgueltig) return { stationen, erreichbar: true };
  }
  return { stationen, erreichbar: false };
}

/** Weg als Element: „Chef → Boss“, die endgültige Stelle hervorgehoben */
export function wegAnzeige(weg, aktuellerIndex = -1) {
  return h("span.weg", weg.stationen.map((s, i) => [
    i ? h("span.pfeil", " → ") : null,
    h(i === aktuellerIndex ? "strong.jetzt" : s.endgueltig ? "strong" : "span", s.name),
  ]));
}

// ---------------------------------------------------------------- Server
export class ApiFehler extends Error {
  constructor(status, detail, roh = "") {
    let d = detail && typeof detail === "object" && detail.code ? detail : { code: "allgemein" };
    // Unbekannte Antwort (z. B. Prüfung der Anfrage, Proxy, Absturz): Code und Text zeigen, damit man es nachverfolgen kann
    if (d.code === "allgemein" && status) {
      const text = (typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((x) => x.msg || "").join("; ") : roh || "")
        .replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().slice(0, 160);
      d = { code: "unbekannt", status, text: text || "–" };
    }
    super(fehlerText(d));
    this.status = status;
    this.code = d.code;
    this.detail = d;
  }
}

export function fehlerText(detail) {
  const text = t(`fehler.${detail.code}`, detail);
  return text.startsWith("⟨") ? t("fehler.allgemein") : text;
}

let beiAbmeldung = () => {};
export function wennAbgemeldet(fn) {
  beiAbmeldung = fn;
}

export async function api(pfad, { methode = "GET", daten, roh = false } = {}) {
  const optionen = { method: methode, headers: {}, credentials: "same-origin" };
  if (daten !== undefined) {
    optionen.headers["Content-Type"] = "application/json";
    optionen.body = JSON.stringify(daten);
  }
  let r;
  try {
    r = await fetch(`/api/${pfad}`, optionen);
  } catch {
    throw new ApiFehler(0, { code: "netzwerk" });
  }
  if (!r.ok) {
    let detail = null;
    try {
      detail = (await r.json()).detail;
    } catch {}
    if (r.status === 401 && pfad !== "anmelden") beiAbmeldung();
    throw new ApiFehler(r.status, detail);
  }
  return roh ? r : r.json();
}

// ---------------------------------------------------------------- DOM
/**
 * h("button.knopf", {onclick: fn, type: "button"}, "Text", kindElement)
 * Texte werden immer als Text eingefügt, nie als HTML.
 */
export function h(tag, attribute = {}, ...kinder) {
  const [name, ...klassen] = tag.split(".");
  const el = document.createElement(name || "div");
  if (klassen.length) el.className = klassen.join(" ");
  if (attribute === null || typeof attribute !== "object" || attribute instanceof Node || Array.isArray(attribute)) {
    kinder.unshift(attribute);
    attribute = {};
  }
  for (const [k, v] of Object.entries(attribute)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className += (el.className ? " " : "") + v;
    else if (k === "style" && typeof v === "object") {
      for (const [eig, wert] of Object.entries(v)) {
        if (eig.startsWith("--")) el.style.setProperty(eig, wert);
        else el.style[eig] = wert;
      }
    }
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kind of kinder.flat(Infinity)) {
    if (kind === null || kind === undefined || kind === false) continue;
    el.append(kind instanceof Node ? kind : String(kind));
  }
  return el;
}

export function leeren(el, ...kinder) {
  el.replaceChildren(...kinder.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false));
  return el;
}

// ---------------------------------------------------------------- Meldungen
export function melden(text, art = "ok") {
  const el = h(`div.meldung.${art}`, { role: art === "fehler" ? "alert" : "status" }, text);
  document.getElementById("meldungen").append(el);
  setTimeout(() => el.classList.add("weg"), art === "fehler" ? 6000 : 3000);
  setTimeout(() => el.remove(), art === "fehler" ? 6500 : 3500);
}

export function fehlerMelden(e) {
  console.error(e);
  melden(e instanceof ApiFehler ? e.message : t("fehler.allgemein"), "fehler");
}

// ---------------------------------------------------------------- Dialoge
/**
 * Formular-Dialog. felder: [{name, label, typ, wert, optionen, pflicht, hilfe, attr}]
 * typ: text | number | password | time | date | color | auswahl | haken | mehrfach (Häkchenliste, Wert = Array) | textfeld | ueberschrift
 * speichern(werte) darf einen Fehler werfen – dann bleibt der Dialog offen und zeigt ihn an.
 */
export function formularDialog({ titel, felder, speichernText, speichern, gross = false }) {
  return new Promise((fertig) => {
    const fehlerZeile = h("p.dialog-fehler", { hidden: true });
    const eingaben = {};
    const zeilen = felder.map((f) => {
      let feld;
      if (f.typ === "ueberschrift") return h("h3.dialog-abschnitt", f.label);
      if (f.typ === "element") {
        // eigenes Bedienelement: f.element (DOM) und f.lesen() → Wert
        const el = f.element;
        el.wertLesen = f.lesen;
        eingaben[f.name] = el;
        return h("div.feld", f.label ? h("span", f.label) : null, el, f.hilfe && h("small", f.hilfe));
      }
      if (f.typ === "auswahl") {
        feld = h("select", { name: f.name }, f.optionen.map(([wert, text]) => h("option", { value: wert, selected: String(wert) === String(f.wert) }, text)));
      } else if (f.typ === "mehrfach") {
        const gewaehlt = new Set((f.wert || []).map(String));
        feld = h("div.mehrfach", f.optionen.map(([wert, text]) => h("label.haken", h("input", { type: "checkbox", value: wert, checked: gewaehlt.has(String(wert)) }), h("span", text))));
        feld.wertLesen = () => [...feld.querySelectorAll("input:checked")].map((i) => (isNaN(Number(i.value)) ? i.value : Number(i.value)));
        eingaben[f.name] = feld;
        return h("div.feld", h("span", f.label), feld, f.hilfe && h("small", f.hilfe));
      } else if (f.typ === "textfeld") {
        feld = h("textarea", { name: f.name, rows: 3, ...(f.attr || {}) }, f.wert ?? "");
      } else if (f.typ === "haken") {
        feld = h("input", { type: "checkbox", name: f.name, checked: !!f.wert });
      } else {
        feld = h("input", { type: f.typ || "text", name: f.name, value: f.wert ?? "", required: !!f.pflicht, ...(f.attr || {}) });
      }
      eingaben[f.name] = feld;
      return h(`label.feld${f.typ === "haken" ? ".haken" : ""}`, f.typ === "haken" ? [feld, h("span", f.label)] : [h("span", f.label), feld], f.hilfe && h("small", f.hilfe));
    });
    const dialog = h(gross ? "dialog.dialog.gross" : "dialog.dialog");
    const form = h(
      "form",
      { method: "dialog" },
      h("h2", titel),
      zeilen,
      fehlerZeile,
      h(
        "div.dialog-knoepfe",
        h("button.knopf-flach", { type: "button", onclick: () => dialog.close() }, t("allgemein.abbrechen")),
        h("button.knopf", { type: "submit" }, speichernText || t("allgemein.speichern"))
      )
    );
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const werte = {};
      for (const [name, el] of Object.entries(eingaben)) {
        werte[name] = el.wertLesen ? el.wertLesen() : el.type === "checkbox" ? el.checked : el.type === "number" ? (el.value === "" ? null : Number(el.value)) : el.value;
      }
      try {
        const ergebnis = await speichern(werte);
        dialog.close();
        fertig(ergebnis ?? werte);
      } catch (err) {
        fehlerZeile.textContent = err instanceof ApiFehler ? err.message : err.message || t("fehler.allgemein");
        fehlerZeile.hidden = false;
      }
    });
    dialog.append(form);
    dialog.addEventListener("close", () => {
      dialog.remove();
      fertig(null);
    });
    document.body.append(dialog);
    dialog.showModal();
    form.querySelector("input, select")?.focus();
  });
}

export function bestaetigen(text, knopf = null) {
  return new Promise((fertig) => {
    const dialog = h("dialog.dialog");
    dialog.append(
      h(
        "form",
        { method: "dialog" },
        h("p", text),
        h(
          "div.dialog-knoepfe",
          h("button.knopf-flach", { value: "nein" }, t("allgemein.abbrechen")),
          h("button.knopf.gefahr", { value: "ja" }, knopf || t("allgemein.loeschen"))
        )
      )
    );
    dialog.addEventListener("close", () => {
      dialog.remove();
      fertig(dialog.returnValue === "ja");
    });
    document.body.append(dialog);
    dialog.showModal();
  });
}

/** Auswahl zwischen mehreren Wegen. optionen: [[wert, titel, erklaerung], …] → gewählter Wert oder null. */
export function auswahlDialog(titel, text, optionen) {
  return new Promise((fertig) => {
    const dialog = h("dialog.dialog");
    dialog.append(
      h(
        "form",
        { method: "dialog" },
        h("h2", titel),
        text ? h("p", text) : null,
        h("div.auswahl-optionen", optionen.map(([wert, ueberschrift, erklaerung]) =>
          h("button.auswahl-option", { value: wert }, h("strong", ueberschrift), erklaerung ? h("small", erklaerung) : null))),
        h("div.dialog-knoepfe", h("button.knopf-flach", { value: "" }, t("allgemein.abbrechen")))
      )
    );
    dialog.addEventListener("close", () => {
      dialog.remove();
      fertig(dialog.returnValue || null);
    });
    document.body.append(dialog);
    dialog.showModal();
  });
}

// ---------------------------------------------------------------- Angemeldeter Benutzer
export const zustand = { benutzer: null, version: "", ich: null };

export function darf(recht) {
  return !!zustand.benutzer?.rechte.includes(recht);
}


// ---------------------------------------------------------------- Budget, Drucken, Export
/** Budget der Kostenstelle in der Ansicht einer Anforderung bzw. eines Ausnahmeantrags */
export function budgetBox(b, kostenstelle) {
  if (!b) return null;
  const zeile = (titel, wert, klasse = "") => h("div", h("dt", titel), h(`dd${klasse}`, geld(wert)));
  const knapp = b.frei_danach !== null && b.frei_danach !== undefined && b.frei_danach < 0;
  return h("div.box.budget-box",
    h("h2", t("budget.titel", { kostenstelle: kostenstelle || "", jahr: b.jahr })),
    h("dl.kopfdaten",
      zeile(t("budget.budget"), b.budget), zeile(t("budget.ausgegeben"), b.ausgegeben), zeile(t("budget.gebunden"), b.gebunden),
      zeile(t("budget.beantragt"), b.beantragt), zeile(t("budget.frei"), b.frei, b.frei < 0 ? ".negativ" : ".gut"),
      b.frei_danach !== null && b.frei_danach !== undefined ? zeile(t("budget.frei_danach"), b.frei_danach, knapp ? ".negativ" : "") : null),
    knapp ? h("p.warnung", t(b.modus === "stopp" ? "budget.reicht_nicht_stopp" : "budget.reicht_nicht")) : null,
    h("p.hinweis", t("budget.hilfe")));
}

/** Knopf „Drucken / PDF“: druckt die aktuelle Seite (Kopf, Menü und Knöpfe fallen beim Drucken weg) */
export function druckKnopf() {
  return h("button.knopf-flach.nicht-drucken", { type: "button", onclick: () => window.print() }, `🖨 ${t("druck.drucken_pdf")}`);
}

/** Link „Excel (CSV)“ auf einen Export der Schnittstelle */
export function exportKnopf(pfad) {
  return h("a.knopf-flach.nicht-drucken", { href: `api/export/${pfad}`, download: "" }, `⬇ ${t("export.knopf")}`);
}
