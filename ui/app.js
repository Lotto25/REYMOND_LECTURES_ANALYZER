"use strict";

const paths = {
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/>',
  play: '<path d="m8 5 11 7-11 7Z"/>',
  download: '<path d="M12 3v12m-4-4 4 4 4-4M5 16v4h14v-4"/>',
  out: '<path d="M13 5h6v6m0-6-9 9m7-1v6H5V7h6"/>',
  file: '<path d="M7 3h7l4 4v14H7zM14 3v5h5M10 12h5m-5 4h5"/>',
  pages: '<rect x="7" y="6" width="12" height="15" rx="1"/><path d="M4 17V3h11"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4 6h1m-1 6h1m-1 6h1"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  left: '<path d="m14 6-6 6 6 6"/>',
  right: '<path d="m10 6 6 6-6 6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8v.1"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18m-9-9c4 4 4 14 0 18-4-4-4-14 0-18Z"/>',
  filter: '<path d="M4 6h16M7 12h10m-7 6h4"/>',
  order: '<path d="m8 9 4-4 4 4m-8 6 4 4 4-4"/>',
  up: '<path d="m7 14 5-5 5 5"/>',
  down: '<path d="m7 10 5 5 5-5"/>',
};

const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
  stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`;
const html = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const fold = (value) => String(value ?? "").toLocaleLowerCase("pl").normalize("NFD")
  .replace(/\p{Diacritic}/gu, "").replaceAll("ł", "l");
const number = new Intl.NumberFormat("pl-PL");
const collator = new Intl.Collator("pl", { sensitivity: "base", numeric: true });
const statusNames = { candidate: "Do sprawdzenia", verified: "Sprawdzone", rejected: "Odrzucone" };
const emptyPDF = { archive: [], evidence: [], candidates: [], coverage: [], review_statuses: [] };
const view = document.querySelector("#view");
const jobPanel = document.querySelector("#job-panel");
const dialog = document.querySelector("#dialog");
const dialogContent = document.querySelector("#dialog-content");
const state = {
  route: currentRoute(),
  authors: [],
  author: "reymont",
  sources: [],
  source: "",
  overviewSource: "",
  tab: "evidence",
  pdf: emptyPDF,
  research: { records: [], configured: false },
  readingAuthors: { records: [], reymont_rows: [] },
  jobs: {},
  filters: {},
  hideReymont: false,
  ready: false,
};
const pageSize = 10;
let jobLogPointer = null;
let jobLogResumeTimer = null;

function currentRoute() {
  return { "#research": "research", "#pdf": "pdf" }[location.hash] || "readingAuthors";
}

function activeTable() {
  return state.route === "pdf" ? state.tab : state.route;
}

function authorFilterAvailable() {
  return !["coverage", "archive"].includes(activeTable());
}

function currentFilter() {
  const key = `${state.author}:${state.route === "pdf" ? state.source : state.overviewSource}:${activeTable()}`;
  state.filters[key] ??= { columns: {}, sort: "", direction: 1, page: 1 };
  return state.filters[key];
}

function authorName() {
  return state.authors.find((author) => author.id === state.author)?.name || "";
}

function webQuery() {
  return `"${authorName()}" czytał lektury listy wspomnienia`;
}

function scoped(path, source = false, extra = {}) {
  const params = new URLSearchParams({ author: state.author, ...extra });
  if (source) params.set("source", state.source);
  return `${path}?${params}`;
}

async function request(path, data, options) {
  const response = await fetch(path, options || (data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  }));
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Wystąpił błąd połączenia z panelem.");
  return payload;
}

function message(text) {
  const notice = document.querySelector("#notice");
  clearTimeout(message.timer);
  notice.textContent = text;
  notice.hidden = false;
  message.timer = setTimeout(() => { notice.hidden = true; }, 5000);
}

function action(label, attributes, iconName, look = "") {
  return `<button type="button" class="button ${look}" ${attributes}>${iconName ? icon(iconName) : ""}${html(label)}</button>`;
}

function link(label, url, iconName, external = false, look = "button") {
  const attributes = external ? 'target="_blank" rel="noopener noreferrer"' : "";
  return `<a class="${look}" href="${html(url)}" ${attributes}>${iconName ? icon(iconName) : ""}${html(label)}</a>`;
}

function safeWeb(value) {
  try {
    const url = new URL(value);
    if (url.protocol === "https:" || url.protocol === "http:") return url.href;
  } catch {
    return "";
  }
  return "";
}

function metric(label, count, glyph, hint = "") {
  return `<div class="metric"><span class="metric-label">${icon(glyph)}${html(label)}</span>
    <strong>${html(count)}</strong>${hint ? `<small>${html(hint)}</small>` : ""}</div>`;
}

function engineBar() {
  const ai = state.pdf.gemini;
  if (!ai) return "";
  const job = state.jobs[state.source];
  const busy = ["queued", "running"].includes(job?.status);
  const running = busy && job.gemini;
  const hybrid = ai.enabled || running;
  const info = ai.done ? `Gemini · ${ai.done}/${ai.total} partii · ${ai.enabled ? `nowe tropy ${ai.added}` : "wyniki ukryte"} · odrzucone ${ai.rejected}`
    : ai.ready ? "Analiza lokalna działa bez wysyłania tekstu do Google." : "Gemini będzie dostępne po odczytaniu PDF-u.";
  return `<section class="engine" aria-label="Tryb analizy PDF">
    <div><strong>Tryb analizy</strong><span class="meta">${html(info)}</span></div>
    <div class="buttons"><div class="switcher" role="group" aria-label="Wybierz tryb analizy">
      <button type="button" aria-pressed="${!hybrid}" data-action="gemini-local" ${busy || !hybrid ? "disabled" : ""}>Lokalnie</button>
      <button type="button" aria-pressed="${!!hybrid}" data-action="${ai.done ? "gemini-cached" : "gemini-setup"}"
        ${busy || hybrid || !ai.ready ? "disabled" : ""}>Lokalnie + Gemini</button>
    </div>
    ${running ? action("Wstrzymaj", 'data-action="gemini-pause"', null, "small")
      : ai.enabled && ai.done < ai.total ? action("Wznów Gemini", `data-action="gemini-setup" ${busy || !ai.ready ? "disabled" : ""}`, "play", "small primary") : ""}</div>
  </section>`;
}

function pdfView() {
  if (!state.source) return [`<section class="hero"><div class="hero-copy"><h1>Źródła PDF</h1>
    <p>Dodaj listy, wspomnienia lub inne dokumenty dotyczące tego autora. Aplikacja sama wykona OCR i wyszuka ślady lektury.</p></div>
    <div class="buttons">${action("Dodaj PDF", 'data-action="add-source"', "plus", "primary")}</div></section>`, ""];
  const { pdf } = state;
  const processed = pdf.coverage.filter((row) => row[2] > 0).length;
  const control = pdf.coverage.filter((row) => row[5] != null).length;
  const available = pdf.source_available ? link("Otwórz PDF", scoped("/source.pdf", true), "out", true) : "";
  const origin = safeWeb(pdf.source_url);
  const job = state.jobs[state.source];
  const analyzing = ["queued", "running"].includes(job?.status);
  return [`<section class="hero">
    <div class="hero-copy"><h1 class="source-name">${html(pdf.source || state.sources.find((source) => source.id === state.source)?.name)}</h1>
    ${origin ? link("Oryginalny adres PDF", origin, "out", true, "inline-link") : ""}
    ${pdf.source_available ? "" : '<p>Brakuje pliku PDF. Użyj <strong>Dodaj PDF</strong>, aby dołączyć źródło.</p>'}</div>
    <div class="buttons">${available}${action("Ponów analizę", `data-action="launch-pdf" ${pdf.source_available && !analyzing ? "" : "disabled"}`, "play")}</div>
  </section><div id="engine-bar">${engineBar()}</div>`, `<div class="metrics" aria-label="Podsumowanie analizy PDF">
    ${metric("Strony z tekstem OCR", `${number.format(processed)} / ${number.format(pdf.coverage.length)}`, "pages")}
    ${metric("Sprawdzone cytaty", number.format(pdf.evidence.length), "check")}
    ${metric("Do sprawdzenia", number.format(pdf.candidates.length), "list")}
    ${metric("Strony z drugim OCR", number.format(control), "file")}
  </div>
  ${results()}`];
}

function webTargets(query) {
  const search = (value) => `https://www.google.com/search?q=${encodeURIComponent(value)}`;
  return [
    ["Polona", search(`${query} site:polona.pl`)],
    ["Biblioteki cyfrowe", search(`${query} (site:jbc.bj.uj.edu.pl OR site:rcin.org.pl OR site:wbc.poznan.pl)`)],
    ["Wikiźródła", search(`${query} site:pl.wikisource.org`)],
  ].map(([label, url]) => link(label, url, "out", true, "inline-link")).join("");
}

function researchView() {
  const { records, configured } = state.research;
  const verified = records.filter((row) => row.status === "verified").length;
  const candidates = records.filter((row) => row.status === "candidate").length;
  const domains = new Set(records.map((row) => safeWeb(row.url)).filter(Boolean).map((url) => new URL(url).hostname)).size;
  return [`<section class="hero research">
    <div class="hero-copy"><div class="eyebrow">Źródła zewnętrzne</div><h1>Research internetowy</h1>
    <p>Wyszukuj świadectwa lektur i zapisuj cytaty z dokładną lokalizacją źródła.</p></div>
    <div class="buttons">${action("Dodaj źródło", 'data-action="add-web"', "plus", "primary")}</div>
  </section>`, `<section class="research-box" aria-labelledby="web-search-title">
    <h2 id="web-search-title">Kwerenda internetowa</h2>
    <div class="query-row">
      ${link("Szukaj w Google", `https://www.google.com/search?q=${encodeURIComponent(webQuery())}`, "out", true)}
      ${action("Uruchom kwerendę API", `data-action="launch-web" ${configured ? "" : "disabled"}`, "play", "primary")}
      ${action("Pobierz PDF z adresu", 'data-action="import-url"', "download")}
    </div>
    <div class="research-links"><span>Przeszukaj</span><span class="research-links">${webTargets(webQuery())}</span></div>
    <p>${configured ? "Automatyczna kwerenda zapisuje znalezione cytaty jako tropy do sprawdzenia." : "Kwerenda automatyczna pojawi się po ustawieniu OPENAI_API_KEY. Wyszukiwanie w przeglądarce i dodawanie źródeł działa od razu."}</p>
  </section>
  <div class="metrics three" aria-label="Podsumowanie kwerendy">
    ${metric("Sprawdzone cytaty", number.format(verified), "check")}
    ${metric("Do sprawdzenia", number.format(candidates), "list")}
    ${metric("Serwisy źródłowe", number.format(domains), "globe")}
  </div>
  ${results()}`];
}

function results() {
  const pdf = state.route === "pdf";
  const tabs = [
    ["evidence", "Sprawdzone cytaty", state.pdf.evidence.length],
    ["candidates", "Do sprawdzenia", state.pdf.candidates.length],
    ["coverage", "Pokrycie PDF", state.pdf.coverage.length],
    ...(state.pdf.archive.length ? [["archive", "Archiwum cytatów", state.pdf.archive.length]] : []),
  ];
  return `<section class="results" aria-labelledby="results-title">
    <div class="results-head"><div class="results-heading">
    <h2 id="results-title">${({ pdf: "Wyniki analizy", research: "Zapisane źródła", readingAuthors: "Nazwiska i świadectwa" })[state.route]}</h2>
    ${pdf && state.pdf.updated ? action("Dodaj cytat", 'data-action="add-pdf"', "plus", "small") : ""}
    </div>
    ${pdf ? `<div class="tabs" aria-label="Zestawy wyników">${tabs.map(([key, label, count]) =>
      `<button type="button" class="tab" data-tab="${key}" aria-pressed="${key === state.tab}">
        ${label}<span class="count">${number.format(count)}</span></button>`).join("")}</div>` : ""}
    </div>
    ${activeTable() === "archive" ? '<p class="archive-info">Ręcznie zapisane cytaty bez ustalonego autora, o otrzymaniu książki lub o lekturze streszczeń.</p>' : ""}
    <div class="table-tools">
      ${state.route === "readingAuthors" ? `<label class="filters">Źródło <select id="overview-source">
        <option value="">Wszystkie PDF-y i internet</option>
        ${state.sources.map(({ id, name }) => `<option value="${html(id)}" ${id === state.overviewSource ? "selected" : ""}>${html(name)}</option>`).join("")}
      </select></label>` : ""}
      ${action("Wyczyść filtry", 'data-action="clear-filters"', "filter", "small")}
      ${authorFilterAvailable() ? `<label class="author-filter" title="Na podstawie kolumny Autor tekstu">
        <input type="checkbox" id="hide-reymont" ${state.hideReymont ? "checked" : ""}>${state.author === "reymont" ? "Ukryj utwory Reymonta" : "Ukryj utwory badanego autora"}
      </label>` : ""}
    </div>
    <p class="mobile-table-hint">Przewiń tabelę w bok, aby zobaczyć pozostałe kolumny.</p>
    <div class="table-scroll" id="table"></div>
    <div id="pagination"></div>
  </section>`;
}

function readingAuthorsView() {
  const { records } = state.readingAuthors;
  const probable = records.filter((row) => row.status === "Lektura prawdopodobna").length;
  const familiar = records.filter((row) => row.status === "Znajomość fragmentu").length;
  const direct = records.length - probable - familiar;
  return [`<section class="hero"><div class="hero-copy"><h1>Autorzy lektur</h1>
    <p>Wybierz nazwisko, aby otworzyć cytaty i strony źródłowe. Każdy autor jest liczony raz według najmocniejszego świadectwa.</p></div>
    ${action("Dodaj PDF", 'data-action="add-source"', "plus", "primary")}</section>`,
    `<div class="metrics three" aria-label="Autorzy według świadectwa">
      ${metric("Lektura lub jej fragment", direct, "pages")}
      ${metric("Lektura prawdopodobna", probable, "list")}
      ${metric("Tylko znajomość fragmentu", familiar, "file")}
    </div>${results()}`];
}

const badge = (value, css = "") => `<span class="badge ${css}">${html(value)}</span>`;
const textCell = (value) => html(value || "—");
const quoteCell = (value) => `<span class="cell-quote">${html(value || "—")}</span>`;
const titleCell = (value, index) => `<button type="button" class="title-button" data-record="${index}">${html(value)}</button>`;
const pageCell = (record) => `<span class="page-num">${record.page}</span>
  ${record.printed ? `<span class="meta">druk ${record.printed}</span>` : ""}`;

function tableData() {
  if (activeTable() === "readingAuthors") return {
    rows: state.readingAuthors.records.map((author) => ({
      ...author, count: author.works.length,
      titles: [...new Set(author.works.map((work) => work.title))].join(" · "),
      review: author.checked === author.works.length ? "Sprawdzone" : author.checked ? "Część sprawdzona" : "Do sprawdzenia",
    })),
    columns: [
      ["name", "Autor tekstu", (row, index) => titleCell(row.name, index), "title-col"],
      ["titles", "Utwory", (row) => quoteCell(row.titles), "quote-col"],
      ["status", "Zakres", (row) => badge(row.status, pdfStatus(row.status)), "status-col"],
      ["count", "Świadectwa", (row) => html(row.count)],
      ["review", "Kontrola cytatów", (row) => textCell(row.review)],
    ],
  };
  if (["evidence", "archive"].includes(activeTable())) return {
    rows: state.pdf[activeTable()].map(([title, author, label, quote, location, printed, page, , note, scope]) => (
      { title, author, status: scope || label, label, quote, location, page, printed, note }
    )),
    columns: [
      ["author", "Autor tekstu", (row) => textCell(row.author)],
      ["title", "Tytuł", (row, index) => titleCell(row.title, index), "title-col"],
      ["quote", "Cytat", (row) => quoteCell(row.quote), "quote-col"],
      ["status", "Zakres", (row) => badge(row.status, pdfStatus(row.status)), "status-col"],
      ["page", "Strona PDF", pageCell, "page-col"],
    ],
  };
  if (activeTable() === "candidates") return {
    rows: state.pdf.candidates.map(([page, status, layer, , quote, , score, , reason, title, location, author]) => ({
      page, status, layer, quote, score, reason, author, title: title || "Tytuł nieustalony", location,
    })),
    columns: [
      ["author", "Autor tekstu", (row, index) => titleCell(row.author, index), "title-col"],
      ["title", "Tytuł", (row) => textCell(row.title)],
      ["status", "Zakres", (row) => badge(row.status, pdfStatus(row.status)), "status-col"],
      ["quote", "Cytat", (row) => quoteCell(row.quote), "quote-col"],
      ["layer", "Metoda", (row) => row.layer === "Gemini" ? badge("Gemini", "candidate") : textCell(row.layer)],
      ["page", "Strona PDF", pageCell, "page-col"],
    ],
  };
  if (activeTable() === "coverage") return {
    rows: state.pdf.coverage.map(([page, status, ocr, embedded, score, control, controlScore]) => (
      { page, status, ocr, embedded, score, control, controlScore }
    )),
    columns: [
      ["page", "Strona PDF", (row, index) => titleCell(row.page, index), "page-col"],
      ["status", "Status odczytu", (row) => badge(row.status, row.status === "Tekst zapisany" ? "verified" : "candidate")],
      ["ocr", "Znaki OCR", (row) => html(row.ocr)],
      ["embedded", "Znaki PDF", (row) => html(row.embedded)],
      ["score", "Ocena OCR", (row) => html(row.score ?? "—")],
      ["control", "Znaki kontroli", (row) => html(row.control ?? "—")],
      ["controlScore", "Ocena kontroli", (row) => html(row.controlScore ?? "—")],
    ],
  };
  return {
    rows: state.research.records.map((record) => ({ ...record, statusLabel: statusNames[record.status] })),
    columns: [
      ["author", "Autor tekstu", (row) => textCell(row.author)],
      ["title", "Tytuł", (row, index) => titleCell(row.title, index), "title-col"],
      ["quote", "Cytat", (row) => quoteCell(row.quote), "quote-col"],
      ["source", "Źródło", (row) => safeWeb(row.url) ? link(row.source, safeWeb(row.url), "out", true, "inline-link source-link")
        : textCell(row.source), "source-col"],
      ["statusLabel", "Status", (row) => badge(row.statusLabel, row.status), "status-col"],
    ],
  };
}

function pdfStatus(status) {
  if (["Deklaracja lektury", "Przeczytany fragment", "Lektura w toku"].includes(status)) return "verified";
  return status === "Lektura prawdopodobna" ? "candidate" : "";
}

function renderTable() {
  const filter = currentFilter();
  const { columns } = tableData();
  document.querySelector("#table").innerHTML = `<table class="result-table">
    <thead><tr>${columns.map(([key, label, , css]) => {
    const active = filter.sort === key;
    const direction = filter.direction === 1 ? "ascending" : "descending";
    return `<th scope="col" class="${css || ""}" ${active ? `aria-sort="${direction}"` : ""}>
      <button type="button" class="column-sort" data-sort="${key}" aria-label="Sortuj: ${html(label)}">
      ${html(label)}${icon(active ? (filter.direction === 1 ? "up" : "down") : "order")}</button></th>`;
  }).join("")}<th scope="col" class="action-col"><span class="sr-only">Szczegóły</span></th></tr>
  <tr class="column-filters">${columns.map(([key, label]) => `<td>
    <input type="search" data-column="${key}" aria-label="Filtr: ${html(label)}"
      placeholder="Filtruj…" value="${html(filter.columns[key])}">
  </td>`).join("")}<td></td></tr></thead><tbody id="result-rows"></tbody></table>`;
  paintRows();
}

function searchableValues(row, key) {
  if (key === "page") return [row.page, row.printed];
  if (key === "author") return [row.author || "nieustalony"];
  if (key === "source") return [row.source, row.location, row.url];
  return [row[key]];
}

function emptyMessage() {
  if (state.route === "pdf" && state.pdf.updated && state.tab === "candidates") {
    return "Brak nowych świadectw z ustalonym autorem tekstu.";
  }
  if (state.route === "readingAuthors") return "Brak świadectw dla wybranych źródeł.";
  return "W tej tabeli nie ma jeszcze wyników.";
}

function paintRows() {
  const { columns, rows } = tableData();
  const filter = currentFilter();
  const terms = Object.entries(filter.columns).map(([key, term]) => [key, fold(term).trim()]).filter(([,term]) => term);
  const ownRows = activeTable() === "candidates" ? state.pdf.own_candidate_rows : state[state.route].reymont_rows;
  const excluded = state.hideReymont && authorFilterAvailable() ? new Set(ownRows) : new Set();
  const matching = rows.map((row, index) => ({ row, index })).filter(({ row, index }) =>
    !excluded.has(index)
    && terms.every(([key, term]) => searchableValues(row, key).some((value) => fold(value).includes(term))));
  if (filter.sort) {
    const order = filter.sort;
    matching.sort((a, b) => {
      const left = a.row[order];
      const right = b.row[order];
      if (left == null || left === "") return right == null || right === "" ? 0 : 1;
      if (right == null || right === "") return -1;
      return filter.direction * (typeof left === "number" && typeof right === "number"
        ? left - right : collator.compare(left, right));
    });
  }
  const pages = Math.max(1, Math.ceil(matching.length / pageSize));
  filter.page = Math.min(filter.page, pages);
  const start = (filter.page - 1) * pageSize;
  const shown = matching.slice(start, start + pageSize);
  document.querySelector("#result-rows").innerHTML = shown.length ? shown.map(({ row, index }) => `<tr>
    ${columns.map(([, , render, css]) => `<td class="${css || ""}">${render(row, index)}</td>`).join("")}
    <td class="action-col"><button type="button" class="icon-button" data-record="${index}" aria-label="Otwórz szczegóły">${icon("right")}</button></td></tr>`).join("")
    : `<tr><td class="empty" colspan="${columns.length + 1}">${rows.length ? "Brak wyników dla tych filtrów." : emptyMessage()}</td></tr>`;
  document.querySelector("#pagination").innerHTML = `<div class="table-footer">
    <span aria-live="polite">${matching.length ? `${number.format(start + 1)}–${number.format(start + shown.length)} z ${number.format(matching.length)}`
      : "0 wyników"}${matching.length !== rows.length ? ` · wszystkie ${number.format(rows.length)}` : ""}</span>
    <div class="pagination"><button type="button" class="icon-button" data-pager="-1" aria-label="Poprzednia strona" ${filter.page === 1 ? "disabled" : ""}>${icon("left")}</button>
    <span>${filter.page} / ${pages}</span>
    <button type="button" class="icon-button" data-pager="1" aria-label="Następna strona" ${filter.page === pages ? "disabled" : ""}>${icon("right")}</button></div></div>`;
}

function renderJob() {
  const engine = view.querySelector("#engine-bar");
  if (engine) engine.innerHTML = engineBar();
  const job = state.jobs[state.route === "pdf" ? state.source : state.route];
  let details = jobPanel.firstElementChild;
  if (!job || job.status === "idle" || details?.dataset.revision !== job.revision) {
    jobPanel.replaceChildren();
    jobLogPointer = null;
    clearTimeout(jobLogResumeTimer);
    jobLogResumeTimer = null;
    details = null;
  }
  if (!job || !job.stage || job.status === "idle") return;
  const active = ["queued", "running"].includes(job.status);
  if (!details) {
    jobPanel.innerHTML = `<details class="job"><summary role="status"></summary>
      <pre tabindex="0" aria-label="Log postępu"></pre></details>`;
    details = jobPanel.firstElementChild;
    details.dataset.revision = job.revision;
    details.open = active;
  }
  details.className = `job ${job.status}`;
  const heading = details.querySelector("summary");
  if (heading.textContent !== job.stage) heading.textContent = job.stage;
  const log = details.querySelector("pre");
  if (jobLogPointer === null && jobLogResumeTimer === null) {
    const lines = job.log.join("\n") || "Oczekiwanie na wynik…";
    if (log.textContent !== lines) log.textContent = lines;
    log.scrollTop = log.scrollHeight;
  }
  const button = view.querySelector(state.route === "pdf" ? '[data-action="launch-pdf"]' : '[data-action="launch-web"]');
  if (button) button.disabled = active || (state.route === "research" ? !state.research.configured : !state.pdf.source_available);
}

function resumeJobLogAfter(delay) {
  clearTimeout(jobLogResumeTimer);
  jobLogResumeTimer = setTimeout(() => {
    jobLogResumeTimer = null;
    renderJob();
  }, delay);
}

jobPanel.addEventListener("pointerdown", ({ target, pointerId, button }) => {
  if (button === 0 && target.closest("pre")) jobLogPointer = pointerId;
});

function releaseJobLog(event) {
  if (jobLogPointer === null || (event.type !== "blur" && jobLogPointer !== event.pointerId)) return;
  jobLogPointer = null;
  resumeJobLogAfter(0);
}

window.addEventListener("pointerup", releaseJobLog, true);
window.addEventListener("pointercancel", releaseJobLog, true);
window.addEventListener("blur", releaseJobLog);

jobPanel.addEventListener("scroll", ({ target }) => {
  if (target.matches("pre") && jobLogPointer === null && target.scrollHeight - target.clientHeight - target.scrollTop > 1) {
    resumeJobLogAfter(600);
  }
}, true);

jobPanel.addEventListener("toggle", ({ target }) => {
  if (target.open) renderJob();
}, true);

function renderDownloads() {
  const pdf = state.route === "pdf";
  const csvPath = {
    evidence: "/download/pdf.csv", candidates: "/download/tropy.csv",
    coverage: "/download/pokrycie.csv", research: "/download/research.csv", readingAuthors: "/download/autorzy-lektur.csv",
  }[activeTable()];
  const params = state.hideReymont && authorFilterAvailable() ? { hide_reymont: "1" } : {};
  if (state.route === "readingAuthors" && state.overviewSource) params.source = state.overviewSource;
  const csvUrl = scoped(csvPath, pdf, params);
  document.querySelector("#top-actions").innerHTML =
    csvPath && (!pdf || state.source) ? link("Pobierz CSV", csvUrl, "download") : "";
}

function renderSidebar() {
  const selector = document.querySelector("#author-select");
  const options = state.authors.map(({ id, name }) => `<option value="${html(id)}">${html(name)}</option>`).join("");
  if (selector.innerHTML !== options) selector.innerHTML = options;
  selector.value = state.author;
  selector.disabled = false;
  const labels = { queued: "W kolejce", running: "Trwa analiza", success: "Gotowe", error: "Błąd analizy", idle: "Brak PDF" };
  const list = document.querySelector("#source-list");
  const sourceButtons = state.sources.map(({ id, name, status, available }) =>
    `<button type="button" class="source-item" data-source="${html(id)}" aria-current="${state.route === "pdf" && state.source === id}">
      <span>${html(name)}</span><small>${html(available ? labels[status] : "Brak PDF")}</small></button>`).join("");
  const content = sourceButtons || '<p class="source-empty">Brak dodanych PDF-ów.</p>';
  if (list.innerHTML !== content) list.innerHTML = content;
}

function render() {
  const pdf = state.route === "pdf";
  document.querySelectorAll("[data-route]").forEach((item) => {
    if (item.dataset.route === state.route) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  });
  document.querySelector("#crumb-author").textContent = authorName();
  document.querySelector("#crumb").textContent = ({ pdf: "Źródła PDF", research: "Research internetowy", readingAuthors: "Autorzy lektur" })[state.route];
  renderSidebar();
  renderDownloads();
  const [heading, content] = ({ pdf: pdfView, research: researchView, readingAuthors: readingAuthorsView })[state.route]();
  view.querySelector("#view-heading").innerHTML = heading;
  view.querySelector("#view-content").innerHTML = content;
  view.setAttribute("aria-busy", "false");
  if (!pdf || state.source) renderTable();
  renderJob();
}

function popup(title, body, subtitles = "") {
  dialogContent.innerHTML = `<div class="dialog-header"><div><h2 id="dialog-title">${html(title)}</h2>
    ${subtitles ? `<div class="meta">${html(subtitles)}</div>` : ""}</div>
    <button type="button" class="icon-button" data-action="close" aria-label="Zamknij">${icon("close")}</button></div>
    <div class="dialog-body">${body}</div>`;
  if (!dialog.open) dialog.showModal();
  else dialog.querySelector("[data-action='close']").focus();
}

function scanPreview(page) {
  if (!state.pdf.source_available) return "";
  return `<details class="scan" data-scan="${page}" data-scan-url="${html(scoped(`/scan/${page}.png`, true))}">
    <summary>Podgląd skanu strony ${page}</summary></details>`;
}

function showDetails(index) {
  const row = tableData().rows[index];
  if (!row) return;
  if (activeTable() === "readingAuthors") {
    popup(row.name, `<div class="author-evidence">${row.works.map((work) => `
      <section><h3>${html(work.title)}</h3>
        <div>${badge(work.status, pdfStatus(work.status))}
        ${badge(work.checked ? "Cytat sprawdzony" : "Do sprawdzenia", work.checked ? "" : "candidate")}</div>
        <blockquote>${html(work.quote)}</blockquote>
        ${work.reason ? `<p>${html(work.reason)}</p>` : ""}
        ${work.references.map((ref) => {
          const url = ref.url.startsWith("/source.pdf?") ? ref.url : safeWeb(ref.url);
          return `<p class="meta">${html(ref.source)}${ref.page ? ` · PDF ${ref.page}` : ""}${ref.location ? ` · ${html(ref.location)}` : ""}</p>
            ${url ? link("Otwórz źródło", url, "out", true, "inline-link") : ""}`;
        }).join("")}
      </section>`).join("")}</div>`, authorName());
    return;
  }
  if (activeTable() === "research") {
    const url = safeWeb(row.url);
    const actions = row.status === "candidate"
      ? action("Oznacz jako sprawdzone", 'data-action="web-status" data-status="verified"', "check", "primary")
        + action("Odrzuć trop", 'data-action="web-status" data-status="rejected"', null)
      : action("Przenieś do sprawdzenia", 'data-action="web-status" data-status="candidate"', null);
    popup(row.title, `<div>${badge(row.statusLabel, row.status)} ${badge(row.scope || "Lektura prawdopodobna")}</div><blockquote>${html(row.quote)}</blockquote>
      <p><strong>${html(row.source)}</strong><br>${html(row.location)}</p>
      ${row.note ? `<p>${html(row.note)}</p>` : ""}
      ${row.quote_check ? `<p class="meta">${html(row.quote_check)}</p>` : ""}
      ${row.status === "candidate" ? `<p>Porównaj cytat z oryginałem i potwierdź, że czytelnikiem jest ${html(authorName())}.</p>${scopeSelect(row.scope)}` : ""}
      <div class="dialog-actions" data-web-record="${html(row.id)}">
      ${url ? link("Otwórz źródło", url, "out", true)
        + action("Pobierz jako źródło PDF", `data-action="import-url" data-url="${html(url)}"`, "download") : ""}${actions}</div>`, row.author);
    return;
  }
  const title = row.title || `Strona PDF ${row.page}`;
  popup(title, `<div>${badge(row.status, pdfStatus(row.status))}</div>
    ${row.label && row.label !== row.status ? `<p>${html(row.label)}</p>` : ""}
    ${row.reason ? `<p>${html(row.reason)}</p>` : ""}
    ${row.quote ? `<blockquote>${html(row.quote)}</blockquote>` : ""}
    ${row.location ? `<p><strong>${html(row.location)}</strong></p>` : ""}
    <p class="meta">PDF ${row.page}${row.printed ? ` · strona drukowana ${row.printed}` : ""}${row.layer
      ? ` · ${html(row.layer)}` : ""}${row.score != null ? ` · ocena OCR ${row.score}` : ""}</p>
    ${row.note ? `<p>${html(row.note)}</p>` : ""}
    <div class="dialog-actions">${state.pdf.source_available ? link("Otwórz stronę PDF", `${scoped("/source.pdf", true)}#page=${row.page}`, "out", true) : ""}
    ${["coverage", "candidates"].includes(activeTable()) ? action("Dodaj sprawdzony cytat", `data-action="add-pdf" data-index="${index}"`, "plus", "primary") : ""}</div>
    ${scanPreview(row.page)}`, row.author);
}

function field(name, label, options = {}) {
  const { value = "", type = "text", required = false, wide = false } = options;
  const attributes = `name="${name}" ${required ? "required" : ""}`;
  const control = type === "textarea" ? `<textarea ${attributes}>${html(value)}</textarea>`
    : `<input ${attributes} type="${type}" value="${html(value)}" ${type === "number" ? 'min="1" step="1"' : ""}>`;
  return `<label class="field ${wide ? "wide" : ""}">${label}${control}</label>`;
}

function pdfForm(row = {}) {
  const { page = "", author = "", title = "", quote = "", location = "" } = row;
  popup("Dodaj sprawdzony cytat", `<p class="meta">Przepisz fragment z oryginału i wskaż, co wynika z tego źródła.</p>
    <form id="pdf-evidence-form" class="form-grid">
      ${field("title", "Tytuł (jeśli znany)", { value: title === "Tytuł nieustalony" ? "" : title })}${field("author", "Autor czytanego utworu", { value: author, required: true })}
      <label class="field wide">Status<select name="status">${state.pdf.review_statuses.map((status) =>
        `<option value="${html(status)}" ${row.status === status ? "selected" : ""}>${html(status)}</option>`).join("")}</select></label>
      ${field("quote", "Cytat ze skanu", { value: quote, type: "textarea", required: true, wide: true })}
      ${field("location", "Dokładne miejsce lub okoliczność", { value: location || (page ? `Strona PDF ${page}` : ""), required: true, wide: true })}
      ${field("page", "Strona PDF", { type: "number", value: page, required: true })}
      ${field("printed", "Strona drukowana", { type: "number" })}
      ${field("note", "Uwagi", { wide: true })}
      <div class="dialog-actions field wide">
        <button class="button primary" type="submit">${icon("check")}Zapisz cytat</button>
        ${page && state.pdf.source_available ? link("Sprawdź skan", `${scoped("/source.pdf", true)}#page=${page}`, "out", true) : ""}
      </div>
      <p class="field wide error-text" role="alert" hidden></p>
    </form>`);
}

function scopeSelect(scope = "Lektura prawdopodobna") {
  return `<label class="field">Zakres<select name="scope">${state.research.scopes.map((value) =>
    `<option value="${html(value)}" ${value === scope ? "selected" : ""}>${html(value)}</option>`).join("")}</select></label>`;
}

function researchForm() {
  popup("Dodaj źródło internetowe", `<form id="web-evidence-form" class="form-grid">
    ${field("title", "Tytuł (jeśli znany)")}${field("author", "Autor tekstu", { required: true })}
    ${scopeSelect()}
    ${field("quote", "Cytat", { required: true, wide: true, type: "textarea" })}
    ${field("source", "Opis źródła", { required: true, wide: true })}
    ${field("location", "Strona, rozdział lub inne dokładne miejsce", { required: true, wide: true })}
    ${field("url", "Bezpośredni adres źródła", { type: "url", required: true, wide: true })}
    ${field("note", "Uwagi", { wide: true })}
    <label class="field">Status<select name="status"><option value="candidate">Do sprawdzenia</option>
      <option value="verified">Sprawdzone ze źródłem</option></select></label>
    <div class="dialog-actions field wide"><button class="button primary" type="submit">${icon("check")}Zapisz źródło</button></div>
    <p class="field wide error-text" role="alert" hidden></p>
  </form>`);
}

async function geminiForm() {
  const url = scoped("/api/pdf/gemini", true);
  const sourceName = state.pdf.source;
  popup("Lokalnie + Gemini", '<p role="status">Obliczam liczbę zapytań na tym komputerze…</p>', sourceName);
  const token = dialogContent.querySelector('[role="status"]');
  let plan;
  try { plan = await request(url); }
  catch (error) {
    if (token.isConnected) token.textContent = error.message;
    return;
  }
  if (!dialog.open || !token.isConnected || scoped("/api/pdf/gemini", true) !== url) return;
  if (!plan.pending.length) {
    popup("Analiza Gemini", "<p>Wszystkie partie tego dokumentu zostały już sprawdzone.</p>");
    return;
  }
  const choices = plan.pending.map((row) =>
    `<option value="${row.id}">Partia ${row.id + 1} · PDF ${row.first}${row.first === row.last ? "" : "–" + row.last}</option>`).join("");
  popup("Lokalnie + Gemini", `<form id="gemini-form" class="form-grid" autocomplete="off">
    <div class="field wide ai-plan"><strong>${html(plan.model)} · pozostało ${plan.pending.length} z ${plan.total} partii</strong>
      <p>Jedna partia to jedno zapytanie. Zacznij od jednej. Aplikacja zapisuje postęp i zatrzymuje się po wyczerpaniu limitu.</p>
      ${plan.skipped ? `<p>Strony bez odczytu pominięte w analizie · ${plan.skipped}</p>` : ""}</div>
    <label class="field">Zacznij od<select name="start">${choices}</select></label>
    <label class="field">Maksymalna liczba zapytań<input name="limit" type="number" min="1" step="1" max="${plan.pending.length}" value="1" required></label>
    <div class="field wide"><span id="gemini-range" aria-live="polite"></span>
      ${action("Wszystkie pozostałe od wybranej partii", 'data-action="gemini-all"', null, "small")}</div>
    <label class="field wide">Klucz Gemini API ${plan.configured ? "(opcjonalnie, skonfigurowano GEMINI_API_KEY)" : ""}
      <input type="password" name="key" autocomplete="off" spellcheck="false" maxlength="512" ${plan.configured ? "" : "required"} placeholder="Wklej klucz na czas tego uruchomienia"></label>
    <div class="field wide"><p class="meta">Wpisanego klucza aplikacja nie zapisuje. Model ma limit bezpłatny. Sprawdź plan projektu, bo klucz z rozliczeniami może generować opłaty. Przy udostępnianiu aplikacji użytkownikom w EOG Google wymaga płatnej usługi.</p>
      <div class="buttons">${link("Utwórz klucz", "https://aistudio.google.com/apikey", "out", true, "inline-link")}
      ${link("Limity", "https://aistudio.google.com/rate-limit", "out", true, "inline-link")}
      ${link("Plan projektu", "https://aistudio.google.com/projects", "out", true, "inline-link")}
      ${link("Warunki Google", "https://ai.google.dev/gemini-api/terms", "out", true, "inline-link")}</div></div>
    <label class="choice ai-consent"><input type="checkbox" name="consent" required>
      <span>Zgadzam się wysłać do Google nazwisko badanego autora (${html(authorName())}), tekst wybranych partii i krótki kontekst z sąsiednich stron. Oryginalny plik zostaje na komputerze.</span></label>
    <div class="dialog-actions field wide"><button class="button primary" type="submit">${icon("play")}Uruchom Gemini</button>
      ${action("Anuluj", 'data-action="close"')}</div>
    <p class="field wide error-text" role="alert" hidden></p>
  </form>`, sourceName);
  const form = dialog.querySelector("#gemini-form");
  form.dataset.digest = plan.digest;
  form.dataset.url = url;
  const { start, limit } = form.elements;
  const update = () => {
    const remaining = plan.pending.slice(start.selectedIndex);
    limit.max = remaining.length;
    if (limit.valueAsNumber > remaining.length) limit.value = remaining.length;
    const last = remaining[limit.valueAsNumber - 1];
    form.querySelector("#gemini-range").textContent = last
      ? `Zakres PDF ${remaining[0].first}–${last.last} · pomijam zapisane partie` : "Wpisz poprawną liczbę zapytań.";
  };
  form.addEventListener("input", update);
  form.querySelector('[data-action="gemini-all"]').onclick = () => { limit.value = limit.max; update(); };
  update();
}

dialog.addEventListener("close", () => {
  const key = dialog.querySelector('#gemini-form [name="key"]');
  if (key) key.value = "";
});

function pdfRunForm() {
  popup("Uruchom analizę lokalną PDF", `<form id="pdf-run-form" class="form-grid">
    <p class="field wide meta">Ten krok nie korzysta z Gemini. Po zmianie odczytu stron analiza Gemini wymaga ponownego uruchomienia.</p>
    <div class="choices field wide">
      <label class="choice"><input name="mode" type="radio" value="resume" checked>
        <span><strong>Wznów i odśwież</strong><span class="meta">Odczyt brakujących stron, kontrolny OCR i nowa tabela.</span></span></label>
      <label class="choice"><input name="mode" type="radio" value="full">
        <span><strong>Przelicz cały PDF</strong><span class="meta">Nowy OCR wszystkich stron z zachowaniem ręcznie zapisanych cytatów.</span></span></label>
    </div>
    <div class="dialog-actions field wide"><button type="submit" class="button primary">${icon("play")}Rozpocznij</button></div>
    <p class="field wide error-text" role="alert" hidden></p>
  </form>`);
}

function sourceForm(url = null) {
  const internet = url !== null;
  popup(internet ? "Pobierz PDF z internetu" : "Dodaj pliki PDF", `<p class="meta">PDF-y trafią do profilu <strong>${html(authorName())}</strong>. Analiza ruszy automatycznie.</p>
    <form id="${internet ? "source-url-form" : "upload-form"}" class="form-grid">
      ${internet ? field("url", "Bezpośredni adres PDF", { value: url, type: "url", wide: true, required: true })
        : '<label class="field wide">Pliki PDF z komputera<input type="file" name="files" accept=".pdf,application/pdf" multiple required></label>'}
      <div class="dialog-actions field wide"><button class="button primary" type="submit">${icon(internet ? "download" : "plus")}${internet ? "Pobierz i dodaj PDF" : "Dodaj i analizuj"}</button>
      ${internet ? action("Dodaj plik z komputera", 'data-action="add-source"', "file") : action("Pobierz z adresu", 'data-action="import-url"', "download")}</div>
      <p class="field wide meta" role="status" hidden></p>
      <p class="field wide error-text" role="alert" hidden></p>
    </form>`);
}

async function loadAuthor(author, selected = "") {
  const revision = Symbol();
  loadAuthor.revision = revision;
  loadAuthor.pending = true;
  if (state.author !== author) state.overviewSource = "";
  state.author = author;
  localStorage.setItem("reymont-author", author);
  try {
    const [sources, web] = await Promise.all([request(scoped("/api/sources")), request(scoped("/api/research"))]);
    if (loadAuthor.revision !== revision) return;
    const saved = selected || localStorage.getItem(`reymont-source:${author}`);
    const source = sources.find((item) => item.id === saved)?.id || sources[0]?.id || "";
    const params = new URLSearchParams({ author, source });
    const jobs = await request(scoped("/api/jobs"));
    const pdf = source ? await request(`/api/pdf?${params}`) : emptyPDF;
    const readingAuthors = state.route === "readingAuthors" ? await request(overviewUrl())
      : { records: [], reymont_rows: [] };
    if (loadAuthor.revision !== revision) return;
    Object.assign(state, { sources, source, pdf, research: web, readingAuthors, jobs, ready: true });
    state.tab = pdf.evidence.length ? "evidence" : "candidates";
    if (source) localStorage.setItem(`reymont-source:${author}`, source);
    render();
  } finally {
    if (loadAuthor.revision === revision) loadAuthor.pending = false;
  }
}

async function selectSource(source) {
  if (location.hash !== "#pdf") location.hash = "#pdf";
  state.route = "pdf";
  await loadAuthor(state.author, source);
}

function overviewUrl() {
  return scoped("/api/reading-authors", false, state.overviewSource ? { source: state.overviewSource } : {});
}

document.addEventListener("change", async ({ target }) => {
  if (target.id !== "overview-source") return;
  state.overviewSource = target.value;
  try { await refreshReadingAuthors(); } catch (error) { message(error.message); }
});

async function refreshReadingAuthors() {
  const author = state.author;
  const url = overviewUrl();
  const report = await request(url);
  if (state.author === author && overviewUrl() === url && state.route === "readingAuthors" && !loadAuthor.pending) {
    state.readingAuthors = report;
    render();
  }
}

async function checkJobs() {
  if (checkJobs.active || loadAuthor.pending) return;
  checkJobs.active = true;
  try {
    const { author, source } = state;
    const [jobs, sources] = await Promise.all([request(scoped("/api/jobs")), request(scoped("/api/sources"))]);
    if (state.author !== author || state.source !== source || loadAuthor.pending) return;
    let updated = false;
    for (const [key, jobId] of [["pdf", source], ["research", "research"]]) {
      const job = jobs[jobId];
      const previous = state.jobs[jobId];
      const completed = (job?.status === "success" && (previous?.revision !== job.revision || previous?.status !== "success"))
        || (job?.gemini && job.completed_batches && (job.revision !== previous?.revision || job.completed_batches !== previous?.completed_batches));
      if (completed) {
        const result = await request(scoped(`/api/${key}`, key === "pdf"));
        if (state.author !== author || state.source !== source || loadAuthor.pending) return;
        state[key] = result;
        updated ||= key === state.route;
      }
    }
    const overviewUpdated = state.route === "readingAuthors" && Object.entries(jobs).some(([id, job]) =>
      (job.status === "success" && (state.jobs[id]?.status !== "success" || state.jobs[id]?.revision !== job.revision))
      || (job.gemini && job.completed_batches && (state.jobs[id]?.revision !== job.revision || state.jobs[id]?.completed_batches !== job.completed_batches)));
    const jobId = state.route === "pdf" ? source : state.route;
    const changed = JSON.stringify(jobs[jobId]) !== JSON.stringify(state.jobs[jobId]);
    state.jobs = jobs;
    if (!source && sources.length) {
      await loadAuthor(author, sources[0].id);
      return;
    }
    if (JSON.stringify(state.sources) !== JSON.stringify(sources)) {
      state.sources = sources;
      renderSidebar();
    }
    if (overviewUpdated) await refreshReadingAuthors();
    else if (updated) render();
    else if (changed) renderJob();
  } catch {
    // The local server may be restarting. A later poll can refresh its state.
  } finally {
    checkJobs.active = false;
  }
}

document.addEventListener("input", (event) => {
  const { target } = event;
  if (target.id === "hide-reymont") {
    state.hideReymont = target.checked;
    currentFilter().page = 1;
    renderDownloads();
    paintRows();
    return;
  }
  if (!target.dataset.column) return;
  const filter = currentFilter();
  filter.columns[target.dataset.column] = target.value;
  filter.page = 1;
  paintRows();
});

document.querySelector("#author-select").addEventListener("change", async (event) => {
  try {
    await loadAuthor(event.target.value);
  } catch (error) {
    message(error.message);
  }
});

document.addEventListener("click", async (event) => {
  const item = event.target.closest("button");
  if (!item || item.disabled || !state.ready || loadAuthor.pending) return;
  const { action: task, record, tab, pager, sort, status, source, url } = item.dataset;
  if (source) {
    try { await selectSource(source); } catch (error) { message(error.message); }
    return;
  }
  if (record !== undefined) return showDetails(Number(record));
  if (tab) {
    state.tab = tab;
    render();
    view.querySelector(`[data-tab="${tab}"]`).focus();
  }
  if (pager) {
    currentFilter().page += Number(pager);
    paintRows();
    view.querySelector(`[data-pager="${pager}"]:not(:disabled)`)?.focus();
  }
  if (sort) {
    const filter = currentFilter();
    filter.direction = filter.sort === sort ? -filter.direction : 1;
    filter.sort = sort;
    filter.page = 1;
    renderTable();
    view.querySelector(`[data-sort="${sort}"]`).focus();
  }
  if (task === "clear-filters") {
    const filter = currentFilter();
    filter.columns = {};
    filter.page = 1;
    const authorFilter = view.querySelector("#hide-reymont");
    if (authorFilter) {
      state.hideReymont = authorFilter.checked = false;
      renderDownloads();
    }
    renderTable();
  }
  if (task === "close") dialog.close();
  if (task === "add-pdf") pdfForm(item.dataset.index === undefined ? {} : tableData().rows[Number(item.dataset.index)]);
  if (task === "add-author") popup("Dodaj badanego autora", `<form id="author-form" class="form-grid">
    ${field("name", "Imię i nazwisko lub nazwisko", { wide: true, required: true })}
    <div class="dialog-actions field wide"><button class="button primary" type="submit">${icon("plus")}Dodaj autora</button></div>
    <p class="field wide error-text" role="alert" hidden></p></form>`);
  if (task === "add-source") sourceForm();
  if (task === "import-url") sourceForm(url || "");
  if (task === "add-web") researchForm();
  if (task === "launch-pdf") pdfRunForm();
  if (task === "gemini-setup") await geminiForm();
  if (["gemini-local", "gemini-cached", "gemini-pause"].includes(task)) {
    item.disabled = true;
    try {
      await request(scoped("/api/pdf/gemini", true), { action: task.slice(7) });
      if (task === "gemini-pause") message("Zatrzymuję analizę po bieżącej partii.");
      await checkJobs();
    } catch (error) { item.disabled = false; message(error.message); }
  }
  if (task === "launch-web" || task === "web-status") {
    item.disabled = true;
    try {
      if (task === "launch-web") {
        await request(scoped("/api/research/run"), {});
        await checkJobs();
      } else {
        await request(scoped("/api/research/status"), { id: item.closest("[data-web-record]").dataset.webRecord,
          status, scope: dialog.querySelector('[name="scope"]')?.value });
        dialog.close();
        state.research = await request(scoped("/api/research"));
        render();
        message("Status wzmianki zapisany.");
      }
    } catch (error) {
      item.disabled = false;
      message(error.message);
    }
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!["author-form", "upload-form", "source-url-form", "pdf-run-form", "pdf-evidence-form", "web-evidence-form", "gemini-form"].includes(form.id)) return;
  event.preventDefault();
  const submit = form.querySelector('button[type="submit"]');
  const errorBox = form.querySelector(".error-text");
  submit.disabled = true;
  errorBox.hidden = true;
  const values = Object.fromEntries(new FormData(form));
  try {
    if (form.id === "author-form") {
      const author = await request("/api/authors", values);
      state.authors = await request("/api/authors");
      dialog.close();
      state.route = "pdf";
      location.hash = "#pdf";
      await loadAuthor(author.id);
    } else if (form.id === "source-url-form" || form.id === "upload-form") {
      const progress = form.querySelector('[role="status"]');
      const importedInto = state.author;
      progress.hidden = false;
      let selected = "";
      const errors = [];
      if (form.id === "source-url-form") {
        progress.textContent = "Pobieranie PDF…";
        ({ id: selected } = await request(scoped("/api/sources/download"), values));
      } else {
        const uploadPath = scoped("/api/sources/upload");
        for (const file of form.elements.files.files) {
          progress.textContent = `Dodawanie ${file.name}…`;
          try {
            ({ id: selected } = await request(uploadPath, undefined, { method: "POST", body: file,
              headers: { "Content-Type": "application/pdf", "X-PDF-Name": encodeURIComponent(file.name) } }));
          } catch (error) {
            errors.push(`${file.name}: ${error.message}`);
          }
        }
      }
      progress.hidden = true;
      if (errors.length) {
        if (selected && state.author === importedInto) await loadAuthor(importedInto, selected);
        throw new Error(errors.join(" "));
      }
      if (form.isConnected && dialog.open) dialog.close();
      if (state.author === importedInto) await selectSource(selected);
      message("PDF dodany. Wyniki pojawią się po analizie.");
    } else if (form.id === "gemini-form") {
      if (form.dataset.url !== scoped("/api/pdf/gemini", true)) throw new Error("Wybierz ponownie właściwy dokument.");
      await request(form.dataset.url, { action: "run", digest: form.dataset.digest, key: values.key,
        start: Number(values.start), limit: Number(values.limit), consent: form.elements.consent.checked });
      form.reset();
      dialog.close();
      state.tab = "candidates";
      render();
      await checkJobs();
    } else if (form.id === "pdf-run-form") {
      await request(scoped("/api/pdf/run", true), values);
      dialog.close();
      await checkJobs();
    } else if (form.id === "pdf-evidence-form") {
      values.page = Number(values.page);
      values.printed = values.printed ? Number(values.printed) : null;
      await request(scoped("/api/pdf/evidence", true), values);
      dialog.close();
      state.pdf = await request(scoped("/api/pdf", true));
      state.tab = "evidence";
      render();
      message("Cytat z PDF został zapisany.");
    } else {
      await request(scoped("/api/research/evidence"), values);
      dialog.close();
      state.research = await request(scoped("/api/research"));
      render();
      message("Źródło internetowe zostało zapisane.");
    }
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
    submit.disabled = false;
  }
});

document.addEventListener("toggle", ({ target }) => {
  if (!target.open || !target.dataset.scan || target.querySelector("img")) return;
  const img = document.createElement("img");
  img.src = target.dataset.scanUrl;
  img.alt = `Skan strony PDF ${target.dataset.scan}`;
  target.append(img);
}, true);

window.addEventListener("hashchange", async () => {
  state.route = currentRoute();
  if (!state.ready || loadAuthor.pending) return;
  if (state.route === "readingAuthors") {
    try { await refreshReadingAuthors(); } catch (error) { message(error.message); }
  } else {
    render();
  }
});

request("/api/authors")
  .then(async (authors) => {
    state.authors = authors;
    const saved = localStorage.getItem("reymont-author");
    await loadAuthor(authors.find((author) => author.id === saved)?.id || authors[0].id);
    setInterval(checkJobs, 1700);
  })
  .catch((error) => {
    view.querySelector("#view-heading").innerHTML = `<p class="loading error-text">${html(error.message)} Odśwież stronę, aby spróbować ponownie.</p>`;
    view.setAttribute("aria-busy", "false");
  });
