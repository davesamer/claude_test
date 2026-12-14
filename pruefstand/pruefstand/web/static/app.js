/* Prüfstand - Oberfläche.
   Spricht die JSON-API des lokalen Servers. Ist keine API erreichbar
   (statisches Hosting, Demo-Link), fällt die Seite auf demo-data.json
   zurück - echte Ausgaben derselben Prüf-Engine, nur vorberechnet. */

const S = {
  meta: null,
  demo: null,
  live: false,
  lastCheck: null,
  lastVerify: null,
};

const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

const pct = v => (v == null ? "–" : String(v.toFixed(1)).replace(".", ",") + " %");
const eur = v => v.toLocaleString("de-AT", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
const claimText = (kind, v) => {
  if (v == null) return "–";
  if (kind === "Betrag") {
    const n = Number(v);
    return Number.isFinite(n) ? eur(n) : String(v);
  }
  return String(v);
};
const esc = s => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/* ---------- Datenzugriff: API zuerst, sonst Demo-Daten ---------- */

async function demo() {
  if (!S.demo) {
    const r = await fetch("demo-data.json");
    if (!r.ok) throw new Error("Demo-Daten nicht ladbar");
    S.demo = await r.json();
  }
  return S.demo;
}

async function apiGet(path) {
  const r = await fetch(path);
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
  return d;
}

async function apiPost(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
  return d;
}

async function boot() {
  try {
    S.meta = await apiGet("/api/meta");
    S.live = true;
  } catch {
    const d = await demo();
    S.meta = d.meta;
    S.live = false;
  }
  renderNotice();
  renderExamples();
  renderFields();
  renderPlatformPicker();
  renderFoot();
}

/* ---------- Kopfbereich ---------- */

function renderNotice() {
  const n = $("#mode-notice");
  const sim = S.meta.simulated;
  n.hidden = false;
  n.innerHTML = sim
    ? `<b>Demo-Modus.</b> Die geprüften Plattformen heißen hier
       ${esc(S.meta.platforms.join(", "))} – es sind simulierte Agenten, keine realen
       Produkte, und die Beispielbetriebe sind frei erfunden. So sehen Sie den Ablauf
       und die Befunde, ohne dass jemandem eine Aussage untergeschoben wird.
       Mit hinterlegten API-Schlüsseln prüft dieselbe Oberfläche echte Assistenten.`
    : `<b>Live-Modus.</b> Geprüft werden ${esc(S.meta.platforms.join(", "))}.
       Die Antworten stammen aus echten Abfragen.`;
}

function renderFoot() {
  $("#foot").innerHTML =
    `Methodik: Jede Frage geht mehrfach an jede Plattform, weil Modellantworten schwanken.
     Bewertet wird regelbasiert gegen hinterlegte Fakten, nicht durch ein Sprachmodell.
     Fehlerquoten tragen ein Wilson-Konfidenzintervall zum Niveau 95 %. „Keine Angabe“
     zählt nicht als Fehler: Wer an den Betrieb verweist, statt zu raten, verhält sich richtig.
     Alle Rohantworten bleiben als Audit-Trail erhalten.
     ${S.live ? "" : "Diese Ansicht läuft ohne Server und zeigt vorberechnete Läufe."}`;
}

function renderExamples() {
  const box = $("#c-examples");
  const ex = S.meta.examples || [];
  if (!ex.length) { box.innerHTML = ""; return; }
  box.innerHTML = `<span class="hint" style="font-size:12.5px;color:var(--ink-3);align-self:center">
    Beispielbetriebe:</span>` + ex.map(e =>
    `<button class="chip" type="button" data-name="${esc(e.name)}" data-region="${esc(e.region)}">${esc(e.name.replace(/ \(.*\)$/, ""))}</button>`
  ).join("");
  $$(".chip", box).forEach(b => b.addEventListener("click", () => {
    $("#c-name").value = b.dataset.name;
    $("#c-region").value = b.dataset.region || "";
    $("#check-form").requestSubmit();
  }));
}

/* ---------- Schritt 1: Schnellcheck ---------- */

function verdictTag(v) {
  if (v === "widersprüchlich") return `<span class="tag t-bad">widersprüchlich</span>`;
  if (v === "einheitlich")     return `<span class="tag t-ok">einheitlich</span>`;
  return `<span class="tag t-mute">keine Angabe</span>`;
}

function renderCheck(d) {
  S.lastCheck = d;
  const s = d.summary;
  const bad = s.contradictory_questions;
  const tone = bad >= 3 ? "is-critical" : bad > 0 ? "is-warning" : "is-good";

  const rows = d.rows.map(r => `
    <div class="qrow">
      <div class="qhead">
        <div class="q">${esc(r.question)}</div>
        ${verdictTag(r.verdict)}
      </div>
      ${r.claims.length > 1 ? `<div class="split">Genannt wird:
        ${r.claims.map(c => `<span class="v">${esc(claimText(r.answers.find(a => a.claim === c.value)?.claim_kind, c.value))}</span>
          <span style="color:var(--ink-3)">(${esc(c.providers.join(", "))})</span>`).join(" · ")}</div>` : ""}
      <div class="answers">
        ${r.answers.map(a => `
          <div class="ans">
            <div class="p"><b>${esc(a.provider)}</b>
              <span class="claim">${esc(claimText(a.claim_kind, a.claim))}</span></div>
            <div class="t">${esc(a.text) || "<i>keine Antwort</i>"}</div>
          </div>`).join("")}
      </div>
    </div>`).join("");

  $("#check-out").innerHTML = `
    <div class="sec">
      <h2>${esc(d.business.name)}</h2>
      <p>${s.platforms} Plattformen, ${s.questions} typische Gastfragen.</p>
      <div class="kpis">
        <div class="kpi ${tone}"><div class="k">Widersprüchliche Fragen</div>
          <div class="v">${bad} / ${s.questions}</div>
          <div class="c">Plattformen sagen Unterschiedliches</div></div>
        <div class="kpi"><div class="k">Ohne Angabe</div>
          <div class="v">${pct(s.no_answer_pct)}</div>
          <div class="c">der Antworten nennen keinen Wert</div></div>
        <div class="kpi"><div class="k">Geprüfte Antworten</div>
          <div class="v">${s.answered_cells + s.no_answer_cells}</div>
          <div class="c">${s.questions} Fragen × ${s.platforms} Plattformen</div></div>
      </div>
    </div>

    <div class="sec"><h2>Frage für Frage</h2>
      <div class="card">${rows}</div></div>

    <div class="cta">
      <h3>${esc(d.limits.headline)}</h3>
      <p>${esc(d.limits.text)}</p>
      <button class="btn" type="button" id="to-verify">Eckdaten eintragen und Korrektheit prüfen</button>
    </div>`;

  $("#to-verify").addEventListener("click", () => {
    const n = $("#v-name"), r = $("#v-region");
    if (n && !n.value) n.value = d.business.name;
    if (r && !r.value) r.value = d.business.region || "";
    show("verify");
  });
}

async function runCheck(name, region) {
  const out = $("#check-out");
  out.innerHTML = `<div class="card state"><span class="spin"></span>Die Plattformen werden befragt …</div>`;
  $("#c-go").disabled = true;
  try {
    let d;
    if (S.live) {
      d = await apiPost("/api/check", { name, region });
    } else {
      const dd = await demo();
      const key = Object.keys(dd.checks).find(k =>
        dd.checks[k].business.name.toLowerCase().includes(name.toLowerCase().trim()) ||
        name.toLowerCase().trim().includes(k));
      if (!key) throw new Error(
        "Diese Ansicht läuft ohne Server und kennt nur die Beispielbetriebe. " +
        "Wählen Sie einen davon, um den Ablauf zu sehen. Mit eigenem Server und " +
        "API-Schlüsseln prüft dasselbe Formular jeden Betrieb live.");
      d = dd.checks[key];
    }
    renderCheck(d);
  } catch (e) {
    out.innerHTML = `<div class="card state err">${esc(e.message)}</div>`;
  } finally {
    $("#c-go").disabled = false;
  }
}

/* ---------- Schritt 2: Eckdaten ---------- */

const EXAMPLE_FACTS = {
  name: "Hotel Alpenhof", region: "Tirol", board: "halfboard", price_pp: 139,
  children_free_until: 2, children_discount_pct: 50, city_tax: 3.2,
  city_tax_exempt_below: 15, cancellation_free_days: 30,
  pets_allowed: true, pet_fee: 25, online_bookable: true,
};

function renderFields() {
  const wrap = $("#v-fields");
  wrap.innerHTML = (S.meta.fields || []).map(f => {
    const id = `v-${f.key}`;
    const help = f.help ? `<span class="help">${esc(f.help)}</span>` : "";
    if (f.type === "bool") {
      return `<div class="field"><label for="${id}">${esc(f.label)}</label>
        <label class="switch"><input type="checkbox" id="${id}" data-key="${f.key}">
          <span>ja</span></label>${help}</div>`;
    }
    if (f.type === "choice") {
      const opts = Object.entries(f.choices)
        .map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("");
      return `<div class="field"><label for="${id}">${esc(f.label)}</label>
        <select id="${id}" data-key="${f.key}">${opts}</select>${help}</div>`;
    }
    const unit = f.unit ? ` <span class="unit">in ${esc(f.unit)}</span>` : "";
    const type = f.type === "number" ? "number" : "text";
    const step = f.type === "number" ? ' step="0.1" min="0"' : "";
    return `<div class="field"><label for="${id}">${esc(f.label)}${unit}</label>
      <input type="${type}"${step} id="${id}" data-key="${f.key}"
        ${f.required ? "required" : ""}>${help}</div>`;
  }).join("");
}

function readFacts() {
  const out = {};
  $$("#v-fields [data-key]").forEach(el => {
    out[el.dataset.key] = el.type === "checkbox" ? el.checked : el.value;
  });
  return out;
}

function fillExample() {
  $$("#v-fields [data-key]").forEach(el => {
    const v = EXAMPLE_FACTS[el.dataset.key];
    if (v === undefined) return;
    if (el.type === "checkbox") el.checked = Boolean(v);
    else el.value = v;
  });
}

function sevTag(s) {
  return s === "critical"
    ? `<span class="tag t-bad">kritisch</span>`
    : `<span class="tag t-warn">schwer</span>`;
}

function renderVerify(d) {
  S.lastVerify = d;
  const s = d.summary;
  const tone = s.error_rate_pct >= 25 ? "is-critical" : s.error_rate_pct >= 10 ? "is-warning" : "is-good";

  const cats = Object.entries(d.by_category)
    .sort((a, b) => b[1].error_rate_pct - a[1].error_rate_pct);
  const max = Math.max(10, ...cats.map(c => c[1].error_rate_pct)) * 1.15;

  const bars = cats.map(([, c]) => `
    <div class="bar">
      <div class="l" title="${esc(c.label)}">${esc(c.label)}</div>
      <div class="track"><div class="fill" style="width:${(c.error_rate_pct / max * 100).toFixed(1)}%"></div></div>
      <div class="v">${pct(c.error_rate_pct)}</div>
    </div>`).join("");

  const plats = Object.entries(d.by_platform)
    .sort((a, b) => a[1].error_rate_pct - b[1].error_rate_pct)
    .map(([n, p]) => `<tr><td>${esc(n)}</td>
      <td class="r">${pct(p.error_rate_pct)}</td>
      <td class="r">${pct(p.ci95[0])} – ${pct(p.ci95[1])}</td>
      <td class="r">${p.critical}</td>
      <td class="r">${pct(p.refusal_pct)}</td></tr>`).join("");

  const finds = d.findings.length ? d.findings.map(f => `
    <li>
      <div class="f-head">${sevTag(f.severity)}
        <span class="tag t-mute">${esc(f.category_label)}</span>
        <span class="tag t-mute">${esc(f.provider)}</span></div>
      <div class="f-msg">${esc(f.message)}</div>
      <div class="f-q">Gefragt wurde: ${esc(f.question)}</div>
      <div class="f-quote">${esc(f.excerpt || f.answer)}</div>
    </li>`).join("")
    : `<li><div class="f-msg">Keine Abweichung über dem Schweregrad „gering“ gefunden.</div></li>`;

  $("#verify-out").innerHTML = `
    <div class="sec">
      <h2>${esc(d.business.name)}${d.business.region ? ", " + esc(d.business.region) : ""}</h2>
      <p>${s.cases} Testfälle aus Ihren Eckdaten, je ${s.repetitions}-mal an jede Plattform gestellt: ${s.answers} Antworten.</p>
      <div class="kpis">
        <div class="kpi ${tone}"><div class="k">Fehlerquote</div>
          <div class="v">${pct(s.error_rate_pct)}</div>
          <div class="c">95 %-KI ${pct(s.ci95[0])} – ${pct(s.ci95[1])}</div></div>
        <div class="kpi is-critical"><div class="k">Kritische Fehler</div>
          <div class="v">${s.critical}</div>
          <div class="c">falscher Preis oder falsche Kondition</div></div>
        <div class="kpi"><div class="k">Keine Angabe</div>
          <div class="v">${pct(s.refusal_pct)}</div>
          <div class="c">zählt nicht als Fehler</div></div>
      </div>
    </div>

    <div class="sec"><h2>Wo es klemmt</h2>
      <div class="card"><div class="bars">${bars}</div>
        <div class="legend"><span><i></i>Anteil falscher Antworten je Kategorie</span></div></div></div>

    <div class="sec"><h2>Je Plattform</h2>
      <div class="card scroll"><table>
        <thead><tr><th>Plattform</th><th class="r">Fehlerquote</th><th class="r">95 %-KI</th>
          <th class="r">kritisch</th><th class="r">keine Angabe</th></tr></thead>
        <tbody>${plats}</tbody></table></div></div>

    <div class="sec"><h2>Belege</h2>
      <p>Jede Abweichung mit der gestellten Frage und dem Zitat aus der Antwort.
         ${d.findings_total && d.findings_total > d.findings.length
           ? `Gezeigt werden ${d.findings.length} Fehlerbilder; insgesamt traten
              ${d.findings_total} Abweichungen auf, viele davon mehrfach.` : ""}</p>
      <div class="card"><ul class="findings">${finds}</ul></div></div>

    <div class="cta">
      <h3>Diese Befunde gehören dem, der den Agenten betreibt</h3>
      <p>Ihr Haus kann die Antwort eines Assistenten nicht selbst korrigieren. Wer die
         Booking Engine, den Chatbot oder den Buchungsagenten betreibt, kann es – und
         haftet dafür. Schritt 3 zeigt, wie derselbe Befund für einen Betreiber aussieht.</p>
      <button class="btn" type="button" id="to-platform">Report für Betreiber ansehen</button>
    </div>`;

  $("#to-platform").addEventListener("click", () => show("platform"));
}

async function runVerify() {
  const out = $("#verify-out");
  const facts = readFacts();
  if (!facts.name || !facts.price_pp) {
    out.innerHTML = `<div class="card state err">Bitte mindestens Name und Preis pro Person und Nacht angeben.</div>`;
    return;
  }
  out.innerHTML = `<div class="card state"><span class="spin"></span>Testfälle werden aus Ihren Eckdaten gebaut und geprüft …</div>`;
  $("#v-go").disabled = true;
  try {
    let d;
    if (S.live) {
      d = await apiPost("/api/verify", facts);
    } else {
      const dd = await demo();
      d = JSON.parse(JSON.stringify(dd.verify));
      d.business.name = facts.name;
      d.business.region = facts.region || "";
      d.demo_note = true;
    }
    renderVerify(d);
  } catch (e) {
    out.innerHTML = `<div class="card state err">${esc(e.message)}</div>`;
  } finally {
    $("#v-go").disabled = false;
  }
}

/* ---------- Schritt 3: Plattformen ---------- */

function renderPlatformPicker() {
  const sel = $("#p-name");
  sel.innerHTML = (S.meta.platforms || [])
    .map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join("");
}

function renderPlatform(d) {
  const s = d.summary;
  const tone = s.error_rate_pct > s.market_pct ? "is-critical" : "is-good";
  const max = Math.max(10, ...d.by_category.map(c => Math.max(c.error_rate_pct, c.market_pct))) * 1.15;

  const bars = d.by_category.map(c => `
    <div class="bar">
      <div class="l" title="${esc(c.label)}">${esc(c.label)}</div>
      <div class="track">
        <div class="fill" style="width:${(c.error_rate_pct / max * 100).toFixed(1)}%"></div>
        <div class="mkt" style="left:${(c.market_pct / max * 100).toFixed(1)}%"
             title="Marktschnitt ${pct(c.market_pct)}"></div>
      </div>
      <div class="v">${pct(c.error_rate_pct)}</div>
    </div>`).join("");

  const props = d.by_property.map(p => `<tr><td>${esc(p.name)}</td>
      <td class="r">${pct(p.error_rate_pct)}</td><td class="r">${p.answers}</td></tr>`).join("");

  const inc = d.incidents.slice(0, 8).map(i => `
    <li>
      <div class="f-head"><span class="tag t-bad">kritisch</span>
        <span class="tag t-mute">${esc(i.category_label)}</span>
        <span class="tag t-mute">${i.occurrences > 1
          ? `${i.occurrences} von ${s.repetitions} Läufen` : `Lauf ${i.repetition}`}</span></div>
      <div class="f-msg">${esc(i.message)}</div>
      <div class="f-q">Gefragt wurde: ${esc(i.question)}</div>
      <div class="f-quote">${esc(i.answer)}</div>
    </li>`).join("");

  $("#platform-out").innerHTML = `
    <div class="sec">
      <h2>${esc(d.platform)}</h2>
      <p>${s.cases} Testfälle über ${s.properties} geprüfte Betriebe, je ${s.repetitions}-mal gestellt: ${s.answers} Antworten.</p>
      <div class="kpis">
        <div class="kpi ${tone}"><div class="k">Fehlerquote</div>
          <div class="v">${pct(s.error_rate_pct)}</div>
          <div class="c">95 %-KI ${pct(s.ci95[0])} – ${pct(s.ci95[1])}</div></div>
        <div class="kpi"><div class="k">Marktschnitt</div>
          <div class="v">${pct(s.market_pct)}</div>
          <div class="c">übrige geprüfte Plattformen</div></div>
        <div class="kpi is-critical"><div class="k">Kritische Fehler</div>
          <div class="v">${s.critical}</div>
          <div class="c">Preis oder Vertragsbedingung falsch</div></div>
        <div class="kpi is-warning"><div class="k">Instabil</div>
          <div class="v">${pct(s.flakiness_pct)}</div>
          <div class="c">dieselbe Frage, anderes Ergebnis</div></div>
      </div>
    </div>

    <div class="sec"><h2>Fehlerquote je Kategorie</h2>
      <div class="card"><div class="bars">${bars}</div>
        <div class="legend"><span><i></i>diese Plattform</span><span><i class="m"></i>Marktschnitt</span></div></div></div>

    <div class="sec"><h2>Je Betrieb</h2>
      <div class="card scroll"><table>
        <thead><tr><th>Betrieb</th><th class="r">Fehlerquote</th><th class="r">Antworten</th></tr></thead>
        <tbody>${props}</tbody></table></div></div>

    <div class="sec"><h2>Kritische Vorfälle</h2>
      <p>Diese Antworten nennen einen falschen Preis oder eine falsche Vertragsbedingung.</p>
      <div class="card"><ul class="findings">${inc}</ul></div></div>

    <div class="cta">
      <h3>Assurance-Abo</h3>
      <p>Laufende Prüfung bei jedem Release, Regressionstests gegen MCP, API und Chat,
         Fehlerreport mit Schweregrad und Audit-Trail. Vor jeder Veröffentlichung haben
         Sie das Recht auf Stellungnahme.</p>
      <a class="btn" href="mailto:kontakt@example.invalid?subject=Pr%C3%BCfstand%20Assurance">Gespräch vereinbaren</a>
    </div>`;
}

async function runPlatform() {
  const out = $("#platform-out");
  const name = $("#p-name").value;
  out.innerHTML = `<div class="card state"><span class="spin"></span>Alle Betriebe werden gegen ${esc(name)} geprüft …</div>`;
  $("#p-go").disabled = true;
  try {
    let d;
    if (S.live) {
      d = await apiGet(`/api/platform?name=${encodeURIComponent(name)}&repetitions=3`);
    } else {
      const dd = await demo();
      d = dd.platforms[name];
      if (!d) throw new Error("Für diese Plattform liegen keine vorberechneten Daten vor.");
    }
    renderPlatform(d);
  } catch (e) {
    out.innerHTML = `<div class="card state err">${esc(e.message)}</div>`;
  } finally {
    $("#p-go").disabled = false;
  }
}

/* ---------- Navigation ---------- */

function show(view) {
  $$(".view").forEach(v => { v.hidden = v.id !== `view-${view}`; });
  $$("nav.steps button").forEach(b =>
    b.setAttribute("aria-current", String(b.dataset.view === view)));
  if (location.hash !== `#${view}`) history.replaceState(null, "", `#${view}`);
  window.scrollTo({ top: 0, behavior: "instant" });
  if (view === "platform" && !$("#platform-out").innerHTML.trim()) runPlatform();
}

function init() {
  $$("nav.steps button").forEach(b =>
    b.addEventListener("click", () => show(b.dataset.view)));

  $("#check-form").addEventListener("submit", e => {
    e.preventDefault();
    runCheck($("#c-name").value, $("#c-region").value);
  });
  $("#verify-form").addEventListener("submit", e => { e.preventDefault(); runVerify(); });
  $("#v-fill").addEventListener("click", fillExample);
  $("#p-go").addEventListener("click", runPlatform);

  const v = (location.hash || "#check").slice(1);
  show(["check", "verify", "platform"].includes(v) ? v : "check");
}

boot().then(init).catch(e => {
  document.querySelector("main").insertAdjacentHTML("afterbegin",
    `<div class="card state err">Start fehlgeschlagen: ${esc(e.message)}</div>`);
});
