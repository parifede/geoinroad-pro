// Esegue lo script iniettato in un finto browser (senza dipendenze) e
// stampa in JSON i risultati dei casi controllati da test_scraper_behavior.py.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs
  .readFileSync(path.join(__dirname, "..", "..", "assets", "auto_login.js"), "utf8")
  .replace("__PORTAL_HOST__", '"geoinroad.dimetior.com"')
  .replace("__USERNAME__", '"user"')
  .replace("__PASSWORD__", '"secret"');

// Lo stesso script caricato su un sito esterno (link o reindirizzamento)
// con un modulo di login: non deve toccare nulla.
function runOffPortal(href) {
  const touched = [];
  const fakeInput = (kind) => ({
    type: kind,
    set value(v) { touched.push(kind + "=" + v); },
    get value() { return ""; },
    getBoundingClientRect: () => ({ width: 100, height: 20 }),
    dispatchEvent() {},
    focus() {},
  });
  const offWindow = {
    location: { href, pathname: "/login", origin: "" },
    getComputedStyle: () => ({ display: "block", visibility: "visible" }),
  };
  offWindow.document = {
    title: "Login",
    body: { innerText: "Login" },
    querySelectorAll: (selector) => (/password/.test(selector) ? [fakeInput("password")] : [fakeInput("text")]),
    querySelector: () => null,
  };
  const offContext = vm.createContext({
    window: offWindow,
    document: offWindow.document,
    console: { log: (line) => touched.push("log:" + String(line).slice(0, 40)) },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    Date,
    setTimeout: (fn) => { try { fn(); } catch (_) {} return 0; },
    clearTimeout() {},
    setInterval: () => 0,
    clearInterval() {},
    URL,
  });
  vm.runInContext(source, offContext);
  return { app: !!offWindow.GeoinroadApp, touched };
}

const RealDate = Date;
const NOW = new RealDate("2026-10-22T10:00:00").getTime();
class FixedDate extends RealDate {
  constructor(...args) {
    if (args.length) super(...args);
    else super(NOW);
  }
  static now() {
    return NOW;
  }
}

function fakeDoc(text, inputs = []) {
  return {
    title: "Geoin ROAD",
    body: { innerText: text },
    documentElement: { textContent: text },
    querySelectorAll(selector) {
      if (selector === "input") {
        return inputs.map((value) => ({ value, getAttribute: () => value }));
      }
      return [];
    },
  };
}

const storage = new Map();
const window = {
  location: { href: "https://geoinroad.dimetior.com/driver", pathname: "/driver", origin: "https://geoinroad.dimetior.com" },
  getComputedStyle: () => ({ display: "block", visibility: "visible" }),
};
window.document = fakeDoc("");
const context = vm.createContext({
  window,
  document: window.document,
  console: { log() {} },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  localStorage: {
    getItem: (key) => (storage.has(key) ? storage.get(key) : null),
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: (key) => storage.delete(key),
    get length() {
      return storage.size;
    },
    key: (index) => Array.from(storage.keys())[index] || null,
  },
  Date: FixedDate,
  setTimeout,
  clearTimeout,
  setInterval,
  clearInterval,
  URL,
});
window.localStorage = context.localStorage;
vm.runInContext(source, context);
const app = window.GeoinroadApp;
const t = app.internals;
const results = {};
results.off_portal = {
  evil: runOffPortal("https://evil.example/login"),
  lookalike: runOffPortal("https://geoinroad.dimetior.com.evil.example/login"),
  plain_http: runOffPortal("http://geoinroad.dimetior.com/login"),
};

const shiftText = "Federico P.\nDRIVER\nDATA:\nPresente no route (HPI7) 06:25 - 15:15";
results.shown_date_wins = app
  .extractCandidateStats(fakeDoc(shiftText, ["22/10/2026"]), "https://geoinroad.dimetior.com/driver?date=2026-08-04")
  .rows.map((row) => row.date);
results.unverified_date_rows = app
  .extractCandidateStats(fakeDoc(shiftText), "https://geoinroad.dimetior.com/driver?date=2026-08-04")
  .rows.length;
results.current_page_rows = app
  .extractCandidateStats(fakeDoc(shiftText, ["mer 22 ott 2026"]), "https://geoinroad.dimetior.com/driver")
  .rows.map((row) => row.date);

const map = {};
const itemsByDay = new Map([
  // Id inventati (90, 60): quelli veri sono nella tabella fissa e non
  // passano dall'apprendimento.
  ["2026-10-20", { day: "2026-10-20", present: false, type_id: 3, activity_id: 90 }],
  ["2026-10-24", { day: "2026-10-24", present: false, type_id: 2, activity_id: 60 }],
]);
results.learned = t.learnDayTypes(
  map,
  [{ rows: [
    { date: "2026-10-20", work_marker: "FA", status: "Ferie e ROL", source: "dom/calendar-default" },
    { date: "2026-10-24", work_marker: "W", status: "Presente no route", source: "dom/calendar-default" },
  ] }],
  itemsByDay
);
results.map_keys = Object.keys(map);
const api = t.apiCalendarRows(
  [
    { day: "2026-08-10", present: false, type_id: 3, activity_id: 90 },
    { day: "2026-08-11", present: false, type_id: 3, activity_id: 70 },
    { day: "2026-08-12", present: true, type_id: 1, activity_id: 1, start_time: "06:25", end_time: "15:15" },
    { day: "2026-10-25", present: false, type_id: 2, activity_id: 60 },
  ],
  map,
  {}
);
results.api_rows = api.rows.map((row) => [row.date, row.work_marker, row.value, row.source]);

// Tabella fissa con giornate vere (numeri presi dallo storico reale).
const real = t.apiCalendarRows(
  [
    { day: "2026-08-17", present: false, type_id: 3, activity_id: 7, start_time: null, end_time: null },
    { day: "2026-08-15", present: false, type_id: 11, activity_id: 27 },
    { day: "2026-08-13", present: true, type_id: 1, activity_id: 1, start_time: "06:25", end_time: "15:40" },
    { day: "2026-08-14", present: true, type_id: 1, activity_id: 1 },
    { day: "2026-08-18", present: true, type_id: 1, activity_id: 2, start_time: "07:00", end_time: "15:00" },
    { day: "2026-08-19", present: true, type_id: 5, activity_id: 11 },
    { day: "2026-09-18", present: true, type_id: 46, activity_id: 9, start_time: "06:25", end_time: "14:55" },
    { day: "2026-09-20", present: true, type_id: 46, activity_id: 9 },
    { day: "2025-05-06", present: false, type_id: 10, activity_id: 26, start_time: "10:00", end_time: "12:00" },
    { day: "2025-03-20", present: false, type_id: 7, activity_id: 14, start_time: "06:25", end_time: "12:55" },
    { day: "2025-03-21", present: false, type_id: 4, activity_id: 8 },
    { day: "2022-09-15", present: false, type_id: 6, activity_id: 5, start_time: "08:00", end_time: "16:30" },
    { day: "2022-05-02", present: false, type_id: 45, activity_id: 29 },
    { day: "2025-07-05", present: false, type_id: 9, activity_id: 31 },
    { day: "2025-07-06", present: false, type_id: 2, activity_id: 12, start_time: "08:00", end_time: "16:00" },
  ],
  {},
  {}
);
results.table_rows = Object.fromEntries(
  real.rows.map((row) => [row.date, [row.work_marker, row.value, row.day_type_via]])
);

const merged = app.mergeStatsPayloads(
  [
    { debug: {}, rows: [{ date: "2026-10-20", label: "MAR 20 Ferie e ROL (HPI7)", value: "8.00", source: "dom/calendar-default" }] },
    { debug: {}, rows: [{ date: "2026-10-20", label: "Ferie e ROL", value: "8.00", source: "geoinroad_api/employees/driver_calendar-default" }] },
  ],
  []
);
results.default_rows_per_day = merged.rows.filter((row) => row.date === "2026-10-20").length;

// Storico: un mese passato solo dalle API, senza calendario renderizzato
// (nel finto browser non si possono aprire iframe: se lo script ci
// provasse, il mese tornerebbe senza sync_range).
const emitted = [];
context.console.log = (line) => emitted.push(String(line));
const requested = [];
storage.set("geoinroad_employee", JSON.stringify({ id: 42 }));
window.$nuxt = {
  $axios: {
    async $get(url) {
      requested.push(url);
      if (url.includes("driver_calendar")) {
        return {
          employee_calendars: [
            { day: "2026-09-01", present: true, type_id: 1, activity_id: 1, start_time: "06:00", end_time: "14:30" },
            { day: "2026-09-02", present: false, type_id: 3, activity_id: 9 },
          ],
        };
      }
      return { routes: [] };
    },
  },
};

(async () => {
  await app.collectStats({
    background: true,
    history: true,
    from: "2026-09-01",
    to: "2026-09-30",
    month: "2026-09",
  });
  const stats = emitted
    .filter((line) => line.startsWith("GEOINROAD_APP::STATS::"))
    .map((line) => JSON.parse(line.slice("GEOINROAD_APP::STATS::".length)));
  const last = stats[stats.length - 1] || {};
  results.history = {
    payload_count: stats.length,
    sync_range: last.sync_range || null,
    history_month: (last.debug || {}).history_month || "",
    background: !!(last.debug || {}).background_sync,
    row_dates: Array.from(new Set((last.rows || []).map((row) => row.date))).sort(),
    calendar_calls: requested.filter((url) => url.includes("driver_calendar")).length,
    route_calls: requested.filter((url) => url.includes("planner/route")).length,
  };

  // Portale aggiornato: niente window.$nuxt. L'app chiama gli stessi
  // indirizzi da sola.
  delete window.$nuxt;
  const calendarBody = {
    employee_calendars: [
      { day: "2026-08-17", present: false, type_id: 3, activity_id: 7, start_time: null, end_time: null },
      { day: "2026-08-13", present: true, type_id: 1, activity_id: 1, start_time: "06:25", end_time: "15:40" },
    ],
  };
  function fakeFetch(requiredAuth, calls) {
    return async (url, init) => {
      const auth = ((init && init.headers) || {}).Authorization || "";
      calls.push({ url: String(url), auth, credentials: (init || {}).credentials || "" });
      if (requiredAuth && auth !== requiredAuth) {
        return { ok: false, status: 401, json: async () => ({}) };
      }
      return {
        ok: true,
        status: 200,
        json: async () => (String(url).includes("driver_calendar") ? calendarBody : { routes: [] }),
      };
    };
  }
  async function lastPayloadOf(options) {
    const before = emitted.length;
    await app.collectStats(options);
    const lines = emitted.slice(before).filter((line) => line.startsWith("GEOINROAD_APP::STATS::"));
    return JSON.parse(lines[lines.length - 1].slice("GEOINROAD_APP::STATS::".length));
  }
  const augustOptions = { background: true, history: true, from: "2026-08-01", to: "2026-08-31", month: "2026-08" };

  // 1. Basta la sessione (cookie).
  const cookieCalls = [];
  window.fetch = fakeFetch("", cookieCalls);
  t.installAuthSniffer();
  const viaCookie = await lastPayloadOf(augustOptions);
  results.direct_cookie = {
    sync_range: viaCookie.sync_range || null,
    via: viaCookie.debug.api_via,
    rows: viaCookie.rows.filter((row) => row.date === "2026-08-17").map((row) => [row.work_marker, row.value]),
    relative_urls: cookieCalls.every((call) => call.url.startsWith("/geoinroad_api/")),
    credentials: Array.from(new Set(cookieCalls.map((call) => call.credentials))),
  };

  // 2. Il portale vuole la chiave: quella vista nelle sue richieste e'
  //    vecchia, vale quella salvata. Numero dipendente dalle richieste.
  storage.delete("geoinroad_employee");
  storage.set("auth._token.local", "Bearer s3cr3tT0k");
  const tokenCalls = [];
  window.fetch = fakeFetch("Bearer s3cr3tT0k", tokenCalls);
  t.installAuthSniffer();
  await window.fetch("/geoinroad_api/planner/route?day=2026-09-01&employee=2460", {
    headers: { Authorization: "Bearer vecchia" },
  });
  const viaToken = await lastPayloadOf(augustOptions);
  results.direct_token = {
    sync_range: viaToken.sync_range || null,
    via: viaToken.debug.api_via,
    employee: t.portalAuth.employee,
    employee_in_urls: tokenCalls.filter((call) => call.url.includes("driver_calendar")).every((call) => call.url.includes("employee=2460")),
    key_names: JSON.stringify(viaToken).includes("auth._token.local"),
    secret_leaked: JSON.stringify(viaToken).includes("s3cr3tT0k"),
  };

  // Un mese di storico alla volta: la seconda richiesta, mentre la prima
  // e' in corso, non parte.
  window.fetch = fakeFetch("", []);
  t.installAuthSniffer();
  const beforeBusy = emitted.length;
  const first = app.collectStats({ ...augustOptions, month: "2026-08" });
  const busyDuring = app.historyBusy();
  await app.collectStats({ ...augustOptions, month: "2026-07", from: "2026-07-01", to: "2026-07-31" });
  await first;
  const months = emitted
    .slice(beforeBusy)
    .filter((line) => line.startsWith("GEOINROAD_APP::STATS::"))
    .map((line) => JSON.parse(line.slice("GEOINROAD_APP::STATS::".length)).debug.history_month);
  results.history_busy = { busy_during: busyDuring, busy_after: app.historyBusy(), months };

  // rc2: il segno "occupato" resiste a una nuova iniezione dello script.
  window.fetch = fakeFetch("", []);
  const running = app.collectStats({ ...augustOptions, month: "2026-08" });
  vm.runInContext(source, context);
  const reinjected = window.GeoinroadApp;
  results.history_busy_reinjected = reinjected.historyBusy();
  await running;
  results.history_busy_reinjected_after = reinjected.historyBusy();

  // rc2: una richiesta che non risponde mai scade.
  let expired = "";
  try {
    await t.withTimeout(new Promise(() => {}), 20);
  } catch (error) {
    expired = String(error);
  }
  results.request_timeout = expired;
  results.request_ok_in_time = await t.withTimeout(Promise.resolve("ok"), 20);

  process.stdout.write(JSON.stringify(results));
})();
