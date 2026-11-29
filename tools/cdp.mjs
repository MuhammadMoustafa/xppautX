/* The headless browser driver of tools/web2check.mjs (the browser check
   of web2): find a Chrome, Chromium or Edge, start it with the
   DevTools protocol on, talk to it over Node's WebSocket (Node 22 or later,
   no npm packages), and start xppautX in browser mode. */
import {spawn, spawnSync} from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';

const win = process.platform === 'win32';

export function findBrowser(explicit) {
  if (explicit) return explicit;
  if (process.env.CHROME) return process.env.CHROME;
  const candidates = win
    ? ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
      'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Microsoft/Edge/Application/msedge.exe']
    : process.platform === 'darwin'
      ? ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Chromium.app/Contents/MacOS/Chromium']
      : ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge'];
  for (const c of candidates) {
    if (path.isAbsolute(c) ? fs.existsSync(c) : spawnSync('which', [c]).status === 0) return c;
  }
  return null;
}

const STDERR_KEPT = 4000; /* bytes of the browser's stderr a failure shows */

/* ---- the DevTools protocol ------------------------------------------------ */

const NOTES_KEPT = 30; /* page events a failure shows: a reload's whole story, not the whole run's */

export class Cdp {
  constructor(url) {
    this.ws = new WebSocket(url);
    this.id = 0;
    this.pending = new Map();
    this.notes = [];
    /* the browser's downloads, from Browser.downloadWillBegin and downloadProgress (startBrowser asks for them): one record each, in the
       order they began, so a check waits for Chrome's own end of a file (state completed or canceled), never for a guessed time */
    this.downloads = [];
    /* why the connection closed, once it has: a send after it fails at once, since a
       closed WebSocket drops what is sent without a word and its answer would never come
       (W168: a browser that died left every call pending, and Node exited 0, a pass) */
    this.closed = null;
    this.ws.onclose = () => {
      this.closed = `the DevTools connection closed${this.browserState ? ` (browser: ${this.browserState()})` : ''}`;
      for (const [, p] of this.pending) p.reject(new Error(`${p.method}: ${this.closed}`));
      this.pending.clear();
      if (this.openFailed) this.openFailed(new Error(this.closed));
    };
    this.ws.onmessage = m => {
      const d = JSON.parse(m.data);
      if (d.method) { this.note(d); this.noteDownload(d); }
      if (d.method && this.onEvent) this.onEvent(d);
      const p = d.id && this.pending.get(d.id);
      if (!p) return;
      this.pending.delete(d.id);
      d.error ? p.reject(new Error(`${p.method}: ${JSON.stringify(d.error)}`)) : p.resolve(d.result);
    };
  }
  open() {
    return new Promise((resolve, reject) => {
      this.ws.onopen = resolve;
      this.ws.onerror = reject;
      this.openFailed = reject; /* closed before it opened */
    });
  }
  /* what the page did, for a failure to name itself (W158): the last
     navigations, console errors, exceptions, the log's errors (a failed
     load among them) and a crashed renderer, oldest first, NOTES_KEPT of them */
  note(d) {
    const p = d.params;
    let text = null;
    switch (d.method) {
      case 'Page.frameNavigated': if (!p.frame.parentId) text = `navigated to ${p.frame.url}`; break;
      case 'Runtime.exceptionThrown': text = `exception: ${p.exceptionDetails.exception?.description || p.exceptionDetails.text}`; break;
      case 'Runtime.consoleAPICalled':
        if (p.type === 'error' || p.type === 'warning') text = `console.${p.type}: ${p.args.map(a => a.value ?? a.description).join(' ')}`;
        break;
      case 'Log.entryAdded': if (p.entry.level === 'error') text = `log: ${p.entry.text} ${p.entry.url || ''}`; break;
      case 'Inspector.targetCrashed': text = 'the renderer crashed'; break;
      default: break;
    }
    if (text === null) return;
    this.notes.push(text);
    if (this.notes.length > NOTES_KEPT) this.notes.shift();
  }
  noteDownload(d) {
    const p = d.params;
    if (d.method === 'Browser.downloadWillBegin') this.downloads.push({guid: p.guid, name: p.suggestedFilename, state: 'inProgress'});
    else if (d.method === 'Browser.downloadProgress') {
      const rec = this.downloads.find(r => r.guid === p.guid);
      if (rec) { rec.state = p.state; rec.reason = p.reason; rec.filePath = p.filePath; }
    }
  }
  /* wait for the download of `name` that began after `since` (a downloads.length taken before what starts it) to end: its file's bytes, or
     null with the reason printed when Chrome canceled it or `ms` (a safety ceiling, never a result) passed. Chrome's events are the
     signal; where they never came, the final file's appearing is (Chrome writes NAME.crdownload and renames it at the end) */
  async waitDownload(file, since, ms = 30000 * Number(process.env.XPP_CHECK_SLOW || 1)) {
    const name = path.basename(file);
    let seen = false;
    const bytes = await waitFor(() => {
      const rec = this.downloads.slice(since).find(r => r.name === name);
      if (rec) seen = true;
      if (rec?.state === 'canceled') return {canceled: rec.reason || 'no reason given'};
      if (rec && rec.state !== 'completed') return null;
      const at = rec?.filePath || file; /* Chrome's own saved path where it says (a name taken becomes "name (1).ext") */
      return fs.existsSync(at) && fs.statSync(at).size > 0 && fs.readFileSync(at);
    }, ms);
    if (bytes?.canceled) console.log(`  (download of ${name} canceled: ${bytes.canceled})`);
    else if (!bytes) console.log(`  (download of ${name} did not end in ${ms / 1000} s: ${seen ? 'Chrome began it' : 'Chrome never began it'}; ${fs.existsSync(path.dirname(file)) ? fs.readdirSync(path.dirname(file)).join(', ') : 'no folder'})`);
    return bytes?.canceled ? null : bytes;
  }
  /* what the page holds right now, and what it did before: for an error */
  async report() {
    let now;
    let deadline;
    try {
      const r = await Promise.race([
        this.send('Runtime.evaluate', {expression: `JSON.stringify({url: location.href, state: document.readyState,
          title: document.title, app: !!document.getElementById('app') && document.getElementById('app').childElementCount,
          text: (document.body ? document.body.innerText : '').slice(0, 200)})`, returnByValue: true}),
        new Promise(resolve => { deadline = setTimeout(() => resolve(null), REPORT_TIMEOUT_MS); })]);
      now = r && r.result ? r.result.value : 'the page did not answer within 3 s';
    } catch (e) {
      now = `the page could not be asked: ${e.message}`;
    } finally {
      clearTimeout(deadline);
    }
    return `page now: ${now}\n  page before: ${this.notes.length ? this.notes.join('\n    ') : '(nothing recorded)'}` +
      (this.browserState ? `\n  browser: ${this.browserState()}` : '');
  }
  send(method, params = {}) {
    if (this.closed) return Promise.reject(new Error(`${method}: ${this.closed}`));
    const id = ++this.id;
    this.ws.send(JSON.stringify({id, method, params}));
    return new Promise((resolve, reject) => this.pending.set(id, {resolve, reject, method}));
  }
  async eval(expression) {
    const r = await this.send('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
    if (r.exceptionDetails) {
      const what = r.exceptionDetails.exception?.description || r.exceptionDetails.text;
      /* the page's own error is its code's; a missing __xpp is the app never having loaded: say what did load */
      throw new Error(`page: ${what}${/__xpp is not defined/.test(what) ? `\n  ${await this.report()}` : ''}`);
    }
    return r.result.value;
  }
}

export const sleep = ms => new Promise(r => setTimeout(r, ms));
const REPORT_TIMEOUT_MS = 3000; /* diagnostics must also work when the renderer is wedged */
const WAIT_TIMEOUT_MS = 15000; /* safety ceiling for external processes and files, not a speed assertion */
const POLL_MS = 40; /* yield between observations of a condition without an event API */
const EXIT_TIMEOUT_MS = 5000; /* safety ceiling for a stopped child to release its files */
const DEVTOOLS_FETCH_TIMEOUT_MS = 1000; /* a hung local DevTools endpoint must not defeat waitFor's deadline */

/* null until the endpoint answers: a browser still starting refuses or stalls the
   request, which waitFor then asks again (macos-ui's Chrome, 2026-10-03) */
async function devtoolsPage(port, accepts) {
  return (await devtoolsPages(port))?.find(t => !accepts || accepts(t));
}

/* every page the browser has open (a window.open's too), null until the endpoint answers */
export async function devtoolsPages(port) {
  try {
    const list = await (await fetch(`http://127.0.0.1:${port}/json/list`,
      {signal: AbortSignal.timeout(DEVTOOLS_FETCH_TIMEOUT_MS)})).json();
    return list.filter(t => t.type === 'page');
  } catch {
    return null;
  }
}

/* a page the browser opened by itself (the page's window.open) whose target `accepts`, connected; null when none shows up */
export async function popupPage(port, accepts) {
  const page = await waitFor(() => devtoolsPage(port, accepts));
  return page ? connectPage(page) : null;
}

async function connectPage(page) {
  const cdp = new Cdp(page.webSocketDebuggerUrl);
  await cdp.open();
  /* not every build has every domain (W13c dropped this catch; restored) */
  for (const domain of ['Page', 'Runtime', 'Log', 'Inspector']) await cdp.send(`${domain}.enable`).catch(() => undefined);
  return cdp;
}

export async function waitFor(read, timeoutMs = WAIT_TIMEOUT_MS) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const value = await read();
    if (value) return value;
    if (Date.now() >= deadline) return null;
    await sleep(POLL_MS);
  }
}

/* The one wait for a page of the app to be up (GitHub #881): the page's script
   has run (window.__xpp exists), it has its hello, `ready` (a condition on `s`,
   the store's state) holds, and the caller's mark on the old page is gone. Until
   then the condition is "not yet", never an error: the page may have no script
   yet, and an evaluation can fail while a document is replaced. A page whose
   script never runs (a request that failed) is only the ceiling's timeout. */
export async function waitForAppPage(cdp, what, ready = 'true', timeoutMs = WAIT_TIMEOUT_MS) {
  const up = await waitFor(() => cdp.eval(`(() => { try { const s = window.__xpp?.state();
    return !window.__left && !!s?.hello && !!(${ready}); } catch { return false; } })()`).catch(() => false), timeoutMs);
  if (!up) throw new Error(`${what} did not load within ${timeoutMs / 1000} s (its app never mounted); ${tcpSummary()}`);
}

/* The machine's TCP table as counts by state, for a failure to name itself (W801: a page's app.js failed with ERR_NO_BUFFER_SPACE in CI, and
   whether the table was full could not be told afterwards: a local full run peaks near 1000 sockets in TIME_WAIT, the table's limit 16384). */
const TCP_STATES = new Set(['ESTABLISHED', 'TIME_WAIT', 'CLOSE_WAIT', 'FIN_WAIT_1', 'FIN_WAIT_2', 'SYN_SENT', 'SYN_RECEIVED', 'SYN_RCVD', 'LAST_ACK', 'LISTENING', 'LISTEN', 'CLOSING']);
function tcpSummary() {
  const args = win ? ['-ano', '-p', 'tcp'] : process.platform === 'darwin' ? ['-an', '-p', 'tcp'] : ['-an'];
  const r = spawnSync('netstat', args, {encoding: 'utf8', maxBuffer: 1 << 24, timeout: REPORT_TIMEOUT_MS});
  if (r.error || r.status !== 0) return 'no TCP table (netstat failed)';
  const counts = new Map();
  for (const line of r.stdout.split('\n')) {
    const state = line.trim().split(/\s+/).find(w => TCP_STATES.has(w));
    if (state) counts.set(state, (counts.get(state) || 0) + 1);
  }
  return `TCP sockets by state: ${[...counts].map(([k, v]) => `${k} ${v}`).join(', ') || 'none'}`;
}

/* Page.navigate returns before the old document is gone: a wait right after it
   can be met by the old page, and the next read then hits the new one while it
   loads (GitHub #210). The old page is marked and the new one waited for (the
   page has its hello); `ready` is a further condition on the new page. */
export async function navigatePage(cdp, url, ready = 'true', timeoutMs = WAIT_TIMEOUT_MS) {
  await cdp.eval('window.__left = true').catch(() => undefined);
  await cdp.send('Page.navigate', {url});
  await waitForAppPage(cdp, `the page at ${url}`, ready, timeoutMs);
}

/* AGENTS.md "Checks that can be trusted": a check that failed and passed on a
   rerun is reported FLAKY, never silently passed (web2check's rule for its
   sections, W40). The unit here is the whole script (`attempt`, which starts and
   stops its own browser and servers): it has no per-check records to match up.
   Fails twice: the second error is thrown. Exit code 0 for FLAKY, as web2check. */
export async function runWithRerun(name, attempt) {
  try {
    await attempt();
  } catch (first) {
    console.log(`${name}: failed (${first.message || first}); rerunning once`);
    await attempt();
    console.log(`FLAKY ${name}  ${first.message || first}`);
    console.log(`${name}: 1 FLAKY (passed only after a rerun)`);
  }
}

/* Draw and frame timing (W58: the program itself carries no code that
   exists only to measure or slow it -- performance is for CI). Injected
   into every document the page navigates to (Page.addScriptToEvaluateOnNewDocument
   runs before any of the page's own scripts), so it needs no cooperation
   from web2/src: a PerformanceObserver for long tasks (the Long Tasks API,
   read back through Runtime.evaluate), and the timestamps of every
   animation frame, whose gaps stand in for how long each frame's drawing
   took (a frame slowed by a synchronous draw shows up as a wider gap
   before the next one). window.__xppPerf is this script's own global,
   never read by the app. */
const PERF_SCRIPT = `(() => {
  const KEEP = 2000;
  window.__xppPerf = {longTasks: [], frames: []};
  try {
    new PerformanceObserver(list => {
      for (const e of list.getEntries()) {
        window.__xppPerf.longTasks.push({start: e.startTime, duration: e.duration});
        if (window.__xppPerf.longTasks.length > KEEP) window.__xppPerf.longTasks.shift();
      }
    }).observe({type: 'longtask', buffered: true});
  } catch (e) { /* no Long Tasks API */ }
  function raf(t) {
    window.__xppPerf.frames.push(t);
    if (window.__xppPerf.frames.length > KEEP) window.__xppPerf.frames.shift();
    requestAnimationFrame(raf);
  }
  requestAnimationFrame(raf);
})();`;

/** installs PERF_SCRIPT for every document this tab navigates to from now
    on; call once, right after Page.enable, before the first Page.navigate */
export async function installPerfObserver(cdp) {
  /* The page asks "Leave site?" before a reload and tells the core it is
     leaving (W108, browser mode): a check must not hang on the prompt, nor
     let the core's 2 s exit race a slow reload, so the page's beforeunload
     listener is stopped before it runs (an accepted prompt would delay the
     reload under the check's first evaluation) and the beacon is a no-op. */
  cdp.onEvent = d => {
    if (d.method === 'Page.javascriptDialogOpening')
      cdp.send('Page.handleJavaScriptDialog', {accept: true}).catch(() => undefined);
  };
  await cdp.send('Page.addScriptToEvaluateOnNewDocument',
    {source: "window.__xppCheckRendering = true; navigator.sendBeacon = () => true; "
      + "window.addEventListener('beforeunload', e => e.stopImmediatePropagation(), true);"});
  return cdp.send('Page.addScriptToEvaluateOnNewDocument', {source: PERF_SCRIPT});
}

/* Wait for a process to exit (W105). Resolves when process.exitCode is not null. */
export async function waitForExit(proc, timeoutMs = EXIT_TIMEOUT_MS) {
  return new Promise(resolve => {
    if (proc.exitCode !== null || proc.signalCode !== null) { resolve(true); return; }
    const done = () => { proc.off('exit', done); clearTimeout(timer); resolve(true); };
    proc.on('exit', done);
    const timer = setTimeout(() => { proc.off('exit', done); resolve(false); }, timeoutMs);
  });
}

/* ---- what a run starts (W891) ---------------------------------------------
   Every process a check starts (Chrome, xppautX in browser mode) is spawned as the leader of its
   own process group (its tree on Windows, by taskkill) and recorded in this run's record file,
   build's sibling in the temp folder: xppweb2-run-<pid>.json, with the run's profile. Every exit
   of the run stops them and removes the profile through cleanupRun(): the end of a check, an
   exception, process.exit, SIGINT, SIGTERM, SIGHUP. A SIGKILL of this process cannot be caught;
   the next run's cleanStaleRuns() stops what a dead run left, by its record. */
const SIGNALS = ['SIGINT', 'SIGTERM', 'SIGHUP'];
const runRecord = path.join(os.tmpdir(), `xppweb2-run-${process.pid}.json`);
const owned = []; /* {proc, name, marker}: the processes this run started and has not stopped */
let runProfile = null; /* the Chrome profile folder this run made */
let recording = false; /* the record file exists: saveRecord() keeps it current */
let hooked = false;

function alive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

/* a process that is still the program a record names (the PID may have been reused): on Windows its image
   name in tasklist; elsewhere its command line must hold the marker (the browser's own profile argument, or
   xppautX's name, which Chrome's launcher path does not always show) */
function isProgram(pid, name, marker) {
  if (win) {
    const r = spawnSync('tasklist', ['/FI', `PID eq ${pid}`, '/FO', 'CSV', '/NH'], {encoding: 'utf8'});
    return r.status === 0 && r.stdout.toLowerCase().includes(name.toLowerCase());
  }
  const r = spawnSync('ps', ['-o', 'args=', '-p', String(pid)], {encoding: 'utf8'});
  return r.status === 0 && r.stdout.includes(marker);
}

/* kills a process group by its leader's PID (a tree by taskkill on Windows); an exited group is no error */
function killGroup(pid) {
  if (win) { spawnSync('taskkill', ['/T', '/F', '/PID', String(pid)], {stdio: 'ignore'}); return; }
  try { process.kill(-pid, 'SIGKILL'); } catch (e) { /* the group is gone */ }
}

function saveRecord() {
  if (!recording) return;
  fs.writeFileSync(runRecord, JSON.stringify({owner: process.pid, profile: runProfile,
    groups: owned.map(o => ({pid: o.proc.pid, name: o.name, marker: o.marker}))}) + '\n');
}

function hookExit() {
  if (hooked) return;
  hooked = true;
  process.on('exit', () => cleanupRun());
  for (const sig of SIGNALS) {
    process.on(sig, () => {
      cleanupRun();
      for (const s of SIGNALS) process.removeAllListeners(s);
      process.kill(process.pid, sig); /* the default action again, so the exit status says the signal */
    });
  }
}

function trackRun(proc, name, marker = name) {
  hookExit();
  owned.push({proc, name, marker});
  recording = true;
  saveRecord();
}

/* stops one process this run started, and its group, and forgets it */
function stopProcess(proc) {
  const i = owned.findIndex(o => o.proc === proc);
  if (i >= 0) owned.splice(i, 1);
  killGroup(proc.pid);
  saveRecord();
}

/* The one cleanup of a run: every process it started (and its group) is stopped, its profile is
   removed, and its record goes once the profile is gone. Sync and idempotent: every exit path
   calls it; returns false while the profile is still locked (Windows), so the caller retries. */
export function cleanupRun() {
  for (const o of owned.splice(0)) killGroup(o.proc.pid);
  let gone = true;
  if (runProfile) {
    try { fs.rmSync(runProfile, {recursive: true, force: true, maxRetries: 5}); runProfile = null; }
    catch (e) { gone = false; }
  }
  if (!gone) { saveRecord(); return false; }
  recording = false;
  try { fs.rmSync(runRecord, {force: true}); } catch (e) { /* best effort */ }
  return true;
}

function isOwnProfile(p, tmp) {
  return typeof p === 'string' && path.dirname(p) === tmp && path.basename(p).startsWith('xppweb2-profile-');
}

/* Stops what a dead run left (W891, the way W142 clears its download folders): a record whose
   owner PID is not running has its processes stopped (each verified as the program it recorded)
   and its profile removed. A profile with no record and an hour old goes too (W105). */
export function cleanStaleRuns() {
  const tmp = os.tmpdir();
  let names = [];
  try { names = fs.readdirSync(tmp); } catch (e) { return; } /* tmpdir may not be readable */
  for (const name of names) {
    const m = /^xppweb2-run-(\d+)\.json$/.exec(name);
    if (!m || Number(m[1]) === process.pid || alive(Number(m[1]))) continue;
    const file = path.join(tmp, name);
    let rec = {};
    try { rec = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { /* unreadable: nothing recorded to stop */ }
    for (const g of Array.isArray(rec.groups) ? rec.groups : []) {
      if (Number.isInteger(g.pid) && g.pid > 0 && typeof g.name === 'string' && typeof g.marker === 'string'
        && isProgram(g.pid, g.name, g.marker)) killGroup(g.pid);
    }
    let gone = true;
    if (isOwnProfile(rec.profile, tmp)) {
      try { fs.rmSync(rec.profile, {recursive: true, force: true, maxRetries: 5}); } catch (e) { gone = false; }
    }
    if (gone) { try { fs.rmSync(file, {force: true}); } catch (e) { /* best effort */ } }
  }
  const oneHourMs = 60 * 60 * 1000;
  for (const name of names) {
    if (!name.startsWith('xppweb2-profile-')) continue;
    const full = path.join(tmp, name);
    try {
      const st = fs.statSync(full);
      if (st.isDirectory() && Date.now() - st.mtimeMs > oneHourMs) fs.rmSync(full, {recursive: true, force: true});
    } catch (e) { /* in use or already removed */ }
  }
}

/* Set up downloads folder for this run: build/web2check-downloads/<pid>.
   Removes stale sibling folders whose pid is not running. */
function setupDownloadsFolder() {
  const base = path.join(process.cwd(), 'build', 'web2check-downloads');
  if (!fs.existsSync(base)) fs.mkdirSync(base, {recursive: true});

  /* Remove stale folders (pids not running) */
  const entries = fs.readdirSync(base, {withFileTypes: true});
  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    const pid = Number(entry.name);
    if (!Number.isNaN(pid) && !alive(pid)) {
      /* process does not exist, remove the folder */
      try {
        fs.rmSync(path.join(base, entry.name), {recursive: true, force: true, maxRetries: 5});
      } catch (rmErr) {
        /* best effort, ignore if removal fails */
      }
    }
  }

  /* Create folder for this run */
  const downloads = path.join(base, String(process.pid));
  fs.mkdirSync(downloads, {recursive: true});
  return downloads;
}

export async function startBrowser(browser, profile) {
  cleanStaleRuns();
  const downloads = setupDownloadsFolder();
  runProfile = profile;

  const proc = spawn(browser, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
    '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--hide-scrollbars', '--mute-audio',
    '--force-device-scale-factor=1', '--font-render-hinting=none', '--disable-lcd-text',
    /* a headless window is never in front: without these Chrome throttles its timers and animation frames
       (macOS treats it as occluded), and the chart draws frames behind the page's state (W20) */
    '--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
    /* inside another sandbox (a Codex agent's), Chrome's own cannot start its GPU and renderer
       processes (access denied) and Chrome exits: the outer one confines it instead (W168) */
    ...(process.env.XPP_CHECK_NO_BROWSER_SANDBOX === '1' ? ['--no-sandbox'] : []),
    'about:blank'],
  {stdio: ['ignore', 'ignore', 'pipe'], detached: !win});
  trackRun(proc, path.basename(browser), `--user-data-dir=${profile}`);
  /* the browser's stderr for its whole life (the tail: STDERR_KEPT bytes) and how it ended: a
     failure names the exit code or signal and what Chrome said (W158) */
  let text = '', ended = null;
  const state = () => (ended ? `exited (${ended})` : `running, pid ${proc.pid}`) + `; stderr:\n${text.slice(-STDERR_KEPT) || '(empty)'}`;
  proc.stderr.on('data', d => { text += d; });
  proc.on('exit', (code, signal) => { ended = signal ? `signal ${signal}` : `code ${code}`; });
  const startMs = 30000 * Number(process.env.XPP_CHECK_SLOW || 1); /* a safety timeout, never a pass/fail budget (W58) */
  const wsUrl = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`browser ${browser} did not start (no DevTools address in ${startMs / 1000} s): ${state()}`)), startMs);
    const look = () => {
      const m = /DevTools listening on (ws:\/\/\S+)/.exec(text);
      if (m) { clearTimeout(timer); resolve(m[1]); }
    };
    proc.stderr.on('data', look);
    proc.on('exit', () => { clearTimeout(timer); reject(new Error(`browser ${browser} exited before it started: ${state()}`)); });
    proc.on('error', e => { clearTimeout(timer); reject(new Error(`browser ${browser} could not be run: ${e.message}`)); });
  }).catch(e => { stopProcess(proc); throw e; });
  const port = new URL(wsUrl).port;
  const page = await waitFor(() => devtoolsPage(port), startMs);
  if (!page) { stopProcess(proc); throw new Error(`browser ${browser} has no page: ${state()}`); }
  const cdp = await connectPage(page);
  cdp.browserState = state;
  /* the events Cdp.report() tells a failure with; not Network, which would send every SSE
     message of the page over this socket (a failed load is the Log's error and the
     chrome-error page Cdp.report() shows) */

  /* Set download behavior once at browser start, for all sections */
  await cdp.send('Browser.setDownloadBehavior', {behavior: 'allow', downloadPath: downloads, eventsEnabled: true})
    .catch(() => cdp.send('Page.setDownloadBehavior', {behavior: 'allow', downloadPath: downloads}))
    .catch(() => undefined);

  const cleanup = async () => {
    try {
      fs.rmSync(downloads, {recursive: true, force: true, maxRetries: 5});
    } catch (e) {
      /* best effort, ignore if removal fails */
    }
  };

  return {proc, cdp, port, downloads, waitForExit: () => waitForExit(proc), cleanup};
}

/* The environment of a program under test: its per-user settings folder (the keymap, XPP_CONFIG_DIR) is in
   its own `dir`, so a check that changes a key never touches the real file */
function configEnv(dir) {
  const config = path.join(dir, 'xpp-config');
  /* W622: the page checks for a newer release when it opens; no check reaches the network, so the setting starts off (the
     updates section turns it on, with fetch stubbed); a check that wrote its own settings keeps them (and turns the check off itself) */
  fs.mkdirSync(config, {recursive: true});
  const prefs = path.join(config, 'settings.json');
  if (!fs.existsSync(prefs)) fs.writeFileSync(prefs, '{"version": 4, "updates": {"check_for_updates": false}}\n');
  return {...process.env, XPP_CONFIG_DIR: config};
}

/* xppautX in browser mode (--browser, not its desktop window) in `dir` with `args` (the model and its options);
   resolves with the process and the address it printed */
export function startServer(bin, dir, args) {
  const proc = spawn(bin, ['--browser', '--no-open', '--port', '0', ...args],
    {cwd: dir, stdio: ['ignore', 'pipe', 'pipe'], env: configEnv(dir), detached: !win});
  trackRun(proc, path.basename(bin));
  return new Promise((resolve, reject) => {
    let text = '';
    const look = d => {
      text += d;
      const m = /(http:\/\/127\.0\.0\.1:\d+\/\?t=\w+)/.exec(text);
      if (m) resolve({proc, url: m[1]});
    };
    proc.stdout.on('data', look);
    proc.stderr.on('data', d => { text += d; });
    proc.on('exit', code => reject(new Error(`${bin} exited (${code}):\n${text}`)));
  });
}

/* W13c: own the window process and attach to its WebView2 page, Windows only. */
export async function startWebView2(bin, dir, args) {
  if (!win) throw new Error('--webview2 requires Windows');
  const port = await new Promise((resolve, reject) => {
    const listener = net.createServer();
    listener.on('error', reject);
    listener.listen(0, '127.0.0.1', () => {
      const assigned = listener.address().port;
      listener.close(() => resolve(assigned));
    });
  });
  const proc = spawn(bin, [...args, '--port', '0'], {cwd: dir, stdio: ['ignore', 'pipe', 'pipe'],
    env: {...configEnv(dir), WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${port}`}});
  trackRun(proc, path.basename(bin));
  let diagnostic = '';
  proc.stdout.on('data', d => { diagnostic = (diagnostic + d).slice(-STDERR_KEPT); });
  proc.stderr.on('data', d => { diagnostic = (diagnostic + d).slice(-STDERR_KEPT); });
  let spawnError;
  proc.on('error', e => { spawnError = e; });
  try {
    const page = await waitFor(async () => {
      if (spawnError) throw spawnError;
      if (proc.exitCode !== null) throw new Error(`WebView2 window exited (${proc.exitCode}): ${diagnostic}`);
      try {
        return await devtoolsPage(port, t => /^http:\/\/127\.0\.0\.1:\d+\/\?t=/.test(t.url));
      } catch { return null; } // DevTools has not started listening yet: wait for the target.
    });
    if (!page) throw new Error(`WebView2 did not expose the xppautX page: ${diagnostic}`);
    const cdp = await connectPage(page);
    return {proc, url: page.url, cdp};
  } catch (e) {
    stopProcess(proc); // only the process this function started
    await waitForExit(proc);
    throw e;
  }
}

/* Ends a startServer() session: {"cmd":"session.quit","save":false} over its own /cmd (as
   File/Quit does), so it removes its autoX scratch folder and exits on its
   own (issue #32 -- a kill leaves the folder behind); a kill is only the
   fallback when quitting does not make it exit in time, or the request
   itself fails (a wedged server). */
export function stopServer(server, timeoutMs = 2000) {
  return new Promise(resolve => {
    if (server.proc.exitCode !== null) { stopProcess(server.proc); resolve(); return; }
    const done = () => { server.proc.off('exit', done); clearTimeout(timer); stopProcess(server.proc); resolve(); };
    server.proc.on('exit', done);
    const timer = setTimeout(() => { if (server.proc.exitCode === null) stopProcess(server.proc); }, timeoutMs);
    try {
      const u = new URL(server.url);
      const req = http.request({host: u.hostname, port: u.port, path: '/cmd' + u.search, method: 'POST',
        headers: {'Content-Type': 'application/json'}}, res => res.resume());
      req.on('error', () => { if (server.proc.exitCode === null) stopProcess(server.proc); });
      req.end(JSON.stringify({cmd: 'session.quit', save: false}));
    } catch {
      if (server.proc.exitCode === null) stopProcess(server.proc);
    }
  });
}
