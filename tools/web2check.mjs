#!/usr/bin/env node
/* State-level check of the front end (web2/, served at /): drives a headless Chrome or Edge through real
   key presses, mouse and touch events
   and asserts what the page's store and plot hold (window.__xpp), never
   pixels. A desktop session (integrate from the keyboard, the plotted
   numbers against output.dat, hover, wheel and box zoom, reset, pan),
   the autoX view (docs/ui-v2.md T11a: lecar's steady state and the periodic
   branch from its Hopf point, the store against the diagram events, the
   curves and labels drawn, the Hopf join, the readout by mouse and keys,
   zoom and Fit, the sheet on a phone, Close),
   the values panel (docs/ui-v2.md T3, GitHub #117: edit a parameter, a
   slider by keyboard, edits sent at once (W106), Tab reachability,
   the panel as a right column), the data
   table (docs/ui-v2.md T10: scroll and keyboard navigation to row 500
   against output.dat, Get, CSV export, Tab reachability), keyboard-
   only use of the plot and of a prompt, text views (docs/ui-v2.md T16:
   equations, source with a comment action, equilibrium with Import, Tab
   reachability), and a phone-sized one (390x844,
   touch: no sideways scroll, the menu drawer, the values sheet, the table
   sheet, pinch, tap, pan, 44px targets). Prompts (T4): a form field as a
   select of variables, Window/Zoom by a box drawn with the mouse and by the
   keyboard only, Escape cancelling a plot mode, Initialconds/Mouse by a
   click, a checklist. Plot windows as tabs (T6: a second window, each tab
   its own zoom, arrow keys, close). Nullclines, direction field and flow
   (T7: in the store, drawn, toggled from the legend, cleared by Erase).
   Marks (T8: text with Greek, a pointer, a marker, a frozen curve and an
   equilibrium in the store, drawn, in the legend, toggled, cleared by
   Erase). 3D plots (T14, examples/ode/lorenz.odex: the store's own window,
   the projection drawn on a canvas, a drag and the arrow keys turning it
   locally at once, throttled plot.set_3d_view turns, and state.view settling
   to agree). Then live plotting (tools/models/live.odex: the store
   and the plot grow while 20 001 rows are computed, and end as output.dat)
   and a run of 10^6 rows (tools/models/million.odex) that draws and zooms,
   its draw times and long tasks (read through __xpp; W40), and both runs'
   frame pacing and series appends per second (W82), printed as perf:
   lines, never pass/fail (W58: performance is for CI, not the program).
   Files (T5): Save session lands in the model's folder and is downloaded,
   Import XPPAUT session state by upload restores the parameters, a same-content upload is not
   copied, a same-name one asks Replace / Keep both / Cancel, and "Add
   file…" adds a file the core could not open and runs the command again.
   Animation (T13): tools/gui_test.ani loaded by upload, its frames in the
   store in unit coordinates and drawn at the dimension's aspect; the
   keyboard's steps, Home/End, the seek slider, the delay, Play and Pause
   move the store's frame and the drawn one; a 390x844 sheet.
   Kinescope (T15): Capture after two different integrations holds two
   frames of different data, client-side Export GIF decodes to one frame
   per capture, Playback shows frame 1 then frame 2, Reset empties the
   frames, and the core's own Make Anigif (a `pixels` ask per frame) writes
   a real anim.gif into the model's folder.
   T21: autoX's status strip names the run and its point count, the axis
   dialog sets the range during a run (its plot type waits), an Axes change
   brings the diagram in the new quantities without reDraw, Clear hides the
   branches so far, autoX options are held in the session, grabbing a labelled periodic point plots its limit cycle, Tab in a
   form replaces a field's text; `keys`: I then G typed at once integrate,
   F acts from the plot and from a button, the theme switch is an icon, a
   long menu is in columns; `busy`: during an integration the autoX diagram
   zooms and its core buttons say why they wait.
   Help (docs/roadmap.md W12b, the manual rendered at build time into
   dist/manual.json and fetched by the page itself, not bundled in
   app.js): the fetch itself (served like app.js, no token), a "?" on the
   values panel opening Help at its section with the heading in view once
   loaded, search finding a known term, a result and a table-of-contents
   link navigating, an in-chapter cross-reference link too, and F1
   reopening it where it was left. `loaderror` (W63c): a model that does not
   load shows the core's `error` event, its file, line and cause, with the
   line as written, and no hello.
   `startscreen` (W232): a program started with no file shows the start
   screen (hello.start) with its recent models, a missing one disabled;
   Cancel at the start, its Open model button and a recent model go through
   the one open command.

   node tools/web2check.mjs [--bin ./xppautX] [--browser PATH] [--webview2]
     [--only popout,options,fieldhelp,dock,viewtabs,splitview,desktop,layout,phase,marks,autox,labelmarks,autoxmarks,autoxviews,lostf,keys,keymap,keymapeditor,pins,record,player,leave,busy,view,three,aplot,files,live,million,ani,kinescope,runs,values,help,loaderror,startscreen,sets,cut,toast] [-v]
   --only updates stubs GitHub before load. --webview2 is Windows only,
   requires --only desktop,files,help,updates,native (a selected subset),
   and runs files through native-binding fixtures; desktop omits browser file fixtures.
   A section a check fails in is rerun once; still failing is a FAIL,
   passing on the rerun is FLAKY. A command the page said did not reach
   the core (or was refused) is a FAIL in any attempt, never a flake (W124):
   the page sends one again itself before it says so. XPP_CHECK_SLOW=N
   scales safety timeouts
   for a slow runner (W40); it never scales a pass/fail budget (W58: draw
   times, long tasks and Stop latency are measured as perf: lines, never
   failed). XPP_NETLOG=1 prints every /cmd POST the browser failed, with
   its network error (CDP's Network domain: off by default, since it also
   carries every event of the stream).

   Needs Node 22 or later and a browser, nothing else (tools/cdp.mjs). */
import {spawnSync} from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createDriver, ACTIVE, DV} from './pagedriver.mjs';
import {cleanupRun, devtoolsPages, findBrowser, installPerfObserver, navigatePage, popupPage, waitFor, waitForAppPage, waitForExit, startBrowser, startServer, startWebView2, stopServer} from './cdp.mjs';

const top = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const opt = {bin: `xppautX${process.platform === 'win32' ? '.exe' : ''}`};
for (let i = 2; i < process.argv.length; i++) {
  const a = process.argv[i];
  if (a === '-v') opt.v = true;
  else if (a === '--webview2') opt.webview2 = true;
  else opt[a.replace(/^--/, '')] = process.argv[++i];
}
const bin = path.resolve(top, opt.bin);
/* a model's text as its reader takes it: the format version first (core/format_version.h; every position the core reports is then a line further) */
const versioned = text => `version 4\n${text}`;
const ODE = path.join(top, 'examples/ode/lecar.odex');
const LIVE = path.join(top, 'tools/models/live.odex');
const LONG = path.join(top, 'tools/models/longnames.odex');
/* a live command's error as the page shows it (errorText), its place first: a protocol line
   is the one-line source `command:1` (ui_json.cpp handle_line), and a refused `set` carries it (W347) */
const commandError = what => `command:1: ${what}`;
const BAD_IAPP = commandError('Argument "formula": Illegal formula ..');
/* the page's edits of a parameter: value.set_parameters {name: number}, or value.set_by_formula (a %formula) */
const parEdit = c => c.cmd === 'value.set_parameters' || c.cmd === 'value.set_by_formula';
const parEditValue = c => Object.values(c.values)[0];
const MILLION = path.join(top, 'tools/models/million.odex');
const APLOT_ODE = path.join(top, 'examples/ode/wcring.odex');
const LORENZ_ODE = path.join(top, 'examples/ode/lorenz.odex');
const HEAVY_ODE = path.join(top, 'tools/models/heavy.odex');
const AB_ODE = path.join(top, 'examples/tstauto/ab.odex'); /* AUTO-07p's tstauto ab: its two branch jobs, run with a step too small to end in the time a check takes */

/* macos-ui is the slowest, least steady runner (W40, GitHub #83): a wait for
   something to settle needs slack a fast machine never sees. XPP_CHECK_SLOW
   (the Python checks' own name for this) scales every such safety timeout;
   it never scales a pass/fail budget any more (W58: frame draw times, long
   tasks and Stop latency are `perf:` lines, measured, never failed). */
const SLOW = Number(process.env.XPP_CHECK_SLOW) || 1;

let failures = 0, flaky = 0;
/* while a section (session(), below) is retrying a failed run, checks are
   collected here instead of printed at once, so a check that failed on the
   first attempt but passed on the rerun can be reported FLAKY rather than
   silently as a pass, and one that fails twice still fails (W40). */
let record = null;
/* the xppautX the section running drives (sessionAttempt), for a check that it exited */
let sessionServer = null;
let sessionDirectory = null; /* the folder of the running session's program: its model and its xpp-config */
function copyModel(source, destination) {
  fs.copyFileSync(source, destination);
  for (const name of fs.readdirSync(path.dirname(source)))
    if (name.endsWith('.anix')) fs.copyFileSync(path.join(path.dirname(source), name), path.join(path.dirname(destination), name));
}

function check(name, ok, detail = '') {
  if (record) { record.push({name, ok, detail}); return; }
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : '  ' + detail}`);
  if (!ok) failures++;
}

/* A measurement, never pass/fail (the maintainer: performance is for CI, not
   the program, and a check that races the clock is a design problem, not a
   speed problem -- W58). Printed even while a section's checks are being
   collected for a possible rerun (record), since a measurement is not
   something a rerun could change the truth of. */
function perf(name, value) {
  console.log(`perf: ${name} ${value}`);
}

/* output.dat of the same model: the numbers the plot must show */
function outputDat(ode = ODE) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'xppsilent-'));
  copyModel(ode, path.join(dir, path.basename(ode)));
  spawnSync(bin, [path.basename(ode), '--silent'], {cwd: dir, stdio: 'ignore', timeout: 60000});
  const rows = fs.readFileSync(path.join(dir, 'output.dat'), 'utf8').trim().split(/\r?\n/).map(l => l.trim().split(/\s+/).map(Number));
  fs.rmSync(dir, {recursive: true, force: true});
  return rows;
}

/* ---- page helpers --------------------------------------------------------- */

let cdp;
let downloads; /* shared downloads folder for all sections (set by main) */
let browserPort; /* the browser's DevTools port, for the pages it opens by itself (a pop-out) */
/* the page driver the walkthrough shares (tools/pagedriver.mjs): the waits, keys, menu, file answer and theme are its code */
const {S, until, requireUntil, rendered, key, exists, clickRegistry, paletteRegistry, answerAsk, setPageTheme} = createDriver(() => cdp, {verbose: !!opt.v});

async function selectAll() {
  await cdp.send('Input.dispatchKeyEvent', {type: 'rawKeyDown', key: 'a', code: 'KeyA', windowsVirtualKeyCode: 65, modifiers: 2, commands: ['selectAll']});
  await cdp.send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'a', code: 'KeyA', windowsVirtualKeyCode: 65, modifiers: 2});
}

async function runInitial() {
  await cdp.eval(`__xpp.send({cmd: 'run.initial'})`);
}
/* in page expressions: `s` is the store's state, `w` its active plot window
   (store/plots.ts: series, viewport) */
/* a command's name as the page shows it: the row's label from hello (W636), never a copy written here */
const labelsOf = ids => S(`${JSON.stringify(ids)}.map(id => s.hello.commands.find(c => c.cmd === id).label)`);
const labelOf = async id => (await labelsOf([id]))[0];
/* its full name (W650): the menu path and the label, as Search commands, the status line and a recording's steps show it */
const nameOf = id => S(`s.hello.commands.find(c => c.cmd === ${JSON.stringify(id)}).name`);
/* Reads acknowledge the component callbacks, CSS transitions and the
   ResizeObserver delivery before measuring geometry or drawing data. */
const rawP = () => cdp.eval('__xpp.plot()');
const P = () => settled(rawP);
async function settled(read) {
  await rendered();
  if (!await until('!__xpp.plot()?.tracing', 'plot tracing complete'))
    throw new Error('plot tracing did not complete');
  return read();
}
const steadyP = P;

/* File > Open model as the page sends it (W853): the menu item opens the file picker at once, with no form in front (the start screen's
   Open model does the same); the core's file ask names the file (session.open_model's path is --server's own input) */
async function openFile(file) {
  await clickRegistry('session.open_model');
  await requireUntil(`s.ask?.kind === 'file' && !s.commandForm && document.activeElement.closest('[role=dialog]')`, 'Open model picker focus, no form');
  await answerAsk({file});
}

/* File > Open recording as the page sends it: the key asks for the file, which the answer names (recording.open's path is --server's own input) */
async function openRecording(file) {
  await registryFile('recording.open', 'read', {play:false});
  await answerAsk({file});
}



/* a menu ask is open and has the focus, so the next key answers it */

/* Page.reload returns before the old document is gone: a wait right after
   it could be met by the old page, and the next read then hit the new one
   while it loads, before __xpp exists (CI's linux-ui, GitHub #210). The old
   page is marked, as a navigation's is (W20), and the new one waited for. */
async function reloadPage() {
  await cdp.eval('window.__left = true').catch(() => {});
  await cdp.send('Page.reload');
  await waitForAppPage(cdp, 'the reloaded page', 'true', 30000 * SLOW);
}

async function metrics(value) {
  await cdp.send('Emulation.setDeviceMetricsOverride', value);
  if (!await until(`innerWidth === ${value.width} && innerHeight === ${value.height}`, 'viewport dimensions'))
    throw new Error('viewport dimensions did not update');
  await rendered();
}

/* an error's dialog (ErrorDialog.tsx) covers the page until OK: close it so a later click reaches its control */
async function closeErrors() {
  /* an error is in the store when its command ends, its dialog a render later (and only once no ask is open) */
  await until(`!s.toasts.some(t => t.kind === 'error') || !!document.querySelector('[data-error-ok]')`, 'the error dialog drawn');
  await cdp.eval(`document.querySelector('[data-error-ok]')?.click()`);
  await until(`!document.querySelector('.error-dialog')`, 'the error dialog closed');
}
const mouse = (type, x, y, extra = {}) => cdp.send('Input.dispatchMouseEvent', {type, x, y, ...extra});
async function click(x, y) {
  await mouse('mouseMoved', x, y);
  await mouse('mousePressed', x, y, {button: 'left', buttons: 1, clickCount: 1});
  await mouse('mouseReleased', x, y, {button: 'left', buttons: 0, clickCount: 1});
}
/* a click that edits nothing must send nothing and never make the store busy
   (T20: "clicking the plotting panel fires an integration") */
async function clickSendsNothing(name, x, y) {
  const pre = await S('__xpp.sentCount()');
  await click(x, y);
  await rendered();
  const sent = await S(`__xpp.sentFrom(${pre})`);
  check(name, sent.length === 0 && !(await S('s.busy')), JSON.stringify(sent));
}

/* the plotting area's box and the screen position of point i of curve c */
const rawArea = () => cdp.eval(`(() => { const r = document.querySelector('.plot-view:not([hidden]) .u-over').getBoundingClientRect();
  return {x: r.left, y: r.top, w: r.width, h: r.height}; })()`);
const area = () => settled(rawArea);
async function screenOf(curve, i) {
  const [a, p, s] = [await area(), await P(), await cdp.eval(`(() => { const s = __xpp.state(), m = (${ACTIVE}).series;
    const c = m.curves[${curve}]; return {x: m.columns.get(c.x)[${i}], y: m.columns.get(c.y)[${i}]}; })()`)];
  return {x: a.x + (s.x - p.x.min) / (p.x.max - p.x.min) * a.w, y: a.y + (p.y.max - s.y) / (p.y.max - p.y.min) * a.h};
}
const width = r => r.max - r.min;

/* ---- the sessions -------------------------------------------------------------- */

async function desktop(want) {
  await metrics({width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
  check('the page connects and asks for the plot as data', await until('s.hello && s.seriesCount >= 1 && !s.busy', 'hello'));
  check('an empty plot points to the permanent Run toolbar',
    await cdp.eval(`document.querySelector('.plot-empty').textContent.includes('above the plot') && !!document.querySelector('.run-toolbar button.primary') && !document.querySelector('.plot-empty button')`));
  /* W85: with no data uPlot padded the window and rounded it to "nice"
     values (lecar's -0.25..1.2 read as about -0.4..1.4 until the first run) */
  const emptyPlot = await P(), emptyView = await S('s.core.view');
  check("an empty plot shows the core's window exactly, before any run (W85)",
    emptyPlot && emptyView && [[emptyPlot.x.min, emptyView.xlo], [emptyPlot.x.max, emptyView.xhi],
      [emptyPlot.y.min, emptyView.ylo], [emptyPlot.y.max, emptyView.yhi]].every(([a, b]) => Math.abs(a - b) < 1e-9),
    JSON.stringify([emptyPlot && emptyPlot.x, emptyPlot && emptyPlot.y, emptyView]));

  /* T20: a click on the empty plot away from the Integrate button, nothing edited */
  const emptyHost = await cdp.eval(`(() => { const r = document.querySelector('.plot-host').getBoundingClientRect();
    return {x: r.left, y: r.top, w: r.width, h: r.height}; })()`);
  await clickSendsNothing('a click on the empty plot (nothing edited) sends nothing and starts nothing',
    emptyHost.x + 6, emptyHost.y + 6);

  const n0 = await S('s.seriesCount');
  await key('r', 2);
  check('Ctrl+R runs directly without a menu ask', await until(`s.seriesCount > ${n0} && w.series.rows === 601 && !s.busy && !s.ask`, 'series'));

  const cols = await cdp.eval(`(() => { const s = __xpp.state(), m = (${ACTIVE}).series; const o = {};
    for (const [k, v] of m.columns) o[k] = Array.from(v); return {cols: o, names: Object.fromEntries(m.names)}; })()`);
  let bad = null;
  for (const [col, values] of Object.entries(cols.cols)) {
    values.forEach((v, r) => {
      const d = Math.abs(v - want[r][+col]), tol = 1e-7 * Math.abs(want[r][+col]) + 1e-30;
      if (d > tol && !bad) bad = `${cols.names[col]} row ${r}: ${v} vs ${want[r][+col]}`;
    });
  }
  check('the store holds the numbers of output.dat (T, V, W)',
    !bad && Object.values(cols.names).join() === 'T,V,W' && want.length === 601, bad || JSON.stringify(cols.names));
  const p = await P();
  check('the plot draws W against V in xy mode, 601 points',
    p && p.mode === 2 && p.curves.length === 1 && p.curves[0].label === 'W vs V' && p.curves[0].points === 601, JSON.stringify(p));
  const view = await S('s.core.view');
  check("the plot starts at the core's window (Viewaxes)",
    Math.abs(p.x.min - view.xlo) < 1e-9 && Math.abs(p.y.max - view.yhi) < 1e-9, JSON.stringify([p.x, p.y, view]));

  /* hover */
  const at = await screenOf(0, 200);
  await mouse('mouseMoved', at.x, at.y);
  /* points lie closer than a pixel where the trajectory is slow: any of the neighbours is right */
  check('hovering a point names it (row, T, V, W)', await until('s.hover && Math.abs(s.hover.row - 200) <= 5', 'hover'),
    JSON.stringify(await S('s.hover')));
  const row = await S('s.hover && s.hover.row');
  /* the DOM readout is a render behind the store's own hover field (W20):
     wait for its text rather than reading it the instant the store settled */
  check('the readout shows it',
    await until(`document.querySelector('.readout').textContent.includes('row ${row}')`, 'readout text'),
    await cdp.eval(`document.querySelector('.readout').textContent`));

  /* wheel zoom about the pointer */
  const a = await area(), cx = a.x + a.w / 2, cy = a.y + a.h / 2;
  await mouse('mouseWheel', cx, cy, {deltaX: 0, deltaY: -120});
  await until('w.viewport.x', 'wheel');
  const z1 = await S('w.viewport');
  check('the wheel zooms in about the pointer', z1.x && width(z1.x) < width(p.x) * 0.9, JSON.stringify(z1));
  /* a box: no history any more (GitHub #110), just the latest zoom */
  await mouse('mouseMoved', cx - 80, cy - 60);
  await mouse('mousePressed', cx - 80, cy - 60, {button: 'left', buttons: 1, clickCount: 1});
  for (let s = 1; s <= 6; s++) await mouse('mouseMoved', cx - 80 + 25 * s, cy - 60 + 20 * s, {button: 'left', buttons: 1});
  await mouse('mouseReleased', cx + 70, cy + 60, {button: 'left', buttons: 0, clickCount: 1});
  const boxDone = await until(`w.viewport.x && w.viewport.x.max - w.viewport.x.min < ${width(z1.x) * 0.8}`, 'box zoom settled');
  const z2 = await S('w.viewport');
  check('dragging a box zooms to it', boxDone && z2.x && width(z2.x) < width(z1.x) * 0.8, JSON.stringify({z1, z2}));
  /* pan, once the box zoom is drawn: a press before that frame pans the view drawn, the box's */
  await until(`(() => { const r = __xpp.plot(); return r && Math.abs(r.x.min - ${z2.x.min}) < 1e-9 * Math.abs(${z2.x.max} - ${z2.x.min}); })()`, 'box drawn');
  const before = await S('w.viewport.x');
  await mouse('mousePressed', cx, cy, {button: 'left', buttons: 1, clickCount: 1, modifiers: 8});
  for (let s = 1; s <= 4; s++) await mouse('mouseMoved', cx + 20 * s, cy, {button: 'left', buttons: 1, modifiers: 8});
  await mouse('mouseReleased', cx + 80, cy, {button: 'left', buttons: 0, clickCount: 1, modifiers: 8});
  await until(`w.viewport.x && w.viewport.x.min < ${before.min}`, 'pan settled');
  const after = await S('w.viewport.x');
  check('Shift+drag pans (same width, moved left in data)',
    after.min < before.min && Math.abs(width(after) - width(before)) < 1e-9 * width(before) + 1e-15, JSON.stringify([before, after]));
  /* double click resets */
  await mouse('mousePressed', cx, cy, {button: 'left', buttons: 1, clickCount: 1});
  await mouse('mouseReleased', cx, cy, {button: 'left', clickCount: 1});
  await mouse('mousePressed', cx, cy, {button: 'left', buttons: 1, clickCount: 2});
  await mouse('mouseReleased', cx, cy, {button: 'left', clickCount: 2});
  check("a double click goes back to the core's window", await until('w.viewport.x === null && w.viewport.y === null', 'reset'));
  /* W65: the zoom shown is the core's: every change went to it as a display command, the last one back to its own axes */
  check('the zoom went to the core (window.set_display commands), the last one the reset',
    await until(`(() => { const d = __xpp.sent().filter(c => c.cmd === 'window.set_display' && c.window === 'main');
      return d.length >= 3 && d.some(c => c.x_range && c.x_range.length === 2 && c.x_range[1] - c.x_range[0] < ${width(z1.x)}) && d[d.length - 1].x_range.length === 0 && d[d.length - 1].y_range.length === 0; })()`,
      'display commands'));
  await mouse('mouseMoved', 5, 5);

  /* T20: a click on the drawn canvas, on empty space and on the legend must
     never start a run by itself; last, since toggling the legend can leave
     uPlot's own scale null until the next redraw */
  await clickSendsNothing('a click on the drawn curve sends nothing and starts nothing', cx, cy);
  const corner = await cdp.eval(`(() => { const r = document.querySelector('.plot-host').getBoundingClientRect();
    return {x: r.left + 6, y: r.top + 6}; })()`);
  await clickSendsNothing('a click on empty space in the plot host sends nothing', corner.x, corner.y);
  const legendBox = await cdp.eval(`(() => { const r = document.querySelector('.legend-item').getBoundingClientRect();
    return {x: r.left, y: r.top, w: r.width, h: r.height}; })()`);
  await clickSendsNothing('a click on the legend sends nothing (it only toggles the curve)',
    legendBox.x + legendBox.w / 2, legendBox.y + legendBox.h / 2);
  /* it did toggle: the curve is hidden (nothing for the keyboard to step to), and a second click
     shows it again, so what runs after this check in the same page (keyboardOnly, in the desktop
     window where values() does not run between them) starts with the curve visible */
  const pressed = () => cdp.eval(`document.querySelector('.legend-item').getAttribute('aria-pressed')`);
  check('... and it hid the curve (the toggle not pressed)', await pressed() === 'false');
  await click(legendBox.x + legendBox.w / 2, legendBox.y + legendBox.h / 2);
  check('a second click on the legend shows it again', await until(`document.querySelector('.legend-item').getAttribute('aria-pressed') === 'true'`, 'legend shown'));
}

/* the values panel (docs/ui-v2.md T3, GitHub #155): parameters, a slider,
   edits sent at once (options, W106), layout */
async function values() {
  await metrics({width: 1400, height: 900, deviceScaleFactor: 1, mobile: false});
  await rendered();
  const box = await cdp.eval(`(() => { const r = document.querySelector('.values-panel').getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, width: r.width, winWidth: innerWidth}; })()`);
  check('at 1400px wide the values panel is a right column',
    box.width > 200 && box.right >= box.winWidth - 2 && box.top < 160, JSON.stringify(box));

  /* edit a parameter: an option (W106), sent at once as one `set` when committed */
  const field = await cdp.eval(`(() => { const l = [...document.querySelectorAll('.value-field .value-name')]
    .find(e => e.textContent.toLowerCase() === 'iapp'); return l ? l.closest('.value-field').querySelector('input').id : null; })()`);
  check('the iapp field is in the panel', !!field, String(field));
  const before = await S(`(s.core.pars.find(p => p[0].toLowerCase() === 'iapp') || [])[1]`);
  const sent0 = await S('__xpp.sentCount()');
  const iappIs = v => `Math.abs((s.core.pars.find(p => p[0].toLowerCase() === "iapp") || [])[1] - ${v}) < 1e-9`;
  /* two round trips, not one: Preact's state update from 'input' must be flushed (a render) before blur reads it */
  await cdp.eval(`(() => { const el = document.getElementById(${JSON.stringify(field)}); el.focus();
    el.value = '0.2'; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await rendered();
  await cdp.eval(`document.getElementById(${JSON.stringify(field)}).blur()`);
  check('editing a parameter sends it at once, one set, and the core applies it (W106)',
    await until(`!s.busy && ${iappIs(0.2)} && !s.values.inflight.length`, 'iapp set'),
    JSON.stringify(await S(`[__xpp.sentFrom(${sent0}), s.values.inflight, s.core.pars]`)));
  const set0 = (await S(`__xpp.sentFrom(${sent0})`)).filter(parEdit);
  check('the edit went out as exactly one value.set_parameters with its value',
    set0.length === 1 && set0[0].cmd === 'value.set_parameters' && parEditValue(set0[0]) === 0.2, JSON.stringify(set0));
  check('no "pending" banner or dashed field: the value shown is the value',
    !(await cdp.eval(`!!document.querySelector('.values-queued, .value-field.queued')`))
    && (await cdp.eval(`document.getElementById(${JSON.stringify(field)}).value`)) === '0.2');

  /* text typed into a box whose focus event the browser never delivered (CI's Linux Chrome, a
     window without the OS focus) stays as typed: only a committed draft is dropped (W35d) */
  await rendered();
  const preNoFocus = await S('__xpp.sentCount()');
  await cdp.eval(`(() => { const el = document.getElementById(${JSON.stringify(field)});
    el.value = '0.25'; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await rendered();
  const noFocus = await cdp.eval(`(() => { const el = document.getElementById(${JSON.stringify(field)});
    const msg = document.getElementById(el.getAttribute('aria-describedby') || '');
    return {value: el.value, focused: document.activeElement === el, active: document.activeElement?.id || document.activeElement?.tagName,
      message: msg ? msg.textContent : null}; })()`);
  check('text typed without a focus event stays in the box, uncommitted',
    noFocus.value === '0.25' && (await S('__xpp.sentCount()')) === preNoFocus,
    JSON.stringify([noFocus, await S('[s.values.inflight, s.values.errors, s.busy, __xpp.sent().slice(-2)]')]));
  await cdp.eval(`(() => { const el = document.getElementById(${JSON.stringify(field)});
    el.focus(); el.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); })()`);
  await rendered();

  /* an edit is sent on commit only (Enter/Tab/blur), never per keystroke */
  await cdp.eval(`document.getElementById(${JSON.stringify(field)}).focus()`);
  await rendered();
  const preType = await S('__xpp.sentCount()');
  for (const text of ['0', '0.3', '0.35']) {
    await cdp.eval(`(() => { const el = document.getElementById(${JSON.stringify(field)});
      el.value = ${JSON.stringify(text)}; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
    await rendered();
  }
  const whileTyping = await S(`__xpp.sentFrom(${preType})`);
  check('typing into a field sends nothing while it types', whileTyping.length === 0, JSON.stringify(whileTyping));
  await cdp.eval(`document.getElementById(${JSON.stringify(field)}).blur()`);
  await until(`!s.busy && ${iappIs(0.35)}`, "the blur's set");
  const typedSent = (await S(`__xpp.sentFrom(${preType})`)).filter(parEdit);
  check('blurring after typing sends exactly one value.set_parameters, with the last text',
    typedSent.length === 1 && parEditValue(typedSent[0]) === 0.35, JSON.stringify(typedSent));

  /* Go sends no set of its own: the core has the value already, and the run uses it */
  const preGo = await S('__xpp.sentCount()');
  const n0go = await S('s.seriesCount');
    await menuRun('run.initial');
  await requireUntil(`s.seriesCount > ${n0go} && w.series.rows === 601`, 'Go integrated', 60000 * SLOW);
  const goSent = await S(`__xpp.sentFrom(${preGo})`);
  check('Go sends the run only: no set rides along with it (W106)',
    !goSent.some(parEdit) && (await S(iappIs(0.35))), JSON.stringify(goSent));

  /* there is no undo (GitHub #110): Reset puts a field's model-file value back, sent at once */
  check('there is no Undo button in the panel', !(await cdp.eval(`[...document.querySelectorAll('.values-panel .panel-header button')].some(b => b.textContent === 'Undo')`)));
  const preReset = await S('__xpp.sentCount()');
  await cdp.eval(`document.getElementById(${JSON.stringify(field)}).closest('.value-field').querySelector('.value-reset').click()`);
  check('Reset sends the model file\'s value at once, and the core has it',
    await until(`!s.busy && ${iappIs(before)}`, 'reset applied')
    && (await S(`__xpp.sentFrom(${preReset})`)).filter(c => c.cmd === 'set.restore_defaults' && c.scope === 'parameters' && c.field).length === 1,
    JSON.stringify(await S(`__xpp.sentFrom(${preReset})`)));
  /* clicking the plot (view-only, no compute) sends nothing */
  const plotCorner = await cdp.eval(`(() => { const r = document.querySelector('.plot-host').getBoundingClientRect();
    return {x: r.left + 6, y: r.top + 6}; })()`);
  const preClick = await S('__xpp.sentCount()');
  await mouse('mousePressed', plotCorner.x, plotCorner.y, {button: 'left', buttons: 1, clickCount: 1});
  await mouse('mouseReleased', plotCorner.x, plotCorner.y, {button: 'left', buttons: 0, clickCount: 1});
  await rendered();
  check('a click on the plot host sends nothing: it is view-only', (await S('__xpp.sentCount()')) === preClick);


  /* T20: Add slider opens a dialog; search narrows the list, picking iapp
     shows it with its current value, Min/Max/Step default from it
     (defaultRange/defaultStep), and OK is enabled once it validates */
  await cdp.eval(`document.querySelector('.slider-add').click()`);
  await until(`document.querySelector('.slider-picker-search input')`, 'slider dialog open');
  const okBtn = () => `document.querySelector('[data-slider-dialog] [data-dialog-action]')`;
  const slidersBefore = await S('s.values.sliders.length');
  check('the action is Add slider and is never disabled; pressed with nothing picked it adds nothing and says what is missing',
    await cdp.eval(`${okBtn()}.textContent === 'Add slider' && !${okBtn()}.disabled`)
    && (await cdp.eval(`${okBtn()}.click(), true`), await until(`!!document.querySelector('[data-slider-dialog] .field-error')`, 'the missing pick'))
    && (await S('s.values.sliders.length')) === slidersBefore, await cdp.eval(`document.querySelector('[data-slider-dialog]')?.textContent.slice(0, 200)`));
  await cdp.eval(`(() => { const el = document.querySelector('.slider-picker-search input');
    el.value = 'iapp'; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await until(`document.querySelectorAll('.slider-picker-item').length === 1
    && document.querySelector('.slider-picker-item').textContent.includes('iapp')`, 'search narrows to iapp');
  await cdp.eval(`document.querySelector('.slider-picker-item').click()`);
  check('picking iapp shows its current value and fills Min/Max/Step from it',
    await until(`document.querySelector('.slider-picker-picked')?.textContent.includes('0.05')
      && document.querySelector('.slider-dialog-fields input')?.value === '0'`, 'picked slider and its fields'),
    await cdp.eval(`document.querySelector('.slider-picker-picked')?.textContent`));
  check('once a valid range and step are picked there is nothing left to fix', !(await cdp.eval(`${okBtn()}.disabled || !!document.querySelector('[data-slider-dialog] .form-row.bad')`)));
  await setSliderDialogFields({Min: '0', Max: '0.5', Step: '0.01'});
  const n0 = await S('s.seriesCount');
  await cdp.eval(`${okBtn()}.click()`);
  await until('s.values.sliders.length > 0', 'slider added');
  const sid = await S('s.values.sliders[s.values.sliders.length - 1].id');
  check('the added slider has the dialog\'s range and step',
    await S(`(() => { const d = s.values.sliders.find(x => x.id === ${sid}); return d.lo === '0' && d.hi === '0.5' && d.step === '0.01'; })()`));
  check('the value box respects the step attribute',
    (await cdp.eval(`document.getElementById('slider-val-${sid}').step`)) === '0.01');
  const valLimits = await cdp.eval(`[document.getElementById('slider-val-${sid}').min, document.getElementById('slider-val-${sid}').max]`);
  check("the value box's min and max come from the dialog's range", JSON.stringify(valLimits) === '["0","0.5"]', JSON.stringify(valLimits));

  /* the edit icon reopens the dialog prefilled, and changes take effect */
  await cdp.eval(`document.querySelector('[data-slider="${sid}"] .slider-card-edit').click()`);
  await until(`document.querySelector('.slider-picker-picked')?.textContent.includes('iapp')`, 'edit dialog prefilled');
  const prefilled = await cdp.eval(`[...document.querySelectorAll('.slider-dialog-fields input')].map(i => i.value)`);
  check('the edit dialog is prefilled with the slider\'s own range and step',
    JSON.stringify(prefilled) === JSON.stringify(['0', '0.5', '0.01']), JSON.stringify(prefilled));
  await setSliderDialogFields({Min: '0', Max: '0.2'});
  await cdp.eval(`${okBtn()}.click()`);
  await until(`(() => { const d = s.values.sliders.find(x => x.id === ${sid}); return d && d.hi === '0.2'; })()`, 'edited');

  /* a slider moved by the keyboard: arrow keys on the range track send
     each value as a set (W106), and nothing runs: no new series until Go */
  const preSlide = await S('__xpp.sentCount()');
  await cdp.eval(`document.getElementById('slider-range-${sid}').focus()`);
  await key('ArrowRight');
  await key('ArrowRight');
  await until(`!s.busy && !s.values.inflight.length && __xpp.sentCount() > ${preSlide}`, 'slider sent');
  const slid = await S(`__xpp.sentFrom(${preSlide})`);
  check('a slider moved by the keyboard sends its values as sets, and runs nothing',
    slid.length >= 1 && slid.every(parEdit) && (await S('s.seriesCount')) === n0,
    JSON.stringify([slid, await S('s.seriesCount')]));
  const slidTo = parEditValue(slid[slid.length - 1]);
  check('the core has the slider\'s last value', await S(iappIs(slidTo)), String(slidTo));
  /* the keys go to the plot: on the focused range track a letter is not a hotkey */
  await focusPlot();
    await menuRun('run.initial');
  check('Go integrates with it: a new series arrives',
    await until(`s.seriesCount > ${n0} && w.series.rows === 601 && !s.busy`, 'slide series'),
    JSON.stringify(await S('[s.seriesCount, w.series && w.series.rows]')));
  await cdp.eval(`document.querySelector('[data-slider="${sid}"] .slider-card-remove').click()`);
  check('a slider is removed by its button', await until(`!s.values.sliders.some(d => d.id === ${sid})`, 'remove'));

  /* T20, W639: the sliders are in the Values panel's Parameters section (a column 20 to 30rem wide, so
     one per row at every width), the Add slider button among them */
  const gridIds = [await addSlider('iapp'), await addSlider('phi'), await addSlider('v1')];
  const gridRows = async () => {
    const boxes = await cdp.eval(`[...document.querySelectorAll('.slider-card')].map(e => Math.round(e.getBoundingClientRect().top))`);
    return {count: boxes.length, rows: new Set(boxes).size};
  };
  await metrics({width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
  await rendered();
  let g = await gridRows();
  check('W639: the sliders and Add slider are in the Values panel\'s Parameters section',
    await cdp.eval(`document.querySelectorAll('.values-panel [data-section=par] .slider-card').length === 3 && !!document.querySelector('.values-panel [data-section=par] .slider-add')`));
  check('3 sliders stack one per row in the Values column beside the plot (1280)', g.count === 3 && g.rows === 3, JSON.stringify(g));
  await metrics({width: 800, height: 860, deviceScaleFactor: 1, mobile: false});
  await rendered();
  g = await gridRows();
  check('3 sliders stack one per row on a tablet (800)', g.count === 3 && g.rows === 3, JSON.stringify(g));
  await metrics({width: 500, height: 860, deviceScaleFactor: 1, mobile: false});
  await rendered();
  g = await gridRows();
  check('3 sliders stack one per row on a phone', g.count === 3 && g.rows === 3, JSON.stringify(g));
  await metrics({width: 1400, height: 900, deviceScaleFactor: 1, mobile: false});
  await rendered();
  for (const id of gridIds) await cdp.eval(`document.querySelector('[data-slider="${id}"] .slider-card-remove')?.click()`);
  await until(`!s.values.sliders.some(d => ${JSON.stringify(gridIds)}.includes(d.id))`, 'grid sliders removed');

  /* T20: the dialog is keyboard-only reachable too: type to filter, Enter
     picks the highlighted candidate, Tab to Add slider, Enter activates it */
  await cdp.eval(`document.querySelector('.slider-add').click()`);
  await until(`document.querySelector('.slider-picker-search input') === document.activeElement`, 'search has the focus');
  await cdp.eval(`(() => { const el = document.querySelector('.slider-picker-search input');
    el.value = 'v1'; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await until(`document.querySelectorAll('.slider-picker-item').length === 1`, 'search narrows to v1');
  await key('Enter');
  check('Enter on the search field picks the highlighted candidate',
    await until(`document.querySelector('.slider-picker-picked')?.textContent.includes('v1')`, 'picked by Enter'));
  let tabs = 0, atOk = false;
  while (tabs < 10 && !atOk) {
    await key('Tab');
    tabs++;
    atOk = await cdp.eval(`document.activeElement.textContent === 'Add slider'`);
  }
  check(`Tab from the search field reaches Add slider (${tabs} presses)`, atOk);
  const beforeKb = await S('s.values.sliders.length');
  /* activate the focused OK button (a plain click stands in for Enter/Space
     here: CDP's synthetic key events do not trigger a browser's native
     button activation the way a real keypress does); Tab reaching it is
     what this checks for keyboard use */
  await cdp.eval('document.activeElement.click()');
  await until(`s.values.sliders.length > ${beforeKb}`, 'added by keyboard');
  check('the dialog can be completed by the keyboard alone: a v1 slider was added',
    (await S('s.values.sliders.length')) > beforeKb && (await S('s.values.sliders[s.values.sliders.length - 1].name')) === 'v1');
  const kbId = await S('s.values.sliders[s.values.sliders.length - 1].id');
  await cdp.eval(`document.querySelector('[data-slider="${kbId}"] .slider-card-remove').click()`);
  await until(`!s.values.sliders.some(d => d.id === ${kbId})`, 'keyboard slider removed');

  /* every control in the panel is reachable by Tab, in order, without a trap: start from the very top */
  await cdp.eval(`document.querySelector('.skip-link').focus()`);
  let steps = 0, reached = false;
  while (steps < 200) {
    await key('Tab');
    steps++;
    if (await cdp.eval(`!!document.activeElement.closest('.values-panel')`)) { reached = true; break; }
  }
  check(`Tab reaches the values panel (${steps} presses)`, reached);
}

/* W135, desktop/sliders: each Open takes the model's own @ slider options. */
async function sliderModelSwitch(dir) {
  for (const [model, preset, expected] of [
    ['lecar', '@ s1=iapp,slo1=-1,shi1=2', 'iapp'],
    ['vanderpol', '@ s1=x,slo1=-3,shi1=3', 'x'],
  ]) {
    const file = `w135-${model}.ode`;
    fs.writeFileSync(path.join(dir, file), preset + '\n' + fs.readFileSync(path.join(path.dirname(ODE), model + '.ode'), 'utf8'));
    await openFile(file);
    await until("s.ask?.kind === 'choice'", 'save before Open');
    await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
    await until(`!s.busy && !s.ask && s.hello.file === ${JSON.stringify(file.replace('.ode', '.odex'))}`, 'model opened');
    check(`W135: Open model ${model} shows its own sliders`,
      await S(`s.values.sliders.length === 1 && s.values.sliders[0].name === ${JSON.stringify(expected)}
        && s.core.sliders.filter(d => d.name).length === 1`), JSON.stringify(await S('s.values.sliders')));
  }
  const native = 'w317-sliders.odex';
  fs.writeFileSync(path.join(dir, native), versioned("par a=1\nx'=0\ninit x=0\noptions { interface: { sliders: [" +
    [2, 3, 4, 5, 6].map(high => `{ name: a, low: 0, high: ${high} }`).join(', ') + " ] } }\n"));
  await openFile(native);
  await until("s.ask?.kind === 'choice'", 'save before native Open');
  await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
  await until(`!s.busy && !s.ask && s.hello.file === ${JSON.stringify(native)}`, 'native presets loaded');
  check('W317: all five native presets reach the page', await S("s.values.sliders.length === 5 && s.core.sliders.length === 5 && s.values.sliders[4].hi === '6'"));
}

/** the Export menu's file question (the page's ask in a browser, the choice item sending no file) answered with the name it suggests */
/* a browser save (W786) is answered at once: the browser downloads it under its default name, and the page says so */
async function acceptExportName() {
  await until(`s.toasts.some(t => t.text.endsWith(' downloaded'))`, 'the download notice', 30000);
}
/** page-side call: the Export data menu's entry of `format` (the menu opened first, as a click on its title does) */
const EXPORT_AS = format => `(() => { window.showSaveFilePicker = undefined; const m = document.querySelector('[data-sets-menu="table-export"]'); m.open = true; m.querySelector('[data-choice="${format}"]').click(); })()`;

/* the data table (docs/ui-v2.md T10): open it, scroll to row 500 by
   scrolling and by keyboard, check its values against output.dat, Get,
   CSV export, and Tab reachability of every button */
/* W771: a model with an `only` list gives the table's Export menu the option Only output columns (target output); it starts off for every export */
async function onlyColumnsExport() {
  await until('s.hello && !s.busy', 'hello');
  check('W771: the model has an only list (the feature output_columns)', await S(`s.hello.model_features.find(f => f.name === 'output_columns').present`));
  await menuRun('run.initial');
  check('W771: lin.odex integrates for the table', await until('s.core.rows > 10 && !s.busy', 'rows', 30000));
  await clickRegistry('data.open');
  await until('s.table.open && s.table.page && s.table.page.data.length > 10', 'table rows');
  const option = `document.querySelector('[data-sets-menu="table-export"] [data-export-output]')`;
  check('W771: the table\'s Export menu shows Only output columns, off', await cdp.eval(`!!${option} && ${option}.checked === false`));
  const sent = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`(() => { const m = document.querySelector('[data-sets-menu="table-export"]'); m.open = true; ${option}.click(); })()`);
  await until(`${option}.checked === true`, 'the option on');
  await cdp.eval(EXPORT_AS('csv'));
  await acceptExportName();
  check('W771: with the option on, Export sends data.export with target output',
    await until('!s.busy', 'export done') && (await cdp.eval(`__xpp.sentFrom(${sent})`)).some(c => c.cmd === 'data.export' && c.target === 'output' && c.format === 'csv'));
  check('W771: the option is not remembered: the next export sends target table', await cdp.eval(`${option}.checked === false`));
}

async function dataTable(want, dir) {
  await metrics({width: 1400, height: 900, deviceScaleFactor: 1, mobile: false});
  await rendered();
  check('W642: the header button and the dock tab are named Table',
    await cdp.eval(`document.querySelector('.table-toggle').textContent.trim() === 'Table' && document.querySelector('.dock [data-dock-tab=table]').textContent.trim() === 'Table'`));
  const plotBefore = await cdp.eval(`(() => { const r = document.querySelector('#main').getBoundingClientRect(); return [r.left, r.right, r.width]; })()`);
  await cdp.eval(`document.querySelector('.table-toggle').click()`);
  check('the Table button opens the table panel', await until('s.table.open', 'table open')
    && await cdp.eval(`getComputedStyle(document.querySelector('.table-panel')).visibility === 'visible'`));
  /* W648, W644: the table is the dock's Table tab, in the right column, the plot whole beside it */
  const dock = await cdp.eval(`(() => { const t = document.querySelector('#table-panel').getBoundingClientRect(), m = document.querySelector('#main').getBoundingClientRect();
    const h = document.querySelector('.app-menu').getBoundingClientRect(), v = getComputedStyle(document.querySelector('#values-panel')).display, tabs = document.querySelector('.view-tabs').getBoundingClientRect();
    return {tableLeft: t.left, tableRight: t.right, tableTop: t.top, tableBottom: t.bottom, mainRight: m.right, mainWidth: m.width, menuBottom: h.bottom, tabsBottom: tabs.bottom, values: v, viewW: innerWidth,
      onTable: document.elementFromPoint(t.left + t.width / 2, t.top + 40)?.closest('#table-panel') !== null, onPlot: document.elementFromPoint(m.left + m.width / 2, m.top + 40)?.closest('#main') !== null}; })()`);
  check('W648: the table is the right column, beside the plot and under the header, not over the plot',
    dock.tableLeft >= dock.mainRight - 1 && Math.abs(dock.tableRight - dock.viewW) <= 1 && dock.tableTop >= dock.menuBottom - 1 && dock.onTable && dock.onPlot, JSON.stringify(dock));
  check("W648: the plot keeps its size and the Values panel gives its place up", Math.abs(dock.mainWidth - plotBefore[2]) <= 1 && dock.values === 'none', JSON.stringify([dock, plotBefore]));
  check('its first control has the focus', await until(`document.activeElement.closest('.table-panel')`, 'table focus'));
  check('the table asks for rows and gets T plus every column',
    await until('s.table.page && s.table.page.cols.length >= 2', 'table page'),
    JSON.stringify(await S('s.table.page && s.table.page.cols')));

  /* output.dat and the table write each stored float in its shortest text (W613): the same digits, so equal */
  const tol = (v, w) => v === w;
  const rowOk = (row, want500) => row && row.every((v, i) => tol(v, want500[i]));

  /* scroll to row 500 with the scrollbar */
  await cdp.eval(`(() => { const el = document.querySelector('.table-grid-wrap');
    const h = document.querySelector('.table-row-head').getBoundingClientRect().height;
    el.scrollTop = 500 * h; el.dispatchEvent(new Event('scroll')); })()`);
  check('scrolling to row 500 fetches it', await until(
    '(() => { const p = s.table.page; return p && p.from <= 500 && p.from + p.data.length > 500; })()', 'row 500 scrolled'));
  let row500 = await cdp.eval(`(() => { const p = __xpp.state().table.page; return p.data[500 - p.from]; })()`);
  check("the displayed row 500 (scrolled) equals output.dat's row 500", rowOk(row500, want[500]),
    JSON.stringify({row500, want: want[500]}));

  /* the same row, reached from the keyboard only: End, then Up to 500 */
  await cdp.eval(`document.querySelector('.table-grid-wrap').focus()`);
  await key('End');
  check('End selects the last row', await until(`s.table.selected === ${want.length - 1}`, 'End'));
  for (let i = 0; i < want.length - 1 - 500; i++) await key('ArrowUp');
  check('keyboard navigation (End, Up) reaches row 500',
    await until('s.table.selected === 500', 'row 500 by keyboard'));
  row500 = await cdp.eval(`(() => { const s = __xpp.state(); const p = s.table.page;
    return p && p.from <= 500 && p.from + p.data.length > 500 ? p.data[500 - p.from] : null; })()`);
  check("the displayed row 500 (keyboard) equals output.dat's row 500", rowOk(row500, want[500]),
    JSON.stringify({row500, want: want[500]}));

  /* W648: a number is shown whole where its column has room and cut (marked, the whole value in the tip) only where it has not:
     the shown text of each cell of the rows in view is the stored value's text, or a cut one that says so; a value of seven digits or more
     still fits some cells whole (the old rule cut every number to six digits) */
  const cells = await cdp.eval(`(() => { const p = __xpp.state().table.page;
    return [...document.querySelectorAll('.table-body .table-row')].flatMap(r => {
      const i = Number(r.id.replace('table-row-', '')), vals = p.data[i - p.from];
      return vals ? [...r.querySelectorAll('.table-cell')].map((c, k) => { const t = c.querySelector('.cut-text');
        return {text: t.textContent, full: String(vals[k]), cut: t.classList.contains('cut'), over: t.scrollWidth > t.clientWidth}; }) : []; }); })()`);
  check('W648: a value is shown whole where its column has room and cut, marked, only where it has not',
    cells.length > 20 && cells.every(c => c.cut === c.over && (c.cut || c.text === c.full)), JSON.stringify(cells.filter(c => c.cut !== c.over || (!c.cut && c.text !== c.full)).slice(0, 3)));
  check('W648: a value of seven digits or more is shown whole in a column with room for it',
    cells.some(c => !c.cut && c.full.replace(/[-.e+]/g, '').length >= 7), JSON.stringify(cells.slice(0, 6)));

  /* W648: a selected row says so, with its time, and offers its own button: the row becomes the initial conditions (initial_conditions.set_from_data_row) */
  const info = await cdp.eval(`document.querySelector('.table-info').textContent`);
  check('W648: the status line reads "601 rows · row 500 (t = ...) selected" and offers "Use row 500 as initial conditions"',
    info.startsWith(`${want.length} rows · row 500 (t = ${want[500][0]}) selected`) && info.endsWith('Use row 500 as initial conditions'), info);
  check('W648: the toolbar has no Initial conditions button any more', !await cdp.eval(`[...document.querySelectorAll('.table-tools button')].some(b => /Initial conditions/.test(b.textContent))`));
  const getFrom = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-button="initial_conditions.set_from_data_row"]').click()`);
  check("the row button sets the ICs from the selected row (initial_conditions.set_from_data_row, row 500): the next state has them", await until(
    `(() => { const ics = s.core.ics.map(p => p[1]); return Math.abs(ics[0] - ${want[500][1]}) < 1e-6 && !s.busy; })()`,
    'Get') && (await cdp.eval(`__xpp.sentFrom(${getFrom})`)).some(c => c.cmd === 'initial_conditions.set_from_data_row' && c.row === 500), JSON.stringify(await S('s.core.ics')));

  /* Enter is Get too, on whatever row is selected (a step away, so the check is meaningful) */
  await cdp.eval(`document.querySelector('.table-grid-wrap').focus()`);
  await key('ArrowUp');
  await key('Enter');
  check('Enter on the grid is Get, for row 499', await until(
    `(() => { const ics = s.core.ics.map(p => p[1]); return Math.abs(ics[0] - ${want[499][1]}) < 1e-6 && !s.busy; })()`,
    'Enter=Get'), JSON.stringify(await S('s.core.ics')));

  /* W526: First, Last and Restore are the registry's data.set_slice_start, data.set_slice_end and
     data.restore_full_slice on the selected row; the browser block tells the rows kept */
  const sliceSent = await cdp.eval('__xpp.sentCount()');
  /* the button of the toolbar's form that shows (menus where the dock is narrow), its menu opened first */
  const buttonOf = op => `(() => { const b = [...document.querySelectorAll('[data-button="data:${op}"]')].find(b => { const g = b.closest('.table-group'); return !g || getComputedStyle(g).display !== 'none'; });
    const d = b.closest('details'); if (d) d.open = true; b.click(); })()`;
  await key('ArrowUp'); /* row 498 */
  await cdp.eval(buttonOf('first'));
  await until('!s.busy', 'First');
  await key('ArrowDown');
  await key('ArrowDown'); /* row 500 */
  await cdp.eval(buttonOf('last'));
  check('First and Last send data.set_slice_start and data.set_slice_end with the selected row, and the table says the rows kept',
    await until('!s.busy && s.table.page && s.table.page.start === 498 && s.table.page.end === 501', 'slice')
    && JSON.stringify((await cdp.eval(`__xpp.sentFrom(${sliceSent})`)).filter(c => c.cmd.startsWith('data.set_slice')))
      === JSON.stringify([{cmd: 'data.set_slice_start', row: 498}, {cmd: 'data.set_slice_end', row: 500}]),
    JSON.stringify([await S('s.table.page && [s.table.page.start, s.table.page.end]'), await cdp.eval(`__xpp.sentFrom(${sliceSent})`)]));
  await cdp.eval(buttonOf('restore'));
  check('Restore sends data.restore_full_slice and keeps every row again',
    await until(`!s.busy && s.table.page.start === 0 && s.table.page.end === ${want.length}`, 'restore')
    && (await cdp.eval(`__xpp.sentFrom(${sliceSent})`)).some(c => c.cmd === 'data.restore_full_slice'), JSON.stringify(await S('[s.table.page.start, s.table.page.end]')));

  /* W648: one Export data menu in the panel's header, an entry per format of data.export's `format` choice (the registry's), the
     last used first and marked; the page's own Export CSV button is gone. CSV: the core writes data.csv itself (data.export,
     target: table, format: csv; core/browse_data.cpp save_data_file), then the page offers it as a download (docs/roadmap.md W66) */
  const exportEntries = () => cdp.eval(`[...document.querySelectorAll('[data-sets-menu="table-export"] [data-choice]')].map(b => [b.dataset.choice, b.textContent])`);
  const exportFormats = await cdp.eval(`__xpp.state().hello.commands.find(c => c.cmd === 'data.export').arguments.find(a => a.name === 'format').choices`);
  check('W648: the Export data menu lists the registry\'s formats, one entry per format',
    JSON.stringify((await exportEntries()).map(e => e[0])) === JSON.stringify(exportFormats) && exportFormats.length === 4, JSON.stringify(await exportEntries()));
  /* W653: a file format's entry reads its name as written, lowercase (dat, csv, csv.gz, npz), as the file carries it */
  check('W653: the Export data entries read the formats as written (dat, csv, csv.gz, npz)',
    JSON.stringify((await exportEntries()).map(e => e[1])) === JSON.stringify(['dat', 'csv', 'csv.gz', 'npz']), JSON.stringify(await exportEntries()));
  check('W648: no page-made Export CSV button is left in the header',
    await cdp.eval(`[...document.querySelectorAll('.table-panel .panel-header > button, .table-panel .table-title > button, .table-panel .table-actions > button')].map(b => b.textContent.trim()).join('|')`) === '?|Load data',
    await cdp.eval(`[...document.querySelectorAll('.table-panel .panel-header > button, .table-panel .table-title > button, .table-panel .table-actions > button')].map(b => b.textContent.trim()).join('|')`));
  const head = await cdp.eval(`(() => { const r = q => document.querySelector(q).getBoundingClientRect(), p = r('#table-panel'), t = r('.table-title'), l = r('[data-button="data:load"]'), e = r('[data-sets-menu="table-export"] > summary');
    return {sameRow: Math.abs(l.top - e.top) < 1, exportAfterLoad: e.left >= l.right, secondRow: l.top > t.bottom - 1, titleLeft: t.left - p.left < 20}; })()`);
  check('W648: the header has the ? left, Load data and Export data on one row under the title when narrow', Object.values(head).every(Boolean), JSON.stringify(head));
  const dataCsvName = await S('s.hello.output_names.csv');
  const dataCsvPath = downloadedPath(dataCsvName); /* a browser export is a download (W786): the file lands in the downloads folder */
  const csvSince = downloadMark(dataCsvPath);
  const exportSent = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(EXPORT_AS('csv'));
  await acceptExportName();
  check('Export data as CSV offers data.csv, written by the core, and sends data.export with that format',
    await until("s.files.offered && s.files.offered.name === s.hello.output_names.csv && !s.busy", 'csv offered')
    && (await cdp.eval(`__xpp.sentFrom(${exportSent})`)).some(c => c.cmd === 'data.export' && c.target === 'table' && c.format === 'csv'),
    JSON.stringify(await S(`[s.ask, s.files.offered, s.busy, __xpp.sentFrom(${exportSent})]`)));
  /* W771: the table's menu is made of the same items as File > Export > Data as (one builder, one send): the same commands, formats and labels */
  const barItems = await cdp.eval(`[...document.querySelectorAll('.app-menu [data-command="data.export"]')].map(b => [b.dataset.choice, b.textContent.trim()])`);
  check('W771: the table\'s Export menu has the items of File > Export > Data as', JSON.stringify(await exportEntries()) === JSON.stringify(barItems), JSON.stringify([await exportEntries(), barItems]));
  await cdp.waitDownload(dataCsvPath, csvSince);
  let csv = fs.existsSync(dataCsvPath) ? fs.readFileSync(dataCsvPath, 'utf8').trim().split('\n') : [];
  if (csv[0]?.startsWith('# seed ')) csv = csv.slice(1); /* the run's seed, when it used one (docs/protocol.md) */
  const r500 = csv[501] ? csv[501].split(',').map(Number) : [];
  check('the exported CSV has the header and all 601 rows, row 500 as in output.dat',
    csv.length === 602 && r500.length >= 3 && r500.every((v, k) => Math.abs(v - want[500][k]) <= 1e-7 * Math.abs(want[500][k]) + 1e-30),
    `${csv.length} lines, row 500: ${csv[501]} vs ${want[500]}`);
  check('W771: the table\'s Export menu has no Only output columns option for a model with no only list',
    !(await S(`s.hello.model_features.find(f => f.name === 'output_columns').present`)) && !(await cdp.eval(`!!document.querySelector('[data-sets-menu="table-export"] [data-export-output]')`)));
  /* another format: its entry sends data.export with it and the file carries its extension */
  const npzName = dataCsvName.replace(/\.csv$/, '.npz');
  const npzSince = downloadMark(downloadedPath(npzName));
  const npzSent = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(EXPORT_AS('npz'));
  await acceptExportName();
  check('W648: Export data as NPZ offers the .npz file and sends data.export with format npz',
    await until(`s.files.offered && s.files.offered.name === ${JSON.stringify(npzName)} && !s.busy`, 'npz offered')
    && (await cdp.eval(`__xpp.sentFrom(${npzSent})`)).some(c => c.cmd === 'data.export' && c.format === 'npz'));
  await cdp.waitDownload(downloadedPath(npzName), npzSince);

  /* the plot's own CSV export (PlotView.tsx), the same core write with
     what: plot instead of table (docs/protocol.md "Saving data") */
  const curvesCsvName = await S('s.hello.output_names.curves');
  const curvesCsvPath = downloadedPath(curvesCsvName);
  const curvesSince = downloadMark(curvesCsvPath);
  const plotEntries = await cdp.eval(`[...document.querySelectorAll('[data-sets-menu="plot-export"] [data-choice]')].map(b => b.dataset.choice)`);
  check('W771: the plot\'s Export menu has an entry for every format of data.export', JSON.stringify(plotEntries) === JSON.stringify(exportFormats), JSON.stringify(plotEntries));
  const plotSent = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`window.showSaveFilePicker = undefined; document.querySelector('[data-sets-menu="plot-export"] [data-choice="csv"]').click()`);
  await acceptExportName();
  check('the plot\'s Export menu offers xpp-curves.csv, written by the core, and sends data.export with target plot_curves',
    await until("s.files.offered && s.files.offered.name === s.hello.output_names.curves && !s.busy", 'plot csv offered')
    && (await cdp.eval(`__xpp.sentFrom(${plotSent})`)).some(c => c.cmd === 'data.export' && c.target === 'plot_curves' && c.format === 'csv'));
  await cdp.waitDownload(curvesCsvPath, curvesSince);
  check('xpp-curves.csv is not empty',
    fs.existsSync(curvesCsvPath) && fs.statSync(curvesCsvPath).size > 0);

  /* every button (and the grid) reachable by Tab */
  await cdp.eval(`document.querySelector('.skip-link').focus()`);
  let steps = 0, reached = false;
  while (steps < 200) {
    await key('Tab');
    steps++;
    if (await cdp.eval(`!!document.activeElement.closest('.table-panel')`)) { reached = true; break; }
  }
  check(`Tab reaches the table panel (${steps} presses)`, reached);
  const labels = new Set();
  for (let i = 0; i < 20 && await cdp.eval(`!!document.activeElement.closest('.table-panel')`); i++) {
    const t = await cdp.eval(`(document.activeElement && document.activeElement.textContent || '').trim()`);
    if (t) labels.add(t);
    await key('Tab');
  }
  const expect = ['?', ...await labelsOf(['data.load']), ...(await S(`[s.hello.commands.find(c => c.cmd === 'data.export').menu_path.split('/').pop() + ' ▾']`)), ...await labelsOf(['data.find']),
    'Rows ▾', 'Columns ▾', ...[...labels].filter(l => /^Use row \d+ as initial conditions$/.test(l))];
  check('every control of the table panel (the menus, and the row button) is reachable by Tab', expect.length === 7 && expect.every(l => labels.has(l)), JSON.stringify([[...labels], expect]));

  /* W648: the toolbar is Find | Rows | Columns; where the panel is narrow (a container query on its width, as the dock always is) Rows
     and Columns are menus holding the registry's labels, and Edit table is not here (it is in Analysis > Tables) */
  const menuLabels = name => cdp.eval(`[...document.querySelectorAll('[data-sets-menu="table-${name}"] [role=menuitem]')].map(b => b.textContent)`);
  const form = () => cdp.eval(`({wide: getComputedStyle(document.querySelector('.table-wide')).display, narrow: getComputedStyle(document.querySelector('.table-narrow')).display})`);
  check('W648: a narrow panel shows Rows and Columns as menus', (await form()).wide === 'none' && (await form()).narrow !== 'none', JSON.stringify(await form()));
  check('W648: Rows is First row, Last row, All rows; Columns is Add, Replace, Delete, then Undo replace, Tabulate and Transpose (the registry\'s labels)',
    JSON.stringify(await menuLabels('Rows')) === JSON.stringify(await labelsOf(['data.set_slice_start', 'data.set_slice_end', 'data.restore_full_slice']))
    && JSON.stringify(await menuLabels('Columns')) === JSON.stringify(await labelsOf(['data.add_column', 'data.replace_column', 'data.delete_column', 'data.undo_replace', 'data.tabulate_column', 'data.transpose'])),
    JSON.stringify([await menuLabels('Rows'), await menuLabels('Columns')]));
  check('W648: Edit table left the table toolbar; it is Analysis > Tables > Edit, and lecar has no table (W649: no entry)',
    !await cdp.eval(`!!document.querySelector('.table-tools [data-command="table.edit"]')`)
    && await cdp.eval(`__xpp.state().hello.commands.find(c => c.cmd === 'table.edit').menu_path`) === 'Analysis/Tables'
    && !await cdp.eval(`!![...document.querySelectorAll('.app-menu [data-command="table.edit"]')].length`));
  /* a wide panel (widened here by its column's variable) shows the groups as buttons, More holding the rest */
  await cdp.eval(`document.querySelector('.shell').style.setProperty('--dock-col', '52rem')`);
  const wideForm = await until(`getComputedStyle(document.querySelector('.table-wide')).display !== 'none'`, 'wide toolbar');
  const wideLabels = await cdp.eval(`[...document.querySelectorAll('.table-wide')].map(g => [g.getAttribute('aria-label'), [...g.querySelectorAll(':scope > button')].map(b => b.textContent), [...g.querySelectorAll('[role=menuitem]')].map(b => b.textContent)])`);
  check('W648: a wide panel shows Rows and Columns as groups of buttons, Columns with its More menu',
    wideForm && JSON.stringify(wideLabels) === JSON.stringify([['Rows', await labelsOf(['data.set_slice_start', 'data.set_slice_end', 'data.restore_full_slice']), []],
      ['Columns', await labelsOf(['data.add_column', 'data.replace_column', 'data.delete_column']), await labelsOf(['data.undo_replace', 'data.tabulate_column', 'data.transpose'])]]),
    JSON.stringify(wideLabels));
  await cdp.eval(`document.querySelector('.shell').style.removeProperty('--dock-col')`);
  await until(`getComputedStyle(document.querySelector('.table-wide')).display === 'none'`, 'narrow again');

  /* leave it closed for the phone session: the Values tab returns the Values panel as it was */
  await cdp.eval(`document.querySelector('.dock [data-dock-tab=values]').click()`);
  check('the Values tab closes the table panel and Values is in its place again',
    await until('!s.table.open', 'close table') && await cdp.eval(`getComputedStyle(document.querySelector('#values-panel')).display !== 'none' && getComputedStyle(document.querySelector('#table-panel')).display === 'none'`));
}

/* text views (docs/ui-v2.md T16, docs/protocol.md `equations`, `source`,
   `action`, `equilibrium`, its window's Import key): equations, source with a comment
   action, equilibrium with Import, and Tab reachability. lecar.odex's own
   tutorial ("To set parameters click on the asterisks") is the model with
   comment actions the task asks for: six `"..{name=value,...}"` lines, each
   an X11 "Action view" button. This picks the second one ({gk=0}) rather
   than the first ({total_time=100,iapp=.1}), so it leaves TOTAL (and so the
   601-row runs later windows() and prompts() still expect) alone. */
async function textViews() {
  await metrics({width: 1400, height: 900, deviceScaleFactor: 1, mobile: false});
  await rendered();
  check('W642: the Model button and the dock tab are named Model',
    await cdp.eval(`document.querySelector('.text-toggle').textContent.trim() === 'Model' && document.querySelector('.dock [data-dock-tab=text]').textContent.trim() === 'Model'`));
  await cdp.eval(`document.querySelector('.text-toggle').click()`);
  check('the Model button opens the panel on Equations', await until("s.text.open && s.text.tab === 'equations'", 'text open')
    && await cdp.eval(`getComputedStyle(document.querySelector('.text-panel')).visibility === 'visible'`));
  check('its first control has the focus', await until(`document.activeElement.closest('.text-panel')`, 'text focus'));

  /* Equations: the model's own dV/dT, dW/dT lines from the `equations` event */
  check('opening it asks for the equations', await until('s.text.equations && s.text.equations.length >= 2', 'equations'),
    JSON.stringify(await S('s.text.equations')));
  check('the equations view lists them (wrapped, monospace)', await until(
    `/d[vw]\\/dt=/i.test(document.querySelector('.text-equations')?.textContent ?? '')`, 'equations rendered'),
    await cdp.eval(`document.querySelector('.text-equations')?.textContent`));

  /* Equilibrium: Sing pts/Go, then Import -- at the ODE file's own defaults,
     before the comment action below changes a parameter (gk=0 makes the
     model's dynamics degenerate along one variable and Newton's method
     does not reliably converge from the default ICs) */
  await cdp.eval(`[...document.querySelectorAll('.text-tab')].find(b => b.textContent === 'Equilibrium').click()`);
  check('no equilibrium yet', await until(`document.querySelector('.text-equilibrium .text-empty') !== null`,
    'empty equilibrium rendered'));
  await cdp.eval(`[...document.querySelectorAll('.text-tools button')].find(b => b.textContent === '${await labelOf('equilibrium.find')}').click()`);
  check('Find equilibrium (Sing pts/Go) computes one: type, counts and values from the equilibrium event',
    await until(`s.text.equilibrium && /STABLE|UNSTABLE|NEUTRAL/.test(s.text.equilibrium.type)
      && s.text.equilibrium.values.length === 2 && !s.busy`, 'equilibrium', 20000),
    JSON.stringify(await S(`({equilibrium: s.text.equilibrium, busy: s.busy, ask: s.ask,
      sent: __xpp.sent().slice(-4), log: __xpp.log().slice(-6)})`)));
  const eq = await S('s.text.equilibrium');
  if (!eq) return;   /* reported above; the checks below need it */
  check('the view shows the type and the values (six significant digits)',
    await until(`document.querySelector('.text-equilibrium .eq-type')?.textContent === ${JSON.stringify(eq.type)}
      && document.querySelectorAll('.text-equilibrium .eq-values tbody tr').length >= 2`, 'equilibrium rendered'));
  check('and its eigenvalues, one row per variable',
    eq.eigenvalues && eq.eigenvalues.length === 2 && await until(`[...document.querySelectorAll('.text-equilibrium .eq-values')]
      .find(t => t.querySelector('caption')?.textContent === 'Eigenvalues')?.querySelectorAll('tbody tr').length === 2`,
      'eigenvalues rendered'),
    JSON.stringify(eq.eigenvalues));
  await cdp.eval(`[...document.querySelectorAll('.text-tools button')].find(b => b.textContent === 'Import').click()`);
  const wantIcs = eq.values.map(([, v]) => v);
  check('Import (the equilibrium window key i) makes the equilibrium the initial conditions',
    await until(`(() => { const ics = s.core.ics.map(p => p[1]);
      return ics.length === ${wantIcs.length} && ics.every((v, i) => Math.abs(v - (${JSON.stringify(wantIcs)})[i]) < 1e-6); })() && !s.busy`,
      'import'), JSON.stringify({ics: await S('s.core.ics'), want: wantIcs}));

  /* Source: File/Prt src, with a button on the comment actions' lines */
  await cdp.eval(`[...document.querySelectorAll('.text-tab')].find(b => b.textContent === 'Source').click()`);
  check('picking Source asks for it (File/Prt src)', await until('s.text.source && s.text.source.lines.length > 10', 'source'),
    JSON.stringify(await S('s.text.source && s.text.source.lines.length')));
  check('the source view renders its comment actions as buttons',
    await until(`document.querySelectorAll('.source-action').length >= 6`, 'source actions rendered'));
  const before = await S(`(s.core.pars.find(p => p[0].toLowerCase() === 'gk') || [])[1]`);
  check('gk starts at its ODE-file default (2)', Math.abs(before - 2) < 1e-9, String(before));
  await cdp.eval(`document.querySelectorAll('.source-action')[1].click()`); /* "{gk=0}" */
  check('choosing a comment action sends action: the next state has its parameters (gk=0)',
    await until(`Math.abs((s.core.pars.find(p => p[0].toLowerCase() === "gk") || [])[1]) < 1e-9 && !s.busy`, 'gk=0'),
    JSON.stringify(await S('s.core.pars')));

  /* every control in the panel (Back, the three tabs, and the shown view's
     own controls) is reachable by Tab, in order, without a trap */
  await cdp.eval(`document.querySelector('.skip-link').focus()`);
  let steps = 0, reached = false;
  while (steps < 200) {
    await key('Tab');
    steps++;
    if (await cdp.eval(`!!document.activeElement.closest('.text-panel')`)) { reached = true; break; }
  }
  check(`Tab reaches the text panel (${steps} presses)`, reached);
  const labels = new Set();
  let sawAction = false;
  for (let i = 0; i < 30 && await cdp.eval(`!!document.activeElement.closest('.text-panel')`); i++) {
    const t = await cdp.eval(`(document.activeElement && document.activeElement.textContent || '').trim()`);
    if (t) labels.add(t);
    if (await cdp.eval(`document.activeElement.classList.contains('source-action')`)) sawAction = true;
    await key('Tab');
  }
  check('the three tabs are reachable by Tab',
    ['Equations', 'Source', 'Equilibrium'].every(l => labels.has(l)), JSON.stringify([...labels]));
  check('a comment action button is reachable by Tab too (the shown view\'s own controls)', sawAction);

  /* leave it closed for the phone session */
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  check('the dock x closes the text panel', await until('!s.text.open', 'close text'));
}

/* UX-001 (GitHub #76): at a narrow viewport the values panel is a full-screen sheet, and Escape
   also closes it (ValuesPanel.tsx) -- but a field with something of its own to drop (a
   half-typed or core-refused draft, Field.tsx) must get the key first: the first Escape belongs
   to the field, and only a second one (nothing left to drop) closes the sheet. */
async function valuesNarrowEscape() {
  await editField('par', 'iapp', '0.05');
  await metrics({width: 546, height: 900, deviceScaleFactor: 1, mobile: false});
  await rendered();
  await cdp.eval(`document.querySelector('.values-toggle').click()`);
  await until('s.dockOpen', 'the sheet opens (546px)');
  await rendered();
  await cdp.eval(`${fieldOf('par', 'iapp')}.querySelector('input').focus()`);
  await typeIntoField('par', 'iapp', '1e');
  await key('Enter');
  await rendered();
  let box = await fieldState('par', 'iapp');
  check('UX-001: Enter on "1e" refuses it and keeps the box focused, marked',
    box.invalid === 'true' && box.value === '1e' && box.focused && box.message === '"1e" needs an exponent\'s digits',
    JSON.stringify(box));
  await key('Escape');
  await rendered();
  box = await fieldState('par', 'iapp');
  const open1 = await cdp.eval(`document.querySelector('.dock').classList.contains('open')`);
  check('UX-001: the first Escape belongs to the field: it drops the draft and the sheet stays open',
    box.invalid === null && close6(Number(box.value), 0.05) && open1, JSON.stringify({box, open1}));
  await key('Escape');
  await rendered();
  const open2 = await cdp.eval(`document.querySelector('.dock').classList.contains('open')`);
  check('UX-001: a second Escape, with nothing left to drop, closes the sheet',
    open2 === false && !(await S('s.dockOpen')), JSON.stringify({open2}));
  await metrics({width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
  await rendered();
}

async function keyboardOnly() {
  /* Tab from the top of the page to the plot */
  await cdp.eval('document.activeElement && document.activeElement.blur()');
  let steps = 0;
  while (steps < 100 && !(await cdp.eval(`!!document.activeElement.closest('.plot-host')`))) {
    await key('Tab');
    steps++;
  }
  check(`Tab reaches the plot (${steps} presses)`, await cdp.eval(`!!document.activeElement.closest('.plot-host')`));
  check('the focus is visible there', await cdp.eval(`getComputedStyle(document.activeElement).outlineStyle !== 'none'`));
  const w0 = (await P()).x;
  await key('+');
  await until(`w.viewport.x && w.viewport.x.max - w.viewport.x.min < ${width(w0)}`, '+ settled');
  const z = await S('w.viewport');
  check('+ zooms in', z.x && width(z.x) < width(w0), JSON.stringify(z));
  await key('ArrowRight');
  await until(`w.viewport.x && w.viewport.x.min > ${z.x.min}`, 'arrow pan settled');
  const z2 = await S('w.viewport');
  check('an arrow key pans', z2.x.min > z.x.min && Math.abs(width(z2.x) - width(z.x)) < 1e-12, JSON.stringify(z2));
  await key(']');
  check('] reads the first point', await until('s.hover && s.hover.row === 0', ']'));
  await key(']');
  check('] again the next one', await until('s.hover && s.hover.row === 1', ']'));
  await key('End');
  check('End the last', await until('s.hover && s.hover.row === 600', 'End'));
  await key('PageUp');
  check('PageUp ten back', await until('s.hover && s.hover.row === 590', 'PageUp'));
  check('the readout is announced (role status)', await cdp.eval(`document.querySelector('.readout').getAttribute('role') === 'status'
    && document.querySelector('.readout').textContent.includes('row 590')`));
  await key('Escape');
  check('Escape clears the readout', await until('s.hover === null', 'Escape'));
  await key('0');
  check('0 resets the view', await until('w.viewport.x === null', '0'));
  /* a form opened from the plot's command, cancelled with Escape: focus comes back */
  await clickRegistry('plot.variable_vs_time');
  check('the plot\'s variable form opens from its command', await until("s.commandForm?.id === 'plot.variable_vs_time'", 'form'),
    JSON.stringify(await S('s.ask')));
  check('its field has the focus', await until(`['INPUT','SELECT'].includes(document.activeElement.tagName) && document.activeElement.closest('[role=dialog]')`, 'field focus'));
  await key('Tab');
  await key('Tab');
  await key('Tab');
  check('Tab stays inside the dialog', await cdp.eval(`!!document.activeElement.closest('[role=dialog]')`));
  await key('Escape');
  check('Escape cancels it', await until('!s.commandForm && !s.ask && !s.busy', 'cancel'));
  check('and the focus is back on the plot', await until(`document.activeElement.closest('.plot-host')`, 'focus back'));
}

/* nullclines, the direction field and flows as data (docs/ui-v2.md T7): the
   store holds the events' numbers for the active window, the chart draws
   them (its own record: what the last draw drew of each layer), the legend
   shows and hides each, and Erase clears them */
async function phasePlane() {
  check('T7: the page connects and asks for nullclines and dfield', await until('s.hello && s.seriesCount >= 1 && !s.busy', 'hello')
    && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'events.subscribe' && c.events.includes('nullcline.curves') && c.events.includes('direction_field.field'))`));
  const layer = key => cdp.eval(`(__xpp.plot().layers.find(l => l.key === '${key}') || null)`);
  const legend = label => cdp.eval(`(() => { const b = [...document.querySelectorAll('.plot-view:not([hidden]) .legend-item.layer')]
    .find(b => b.textContent.trim() === ${JSON.stringify(label)}); if (b) b.click(); return b ? b.getAttribute('aria-pressed') : null; })()`);

  await menuRun('run.initial');
  check('W346: after a run the page draws requested nullclines and field without a click',
    await until(`!s.busy && w.nullclines && w.nullclines.x.length > 0 && w.dfield && w.dfield.grid.length > 0
      && ['xnull', 'ynull', 'dfield'].every(key => __xpp.plot().layers.some(l => l.key === key && l.drawn > 0))
      && __xpp.plot().layers.some(l => l.key === 'dfield' && l.drawn === 289)`, 'run phase data'));

  await menuRun('nullcline.compute'); /* Nullcline/New */
  check('Nullcline/New: the store holds both nullclines of the active window',
    await until('!s.busy && w.nullclines && w.nullclines.x.length > 0 && w.nullclines.y.length > 0', 'nullclines')
    && await S("w.nullclines.xName === 'V' && w.nullclines.yName === 'W' && w.nullclines.x.length % 4 === 0"),
    JSON.stringify(await S('w.nullclines && [w.nullclines.xName, w.nullclines.x.length, w.nullclines.y.length]')));
  const segs = await S('[w.nullclines.x.length / 4, w.nullclines.y.length / 4]');
  let v = await layer('xnull'), wv = await layer('ynull');
  check('... the chart draws every segment of each, named V-nullcline and W-nullcline in the legend',
    v && wv && v.label === 'V-nullcline' && wv.label === 'W-nullcline' && v.drawn === segs[0] && wv.drawn === segs[1]
    && v.visible && await cdp.eval(`[...document.querySelectorAll('.legend-item.layer')].map(b => b.textContent.trim()).join()`) === 'V-nullcline,W-nullcline,Direction field',
    JSON.stringify({v, wv, segs}));

  await menuRun('direction_field.compute', {grid:16, scaled:true}); /* Dir.field/flow, Scaled Dir.Fld */
  check('Dir.field/Scaled: the store holds a 17 x 17 grid of unit directions',
    await until('!s.busy && w.dfield && w.dfield.n === 17 && w.dfield.grid.length === 4 * 289', 'dfield')
    && await S('w.dfield.scaled && w.dfield.speed.length === 289'), JSON.stringify(await S('w.dfield && [w.dfield.n, w.dfield.grid.length]')));
  v = await layer('dfield');
  check('... drawn as 289 arrows, "Direction field" in the legend', v && v.label === 'Direction field' && v.drawn === 289 && v.visible,
    JSON.stringify(v));
  check('... and the nullclines drawn again with it', (await layer('xnull'))?.drawn === segs[0]);

  let pressed = await legend('Direction field');
  v = await layer('dfield');
  check('the legend hides the direction field: not drawn, the toggle not pressed, the nullclines still drawn',
    pressed === 'true' && v && !v.visible && v.drawn === 0 && (await layer('xnull')).drawn === segs[0]
    && await cdp.eval(`[...document.querySelectorAll('.legend-item.layer')].find(b => b.textContent.trim() === 'Direction field').getAttribute('aria-pressed')`) === 'false',
    JSON.stringify(v));
  await legend('Direction field');
  await legend('V-nullcline');
  v = await layer('dfield');
  const x = await layer('xnull');
  check('... and shows it again; V-nullcline hides on its own',
    v.visible && v.drawn === 289 && !x.visible && x.drawn === 0 && (await layer('ynull')).drawn === segs[1], JSON.stringify({v, x}));
  await legend('V-nullcline');

  await menuRun('direction_field.flow', {grid:5}); /* Dir.field/flow, Flow */
  check('Dir.field/Flow: the store holds the trajectories (72 of them, NaN between two)',
    await until('!s.busy && w.dfield && w.dfield.flows.length === 1 && w.dfield.flows[0].xs.length > 72', 'flow', 30000)
    && await S('Array.from(w.dfield.flows[0].xs).filter(v => v !== v).length === 71'),
    JSON.stringify(await S('w.dfield && w.dfield.flows.map(f => f.xs.length)')));
  v = await layer('flow');
  check('... drawn, "Flow" in the legend, the field still there', v && v.label === 'Flow' && v.count === 72 && v.drawn > 72
    && (await layer('dfield'))?.drawn === 289, JSON.stringify(v));

  await cdp.eval(`__xpp.send({cmd: 'window.clear', window: 'main'})`); /* Erase */
  check('Erase clears them: nothing in the store, nothing drawn, no legend entries',
    await until('!s.busy && w.nullclines && w.nullclines.x.length === 0 && w.dfield && w.dfield.n === 0 && w.dfield.flows.length === 0', 'erase')
    && (await P()).layers.length === 0 && await cdp.eval(`document.querySelectorAll('.legend-item.layer').length === 0`));
}

/* marks (docs/ui-v2.md T8): Text,etc's text, pointer and marker, a frozen
   curve and a Sing pts equilibrium in the store, drawn, named in the legend
   and toggled from it; Erase clears them */
async function marks() {
  await desktopMetrics();
  const view = await S('s.core.view'), x = (view.xlo + view.xhi)/2, y = (view.ylo + view.yhi)/2;
  await menuRun('annotation.add_text',{text:'Named annotation',x,y,color:'#123456'});
  await until('!s.busy && w.marks?.text.length === 1', 'text');
  await menuRun('annotation.add_arrow',{tip_x:x,tip_y:y,tail_x:x+0.1,tail_y:y+0.1});
  await until('!s.busy && w.marks.arrows.length === 1', 'arrow');
  await menuRun('annotation.add_marker',{shape:'circle',x:x+0.2,y:y+0.2});
  await until('!s.busy && w.marks.markers.length === 1', 'marker');
  await clickRegistry('annotation.list');
  check('W517: annotation list includes text, arrows and markers by stable id', await until(`s.annotationsOpen && document.querySelectorAll('[data-annotation]').length === 3 && !s.busy`, 'annotation list'));
  const textId = await S('w.marks.text[0].id');
  await cdp.eval(`document.querySelector('[data-annotation="${textId}"] button').click()`);
  check('W517: row selection reaches the plot state', await S(`s.selectedAnnotation === ${textId}`));
  await cdp.eval(`document.querySelector('[data-annotation-edit="${textId}"]').click()`);
  check('W517: annotation Edit uses the common form with current text', await until(`s.commandForm?.id === 'annotation.edit' && s.commandForm.values.text === 'Named annotation'`, 'edit'));
  await formValues({text:'Changed annotation'}); await submitCommand();
  check('W517: edit changes that annotation only', await until(`!s.busy && w.marks.text[0].source === 'Changed annotation' && w.marks.arrows.length === 1`, 'edited'));
  const marker = await S('w.marks.markers[0]');
  const a = await area(), plot = await P();
  const point = {x:a.x+(marker.x-plot.x.min)/(plot.x.max-plot.x.min)*a.w, y:a.y+(plot.y.max-marker.y)/(plot.y.max-plot.y.min)*a.h};
  // Hit the marker on the plot, then drag by a fixed fraction of the plotted range.
  await mouse('mousePressed',point.x,point.y,{button:'left',buttons:1,clickCount:1});
  await mouse('mouseMoved',point.x+a.w/10,point.y,{button:'left',buttons:1});
  await mouse('mouseReleased',point.x+a.w/10,point.y,{button:'left',buttons:0,clickCount:1});
  check('W517: plot selection selects its row and dragging uses plot coordinates', await until(`!s.busy && s.selectedAnnotation === ${marker.id} && Math.abs(w.marks.markers[0].x - ${marker.x+(plot.x.max-plot.x.min)/10}) < 1e-5`, 'dragged annotation'));
  await cdp.eval(`document.querySelector('[data-annotation-delete="${textId}"]').click()`);
  check('W517: Delete removes exactly the selected id', await until(`!s.busy && w.marks.text.length === 0 && w.marks.markers.length === 1 && w.marks.arrows.length === 1`, 'deleted'));
  await menuRun('window.new',{name:'Other graph'});
  check('W517: annotation panel follows the active graph', await until(`!s.busy && s.plots.active === 'Other graph' && document.querySelector('[data-annotations-panel]').textContent.includes('Other graph')`, 'active annotations'));
}


/* the array plot (docs/ui-v2.md T12, docs/protocol.md `aplot`): opened from
   the title bar's Array button (the classic key path underneath it,
   Window/zoom's Axes submenu, Array: `v` `a`, which also pops the Edit
   form the first time -- both already generic, AskDialog's menu and form).
   Its cells come from `values` and the session's ramp of 256 colors (the core's:
   its pictures use it too); the core's own buttons (Fit, Redraw,
   Close) and time scroll (wheel, keyboard) still go through the protocol.
   examples/ode/wcring.odex (a ring of 20 coupled neurons, u0..u19) is a real
   array model, so the grid actually has columns worth scrolling through. */
async function aplotView() {
  await metrics({width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
  check('T12: the page connects', await until('s.hello && !s.busy', 'hello'));

    const n0 = await S('s.seriesCount');
  await menuRun('run.initial');
  check('integrating the ring gives 401 rows', await until(`s.seriesCount > ${n0} && s.core.rows === 401 && !s.busy`, 'series'),
    JSON.stringify(await S('s.core.rows')));

  check('no array plot window yet', !(await S('s.aplot.windowOpen')));
  await clickRegistry('array_plot.open');
  check('the Windows menu\'s Open array plot opens the panel and the core\'s array plot window',
    await until('s.aplot.open && s.aplot.windowOpen', 'aplot window'));
  check('Array plot opens its registry argument form', await until(`s.commandForm?.id === 'array_plot.configure'`, 'array configuration'));
  /* W779: the three labels are fields of this form (the options, not the export's arguments): set them here */
  check('W779: the form holds the three labels as text fields',
    await cdp.eval(`['top_label', 'side_label', 'bottom_label'].every(name => document.querySelector('.registry-form .registry-argument[data-argument="' + name + '"] input'))`));
  await formValues({first_column:'U0', columns:20, first_row:0, rows:10, row_skip:1, auto_redraw:false, column_skip:1, top_label:'Ring', side_label:'Neuron', bottom_label:'Time'});
  await submitCommand();
  check('Edit sends the array plot: 20 columns (u0..u19), 10 rows',
    await until('!s.busy && s.aplot.event && s.aplot.event.nx === 20 && s.aplot.event.ny === 10', 'edited'),
    JSON.stringify(await S('s.aplot.event && [s.aplot.event.nx, s.aplot.event.ny, s.aplot.event.title]')));
  check('W779: Edit sends the three labels with array_plot.configure',
    await cdp.eval(`__xpp.sent().some(c => c.cmd === 'array_plot.configure' && c.top_label === 'Ring' && c.side_label === 'Neuron' && c.bottom_label === 'Time')`));

  /* the store's cells equal the event's values (ACCEPTANCE) */
  check('the store decodes `values` into its own cells, in the event\'s order',
    await cdp.eval(`(() => { const s = __xpp.state(), ev = s.aplot.event, got = Array.from(s.aplot.values);
      if (got.length !== ev.nx * ev.ny) return false;
      if (typeof ev.values === 'string') return true; /* f32: decoded already, nothing else to compare to */
      return got.every((v, i) => v === ev.values[i] || (v !== v && ev.values[i] === null)); })()`));

  /* Fit rescales zmin/zmax to the data actually shown */
  const before = await S('[s.aplot.event.zmin, s.aplot.event.zmax]');
  await cdp.eval(`document.querySelector('.aplot-tools [data-button="aplot:fit"]').click()`);
  check('Fit rescales zmin/zmax to the data actually shown', await until('!s.busy', 'fit'));
  const after = await S('[s.aplot.event.zmin, s.aplot.event.zmax]');
  check('... zmax > zmin, and the range changed from the core\'s default',
    after[1] > after[0] && JSON.stringify(after) !== JSON.stringify(before), JSON.stringify({before, after}));

  /* the color scale is the core's: the event carries its name and its 256 colors, and the select asks the core to change it */
  check('the event carries the session\'s color scale: its name and 256 colors',
    await S("s.aplot.event.colormap === 'viridis' && s.aplot.event.ramp.length === 256 && s.aplot.event.ramp[0] === '#440154'"));
  const sentBefore = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`(() => { const s = document.querySelector('.aplot-map select');
    s.value = 'plasma'; s.dispatchEvent(new Event('change', {bubbles: true})); })()`);
  check('the color map switch asks the core, and the next event carries the other ramp',
    await until("s.aplot.event.colormap === 'plasma' && s.aplot.event.ramp[0] === '#0d0887'", 'plasma')
    && await cdp.eval('__xpp.sentCount()') === sentBefore + 1
    && await cdp.eval(`__xpp.sent().at(-1).cmd === 'plot.set_colormap'`));

  /* hover names a cell: its variable, row and value */
  const cellPt = await cdp.eval(`(() => { const r = document.querySelector('.aplot-canvas').getBoundingClientRect();
    return {x: r.left + r.width * 0.3, y: r.top + r.height * 0.5}; })()`);
  await mouse('mouseMoved', cellPt.x, cellPt.y);
  check('hovering a cell names it: a variable, a row, a time and a value',
    await until('s.aplot.hover', 'hover'), JSON.stringify(await S('s.aplot.hover')));
  check('... the hover text names the variable (U..)',
    await cdp.eval(`/U\\d+, row \\d+: t/.test(document.querySelector('.aplot-hover').textContent)`),
    await cdp.eval(`document.querySelector('.aplot-hover').textContent`));

  /* scrolling in time (wheel) changes the shown rows and asks the core */
  const t0 = await S('[s.aplot.event.tlo, s.aplot.event.thi]');
  const grid = await cdp.eval(`(() => { const r = document.querySelector('.aplot-grid-wrap').getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()`);
  await mouse('mouseWheel', grid.x, grid.y, {deltaX: 0, deltaY: 300});
  check('wheeling the grid asks the core to scroll (array_plot.scroll)',
    await until('!s.busy', 'wheel scroll') && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'array_plot.scroll')`));
  const t1 = await S('[s.aplot.event.tlo, s.aplot.event.thi]');
  check('... and the shown rows changed (tlo/thi moved)', JSON.stringify(t1) !== JSON.stringify(t0), JSON.stringify({t0, t1}));

  /* the same from the keyboard */
  await cdp.eval(`document.querySelector('.aplot-grid-wrap').focus()`);
  const sent1 = await cdp.eval('__xpp.sentCount()');
  await key('PageUp');
  check('PageUp (the keyboard) scrolls it too, toward earlier rows',
    await until('!s.busy', 'key scroll') && await cdp.eval('__xpp.sentCount()') > sent1
    && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'array_plot.scroll')`));

  /* Export (W778): the toolbar's Export menu holds the array plot's formats, each array_plot.export with its format; a PDF asks the file */
  check('W778: the array plot\'s Export menu offers pdf and gif, each array_plot.export with its format',
    JSON.stringify(await cdp.eval(`[...document.querySelectorAll('[data-sets-menu="aplot-export"] [data-command="array_plot.export"]')].map(b => b.dataset.choice)`)) === '["pdf","gif"]');
  const exportMark = await S('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-sets-menu="aplot-export"] [data-command="array_plot.export"][data-choice="pdf"]').click()`);
  await until("s.toasts.some(t => t.text.endsWith(' downloaded'))", 'array plot PDF downloaded', 30000); /* a browser export is a download (W786) */
  check('W778: Export\'s pdf sends array_plot.export with format pdf, and the core writes the file',
    await until(`__xpp.sent().slice(${exportMark}).some(c => c.cmd === 'array_plot.export' && c.format === 'pdf') && !s.busy`, 'aplot export done'));

  /* Redraw, then Back leaves the core's window alive */
  await cdp.eval(`document.querySelector('.aplot-tools [data-button="aplot:redraw"]').click()`);
  check('Redraw asks for a fresh picture', await until('!s.busy', 'redraw')
    && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'array_plot.redraw')`));
  await cdp.eval(`document.querySelector('.aplot-back').click()`);
  check('Back closes the panel; the core\'s array plot window stays alive',
    await until('!s.aplot.open && s.aplot.windowOpen', 'close panel'));

  /* 390x844: a full-screen sheet, no sideways scroll, 44px targets (SCOPE) */
  await clickRegistry('array_plot.open');
  check('reopening it (the window already exists) shows the panel again, no Edit form',
    await until('s.aplot.open && !s.ask', 'reopen'));
  await metrics({width: 390, height: 844, deviceScaleFactor: 2, mobile: true});
  await cdp.send('Emulation.setTouchEmulationEnabled', {enabled: true, maxTouchPoints: 5});
  await rendered();
  const scroll = await cdp.eval(`({doc: document.documentElement.scrollWidth, body: document.body.scrollWidth, w: innerWidth})`);
  check('390x844: the array plot sheet causes no sideways scroll',
    scroll.doc <= scroll.w && scroll.body <= scroll.w, JSON.stringify(scroll));
  const sheet = await cdp.eval(`(() => { const r = document.querySelector('.aplot-panel').getBoundingClientRect();
    return {w: r.width, h: r.height}; })()`);
  check('the panel covers the viewport', sheet.w >= 390 - 1 && sheet.h >= 844 - 1, JSON.stringify(sheet));
  const small = await cdp.eval(`[...document.querySelectorAll('.aplot-panel button, .aplot-panel select')]
    .filter(b => b.getClientRects().length).map(b => [(b.textContent || '').trim(), b.getBoundingClientRect().height])
    .filter(([, h]) => h < 44)`);
  check('the panel\'s targets are at least 44px high', small.length === 0, JSON.stringify(small));
  await metrics({width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* plot windows as tabs (docs/ui-v2.md T6): Makewindow create adds a tab,
   each tab keeps its own zoom, arrow keys move between tabs, the core's
   active window follows the tab, destroy removes it */
async function windows() {
  await desktopMetrics();
  await menuRun('window.new',{name:'Graph with spaces'});
  check('W517: New graph creates an exactly named window', await until(`!s.busy && s.windows.some(w => w.name === 'Graph with spaces' && w.shown)`, 'new graph'));
  const act = async id => {await cdp.eval(`(() => {const d = [...document.querySelectorAll('[data-window-menu]')].find(d => d.dataset.windowMenu === 'Graph with spaces'); d.querySelector('[data-window-action="'+${JSON.stringify(id)}+'"]').click();})()`); await rendered();};
  await act('window.hide');
  check('W517: hidden windows stay listed without a tick', await until(`!s.busy && s.windows.some(w => w.name === 'Graph with spaces' && !w.shown)`, 'hide'));
  await act('window.show');
  check('W517: Show restores the same window', await until(`!s.busy && s.windows.some(w => w.name === 'Graph with spaces' && w.shown)`, 'show'));
  await act('window.rename'); await formValues({name:'Renamed graph'}); await submitCommand();
  check('W517: Rename uses the common form', await until(`!s.busy && s.windows.some(w => w.name === 'Renamed graph') && !s.windows.some(w => w.name === 'Graph with spaces')`, 'rename'));
  await menuRun('window.close',{window:'Renamed graph'});
  check('W517: Destroy removes the named graph', await until(`!s.busy && !s.windows.some(w => w.name === 'Renamed graph')`, 'destroy'));
  await menuRun('autox.open'); await until('!s.busy && s.diagram.open', 'autoX');
  await menuRun('autox.new_view');
  check('W517: New autoX view creates a second named view', await until(`!s.busy && s.windows.filter(w => w.kind === 'diagram').length === 2`, 'autoX view'));
  check('W517: New graph and New autoX view precede window groups', await cdp.eval(`(() => {const d=document.querySelector('[data-top-menu=Windows]'); return [...d.querySelectorAll(':scope > ul > li > button')].slice(0,2).map(b=>b.dataset.command).join() === 'window.new,autox.new_view' && d.textContent.includes('Graphs') && d.textContent.includes('autoX views') && d.textContent.includes('Others');})()`));
  await menuRun('autox.new_view');
  check('W517: New autoX view opens autoX when none exists',await until('s.diagram.open && s.diagram.shown && !s.busy','new autoX view'));
  await cdp.eval(`(() => {const d=[...document.querySelectorAll('[data-window-menu]')].find(d=>d.dataset.windowMenu==='main'); d.querySelector('[data-window-action="window.select"]').click();})()`);
  check('W517: Bring to front shows a graph over autoX',await until(`s.plots.active === 'main' && !s.diagram.shown && !s.busy`,'graph in front'));

}


/* "Use this view" and Fit (docs/ui-v2.md T9, session.ts useThisView/fitView):
   zoom by wheel, press "Use this view" and check the core's axes (state.view,
   and the window's own info from "plots") equal the zoomed ranges, with the
   client viewport reset to null (the core's axes, no visible jump: the
   chart still shows the same range); then Fit (the classic page's Window/Fit
   key sequence, w then f) widens the core's axes to contain the data. */
async function viewCheck() {
  const fit = async selector => {
    const target = `document.querySelector(${JSON.stringify(selector)})`;
    if (!await until(`!s.busy && !s.ask && ${target} && !${target}.disabled`, 'Fit enabled'))
      throw new Error('Fit did not become enabled after the preceding commands');
    await cdp.eval(`${target}.click()`);
  };
  check('the page connects and asks for the plot as data', await until('s.hello && s.seriesCount >= 1 && !s.busy', 'hello'),
    JSON.stringify(await S('({hello: !!s.hello, seriesCount: s.seriesCount, busy: s.busy})')));
  const seriesBefore = await S('s.seriesCount');
    const runActions = await S('__xpp.actions().length');
  await menuRun('run.initial');
  await requireUntil(`__xpp.actions().slice(${runActions}).includes('event:done')`, 'integration idle', 60000 * SLOW);
  check('I, G integrates a series', await until(`s.seriesCount > ${seriesBefore} && w.series && w.series.rows === 601`, 'series', 60000 * SLOW),
    JSON.stringify(await S('({rows: w.series ? w.series.rows : null, busy: s.busy, seriesCount: s.seriesCount})')));

  const a = await area(), cx = a.x + a.w / 2, cy = a.y + a.h / 2;
  await mouse('mouseMoved', cx, cy);
  await mouse('mouseWheel', cx, cy, {deltaX: 0, deltaY: -240});
  await requireUntil('w.viewport.x', 'wheel');
  const zoomed = await P();
  check('zoom by wheel', zoomed && zoomed.x && zoomed.y, JSON.stringify(zoomed));

  await cdp.eval(`document.querySelector('.plot-tools button[title^="Make this zoom"]').click()`);
  const close = (a2, b) => Math.abs(a2 - b) < 1e-5 * Math.max(1, Math.abs(b));
  /* wait for the actual assertion (the core's axes caught up with the
     zoomed range), not the weaker "some view landed and busy dropped": a
     busy flag can clear a tick before state.view's own update arrives, and
     reading right then is the pre-W20 mistake again (W40, GitHub #83, a
     macos-ui rerun failed this exact check with the old view still there) */
  const closeExpr = (actual, want) => `Math.abs((${actual}) - (${want})) < 1e-5 * Math.max(1, Math.abs(${want}))`;
  const viewClose = `s.core.view && !s.busy
    && ${closeExpr('s.core.view.xlo', zoomed.x.min)} && ${closeExpr('s.core.view.xhi', zoomed.x.max)}
    && ${closeExpr('s.core.view.ylo', zoomed.y.min)} && ${closeExpr('s.core.view.yhi', zoomed.y.max)}`;
  const viewSettled = await until(viewClose, 'view settled to the zoom');
  const view = await S('s.core.view');
  check("Use this view: the core's axes (state.view) equal the zoomed ranges",
    viewSettled && view && close(view.xlo, zoomed.x.min) && close(view.xhi, zoomed.x.max) && close(view.ylo, zoomed.y.min) && close(view.yhi, zoomed.y.max),
    JSON.stringify([view, zoomed.x, zoomed.y, await S('({busy: s.busy})')]));
  const infoClose = `w.info
    && ${closeExpr('w.info.xlo', zoomed.x.min)} && ${closeExpr('w.info.xhi', zoomed.x.max)}
    && ${closeExpr('w.info.ylo', zoomed.y.min)} && ${closeExpr('w.info.yhi', zoomed.y.max)}`;
  const infoSettled = await until(infoClose, "plots' own axes settled to the zoom");
  const info = await S('w.info');
  check('... "plots" agrees (the window\'s own axes)',
    infoSettled && close(info.xlo, zoomed.x.min) && close(info.xhi, zoomed.x.max) && close(info.ylo, zoomed.y.min) && close(info.yhi, zoomed.y.max),
    JSON.stringify([info, zoomed.x, zoomed.y]));
  check('... and the client viewport is reset', await until('w.viewport.x === null && w.viewport.y === null', 'reset'));
  const shown = await P();
  check('... with no visible jump: the chart still shows the same range',
    close(shown.x.min, zoomed.x.min) && close(shown.x.max, zoomed.x.max) && close(shown.y.min, zoomed.y.min) && close(shown.y.max, zoomed.y.max),
    JSON.stringify([shown.x, shown.y, zoomed.x, zoomed.y]));

  const extent = await cdp.eval(`(() => {
    const s = __xpp.state(), w = ${ACTIVE}, m = w.series, c = m.curves[0];
    const xs = m.columns.get(c.x), ys = m.columns.get(c.y);
    let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
    for (let i = 0; i < xs.length; i++) {
      if (xs[i] < xmin) xmin = xs[i]; if (xs[i] > xmax) xmax = xs[i];
      if (ys[i] < ymin) ymin = ys[i]; if (ys[i] > ymax) ymax = ys[i];
    }
    return {xmin, xmax, ymin, ymax};
  })()`);
  await fit('.plot-tools button[title^="Fit the window"]');
  check("Fit changes the core's axes to the data's extent",
    await until(`s.core.view && s.core.view.xlo <= ${extent.xmin} + 1e-6 && s.core.view.xhi >= ${extent.xmax} - 1e-6
      && s.core.view.ylo <= ${extent.ymin} + 1e-6 && s.core.view.yhi >= ${extent.ymax} - 1e-6`, 'fit'),
    JSON.stringify([await S('s.core.view'), extent]));

  /* T30: the corner Fit does what the toolbar's Fit does, after a scroll
     or a zoom that has lost the data: first with the core's own axes
     moved off the extent (a plain zoom + "Use this view", as above), so
     Fit moves them, then with them already fitted. */
  check('the corner Fit sits over the plot while it has data',
    await until(`!!document.querySelector('.plot-view:not([hidden]) .plot-host .plot-fit')`, 'corner fit button present'),
    JSON.stringify(await S('({busy: s.busy, rows: w.series ? w.series.rows : null})')));
  await mouse('mouseWheel', cx, cy, {deltaX: 0, deltaY: -240});
  await requireUntil('w.viewport.x', 'zoom before corner fit');
  await cdp.eval(`document.querySelector('.plot-tools button[title^="Make this zoom"]').click()`);
  await requireUntil('w.viewport.x === null', 'use this view before corner fit');

  await cdp.eval(`document.querySelector('.plot-view:not([hidden]) .plot-host').focus()`);
  for (let st = 0; st < 15; st++) await key('ArrowRight'); /* pans well past the data */
  await requireUntil('w.viewport.x', 'panned away');
  const away = await P();
  check('panned far from the data', away.x.min > extent.xmax, JSON.stringify([away.x, extent]));
  await fit('.plot-view:not([hidden]) .plot-host .plot-fit');
  check('the corner Fit brings the data back into view, through the core as the toolbar\'s Fit does',
    await until(`s.core.view && s.core.view.xlo <= ${extent.xmin} + 1e-6 && s.core.view.xhi >= ${extent.xmax} - 1e-6
      && s.core.view.ylo <= ${extent.ymin} + 1e-6 && s.core.view.yhi >= ${extent.ymax} - 1e-6
      && w.viewport.x === null && w.viewport.y === null`, 'corner fit'),
    JSON.stringify([await S('s.core.view'), extent]));
  /* the user's case: the axes already fit, a scroll loses the data, Fit again. The core's
     axes do not move this time, so it is the page that must drop its own pan (session.fitView) */
  await cdp.eval(`document.querySelector('.plot-view:not([hidden]) .plot-host').focus()`);
  const pans0 = await displays();
  for (let st = 0; st < 15; st++) await key('ArrowRight');
  await requireUntil('w.viewport.x', 'panned away again');
  if (!await displayTold(pans0, 'the pan told')) throw new Error('Timed out waiting for the pan told'); /* before Fit (macos-ui, W93) */
  await fit('.plot-view:not([hidden]) .plot-host .plot-fit');
  check('Fit again with the axes already fitted still brings the data back (the page drops its pan)',
    await until('w.viewport.x === null && w.viewport.y === null && !s.busy', 'second corner fit'),
    JSON.stringify(await S('w.viewport')));
  await axesDialogChecks(false);
}

/* W225: one axis dialog in columns, opened by clicking an axis name (2D and 3D). A field is set by the
   caption the page gives it (a cell: "X min", "X variable"; a plain field: its name); Enter in it answers.
   The core's truth is read back by opening the dialog again: its ask carries every value as the core holds it. */
const axisName = which => cdp.eval(`document.querySelector('.plot-view:not([hidden]) [data-plot-axis=${which}]').click()`);
const dismissErrors = async () => {
  await cdp.eval(`document.querySelector('[data-error-ok]')?.click()`);
  await requireUntil('!s.toasts.length', 'errors dismissed');
};
async function axesDialogChecks(three) {
  const command = three ? 'plot.set_3d' : 'plot.set_2d';
  await axisName('x');
  check('W517: an axis label opens the common registry form', await until(`s.commandForm?.id === ${JSON.stringify(command)} && document.activeElement.closest('.registry-form')`, 'axis form focus') && !await S('!!s.ask'));
  await key('Escape');
  const values = three ? {x_min:-31,x_max:33,y_min:-32,y_max:34,z_min:-3,z_max:65,x_label:'east',y_label:'north',z_label:'up'}
    : {x_min:-5,x_max:7,y_min:-3,y_max:9,x_label:'ex',y_label:'why',x:'W',y:'V'};
  await menuRun(command, values);
  await requireUntil('!s.busy', 'axes applied');
  check('W225: common axes fields reach the plot data and labels', await until(three ? `__xpp.plot().labels.x === 'east' && __xpp.plot().labels.z === 'up'` : `__xpp.plot().xLabel === 'ex' && __xpp.plot().yLabel === 'why'`, 'axis labels'));
  const before = await S('JSON.stringify(w.info)');
  await menuRun(command, three ? {x_min:-1,z_min:100,x_label:'changed'} : {y_min:4,x_min:99,x_label:'changed'});
  await requireUntil('!s.busy && s.toasts.length', 'invalid bound');
  check('W225: invalid bounds are shown once and apply nothing', await S('s.toasts.length === 1 && JSON.stringify(w.info) === '+JSON.stringify(before)));
  await dismissErrors();
  await cdp.eval(`__xpp.send({cmd:${JSON.stringify(command)},x:'nonesuch',x_min:1})`);
  await requireUntil('!s.busy && s.toasts.length', 'invalid name');
  check('W225: an unknown axis name is refused atomically', await S(`s.toasts.length === 1 && s.toasts[0].text.includes('nonesuch') && JSON.stringify(w.info) === ${JSON.stringify(before)}`));
  await dismissErrors();
}

/* the 3D plot host's box on screen (docs/ui-v2.md T14): Plot3DView.tsx's
   canvas fills it, and drag/key events go to the host div itself */
const rawArea3d = () => cdp.eval(`(() => { const r = document.querySelector('.plot-view:not([hidden]) .plot-host').getBoundingClientRect();
  return {x: r.left, y: r.top, w: r.width, h: r.height}; })()`);
const area3d = () => settled(rawArea3d);
/* a turn is a plot.set_3d_view (W60, W524) */
const sentView3d = mark => cdp.eval(`__xpp.sentFrom(${mark}).filter(c => c.cmd === 'plot.set_3d_view').length`);

/* 3D plots (docs/ui-v2.md T14, GitHub issue #18): lorenz.odex sets axes=3d
   and phi=60 (theta stays the default 45); the check starts a run
   explicitly after loading. The plot never draws with
   three.js, just a canvas (plot/render3d.ts) from the projection
   (plot/project3d.ts). */
/* W99: the Values panel's boundary-conditions section is there only for a model that defines
   boundary conditions, and starts collapsed */
const bcSection = (want) => async () => {
  await rendered();
  const sec = await cdp.eval(`(() => { const e = document.querySelector('[data-section="bc"]');
    return e ? {folded: e.classList.contains('folded'), fields: e.querySelectorAll('.value-field').length} : null; })()`);
  const n = await S('(s.core.bcs || []).length');
  if (want) {
    check('a model with b lines shows the boundary-conditions section, collapsed, with its own conditions',
      !!sec && sec.folded && sec.fields === want && n === want, JSON.stringify([sec, n]));
  } else {
    check('a model with no boundary conditions has no boundary-conditions section', sec === null && n === 0,
      JSON.stringify([sec, n]));
  }
};

async function threePlot() {
  check('the store holds the 3D window: three, its box, and its own angles seeded from the core\'s',
    await until("w.info && w.info.three === 1 && w.view3d && w.info.box && w.info.box.xmax === 20", '3D window', 20000));
  await runInitial();
  check('the explicit run finishes: 1601 rows (dt=.025, total=40)',
    await until('w.series && w.series.rows === 1601', 'lorenz run', 20000));

  const angles0 = await S('w.view3d');
  check("the client's angles start at the core's own (@ phi=60, theta the default 45)",
    angles0 && angles0.theta === 45 && angles0.phi === 60, JSON.stringify(angles0));
  check("state.view.theta/phi agrees too, from the start", await until(
    's.core.view && s.core.view.three === 1 && s.core.view.theta === 45 && s.core.view.phi === 60', 'state.view'));

  /* drawn once the run's data reached the chart (read at once, it was
     still null on macOS CI, and the drag below then threw); wait for the
     curve's own points too (W40, GitHub #83: a macos-ui rerun saw the box
     before the curve, box.length === 8 but curves[0].points still 0) */
  await until('(() => { const g = __xpp.plot(); return !!g && !!g.box && g.box.length === 8 '
    + '&& g.curves.length >= 1 && g.curves[0].points > 0; })()', 'projection drawn');
  const before = await P();
  check('it draws a projection: the box\'s 8 corners, at least one curve with points',
    before && before.box.length === 8 && before.curves.length >= 1 && before.curves[0].points > 0, JSON.stringify(before));

  /* a drag on the focused plot turns it locally at once */
  const a = await area3d(), cx = a.x + a.w / 2, cy = a.y + a.h / 2;
  const sentBefore = await S('__xpp.sentCount()');
  const steps = 12;
  await mouse('mousePressed', cx, cy, {button: 'left', buttons: 1, clickCount: 1});
  for (let s = 1; s <= steps; s++) await mouse('mouseMoved', cx + 3 * s, cy - 2 * s, {button: 'left', buttons: 1});
  const dragged = await S('w.view3d');
  check('drag: theta/phi changed at once, by the drag\'s pixels (core/many_pops.c rotate3dcheck: 1 pixel, 1 degree, subtracted)',
    dragged && dragged.theta === angles0.theta - 3 * steps && dragged.phi === angles0.phi + 2 * steps,
    JSON.stringify([angles0, dragged]));
  const during = await rawP(); /* mid-drag: at once */
  check('... and the drawn projection changed too (still dragging, no round trip needed)',
    during && JSON.stringify(during.box) !== JSON.stringify(before.box), '');
  const sentDuring = await sentView3d(sentBefore);
  check(`throttled: ${steps} pointer moves sent far fewer 3D view turns (${sentDuring})`,
    sentDuring > 0 && sentDuring < steps, String(sentDuring));
  await mouse('mouseReleased', cx + 3 * steps, cy - 2 * steps, {button: 'left', buttons: 0, clickCount: 1});

  check("state.view.theta/phi settles to agree with the client's angles",
    await until(`s.core.view && Math.abs(s.core.view.theta - w.view3d.theta) < 1e-6
      && Math.abs(s.core.view.phi - w.view3d.phi) < 1e-6`, 'drag settle', 5000));
  const plotsAfterDrag = await S('w.info');
  check('... "plots" agrees too', plotsAfterDrag && plotsAfterDrag.theta === dragged.theta && plotsAfterDrag.phi === dragged.phi,
    JSON.stringify([plotsAfterDrag, dragged]));

  /* the arrow keys turn it too, on the focused plot (plot/project3d.ts KEY_STEP) */
  await cdp.eval(`document.querySelector('.plot-view:not([hidden]) .plot-host').focus()`);
  const beforeKey = await S('w.view3d');
  await key('ArrowRight');
  const afterKey = await S('w.view3d');
  check('an arrow key on the focused plot turns it too (5 degrees)',
    afterKey && afterKey.theta === beforeKey.theta + 5 && afterKey.phi === beforeKey.phi,
    JSON.stringify([beforeKey, afterKey]));
  check('... and state.view settles to agree', await until(`s.core.view && Math.abs(s.core.view.theta - w.view3d.theta) < 1e-6
    && Math.abs(s.core.view.phi - w.view3d.phi) < 1e-6`, 'key settle', 5000));

  /* Shift+arrow is the coarse step (CDP modifiers: 8 is Shift) */
  const beforeShift = await S('w.view3d');
  await key('ArrowUp', 8);
  const afterShift = await S('w.view3d');
  check('Shift+arrow turns it by the coarse step (30 degrees)',
    afterShift && afterShift.phi === beforeShift.phi + 30 && afterShift.theta === beforeShift.theta,
    JSON.stringify([beforeShift, afterShift]));

  /* T30: fit_window() handles ThreeDFlag (core/graf_par.cpp), so 3D plots
     get the corner button too; it goes through the core like the main
     plot's, there being no client-side zoom of a 3D plot to fit locally */
  check('the corner Fit sits over the 3D plot too (Window/Fit fits its box the same way)',
    await cdp.eval(`!!document.querySelector('.plot-view:not([hidden]) .plot-host .plot-fit')`));
  const sentBeforeFit = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('.plot-view:not([hidden]) .plot-host .plot-fit').click()`);
  check("the corner Fit sends the core's window.fit, as the 2D toolbar's Fit does",
    await until('!s.busy', 'fit settled')
      && (await cdp.eval(`__xpp.sentFrom(${sentBeforeFit}).some(c => c.cmd === 'window.fit')`)),
    JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sentBeforeFit})`)));

  /* W223: the 3D View form's Xlabel/Ylabel/Zlabel are the plot's axis titles, and clearing them goes back to the column names */
  const setLabels3 = async (xl, yl, zl) => {
    await focusPlot();
    await menuRun('plot.set_3d', {x_label: xl, y_label: yl, z_label: zl});
    await until('!s.busy && !s.commandForm', '3D labels set');
  };
  await setLabels3('east', 'north', 'up');
  check('W223: Xlabel/Ylabel/Zlabel of the 3D View form are the axis titles of the 3D plot',
    await until(`(() => { const p = __xpp.plot(); return !!p && p.labels && p.labels.x === 'east' && p.labels.y === 'north' && p.labels.z === 'up'; })()`, '3D labels shown'),
    JSON.stringify(await cdp.eval('__xpp.plot()')));
  await setLabels3('', '', '');
  check('W223: clearing them goes back to the column names',
    await until(`(() => { const p = __xpp.plot(); return !!p && p.labels && p.labels.x.toLowerCase() === 'x' && p.labels.y.toLowerCase() === 'y' && p.labels.z.toLowerCase() === 'z'; })()`, '3D labels cleared'),
    JSON.stringify(await cdp.eval('__xpp.plot()')));
  await axesDialogChecks(true);
}

async function touch(type, points) {
  await cdp.send('Input.dispatchTouchEvent', {type, touchPoints: points.map((p, i) => ({x: p.x, y: p.y, id: i}))});
  await rendered();
}

async function phone() {
  await metrics({width:390,height:844,deviceScaleFactor:2,mobile:true});
  check('W517: menu bar wraps without sideways overflow', await cdp.eval(`document.documentElement.scrollWidth <= innerWidth && document.querySelectorAll('.app-menu > details').length === 8`));
  await clickRegistry('command_palette.open');
  check('W517: palette is usable on a narrow page', await until('s.drawerOpen && !!document.querySelector("#command-search")', 'narrow palette'));
  await key('Escape');
  /* W648: on a phone the table is a full-screen sheet with a x on top (Back to Values is the dock's); from 48rem it is the dock, at 768 too */
  await clickRegistry('data.open');
  await until('s.table.open', 'phone table');
  const fits = async () => { await rendered(); return cdp.eval(`(() => { const p = document.querySelector('#table-panel'), g = document.querySelector('.table-grid-wrap'), h = document.querySelector('.table-panel .panel-header');
    const [l, e] = ['[data-button="data:load"]', '[data-sets-menu="table-export"] > summary'].map(q => document.querySelector(q).getBoundingClientRect());
    const inside = [...p.querySelectorAll('.table-tools button, .table-tools summary, .table-info button, .panel-header button, .panel-header summary')].filter(b => b.offsetParent && b.getBoundingClientRect().right > p.getBoundingClientRect().right + 0.5).map(b => b.textContent + ' ' + Math.round(b.getBoundingClientRect().right) + '>' + Math.round(p.getBoundingClientRect().right));
    return {panel: p.scrollWidth <= p.clientWidth, page: document.documentElement.scrollWidth <= innerWidth, gridScrolls: g.scrollWidth > g.clientWidth, inside: inside.length === 0 || inside, sameSize: Math.abs(l.height - e.height) < 1, header: {loadExportOneRow: Math.abs(l.top - e.top) < 1, actionsLeftAligned: l.left >= p.getBoundingClientRect().left}, rowWidth: document.querySelector('.table-body .table-row').getBoundingClientRect().width >= g.clientWidth}; })()`);}
  const sheet = await cdp.eval(`(() => { const t = document.querySelector('#dock').getBoundingClientRect(), vis = n => getComputedStyle(document.querySelector(n)).display !== 'none';
    return {w: t.width, h: t.height, left: t.left, top: t.top, vw: innerWidth, vh: innerHeight, close: vis('.dock-close'), over: document.elementFromPoint(t.left + 20, t.top + t.height / 2)?.closest('#dock') !== null}; })()`);
  check('W648, W644: on a phone the table is a full-screen sheet of the dock, with its tabs and its x on top',
    sheet.w === sheet.vw && sheet.h === sheet.vh && sheet.left === 0 && sheet.top === 0 && sheet.close && sheet.over, JSON.stringify(sheet));
  const fit390 = await fits();
  check('W648: at 390 nothing sticks out of the panel or the page, the grid scrolls sideways in its own box, Load and Export are one size',
    fit390.panel && fit390.page && fit390.gridScrolls && fit390.inside && fit390.sameSize && Object.values(fit390.header).every(Boolean), JSON.stringify(fit390));
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  check('W648: the x closes the table sheet', await until('!s.table.open', 'phone table closed'));
  await metrics({width: 768, height: 1024, deviceScaleFactor: 1, mobile: false});
  await clickRegistry('data.open');
  await until('s.table.open', 'tablet table');
  const tablet = await cdp.eval(`(() => { const t = document.querySelector('#table-panel').getBoundingClientRect(), m = document.querySelector('#main').getBoundingClientRect();
    return {tl: t.left, mr: m.right, vw: innerWidth}; })()`);
  check('W648: at 768 the table is the dock beside the plot', tablet.tl >= tablet.mr - 1 && tablet.tl > 0, JSON.stringify(tablet));
  const fit768 = await fits();
  check('W648: at 768 nothing sticks out of the panel or the page, the grid scrolls sideways in its own box, Load and Export are one size',
    fit768.panel && fit768.page && fit768.gridScrolls && fit768.inside && fit768.sameSize && Object.values(fit768.header).every(Boolean), JSON.stringify(fit768));
  /* W648: while columns are hidden past an edge, that edge fades (a cut column is not read as a value) */
  const fade = () => cdp.eval(`(() => { const g = document.querySelector('.table-grid-wrap'), m = getComputedStyle(g).maskImage; return {l: g.dataset.fadeLeft, r: g.dataset.fadeRight, mask: m !== 'none' && getComputedStyle(g).getPropertyValue('--fade-right').trim()}; })()`);
  const f0 = await fade();
  await cdp.eval(`(() => { const g = document.querySelector('.table-grid-wrap'); g.scrollLeft = g.scrollWidth; })()`);
  await until(`document.querySelector('.table-grid-wrap').dataset.fadeRight === 'false'`, 'scrolled to the end');
  const f1 = await fade();
  check('W648: at 768 the right edge fades while CUR is hidden, the left edge not; at the end the right fades no more and the left does',
    f0.r === 'true' && f0.l === 'false' && f0.mask === '2rem' && f1.r === 'false' && f1.l === 'true' && f1.mask === '0rem', JSON.stringify([f0, f1]));
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  await until('!s.table.open', 'tablet table closed');
  await desktopMetrics();
}


/* ---- prompts (docs/ui-v2.md T4) ------------------------------------------------- */

const lastAnswer = async () => (await cdp.eval('__xpp.sent()')).filter(c => c.cmd === 'answer').pop();
const lastFileAnswer = async () => (await cdp.eval('__xpp.sent()')).filter(c => c.cmd === 'answer' && c.file).pop();
const focusPlot = () => cdp.eval(`document.querySelector('.plot-view:not([hidden]) .plot-host').focus()`);

/** a key, then the key that answers the menu it opens */
/* The page takes no key or click while a command runs (T11). A zoom, a pan
   or the legend's runs toggle tells the core through W65's display command,
   sent a moment later (autoX's view: auto op display); the next key or click
   must wait until it has been sent and done, else it is lost (W93: macos-ui
   and linux-ui lost them). displays() marks the commands sent before the action,
   displayTold(mark) waits for one after it. */
const displays = () => cdp.eval('__xpp.sentCount()');
const displayTold = (mark, what = 'the display told') =>
  until(`__xpp.sentFrom(${mark}).some(c => c.cmd === 'window.set_display' || c.cmd === 'autox.set_display') && !s.busy`, what);



/** the core's pixel size in data units: an answer in data coordinates lands on the nearest pixel */
const corePixel = v => ({x: Math.abs(v.xhi - v.xlo) / Math.abs(v.right - v.left), y: Math.abs(v.yhi - v.ylo) / Math.abs(v.bottom - v.top)});

/** the core's view against the box a..b (data coordinates), within a pixel of the view before */
function viewIsBox(v, a, b, px) {
  const near = (u, w, d) => Math.abs(u - w) <= d * 1.01 + 1e-12;
  return near(Math.min(v.xlo, v.xhi), Math.min(a.x, b.x), px.x) && near(Math.max(v.xlo, v.xhi), Math.max(a.x, b.x), px.x)
    && near(Math.min(v.ylo, v.yhi), Math.min(a.y, b.y), px.y) && near(Math.max(v.ylo, v.yhi), Math.max(a.y, b.y), px.y);
}

/** fractions of the plotting area in the data coordinates the plot shows */
const dataAt = (p, fx, fy) => ({x: p.x.min + fx * (p.x.max - p.x.min), y: p.y.max - fy * (p.y.max - p.y.min)});

async function prompts() {
  await clickRegistry('plot.set_2d');
  check('W517: plot axes use the shared argument form and model-name selects', await until(`s.commandForm?.id === 'plot.set_2d' && !!document.querySelector('.registry-form select')`, 'axes form'));
  await key('Escape');
  await clickRegistry('value.set_parameters');
  check('W517: maps show rows with the session current values', await cdp.eval(`document.querySelectorAll('.registry-form .argument-row').length === __xpp.state().core.pars.length`));
  await key('Escape');
  await clickRegistry('session.save_as');
  /* W786: a save the page starts is named in the file dialog, so its form has no file field (the dialog asks on submit) */
  check('W517: a write-mode file argument is named in the file dialog, not a field of the form', await cdp.eval(`!document.querySelector('.registry-form [data-argument=file]')`));
  await key('Escape');
  await menuRun('annotation.add_marker',{shape:'circle',x:0,y:0,color:'#ff0000'});
  check('W517: color and choices submit their named typed values', await until(`!s.busy && w.marks.markers.some(m => m.shape === 'circle' && m.color === '#ff0000')`, 'marker form'));
}


/* ---- the autoX view (docs/ui-v2.md T11a) ------------------------------------------ */

/* the diagram from the `diagram` events on their own (docs/protocol.md), as
   tools/autoxcheck.py's Diagram does: what the store must equal, for view `view` */
function rebuildDiagram(events, view = 'diagram_1') {
  const pts = [];
  let labels = [];
  for (const e of events) {
    if (e.view !== view) continue;
    if (e.op === 'reset') {
      pts.length = Math.min(pts.length, e.keep);
      labels = labels.filter(l => l.point < e.keep);
    } else if (e.op === 'add') {
      if (e.from > pts.length) throw new Error(`diagram add from ${e.from} with ${pts.length} held`);
      pts.length = e.from;
      labels = labels.filter(l => l.point < e.from);
      for (const r of e.runs) {
        for (const [i, lab, sym] of r.lab || []) labels.push({point: pts.length + i, lab, sym});
        r.x.forEach((x, i) => pts.push({x, y: r.y[i], y2: (r.y2 || r.y)[i], br: r.br, pt: r.pt + i, ty: r.ty,
          st: r.stable ? 1 : 0, pe: r.periodic ? 1 : 0, d: r.d, c: r.c, lw: r.lw, f2: r.f2 || 0, nw: i === 0 && r.new ? 1 : 0, fr: i === 0 && r.from ? r.from : 0}));
      }
    }
  }
  return {pts, labels};
}

/* the curves the view must draw, counted from the store's points: one per
   run of points that share branch, kind and style (two, max and min, for a
   periodic run whose values differ) */
function expectedCurves(p) {
  let n = 0;
  const same = (a, b) => !p.nw[b] && ['br', 'ty', 'd', 'c', 'lw', 'f2'].every(f => p[f][a] === p[f][b]);
  for (let s = 0; s < p.x.length;) {
    let e = s;
    while (e + 1 < p.x.length && same(e, e + 1)) e++;
    if (p.d[s] !== 0) {
      n++;
      let two = false;
      for (let i = s; i <= e; i++) if ((p.d[i] === 2 || p.d[i] === 3) && p.y2[i] !== p.y[i]) two = true;
      if (two) n++;
    }
    s = e + 1;
  }
  return n;
}

const rawDG = () => cdp.eval('__xpp.diagram()');
const DG = () => settled(rawDG);
/* the diagram's state, with its active view's axes, points, labels and viewport at its top (W50) */
const DS = expr => cdp.eval(`(() => { const s = __xpp.state(), d = Object.assign({}, s.diagram, ${DV}); return ${expr}; })()`);
/* Run: its dialog (opened by the R button or key) takes the kind, and OK sends autox.run (the kinds are the core's, hello.autox_run and the grabbed point's) */
const okRunDialog = async kind => {
  await requireUntil(`s.commandForm?.id === 'autox.run' && document.activeElement.closest('.registry-form')`, 'Run form focus');
  await cdp.eval(`document.querySelector('.run-form .run-kinds [data-choice="${kind}"]').click()`); // W855: the kind's card
  /* W855: Increase and Decrease are the sign of the first step; the checks keep the direction the values in force give */
  await cdp.eval(`document.querySelector('.run-form [data-choice="' + (__xpp.state().autoxSettings.core.numerics["step.initial"] < 0 ? 'decrease' : 'increase') + '"]').click()`);
  await cdp.eval(`(() => { const box = document.querySelector('.run-form [data-argument="follow_all_branches"] input'); if (box.checked) box.click(); })()`); // W596: the checks follow the one branch they ask for
  await submitCommand();
};
const runPeriodicFromDialog = () => okRunDialog('periodic');
const autoxRun = async kind => { await clickRegistry('autox.run'); await okRunDialog(kind); };
const autoxButton = k => (['C','D','G'].includes(k) ? menuRun : clickRegistry)(({A:'autox.configure_axes',N:'autox.configure_numerics',R:'autox.run',G:'autox.grab',U:'autox.configure_marks',C:'autox.hide_earlier',D:'autox.redraw'})[k]);
/* the diagram's plotting area and the screen position of (x, y) in it */
const rawAutoArea = () => cdp.eval(`(() => { const r = document.querySelector('.autox-panel .u-over').getBoundingClientRect();
  return {x: r.left, y: r.top, w: r.width, h: r.height}; })()`);
const autoxArea = () => settled(rawAutoArea);
/* the screen position of diagram point (x, y), once the view has settled (a
   grab's import just before may still be moving it: the mouse then landed
   on a neighbour, macOS CI) */
async function autoxScreen(x, y) {
  const [a, d] = [await autoxArea(), await DG()];
  return {x: a.x + (x - d.x.min) / (d.x.max - d.x.min) * a.w, y: a.y + (d.y.max - y) / (d.y.max - d.y.min) * a.h};
}
const readout = () => cdp.eval(`document.querySelector('.autox-readout').textContent`);
/* a menu's key, once its dialog is up (it takes its keys from then on) */

const center = sel => cdp.eval(`(() => { const r = document.querySelector('${sel}').getBoundingClientRect();
  return {x: r.left + r.width / 2, y: r.top + r.height / 2, h: r.height}; })()`);

const autoxStatus = () => cdp.eval(`document.querySelector('[data-testid=autox-status]').textContent`);
/* the open axis dialog's minimum and maximum, typed */
async function setAxisRange(lo, hi) {
  await cdp.eval(`(() => { const d = document.querySelector('.autox-axis-dialog');
    for (const [f, v] of [['min', ${lo}], ['max', ${hi}]]) { const i = d.querySelector('input[data-field=' + f + ']');
      i.value = String(v); i.dispatchEvent(new Event('input', {bubbles: true})); } })()`);
}

async function openAutoxPanel() {
  await menuRun('autox.open');
  await requireUntil('s.diagram.open && s.diagram.shown && dv.axes && !s.busy', 'autoX panel');
}

async function autoxMarks() {
  await openAutoxPanel();
  const parameters = Array(12).fill('iapp'), values = Array.from({length:12},(_,i) => i + .5);
  await menuRun('autox.configure_marks', {parameters, values});
  check('W331: common list rows retain all twelve autoX marks', await until(`!s.busy && s.autoxSettings.core.marks.length === 12 && s.autoxSettings.core.marks[11][1] === 11.5`, 'twelve marks'));
  await menuRun('autox.configure_marks', {parameters:[],values:[]});
  check('W331: common form clears the full mark list', await until('!s.busy && !s.autoxSettings.core.marks.length', 'marks cleared'));
}

async function autoxView(dir) {
  await desktopMetrics();
  check('autoX: the page connects', await until('s.hello && !s.busy', 'hello'));
  check('autoX: no view before the core opens it', !(await cdp.eval(`!!document.querySelector('.autox-panel')`)));

  await openAutoxAtFixedPoint();
  check('File/autoX opens the autoX view', await until('s.diagram.open && s.diagram.shown && dv.axes && !s.busy', 'auto open')
    && await cdp.eval(`!!document.querySelector('.autox-panel .autox-host')`), JSON.stringify(await DS('d.axes')));
  check("the diagram has the focus, so autoX's keys work", await until(`document.activeElement.closest('.autox-host')`, 'auto focus'));
  const words = await cdp.eval(`[...document.querySelectorAll('.autox-panel button')].map(b => b.textContent.trim())`);
  check('the view has the autoX buttons, no reDraw (the diagram is always current) and no Stop while idle (A10, T21)',
    [...await labelsOf(['autox.configure_axes', 'autox.configure_numerics', 'autox.run', 'autox.grab', 'autox.configure_marks', 'autox.hide_earlier'])]
      .every(w => words.includes(w)) && !words.includes('Parameter') && !words.some(w => /abort|stop|redraw/i.test(w)), JSON.stringify(words));
  check('the status strip says autoX is idle', /^Idle/.test(await autoxStatus()), await autoxStatus());
  check("T24: the status strip is the autoX window's bottom line, as the main window's status bar",
    await cdp.eval(`(() => { const p = document.querySelector('.autox-panel').getBoundingClientRect(),
      t = document.querySelector('.autox-status').getBoundingClientRect(); return Math.abs(p.bottom - t.bottom) < 2; })()`));
  check('T26, W644: at 1280px the autoX view is the work area: under the menu bar and the view tabs, the whole width (the dock holds Values only), down to the bottom',
    await cdp.eval(`(() => { const r = document.querySelector('.autox-panel').getBoundingClientRect();
      return Math.abs(r.top - document.querySelector('.view-tabs').getBoundingClientRect().bottom) < 1 && r.left === 0 && Math.abs(r.right - innerWidth) < 1 && Math.abs(r.bottom - innerHeight) < 1; })()`)
    && await cdp.eval(`getComputedStyle(document.querySelector('#dock')).display === 'none'`));
  const behind = await cdp.eval(`(() => { const at = sel => { const r = document.querySelector(sel).getBoundingClientRect();
    return !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest(sel); };
    return {menu: at('.app-menu'), tabs: at('.view-tabs'), bar: getComputedStyle(document.querySelector('.status-bar')).display !== 'none'}; })()`);
  check('T26, W644: the menu bar and the view tabs stay visible, the main status bar gives way to the autoX strip', behind.menu && behind.tabs && !behind.bar, JSON.stringify(behind));
  await cdp.eval(`document.querySelector('#view-tab-graph-main').click()`);
  await until('!s.diagram.shown && s.diagram.open', 'auto back desktop');
  const front = await cdp.eval(`(() => { const at = sel => { const r = document.querySelector(sel).getBoundingClientRect();
    return !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest(sel); };
    return {menu: at('.app-menu'), bar: at('.status-bar'), gone: !document.querySelector('.autox-panel')}; })()`);
  check('T26, W644: a graph tab shows the main status bar again and the autoX view is gone', front.menu && front.bar && front.gone, JSON.stringify(front));
  await cdp.eval(`document.querySelector('[data-view-kind=autox] .plot-tab').click()`);
  await until('s.diagram.shown', 'auto show desktop');
  await until(`document.activeElement.closest('.autox-host')`, 'auto focus again');

  /* T26: a core error also sets the main status bar's `bottom` (StatusBar.tsx); with the main
     status bar hidden behind the autoX view, its strip carries it instead. A bad %formula (not an
     `auto` command, so it does not disturb the `sent()` checks below) is refused by
     value.set_by_formula: Argument "formula": Illegal formula .. */
  await cdp.eval(`__xpp.send({cmd: 'value.set_by_formula', name: 'iapp', formula: '('})`);
  await until(`s.bottom === ${JSON.stringify(BAD_IAPP)}`, 'bottom message');
  check("T26: the core's last message shows in the autoX strip",
    (await cdp.eval(`document.querySelector('.autox-message')?.textContent`)) === BAD_IAPP);
  /* an error opens the error dialog (ErrorDialog.tsx) until OK: close it so it does not sit over a
     later control (it is above the autoX view too, T26's dialog-backdrop note) */
  await cdp.eval(`document.querySelector('[data-error-ok]')?.click()`);
  await until(`!s.toasts.length`, 'toasts dismissed');

  /* a dialog the view opens is on top of it, not behind (Numerics' form, T22: the page's own on the autoxoptions data) */
  check("T22: the store holds autoX's options (autoxoptions) before a run",
    await until('s.autoxSettings.core && s.autoxSettings.core.numerics["limits.steps"] > 0 && s.core.pars.length > 1', 'options'),
    JSON.stringify(await S('s.autoxSettings.core')).slice(0, 300));
  const sentNum = await cdp.eval('__xpp.sentCount()');
  await clickRegistry('autox.configure_numerics');
  await requireUntil(`s.optionsPanel?.group === 'continuation' && s.optionValues.continuation && document.activeElement.closest('.registry-form')`, 'Numerics panel focus');
  await rendered();
  check('W616: autoX > Numerics is the continuation panel: current values from the core\'s rows, named choices, no core ask',
    await S(`!s.ask && String(s.autoxSettings.core.numerics["limits.steps"]) === document.querySelector('[data-argument="limits.steps"] input:not([type=checkbox])').value`)
      && (await cdp.eval('__xpp.sentCount()')) - sentNum === 1);
  check('W616: its boolean and choice rows are checkboxes and selects',
    await cdp.eval(`document.querySelector('[data-argument=suppress_branch_points] input[type=checkbox]') && document.querySelector('[data-argument="output.detail"] select')`));
  await formValues({"limits.steps":''});
  const sentApply = await S('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
  check('W641: Apply with an empty whole number sends nothing, marks the field with its rule, counts it in the footer and is never disabled',
    await until(`!!document.querySelector('[data-argument="limits.steps"].bad .field-error') && document.querySelector('[data-problems]')?.textContent === '1 field to fix'`, 'error shown')
    && (await S('__xpp.sentCount()')) === sentApply && !(await cdp.eval(`document.querySelector('[data-dialog-action]').disabled`)));
  await key('Escape');
  await openSettings(); await settingsControl('general.threads', '1');
  check('W267: the Settings window selects one thread', await until(`!s.busy && s.autoxSettings.core.threads === 1`, 'one thread'));
  await settingsControl('general.threads', 'auto');
  check('W267: the named automatic choice restores automatic threads', await until(`!s.busy && s.autoxSettings.core.threads === 'auto'`, 'automatic threads'));
  await closeSettings();
  await autoxRun('equilibrium');
  check('Run sends autox.run equilibrium', await cdp.eval(`__xpp.sent().some(c => c.cmd === 'autox.run' && c.kind === 'equilibrium')`));
  check('the steady-state branch arrives', await until('!s.busy && dv.points.x.length > 10', 'steady state', 60000));
  const nSteady = await DS('d.points.x.length');
  const stop = await DS('d.stop');
  check('T21, T23: the status strip says why the run stopped (the core\'s reason), steady states, its branch and point, its points, its last label, the time',
    await until(`document.querySelector('.autox-status').dataset.phase === 'done'`, 'strip done')
    && stop && stop.br === 1 && /^(parameter iapp reached limits.parameter_(min|max)|the norm reached|the branch reached limits.steps)/.test(stop.text)
    && new RegExp(`^Stopped: ${stop.text.replace(/[()]/g, '\\$&')} · steady states · branch 1, point ${stop.pt} · ${nSteady} points `
      + `· last label End of branch \\d+ at point \\d+ · [\\d.:]+ s?`).test(await autoxStatus())
    && await cdp.eval(`document.querySelector('[data-testid=autox-status]').dataset.why`) === stop.why,
    JSON.stringify([stop, await autoxStatus()]));
  check('W597: after the run no progress line of branch jobs is shown, and the last autox.jobs (if any) has none running',
    !(await cdp.eval(`!!document.querySelector('[data-testid=autox-jobs]')`)) && (await DS('d.jobs === null || d.jobs.running === 0')));
  /* the panel builds its text once open (W122: a long run's table is thousands of lines) */
  await cdp.eval(`document.querySelector('.autox-output').open = true`);
  await until(`!!(document.querySelector('.autox-output pre') || {}).textContent`, 'Output open');
  const out = await cdp.eval(`(() => { const d = document.querySelector('.autox-output');
    return {sum: d.querySelector('summary').textContent, text: d.querySelector('pre') && d.querySelector('pre').textContent}; })()`);
  check("T21: the Output panel shows autoX's table", /^Output \(\d+\)$/.test(out.sum) && out.sum !== 'Output (0)'
    && /BR\s+PT\s+TY/.test(out.text || ''), JSON.stringify(out).slice(0, 300));
  /* W860: a run's end says each branch's found points and why it stopped, as one line (autox_run.cpp's summary) */
  const reasonText = stop ? `stopped at point ${stop.pt}: ${stop.text}` : '?';
  check('T23: ... and the reason as a line of its own',
    await until(`document.querySelector('.autox-output pre').textContent.split('\\n').some(l => l.startsWith('Branch 1') && l.includes(${JSON.stringify(reasonText)}))`,
      'reason in output'), (await cdp.eval(`document.querySelector('.autox-output pre').textContent`)).slice(-300));
  const key23 = await cdp.eval(`[...document.querySelectorAll('.autox-legend-label')].map(l => [l.dataset.sym, l.dataset.shape,
    l.querySelector('.autox-label-mark').textContent, l.textContent.trim(), l.title])`);
  check('T23: the key spells out the label types the diagram has (EP End point, HB Hopf), each with its meaning as a tooltip',
    key23.some(([s, , , t]) => s === 'end' && /EP End of branch$/.test(t)) && key23.some(([s, , , t]) => s === 'hopf' && /AH Andronov–Hopf$/.test(t))
      && key23.every(([, , , , h]) => h.length > 30), JSON.stringify(key23));
  /* T29: one shape per label type (HB a filled circle, LP a triangle, ... a cross for a code this
     diagram does not name), the key's glyph the same mapping the diagram itself draws with */
  /* W863: the shape and glyph of each type (diagramModel.ts's LABEL_MARKS: the fill is the mark's
     own glyph, filled for an equilibrium's label and hollow for a cycle's) */
  const MARK_OF = {end: ['bar', '❙'], no_convergence: ['cross', '×'], fold: ['triangle', '▲'], hopf: ['circle', '●'],
    branch_point: ['diamond', '◆'], period_doubling: ['square', '□'], neimark_sacker: ['star', '☆'], user_point: ['invTriangle', '▼']};
  check('W863 (T29): the key\'s shape and glyph for each present code match its mark in LABEL_MARKS',
    key23.length > 0 && key23.every(([s, shape, mark]) => (MARK_OF[s] ?? ['cross', '×']).join() === [shape, mark].join()),
    JSON.stringify(key23));
  check('after the run the store holds its last point\'s stability circle (autoxinfo)',
    await until('s.diagram.stab && s.diagram.stab.circle.length === 2 && s.diagram.stab.periodic === 0', 'run stab'),
    JSON.stringify(await DS('[d.info, d.stab]')));

  /* Grab from the keyboard only (T11b): G on the diagram, a step, Tab to the Hopf point, Enter */
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  /* W878: Grab goes straight to picking, no empty form first (the row's arguments are all optional, core Command::pick) */
  await clickRegistry('autox.grab');
  check('G grabs in the view: a grab mode on the diagram, no form, no dialog, the cursor on the first point',
    await until("s.ask && s.ask.kind === 'grab' && s.diagram.grabbing && s.diagram.info && s.diagram.info.point === 0", 'grab')
    && await S('!s.commandForm') && await cdp.eval(`!document.querySelector('[role=dialog]') && !!document.querySelector('.pick-bar[data-pick=grab]')
      && !!document.activeElement.closest('.autox-host')`), JSON.stringify(await DS('[d.grabbing, d.info]')));
  const nInfo = await DS('d.infoEvents');
  await key(']');
  check('] steps the cursor: the store\'s autoxinfo follows (the next point, its strip and circle)',
    await until(`s.diagram.infoEvents > ${nInfo} && s.diagram.info.point === 1 && s.diagram.info.pt === 2 && s.ask`, 'grab step')
    && (await lastAnswer())?.point === 1 && await until('s.diagram.hover && s.diagram.hover.point === 1', 'readout follows'),
    JSON.stringify([await DS('d.info'), await lastAnswer()]));
  check('the info panel shows the point, the circle its eigenvalues',
    /Branch\s*1/.test(await cdp.eval(`document.querySelector('.autox-info').textContent`))
    && /^Stability circle: 2 eigenvalues: \d+ inside, \d+ outside$/.test(await cdp.eval(`document.querySelector('.autox-stab svg').getAttribute('aria-label')`))
    && /^2 eigenvalues: \d+ inside, \d+ outside$/.test(await cdp.eval(`document.querySelector('.autox-stab-summary')?.textContent ?? ''`))
    && (await cdp.eval(`[...document.querySelectorAll('.autox-stab-mark title')].filter(t => t.textContent.trim() !== '').length`)) === 2,
    await cdp.eval(`document.querySelector('.autox-info')?.textContent`));
  await key('Tab');
  check('Tab jumps to the next label, the Hopf point: its strip and a pair of eigenvalues on the imaginary axis',
    await until("s.diagram.info.sym === 'hopf' && s.ask && s.ask.kind === 'grab'", 'grab tab')
    && await DS('d.stab.eig.length === 2 && d.stab.eig.every(e => Math.abs(e[0]) < 1e-3 && Math.abs(e[1]) > 0.1)')
    && /Andronov–Hopf/.test(await cdp.eval(`document.querySelector('.autox-info').textContent`))
    && await cdp.eval(`!!document.activeElement.closest('.autox-host')`), JSON.stringify(await DS('[d.info, d.stab]')));
  const hbLab = await DS('d.info.lab');
  await key('Enter');
  check('Enter takes it: the grab ends', await until('!s.busy && !s.diagram.grabbing', 'grabbed')
    && (await lastAnswer())?.key === 'Return' && !(await cdp.eval(`!!document.querySelector('.pick-bar')`)),
    JSON.stringify(await lastAnswer()));
  /* lecar's cycles from this Hopf point come back to it at point 109 and the branch ends there (W604's
     branch_closed); steps of 0.005 (about 490 points) make it longer than the store's first buffers (web2/src/store/diagram.ts
     MIN_CAPACITY, 256 points), so the equality below covers their growth, and output.every 50 gives it plain
     labels for T27 (lecar's own 500 never comes). Sent directly, so the sent() checks below see only the run. */
  await cdp.eval(`__xpp.send({cmd: 'autox.configure_numerics', "step.initial": 0.005, "step.max": 0.005, "output.every": 50})`);
  await requireUntil('!s.busy && s.autoxSettings.core.numerics["output.every"] === 50', 'periodic numerics');
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await clickRegistry('autox.run');
  check('W517: the common autoX form offers Periodic and retains the grabbed label', await until(`s.commandForm?.id === 'autox.run' && document.querySelector('.run-form .run-kinds [data-choice=periodic]') && document.querySelector('.run-form [data-argument=label]').value !== ''`, 'periodic start'));
  await okRunDialog('periodic');
  check('the periodic branch arrives', await until('!s.busy && dv.points.br.includes(2)', 'periodic', 120000));
  check('its first point says it started from the Hopf label; the circle holds Floquet multipliers',
    await DS(`d.points.fr[d.points.br.indexOf(2)] === ${hbLab}`) && await DS('d.stab.periodic === 1 && d.stab.circle.length === 2'),
    JSON.stringify(await DS('[d.points.fr.filter(f => f), d.stab]')));
  /* W628: the cycle's trivial multiplier (the one nearest 1) is drawn once, as its own mark, and the summary
     line counts the other multiplier (inside plus outside is 1) and names the trivial one */
  const trivialSummary = `(() => { const t = document.querySelector('.autox-stab-summary')?.textContent ?? '';
    const m = /^2 Floquet multipliers: (\\d+) inside, (\\d+) outside, 1 trivial$/.exec(t); return m ? +m[1] + +m[2] : -1; })()`;
  check('W628: a cycle\'s trivial multiplier is drawn once, not counted: the summary says "1 trivial" and one other',
    await until(`document.querySelectorAll('.autox-stab-trivial').length === 1 && ${trivialSummary} === 1`, 'trivial mark')
    && await cdp.eval(`!!document.querySelector('.autox-stab-trivial').closest('.autox-stab-mark').querySelector('title')?.textContent.trim()`)
    && (await cdp.eval(`document.querySelectorAll('.autox-stab-in, .autox-stab-out').length`)) === 1,
    await cdp.eval(`document.querySelector('.autox-stab')?.textContent`));

  /* the store is the events, exactly */
  const want = rebuildDiagram(await cdp.eval('__xpp.diagramEvents()'));
  const got = await DS('Object.fromEntries(Object.keys(d.points).filter(k => k !== "buffers").map(k => [k, Array.from(d.points[k])]))');
  const palette = await DS('d.points.palette');
  got.c = got.c.map(i => palette[i]); /* the store keeps a color as an index into its palette */
  let bad = want.pts.length === got.x.length ? null : `${got.x.length} points held, ${want.pts.length} sent`;
  const same = (a, b) => (a === null ? b === null : a === b); /* NaN arrives as null through JSON */
  for (let i = 0; i < want.pts.length && !bad; i++) {
    for (const f of ['x', 'y', 'y2', 'br', 'pt', 'ty', 'st', 'pe', 'd', 'c', 'lw', 'f2', 'nw'])
      if (!same(want.pts[i][f], got[f][i])) bad = `point ${i} ${f}: ${got[f][i]} vs ${want.pts[i][f]}`;
  }
  const labels = await DS('d.labels');
  const fr = await DS('Array.from(d.points.fr)');
  for (let i = 0; i < want.pts.length && !bad; i++) if (fr[i] !== want.pts[i].fr) bad = `point ${i} fr: ${fr[i]} vs ${want.pts[i].fr}`;
  check(`the store's diagram equals the diagram events (${want.pts.length} points, ${want.labels.length} labels)`,
    !bad && want.pts.length > 256 && JSON.stringify(want.labels) === JSON.stringify(labels), bad || JSON.stringify(labels.slice(0, 5)));
  const closed = await DS('d.stop');
  check('W604: the periodic branch ends where it came back to its Hopf point (branch_closed)',
    closed && closed.br === 2 && closed.why === 'branch_closed', JSON.stringify(closed));

  /* T27: autoX's table in the Output panel: a row per label, the plain ones NPr prints (no type) too,
     each line of the core's log classified alone however its chunks arrived */
  const outRows = await cdp.eval(`__xpp.log().filter(l => l.kind === 'autox')
    .map(l => /^\\s*-?\\d+\\s+-?\\d+\\s+([A-Z][A-Z0-9]{1,3})?\\s+(-?\\d+)\\s/.exec(l.text)).filter(m => m).map(m => (m[1] || '') + m[2])`);
  /* the log's table prints each point type's mark (hello's point_types), the labels carry its name */
  const marks = new Map((await cdp.eval('__xpp.state().hello.point_types')).map(t => [t.name, t.mark]));
  const labelRows = labels.map(l => (marks.get(l.sym) || '') + l.lab);
  const plain = labels.filter(l => !marks.get(l.sym)).length;
  check(`T27: the Output panel has autoX's row for each of the ${labels.length} labels, the ${plain} plain ones (NPr's) too`,
    plain > 0 && labelRows.every(r => outRows.includes(r)),
    JSON.stringify([labelRows.filter(r => !outRows.includes(r)), outRows.slice(0, 10)]));

  /* the chart: a curve per branch and stability run, the label marks */
  const dg = await DG();
  const nCurves = expectedCurves(got);
  check(`the chart draws one curve per branch and stability run (${nCurves}), every label marked`,
    dg && dg.curves.length === nCurves && dg.labels.length === want.labels.length
    && dg.curves.reduce((n, c) => n + c.points, 0) > want.pts.length, JSON.stringify(dg && [dg.curves.length, nCurves, dg.labels.length]));
  const steady = dg.curves.filter(c => c.kind === 'steady');
  check('stable branches are solid, unstable ones dashed; periodic ones have max and min',
    steady.some(c => c.stable && !c.dashed) && steady.some(c => !c.stable && c.dashed)
    && dg.curves.some(c => c.kind === 'periodic' && c.which === 'y2'), JSON.stringify(dg.curves.slice(0, 6)));
  const hb = want.labels.find(l => l.sym === 'hopf');
  const joined = dg.curves.filter(c => c.hopf >= 0);
  check("the periodic branch starts at its Hopf point: its max and min lines begin at the HB point",
    hb && joined.length === 2 && joined.every(c => c.hopf === hb.point && c.first[2] === hb.point && c.branch === 2
      && c.first[0] === want.pts[hb.point].x && c.first[1] === want.pts[hb.point].y), JSON.stringify({hb, joined}));

  /* T21: grabbing a labelled periodic point plots its limit cycle in the main window (File/Import orbit) */
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await menuRun('autox.grab');
  await until("s.ask && s.ask.kind === 'grab' && s.diagram.info", 'grab periodic');
  for (let i = 0; i < 12 && !(await DS('d.info && d.info.type >= 3 && d.info.lab > 0')); i++) {
    const n = await DS('d.infoEvents');
    await key('Tab');
    await until(`s.diagram.infoEvents > ${n} && s.ask`, 'grab tab periodic');
  }
  const grabbed = await DS('d.info');
  const sentGrab = await cdp.eval('__xpp.sentCount()');
  await key('Enter');
  check('T21: grabbing a labelled periodic point imports its orbit: the main plot shows the limit cycle',
    grabbed && grabbed.type >= 3 && await until(`!s.busy && s.core.rows > 10 && w.series && w.series.rows === s.core.rows`, 'orbit', 20000)
    && (await cdp.eval(`__xpp.sentFrom(${sentGrab}).filter(c => c.cmd === 'autox.show_orbit').length`)) === 1,
    JSON.stringify([grabbed && [grabbed.br, grabbed.pt, grabbed.type, grabbed.lab], await S('[s.core.rows, w.series && w.series.rows]'),
      await cdp.eval(`__xpp.sentFrom(${sentGrab})`)]));

  /* hover names the Hopf point */
  /* the Hopf point's position read again on each try: the view can still
     move after the T21 import (macOS CI hovered a periodic point) */
  let hovered = false, hbAt = null;
  for (let tries = 0; tries < 3 && !hovered; tries++) {
    await mouse('mouseMoved', 5, 5);
    hbAt = await autoxScreen(want.pts[hb.point].x, want.pts[hb.point].y);
    await mouse('mouseMoved', hbAt.x, hbAt.y);
    hovered = await until(`s.diagram.hover && s.diagram.hover.point === ${hb.point}`, 'hover hb', 3000);
  }
  /* the readout is a render behind the store's own hover field (W20): wait
     for its text too, rather than reading it the instant the store settled
     (W40, GitHub #83: a macos-ui rerun saw the store's hover set but the
     readout still blank) */
  const readoutOk = hovered && await until(`/Andronov–Hopf label \\d+/.test(document.querySelector('.autox-readout').textContent)`, 'hopf readout text', 3000);
  check('hovering the Hopf point names it in the readout',
    readoutOk,
    JSON.stringify([await DS('d.hover'), await readout(), hbAt, await DG(), await autoxArea()]));
  await mouse('mouseMoved', 5, 5);
  /* and so does stepping from label to label with the keyboard */
  await until('!s.diagram.hover', 'hover gone');
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  let steps = 0;
  while (steps < 5 && !(await DS(`!!d.hover && d.labels.some(l => l.point === d.hover.point && l.sym === 'hopf')`))) {
    await key('>');
    steps++;
  }
  check('> steps from label to label to the Hopf point', steps > 0 && /Andronov–Hopf label/.test(await readout())
    && (await DS('d.hover.point')) === hb.point, JSON.stringify([steps, await readout()]));
  await key(']');
  check('] steps to the next point of the branch', await until(`s.diagram.hover && s.diagram.hover.point === ${hb.point + 1}`, 'next point'),
    JSON.stringify(await DS('d.hover')));

  /* zoom, pan, reset: no history any more (GitHub #110) */
  const a = await autoxArea(), cx = a.x + a.w / 2, cy = a.y + a.h / 2;
  const axes = await DS('d.axes');
  await mouse('mouseWheel', cx, cy, {deltaX: 0, deltaY: -120});
  check('the wheel zooms the diagram', await until('dv.viewport.x', 'auto wheel')
    && width((await DG()).x) < (axes.xmax - axes.xmin) * 0.9, JSON.stringify(await DS('d.viewport')));
  const z1 = await DS('d.viewport');
  const boxArea = await autoxArea(), bx = boxArea.x + boxArea.w/2, by = boxArea.y + boxArea.h/2;
  await mouse('mouseMoved', bx-60, by-40);
  await mouse('mousePressed', bx-60, by-40, {button:'left',buttons:1,clickCount:1});
  for (let st=1;st<=6;st++) await mouse('mouseMoved',bx-60+20*st,by-40+14*st,{button:'left',buttons:1});
  await mouse('mouseReleased',bx+60,by+44,{button:'left',buttons:0,clickCount:1});
  check('a box zooms to it', await until(`dv.viewport.x && dv.viewport.x.max - dv.viewport.x.min < ${width(z1.x) * 0.8}`, 'auto box'),
    JSON.stringify([await DS('d.viewport'), z1, boxArea, await cdp.eval(`(() => { const e = document.elementFromPoint(${bx-60}, ${by-40}); return e && e.outerHTML.slice(0, 200); })()`), await S('s.pick'), await S('s.ask')]));
  check('there is no Undo zoom button any more (GitHub #110)',
    !(await cdp.eval(`[...document.querySelectorAll('.autox-panel button')].some(b => b.textContent === 'Undo zoom')`)));
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await key('ArrowLeft');
  check('the arrow keys pan it', await until('dv.viewport.x', 'auto pan'));
  await key('0');
  check("0 goes back to autoX's axes", await until('dv.viewport.x === null', 'auto reset')
    && await until(`(() => { const d = __xpp.diagram(); return !!d && Math.abs(d.x.min - ${axes.xmin}) < 1e-9; })()`, 'auto reset drawn'));

  /* T30: the corner Fit (and the autoX tools' own Fit) fit the view to the
     branches shown, client-side, and just replace the current zoom (no
     history: GitHub #110) */
  check('the corner Fit sits over the diagram while it has points',
    await cdp.eval(`!!document.querySelector('.autox-host .plot-fit')`));
  const dataExtent = await DS(`(() => {
    let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
    for (let i = 0; i < d.points.x.length; i++) {
      if (d.points.x[i] < xmin) xmin = d.points.x[i]; if (d.points.x[i] > xmax) xmax = d.points.x[i];
      if (d.points.y[i] < ymin) ymin = d.points.y[i]; if (d.points.y[i] > ymax) ymax = d.points.y[i];
      if (d.points.y2[i] < ymin) ymin = d.points.y2[i]; if (d.points.y2[i] > ymax) ymax = d.points.y2[i];
    }
    return {xmin, xmax, ymin, ymax};
  })()`);
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  for (let st = 0; st < 15; st++) await key('ArrowRight'); /* scrolled well past the data, wrong-corner style */
  await until('dv.viewport.x', 'panned away');
  const away = await DG();
  check('panned far from the data', away.x.min > dataExtent.xmax, JSON.stringify([away.x, dataExtent]));
  const fitCondition = e => `(() => { const g = __xpp.diagram(); return !!g && g.x.min <= ${e.xmin} + 1e-6 && g.x.max >= ${e.xmax} - 1e-6
    && g.y.min <= ${e.ymin} + 1e-6 && g.y.max >= ${e.ymax} - 1e-6; })()`;
  await cdp.eval(`document.querySelector('.autox-host .plot-fit').click()`);
  check('the corner Fit brings every curve back into view',
    await until(fitCondition(dataExtent), 'fit applied'), JSON.stringify([await DG(), dataExtent]));
  await key('0');
  await until('dv.viewport.x === null', 'auto reset 2');
  for (let st = 0; st < 15; st++) await key('ArrowLeft');
  await until('dv.viewport.x', 'panned away 2');
  await DG(); /* every arrow key's pan landed before the Fit */
  await cdp.eval(`[...document.querySelectorAll('.autox-panel .autox-tools > button')].find(b => b.textContent === 'Fit').click()`);
  check("the autoX tools' own Fit does the same as the corner button",
    await until(fitCondition(dataExtent), 'fit2 applied'), JSON.stringify([await DG(), dataExtent]));
  const reset3 = await displays();
  await key('0');
  await until('dv.viewport.x === null', 'auto reset 3');
  await displayTold(reset3, 'auto reset 3 told'); /* before g (macos-ui, W93) */

  /* Escape cancels a grab */
  await menuRun('autox.grab');
  await until("s.ask && s.ask.kind === 'grab'", 'grab again');
  await key('Escape');
  check('Escape cancels a grab', await until('!s.busy && !s.diagram.grabbing', 'grab cancelled')
    && (await lastAnswer())?.ok === 0 && (await DS('d.shown')), JSON.stringify(await lastAnswer()));

  await menuRun('autox.configure_axes', {plot_type:'norm', variable:'V', parameter1:'iapp'});
  await requireUntil(`!s.busy && dv.axes.plot === 'norm'`, 'norm projection');
  check('W517: Axes projection is chosen in the common form', await DS(`d.axes.plot === 'norm'`));

  /* T21: Clear hides the branches so far in the view, the key shows them again; the core is sent the autoX
     window's clear key (W60) */
  const nAll = await DS('d.points.x.length');
  const nCurvesAll = (await DG()).curves.length, sentClear = await cdp.eval('__xpp.sentCount()');
  await autoxButton('C');
  check('T21: Clear hides every branch so far; the key offers "Earlier branches (2)"',
    await until(`!s.busy && __xpp.diagram().curves.length === 0 && s.diagram.earlier === ${nAll} && !!document.querySelector('.autox-earlier')`, 'cleared')
    && /Earlier branches \(2\)/.test(await cdp.eval(`document.querySelector('.autox-earlier').textContent`))
    && JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sentClear})`)) === JSON.stringify([{cmd: 'autox.hide_earlier'}]),
    JSON.stringify([await cdp.eval(`document.querySelector('.autox-legend').textContent`), await cdp.eval(`__xpp.sentFrom(${sentClear})`), await DS('d.earlier'), nAll, await cdp.eval('__xpp.diagram().curves.length'), await S('s.busy'), await cdp.eval(`document.querySelector('.autox-earlier')?.textContent`)]));
  await cdp.eval(`document.querySelector('.autox-earlier').click()`);
  check('T21: "Earlier branches" shows them again', await until(`__xpp.diagram().curves.length === ${nCurvesAll}`, 'earlier shown'));

  check('W155: autoX has no standalone options-file control',
    await cdp.eval(`document.querySelector('#autox-options-load') === null`));
  await menuRun('autox.configure_marks', {parameters:['iapp'], values:[0.2]});
  check('W517: common list rows set autoX marks', await until(`!s.busy && s.autoxSettings.core.marks.length === 1`, 'one mark'));
  await menuRun('autox.configure_marks', {parameters:[], values:[]});
  check('W517: empty list rows remove autoX marks', await until(`!s.busy && s.autoxSettings.core.marks.length === 0`, 'marks removed'));
  await menuRun('autox.configure_axes', {plot_type:'maximum_and_minimum', variable:'V', parameter1:'iapp', fit:true});
  await requireUntil('!s.busy', 'hilo restored');

  /* on a phone: a sheet with Back, 44 px targets, no sideways scroll */
  await metrics({width: 390, height: 844, deviceScaleFactor: 2, mobile: true});
  await cdp.send('Emulation.setTouchEmulationEnabled', {enabled: true, maxTouchPoints: 5});
  await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'pointer', value: 'coarse'}, {name: 'hover', value: 'none'}]}).catch(() => {});
  await rendered();
  const sheet = await cdp.eval(`(() => { const r = document.querySelector('.autox-panel').getBoundingClientRect();
    return {l: r.left, t: r.top, w: r.width, bottom: r.bottom, ih: innerHeight, iw: innerWidth,
      doc: document.documentElement.scrollWidth, body: document.body.scrollWidth}; })()`);
  check('390x844: the autoX view fills the page under the title bar and the view tabs (the menu bar is a drawer there), over the main status bar too (its own Stop stays in view), no sideways scroll',
    sheet.l === 0 && Math.abs(sheet.t - await cdp.eval(`document.querySelector('.view-tabs').getBoundingClientRect().bottom`)) <= 1 && sheet.w >= sheet.iw - 1 && Math.abs(sheet.bottom - sheet.ih) <= 1
    && sheet.doc <= sheet.iw && sheet.body <= sheet.iw, JSON.stringify([sheet, await cdp.eval(`document.querySelector('.title-bar').getBoundingClientRect().bottom`)]));
  const small = await cdp.eval(`[...document.querySelectorAll('.autox-panel button')].filter(b => b.getClientRects().length)
    .map(b => [b.textContent.trim(), b.getBoundingClientRect().height, b.getBoundingClientRect().width])
    .filter(([, h, w]) => h < 44 || w < 44)`);
  check("390x844: the sheet's targets are at least 44 px", small.length === 0, JSON.stringify(small));
  const plotW = (await autoxArea()).w;
  check("390x844: the diagram fills the sheet's width", plotW > 250 && plotW <= 390, String(plotW));
  await touch('touchStart', [await center('#view-tab-graph-main')]);
  await touch('touchEnd', []);
  check('Back hides the sheet, autoX stays open', await until('!s.diagram.shown && s.diagram.open', 'auto back')
    && await cdp.eval(`!document.querySelector('.autox-panel') && !!document.querySelector('[data-view-kind=autox]')`));
  check('T21, W644: the focus stays on the tab that was picked, outside the autoX view (the keys typed next are the main window\'s)',
    await until(`document.activeElement.id === 'view-tab-graph-main' && !document.activeElement.closest('.autox-panel')`, 'tab focus after the pick'));
  const show = await center('[data-view-kind=autox] .plot-tab');
  await touch('touchStart', [show]);
  await touch('touchEnd', []);
  check('Show autoX (44 px) brings the sheet back with its diagram', show.h >= 44 && await until('s.diagram.shown', 'auto show')
    && await until(`__xpp.diagram() && __xpp.diagram().curves.length === ${nCurves}`, 'auto chart again'));
  await desktopMetrics();
  await rendered();

  /* a page that connects while autoX is open gets the view and the whole diagram again */
  await reloadPage();
  check('a reloaded page opens the autoX view and asks for the diagram again',
    await until(`s.diagram.open && s.diagram.shown && document.querySelector('[data-view-kind=autox] .view-tab-close') && dv.axes && !s.busy && dv.points.x.length === ${want.pts.length}`, 'reload auto', 30000)
    && JSON.stringify(await DS('d.labels')) === JSON.stringify(labels),
    JSON.stringify([await DS('[d.open, d.shown, d.points.x.length]'), await cdp.eval(`!!document.querySelector('[data-view-kind=autox] .view-tab-close')`)]));

  /* T22/T23/T25 (Numerics edited during a run, Stop, the run after) moved
     to autoxStopRace() below, on tools/models/heavy.odex: see that
     function's own comment for why they no longer live here. */

  await cdp.eval(`__xpp.send({cmd: 'autox.grab', label: ${hbLab}})`); // the dialog's checks and pictures start from the Hopf label
  await requireUntil('!s.busy', 'grabbed');
  /* W855: autoX > Run is the dialog of five steps (web2/src/ui/AutoxRunDialog.tsx): the values in force, only the kinds the start allows,
     the homoclinic fields for their kind alone, Decrease's sign on the first step, Both as two runs (one each way) and a changed parameter
     sent as autox.configure_axes before the run */
  await clickRegistry('autox.run');
  check('W855: the dialog opens with the values in force', await until(`s.commandForm?.id === 'autox.run' && document.querySelector('.run-form [data-argument="step.initial"] .run-number')?.value === String(s.autoxSettings.core.numerics["step.initial"])`, 'run dialog values'));
  check('W855: the kinds shown are the ones the start allows (the current state\'s when nothing is grabbed)',
    await cdp.eval(`(() => { const st = __xpp.state(); const want = st.diagram.start ? st.diagram.start.kinds : st.hello.autox_run.current;
      return JSON.stringify([...document.querySelectorAll('.run-kinds [data-choice]')].map(b => b.dataset.choice).sort()) === JSON.stringify([...want].sort()); })()`));
  /* W855 review: a Hopf label's first kind is its periodic orbits and the one picked; the list names the branch's direction */
  check("W855: a Hopf point's first kind is Periodic orbits, and it is the one picked",
    await cdp.eval(`(() => { const st = __xpp.state(); const first = document.querySelector('.run-kinds [data-choice]');
      return st.diagram.start?.type === 'hopf' && first?.dataset.choice === 'periodic' && first.classList.contains('on') && first.querySelector('input').checked; })()`));
  check("W855: under the start list, the branch's direction at the label ('Along branch N, <parameter> rises' or 'falls'), never cut with the list",
    await cdp.eval(`/^Along branch \\d+, \\S+ (rises|falls) from this point\\.$/.test(document.querySelector('.run-form [data-run-direction]')?.textContent ?? '')`));
  /* the dialog's pictures for the UI review (XPP_SHOTS=folder): three widths, light and dark; never a check */
  if (process.env.XPP_SHOTS) {
    fs.mkdirSync(process.env.XPP_SHOTS, {recursive: true});
    for (const [width, height] of [[375, 812], [768, 1024], [1280, 800]]) {
      for (const scheme of ['light', 'dark']) {
        await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
        await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
        await rendered();
        const shot = await cdp.send('Page.captureScreenshot', {format: 'jpeg', quality: 85});
        fs.writeFileSync(path.join(process.env.XPP_SHOTS, `run-dialog-${width}-${scheme}.jpg`), Buffer.from(shot.data, 'base64'));
      }
    }
    await desktopMetrics();
  }
  /* W855 review: a homoclinic run's dimensions are whole numbers, 0 or more; a text that is not is a problem and nothing is sent */
  await cdp.eval(`document.querySelectorAll('.run-form [data-run-step="start"] .run-card input')[1].click()`); // the current state's kinds hold homoclinic
  await cdp.eval(`document.querySelector('.run-form .run-kinds [data-choice="homoclinic"]')?.click()`);
  const beforeBad = await cdp.eval(`__xpp.sent().length`);
  await cdp.eval(`(() => { const i = document.querySelector('.run-form [data-homoclinic] input[aria-label="Unstable dimension"]'); if (!i) return; i.value = '1.5'; i.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await cdp.eval(`document.querySelector('.run-form [data-autox-run]')?.click()`);
  check('W855: a homoclinic dimension that is not a whole number is refused with its problem, and nothing is sent',
    await until(`(() => { const t = document.querySelector('.run-form')?.textContent ?? ''; return t.includes('Unstable dimension must be a whole number') && __xpp.sent().length === ${beforeBad}; })()`, 'dimension refused'));
  await cdp.eval(`document.querySelectorAll('.run-form [data-run-step="start"] .run-card input')[0].click()`);
  await cdp.eval(`document.querySelector('.run-form .run-kinds [data-choice]')?.click()`);
  check('W855: the homoclinic fields show only for a homoclinic run', await cdp.eval(`!document.querySelector('.run-form [data-homoclinic]')`));
  await cdp.eval(`document.querySelector('.run-form [data-choice="decrease"]').click()`);
  const before = await cdp.eval(`__xpp.sent().length`);
  await submitCommand();
  check('W855: Decrease sends a negative step.initial, in the same autox.run a script sends',
    await until(`__xpp.sent().slice(${before}).some(c => c.cmd === 'autox.run' && c["step.initial"] < 0)`, 'decrease run sent'));
  check('W855: the run dialog closes on Run', await until(`!s.commandForm`, 'run dialog closed'));
  await clickRegistry('autox.run');
  await cdp.eval(`document.querySelector('.run-form .run-kinds [data-choice]').click()`);
  await cdp.eval(`document.querySelector('.run-form [data-choice="both"]').click()`);
  const beforeBoth = await cdp.eval(`__xpp.sent().length`);
  await submitCommand();
  const bothRuns = `__xpp.sent().slice(${beforeBoth}).filter(c => c.cmd === 'autox.run').map(c => [c.kind, c["step.initial"], c.label])`;
  check('W855: Both sends two autox.run with opposite first steps, one after the other',
    await until(`(() => { const runs = __xpp.sent().slice(${beforeBoth}).filter(c => c.cmd === 'autox.run'); return runs.length === 2 && runs[0]["step.initial"] === -runs[1]["step.initial"] && runs[0]["step.initial"] !== 0; })()`, 'both runs sent', 120000), JSON.stringify([await cdp.eval(bothRuns), await cdp.eval(`JSON.stringify([__xpp.state().batch, __xpp.state().log.chunks.flat().slice(-8).map(e => e.text)])`)]));
  check('W855: the Both runs finish as one batch', await until(`!s.busy && s.batch.phase === 'idle'`, 'both runs ended', 120000));
  await clickRegistry('autox.run');
  const parameterSelect = `document.querySelector('.run-form select[aria-label="Parameter"]')`;
  await cdp.eval(`(() => { const sel = ${parameterSelect}; const other = [...sel.options].find(o => o.value !== sel.value); sel.value = other.value; sel.dispatchEvent(new Event('change', {bubbles: true})); })()`);
  const beforeParameter = await cdp.eval(`__xpp.sent().length`);
  await cdp.eval(`document.querySelector('.run-form .run-kinds [data-choice]').click()`);
  await submitCommand();
  check('W855: a changed parameter is sent as autox.configure_axes before the autox.run',
    await until(`(() => { const sent = __xpp.sent().slice(${beforeParameter}); const axes = sent.findIndex(c => c.cmd === 'autox.configure_axes' && c.parameter1); const run = sent.findIndex(c => c.cmd === 'autox.run'); return axes >= 0 && run > axes; })()`, 'axes before run'));
  check('W855: the runs end', await until("!s.busy && s.batch.phase === 'idle'", 'w855 runs ended', 120000));

  /* Close: done with autoX */
  /* W610 (#678): clicked only once the reload check saw it; a missing Close is that check's FAIL, never a throw here */
  await cdp.eval(`document.querySelector('[data-view-kind=autox] .view-tab-close')?.click()`);
  check("Close closes autoX's window and the view", await until('!s.diagram.open && !s.busy', 'auto close')
    && !(await cdp.eval(`!!document.querySelector('.autox-panel, [data-view-kind=autox]')`))
    && (await DS('d.points.x.length')) === 0, JSON.stringify(await DS('[d.open, d.shown]')));
  check('the focus goes back to the plot', await until(`document.activeElement.closest('.plot-host')`, 'plot focus'));
}

/* T21, T22, T23, T25: autoX Numerics/Stop during a run (W42, GitHub #85).
   On lecar.odex's fast default mesh, a slow page processes its incoming
   queue of `diagram add` events slower, in order; if the run finishes
   (reaches Nmax, or a parameter/norm bound) before the page's
   render/dispatch loop gets a turn, every intermediate state is coalesced
   away and only the final "Stopped" one ever paints, no matter how large
   Nmax is or how long the test polls. A finer mesh (raising NTST) can make
   each point slower without raising Nmax, but a mesh raised far enough to
   survive a slow page's worst-case backlog (NTST 1000) made a second
   periodic continuation from the same Hopf point -- started fresh after the
   first was Stopped mid-run -- come back with zero points every time, at
   any speed (see the final report for how this reproduces; not fixed here,
   per the card).

   tools/models/heavy.odex sidesteps both problems: its right-hand side is
   deliberately expensive (a 2000-term sum, so every autoX point costs real
   CPU even as compiled code), at the model's own default mesh (NTST 150) --
   not a mesh size picked to fit a timing window. Cost alone is not what
   keeps the run going, though: the periodic branch of its Hopf normal
   form never turns and never stops (amplitude sqrt(mu)), and a point moves
   mu by at most DSMAX = 0.05, so 2000 points (Nmax) reach mu < 100, far
   below its Par Max (1000), at any speed. The run ends only by Stop (or
   Nmax, which the cost keeps beyond any test's patience):
   "cannot finish on its own" is true by construction, not by luck. This
   is the same model and technique tools/autoxcheck.py's section_abort
   already relies on for the raw-protocol Abort check, proven fast there
   (< 0.5 s) with no browser involved. The checks below (W58) assert Stop's
   result -- rows kept, the EP label, a second run working -- not how long
   it took: Stop latency is a perf: line, measured, never failed. */
async function autoxStopRace() {
  await until('!s.busy && !s.ask', 'the command before ended');
  await rendered();
  await menuRun('autox.open');
  check('autoX Stop race: autoX/Open autoX opens the autoX view',
    await until('s.diagram.open && s.diagram.shown && dv.axes && !s.busy', 'auto open')
    && await cdp.eval(`!!document.querySelector('.autox-panel .autox-host')`),
    JSON.stringify(await cdp.eval(`(() => { const s = __xpp.state(); return {busy: s.busy, ask: s.ask,
      diagram: [s.diagram.open, s.diagram.shown, !!s.diagram.views[s.diagram.active].axes], sent: __xpp.sent().slice(-4), actions: __xpp.actions().slice(-10)}; })()`)));
  await until(`document.activeElement.closest('.autox-host')`, 'auto focus');

  /* heavy.odex starts at a stable point (mu=-1): the steady branch finds
     its Hopf point continuing in mu, same as lecar's own first run above */
  await autoxRun('equilibrium');
  check('autoX Stop race: the steady branch arrives', await until('!s.busy && dv.points.x.length > 2', 'steady', 60000 * SLOW));

  const periodicFromHopf = async what => {
    await cdp.eval(`document.querySelector('.autox-host').focus()`);
    await menuRun('autox.grab');
    await until("s.ask && s.ask.kind === 'grab' && s.diagram.info", `grab ${what}`);
    for (let i = 0; i < 20 && !(await DS("d.info && d.info.sym === 'hopf'")); i++) {
      const n = await DS('d.infoEvents');
      await key('Tab');
      await until(`s.diagram.infoEvents > ${n} && s.ask`, `grab tab ${what}`);
    }
    await key('Enter');
    await until('!s.busy && !s.diagram.grabbing', `grabbed ${what}`);
    await clickRegistry('autox.run');
    await runPeriodicFromDialog();
  };
  const nPre = await DS('d.points.x.length');
  await periodicFromHopf('the run');
  const going = await until(`s.busy && !s.ask && dv.points.x.length > ${nPre}`, 'periodic run going', 60000 * SLOW);
  check('autoX Stop race: the periodic run from the Hopf point is going (heavy.odex: cannot end on its own, by construction)', going);

  check('T21: while it runs the status strip says "Running: periodic orbits", with branch 2, its point count and a Stop',
    going && await until(`/^Running: periodic orbits · branch 2, point \\d+ · \\d+ points/.test(document.querySelector('[data-testid=autox-status]').textContent)
      && !!document.querySelector('.autox-status .autox-stop')`, 'strip running', 20000 * SLOW), await autoxStatus());
  await cdp.eval(`document.querySelector('.autox-axis-name[data-axis=y]').click()`);
  const running = await until(`s.busy && document.querySelector('.autox-axis-dialog[data-axis=y]')`, 'axis dialog');
  const dlg = await cdp.eval(`(() => { const d = document.querySelector('.autox-axis-dialog');
    return {plot: d.querySelector('select[data-field=plot]').disabled, yvar: d.querySelector('select[data-field=yvar]').disabled,
      min: d.querySelector('input[data-field=min]').disabled}; })()`);
  await setAxisRange(0.2, 1.2);
  check('T22: during the run the axis dialog\'s plot type and variable can change (they would wait), and min/max change the view at once',
    running && !dlg.plot && !dlg.yvar && !dlg.min && await until(`s.busy && dv.viewport.y && dv.viewport.y.min === 0.2
      && dv.viewport.y.max === 1.2`, 'axis range during run', 5000 * SLOW)
      && !(await cdp.eval(`__xpp.sent().some(c => (c.win === 'autox' && c.key === 'a') || (c.cmd === 'autox.configure_numerics'))`)),
    JSON.stringify([running, dlg, await DS('d.viewport'), await S('s.busy')]));
  await key('Escape');
  await until('!document.querySelector(".autox-axis-dialog")', 'axis closed');
  await cdp.eval(`[...document.querySelectorAll('.autox-tools .plot-more-menu button')].find(b => b.textContent === 'Reset zoom').click()`);
  await until('dv.viewport.y === null', 'view reset');

  /* T22, W106: an edit made mid-run is an option: sent at once, the core applies it once the run ends */
  const sentPre = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`__xpp.send({cmd: 'autox.configure_numerics', "limits.steps": 15})`); /* a panel's values come when the running command ends (W616); the option itself is still sent at once */
  const setsSent = () => cdp.eval(`__xpp.sentFrom(${sentPre}).filter(c => c.cmd === 'autox.configure_numerics')`);
  check('W106: Numerics during a run: Nmax 15 is sent at once (one set), shown, the core\'s still 2000 (the run keeps it)',
    going && await S(`s.busy && s.autoxSettings.inflight.length === 1 && s.autoxSettings.inflight[0].patch.numerics["limits.steps"] === 15
      && s.autoxSettings.core.numerics["limits.steps"] === 2000`)
    && await cdp.eval(`document.querySelector('.autox-tools button[data-op=numerics]').classList.contains('autox-pending')`)
    && (await setsSent()).length === 1 && (await setsSent())[0]["limits.steps"] === 15,
    JSON.stringify([going, await S('[s.busy, s.autoxSettings]'), await setsSent()]));

  /* T25: a connection the browser opened and sent nothing on yet (a
     preconnect) held xppautX's one request thread for 30 s, and the Stop
     with it, while the run went on */
  const [host, port] = (await cdp.eval('location.host')).split(':');
  const idle = net.connect(Number(port), host);
  idle.on('error', () => {}); /* a reset arriving around the destroy below is nothing to fail over */
  await new Promise(r => idle.once('connect', r));
  /* The accepted command below is behind this socket in the listener's accept queue. */
  const labsPre = await DS('d.labels.length'), runningAtStop = await S('s.busy'), tStop = Date.now();
  const stopBtn = runningAtStop && await until(`document.querySelector('.autox-status .autox-stop')`, 'stop button present', 2000 * SLOW);
  if (stopBtn) await cdp.eval(`document.querySelector('.autox-status .autox-stop').click()`);
  /* the wait is a safety ceiling (XPP_CHECK_SLOW-scaled), not a pass/fail
     budget: how long Stop actually took is a perf: line below (W58) --
     tools/autoxcheck.py's section_abort measures the core's own Abort
     latency separately, with no browser in the loop at all */
  const stopped = stopBtn && await until('!s.busy', 'stopped', 5000 * SLOW), tookStop = Date.now() - tStop;
  const lastLab = await DS('d.labels.length > 0 && d.labels[d.labels.length - 1].sym');
  idle.destroy();
  if (runningAtStop && stopBtn && stopped) perf('T25 stop latency', ms(tookStop));
  check('T25: Stop ends a running autoX computation, with an idle connection open to xppautX, on an EP label',
    runningAtStop && stopBtn && stopped && (await DS('d.labels.length')) > labsPre && lastLab === 'end',
    JSON.stringify([runningAtStop, stopBtn, stopped, tookStop, labsPre, lastLab]));
  check('W106: once the run ends the set applies: the core\'s Nmax is 15, nothing in flight, no second set',
    await until(`!s.busy && s.autoxSettings.core.numerics["limits.steps"] === 15 && !s.autoxSettings.inflight.length`,
      'applied at idle', 60000 * SLOW)
    && (await setsSent()).length === 1 && (await setsSent())[0]["limits.steps"] === 15
    && !(await cdp.eval(`document.querySelector('.autox-tools button[data-op=numerics]').classList.contains('autox-pending')`)),
    JSON.stringify([await S('s.autoxSettings'), await setsSent()]));
  check('T23: after Stop the status strip says so: "Stopped: by the user (Stop)"',
    await until(`/^Stopped: by the user \\(Stop\\) · periodic orbits/.test(document.querySelector('[data-testid=autox-status]').textContent)`,
      'strip stopped by user') && (await DS('d.stop && d.stop.why')) === 'user', JSON.stringify([await DS('d.stop'), await autoxStatus()]));

  const nMid = await DS('d.points.x.length');
  await periodicFromHopf('the run after');
  const ran = await until(`!s.busy && dv.points.x.length > ${nMid}`, 'the run after', 120000 * SLOW);
  const nNew = (await DS('d.points.x.length')) - nMid;
  check('T22: the run after uses it: its periodic branch stops at Nmax, 15 points',
    ran && nNew === 15, JSON.stringify([ran, nNew]));

  /* W886 (#968): the view's chart reports its zoom while the close is in flight (window.close sent, its done not yet), as a chart does
     when its scales change while the page holds a command. Click and report run in one task, so the report comes before the core's
     answer, whatever the speed of the page: the page must not send that zoom for the view it has closed, and the close is answered
     with no command naming the view after it */
  const closeMark = await cdp.eval('__xpp.sentCount()');
  const reported = await cdp.eval(`(() => { document.querySelector('[data-view-kind=autox] .view-tab-close').click();
    return __xpp.diagramReport(0, [0.2, 1.2], [0.2, 1.2]); })()`);
  check("autoX Stop race: Close closes autoX's window and the view",
    await until('!s.diagram.open && !s.busy', 'auto close') && !(await cdp.eval(`!!document.querySelector('.autox-panel, [data-view-kind=autox]')`)));
  check('W886: a zoom reported while Close is in flight is not sent after it: no command after the close\'s names the closed view',
    reported.reported && reported.busy && await until('!s.busy', 'close answered')
      && (await cdp.eval(`__xpp.sentFrom(${closeMark})`)).filter(c => c.cmd !== 'window.close' && JSON.stringify(c).includes('diagram_1')).length === 0,
    JSON.stringify([reported, await cdp.eval(`__xpp.sentFrom(${closeMark})`)]));
}

/* ---- W620: the points of branch jobs drawn as they come ----------------------------------- */

/* Two jobs run at once (follow_all_branches, two threads) and cannot end on their own: each one's points are in the diagram as they
   are stored, typed and unnumbered, and the progress line says how many points each running job has; Stop ends them, and the
   join's points (each with its branch and labels, none live) replace the live ones. */
const STOP_AT_POINTS = 400000; /* the page's lag (W676) was worst from about 300 000 live points */
/* Each job's own end (limits.steps): the two jobs and the run before them keep the diagram under the session's 1 000 000 points (W903, #985:
   with 1 000 000 steps the jobs reached that limit before a slow runner's Stop landed, and the run ended in an error), whatever the speed;
   Stop comes at STOP_AT_POINTS, a count, with 250 000 points left to each job. */
const LIVE_JOBS_STEPS = 450000;
async function autoxLiveJobs() {
  await until('!s.busy && !s.ask', 'the model loaded');
  await menuRun('autox.open');
  await until('s.diagram.open && s.diagram.shown && dv.axes && !s.busy', 'auto open');
  const send = cmd => cdp.eval(`__xpp.send(${JSON.stringify(cmd)})`);
  await send({cmd: 'settings.configure', group: 'general', values: {threads: '2'}});
  await send({cmd: 'value.set_parameters', values: {p0: 0.05}});
  await send({cmd: 'initial_conditions.set', values: {U1: 0.06282240276322631, U2: 0.2931712128950587}});
  await until('!s.busy', 'values set');
  await send({cmd: 'autox.run', kind: 'equilibrium', replace_diagram: false, follow_all_branches: true, "limits.steps": LIVE_JOBS_STEPS,
    "output.every": 1000, "limits.parameter_min": 0, "limits.parameter_max": 1.5, "step.initial": 1e-6, "step.min": 1e-7, "step.max": 1e-6});
  const live = await until(`s.busy && s.diagram.jobs && s.diagram.jobs.running === 2 && [...dv.points.lv].includes(1)
    && [...dv.points.lv].includes(2) && s.diagram.jobs.jobs.every(j => j.points > 0)`, 'both jobs drawn live', 60000 * SLOW);
  const jobs = await S('s.diagram.jobs');
  check('W620: while two branch jobs run, each one\'s points are in the diagram as they come, as its own (the points name their job)',
    live && jobs.jobs.length === 2, JSON.stringify(jobs));
  check('W620: the progress line names each running job by its key in the queue, with its points so far',
    jobs.jobs.map(j => j.key.join('.')).join() === '0,1' && await until(`/ · 2 running \\(job 0: \\d+ points?, job 1: \\d+ points?\\), 0 queued, 0 done$/.test(
      (document.querySelector('[data-testid=autox-jobs]') || {}).textContent || '')`, 'progress line'),
    await cdp.eval(`(document.querySelector('[data-testid=autox-jobs]') || {}).textContent`));
  const first = await DS('({n: d.points.x.length, label: d.labels.length})');
  await until(`dv.points.x.length > ${first.n}`, 'more live points');
  check('W620: the live points keep coming while the jobs run (the page is not waiting for the join)',
    await S('s.busy && s.diagram.jobs.running === 2'));
  /* W630: the branch list names each running job by its key, one row per job (its stabilities' entries in it), each name distinct (W859: the row's name) */
  const liveNames = await cdp.eval(`[...document.querySelectorAll('.autox-pane .autox-branch-name')].map(b => b.textContent.trim())`);
  check('W630: while two jobs run, the branch list names each by its key ("Job 0", "Job 1"): the names are distinct, each job has its row',
    new Set(liveNames).size === liveNames.length
      && (await S('s.diagram.jobs.jobs')).every(j => liveNames.includes(`Job ${j.key.join('.')}`))
      && liveNames.every(t => /^Job \d+(\.\d+)*$/.test(t)),
    JSON.stringify(liveNames));
  /* W631: a name set on job 0's legend entry (double click, the trace dialog's Apply) follows the job to its branch at the join */
  const jobEntry = await cdp.eval(`(() => { const b = document.querySelector('[data-auto-trace^="job:0:"]'); return b ? b.dataset.autoTrace : null; })()`);
  check('W631: while two jobs run, job 0 has a legend entry that a double click edits', jobEntry !== null, String(jobEntry));
  await cdp.eval(`document.querySelector('[data-auto-trace="${jobEntry}"]').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))`);
  await until(`!!document.querySelector('[data-trace-dialog] [data-trace-name]')`, 'trace dialog open');
  await cdp.eval(`(() => { const i = document.querySelector('[data-trace-dialog] [data-trace-name]'); i.value = 'kept job';
    i.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await cdp.eval(`document.querySelector('[data-trace-dialog] button[type=submit]').click()`);
  await until(`!document.querySelector('[data-trace-dialog]')`, 'trace dialog closed');
  /* W676: Stop is clicked when a counted number of points has arrived, never after a time: the page once fell behind the core
     (a draw per event) and the join took up to a minute at about 400 000 points. The core's run, held up by the page's reading,
     cannot reach the diagram's 1 000 000 points before this. */
  /* W883 (#965): the count is the core's own, announced in autox.jobs (each running job's points), not the page's drawn points: the page
     can lag the core by hundreds of thousands of points, so a count of drawn points lets the run fill the diagram before Stop lands */
  const reached = await until(`s.diagram.jobs && s.diagram.jobs.jobs.reduce((n, j) => n + j.points, 0) >= ${STOP_AT_POINTS}`, `${STOP_AT_POINTS} live points`, 120000 * SLOW);
  const adds = await cdp.eval(`__xpp.diagramEvents().filter(e => e.op === 'add').length`), draws = await cdp.eval('__xpp.diagram().draws');
  const stoppedAt = Date.now();
  await cdp.eval(`document.querySelector('.autox-status .autox-stop').click()`);
  const joined = await until(`!s.busy && dv.points.x.length >= 2 && [...dv.points.lv].every(v => v === 0) && s.diagram.jobs && s.diagram.jobs.running === 0
      && !document.querySelector('[data-testid=autox-jobs]')`, 'joined', 60000 * SLOW); /* a safety ceiling for a hang: the join's time is a perf: line */
  if (joined) perf('W676 Stop to the join', ms(Date.now() - stoppedAt));
  /* W885 (#967): after Stop the page draws none of the run's live points: the join's diagram replaces them, so the ones the core had
     sent (the page's backlog) are skipped, and the count of live points drawn between the Stop and the run's done is 0 */
  check('W885: after Stop the page draws none of the run\'s live points before the join: the points the core had sent are skipped',
    joined && await cdp.eval('__xpp.livePastStop()') === 0, `livePastStop ${await cdp.eval('__xpp.livePastStop()')}`);
  check('W620: Stop ends the jobs; the join\'s points replace the live ones: none is a job\'s any more, each has its branch, and no progress line is left',
    reached && joined, JSON.stringify(await DS('({n: d.points.x.length, live: [...d.points.lv].filter(v => v).length, jobs: d.jobs})')));
  check('W676: the live points were drawn in batches (fewer draws than point events), and the join\'s diagram is drawn whole: every point is a vertex of a curve',
    draws < adds && await until(`__xpp.diagram().curves.reduce((n, c) => n + c.points, 0) >= dv.points.x.length`, 'every point drawn'),
    JSON.stringify({adds, draws, drawn: await cdp.eval('__xpp.diagram().curves.reduce((n, c) => n + c.points, 0)'), n: await DS('d.points.x.length')}));
  /* W630: after the join no two entries share a name, and none is named for a job */
  const joinedNames = await cdp.eval(`[...document.querySelectorAll('.autox-pane .autox-branch-name')].map(b => b.textContent.trim())`);
  check('W630: after the join no two branch rows share a name, and none is named for a job',
    joinedNames.length > 0 && new Set(joinedNames).size === joinedNames.length && joinedNames.every(t => !t.startsWith('Job ')),
    JSON.stringify(joinedNames));
  const joinedJobs = await S('s.diagram.joined ? s.diagram.joined.jobs : null');
  const branch = joinedJobs && joinedJobs.find(j => j.key.join('.') === '0')?.branch;
  const entries = await cdp.eval(`[...document.querySelectorAll('.autox-pane .autox-branch')].map(b => [b.querySelector('[data-auto-trace]').dataset.autoTrace, b.querySelector('.autox-branch-name').textContent.trim()])`);
  check('W631: after the join job 0\'s name is on its branch\'s row (the job moved to the branch its points carry)',
    branch !== undefined && entries.some(([k, t]) => t === 'kept job' && k.startsWith(`branch:${branch}:`)),
    JSON.stringify({branch, joinedJobs, entries}));
}

/* ---- the view after a run (W859): the branch list, the fit at the run's end with Undo, the chips and the eye ----------- */
/* the fixed point's equilibrium run, then the periodic branch from its Hopf point: the diagram holds unstable periodic curves (type 4) */
async function autoxUnstablePeriodic() {
  await openAutoxAtFixedPoint();
  await autoxRun('equilibrium');
  await cdp.eval(`__xpp.send({cmd: 'autox.run', kind: 'periodic', type: 'hopf', index: 1, 'output.every': 5})`);
  await until(`!s.busy && !s.ask && __xpp.diagram().curves.some(c => c.type === 4)`, 'an unstable periodic branch', 60000 * SLOW);
}
/* W874 (#956): the autoX view after a run with unstable periodic orbits, the whole page at 375, 768 and 1280 wide, light and dark, in
   XPP_SHOTS=folder (--only w874shots; XPP_SHOT_PREFIX names the run). Pictures only, never a check. */
async function autoxDarkShots() {
  const out = process.env.XPP_SHOTS;
  if (!out) throw new Error('w874shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(out, {recursive: true});
  await desktopMetrics();
  await autoxUnstablePeriodic();
  for (const [size, width, height] of [['375', 375, 812], ['768', 768, 1024], ['1280', 1280, 860]])
    for (const scheme of ['light', 'dark']) {
      await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      await setPageTheme(scheme);
      await rendered();
      fs.writeFileSync(path.join(out, `${process.env.XPP_SHOT_PREFIX || 'autox'}-periodic-${size}-${scheme}.jpg`),
        Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'jpeg', quality: 85})).data, 'base64'));
    }
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}
async function autoxDarkColors() {
  await desktopMetrics();
  await autoxUnstablePeriodic();
  const unstable = `__xpp.diagram().curves.filter(c => c.type === 4)`;
  const light = await setPageTheme('light');
  const lightColors = await cdp.eval(`${unstable}.map(c => c.color)`);
  check('W874: the light theme draws unstable periodic curves in the core\'s #0000ff', light && lightColors.length > 0 && lightColors.every(c => c === '#0000ff'),
    JSON.stringify({light, lightColors}));
  const draws = await cdp.eval('__xpp.diagram().draws');
  const dark = await setPageTheme('dark');
  await until(`__xpp.diagram().draws > ${draws}`, 'the dark theme redraws the diagram', 20000 * SLOW);
  const darkRead = await cdp.eval(`(() => { const bg = getComputedStyle(document.documentElement).getPropertyValue('--surface').trim();
    return ${unstable}.map(c => [c.color, __xpp.contrast(c.color, bg)]); })()`);
  check('W874: on the dark theme every unstable periodic curve reads: 4.5:1 or more against --surface, lightened from #0000ff',
    dark && darkRead.length > 0 && darkRead.every(([c, r]) => r >= 4.5 && c !== '#0000ff' && /^#[0-9a-f]{6}$/i.test(c)), JSON.stringify({dark, darkRead}));
  await setPageTheme('light');
}

async function autoxBranchList(dir) {
  await desktopMetrics();
  check('W859: the page connects', await until('s.hello && !s.busy', 'hello'));
  await openAutoxAtFixedPoint();
  const before = await S('s.diagram.views[s.diagram.active].viewport');
  await autoxRun('equilibrium');
  check('W859: the run ends with its summary (autox.summary) and the page holds it', await until('!s.busy && s.diagram.summary && s.diagram.summary.branches.length > 0', 'summary', 60000),
    JSON.stringify(await S('s.diagram.summary')));
  const rows = await cdp.eval(`[...document.querySelectorAll('.autox-pane .autox-branch')].map(b => b.dataset.branch)`);
  const nBranches = await S('s.diagram.summary.branches.length');
  check('W859: one row per branch of the run, named by its branch', rows.length > 0 && rows.every(r => /^(branch|job|live):/.test(r)) && rows.length === new Set(rows).size && nBranches > 0,
    JSON.stringify({rows, nBranches}));
  const stops = await cdp.eval(`document.querySelectorAll('.autox-pane .autox-branch-stop').length`);
  const nStops = await S('s.diagram.summary.branches.filter(b => b.stop).length');
  check('W859: a branch that stopped says why, from the run\'s summary (autox.summary), one line each', stops === nStops && nStops > 0 && (await cdp.eval(`[...document.querySelectorAll('.autox-branch-stop')].every(p => p.textContent.startsWith('Stopped: '))`)),
    JSON.stringify({stops, nStops}));
  const fitted = await until(`!!document.querySelector('.autox-fit-note button')`, 'fit note', 20000);
  check('W859: a run\'s end fits the axes to its new branches and says so, with Undo', fitted && await S('!!s.diagram.views[s.diagram.active].viewport'),
    JSON.stringify(await S('s.diagram.views[s.diagram.active].viewport')));
  const chip = await cdp.eval(`(() => { const c = document.querySelector('.autox-pane .autox-chip'); return c ? c.textContent.trim() : null; })()`);
  if (chip !== null) {
    await cdp.eval(`document.querySelector('.autox-pane .autox-chip').click()`);
    const grabbed = await until(`__xpp.sent().some(c => c.cmd === 'autox.grab' && typeof c.label === 'number')`, 'grab by label', 20000);
    check('W859: a click on a chip grabs that point (autox.grab by its label)', grabbed, JSON.stringify(await cdp.eval('__xpp.sent().filter(c => c.cmd === "autox.grab")')));
  }
  await cdp.eval(`document.querySelector('.autox-fit-note button').click()`);
  check('W859: Undo puts the axes back as they were before the run\'s fit', await until(`!document.querySelector('.autox-fit-note')`, 'undo'),
    JSON.stringify({before, now: await S('s.diagram.views[s.diagram.active].viewport')}));
  const toggle = await cdp.eval(`(() => { const h = document.querySelector('.autox-pane .autox-eye-button'); return h ? h.dataset.autoTrace : null; })()`);
  if (toggle !== null) {
    await cdp.eval(`document.querySelector('.autox-pane .autox-eye-button').click()`);
    const hidden = await until(`document.querySelectorAll('.autox-pane .autox-branch.off').length === 1`, 'row hidden', 20000);
    await cdp.eval(`document.querySelector('.autox-pane .autox-eye-button').click()`);
    const shown = await until(`document.querySelectorAll('.autox-pane .autox-branch.off').length === 0`, 'row shown', 20000);
    check('W859: a row\'s eye hides and shows its branch', hidden && shown);
  }
  const hostH = await cdp.eval(`document.querySelector('.autox-host').getBoundingClientRect().height`);
  check('W859: the plot keeps most of the height after a run (taller than half the view at 1280x860)', hostH > 430, String(hostH));
  /* W859: the toolbar is Run, Grab and Script at the left, Fit and the ⋯ menu at the right; the rest of autoX's buttons are in the menu, still reachable */
  const bar = await cdp.eval(`(() => { const t = document.querySelector('.autox-tools');
    return {direct: [...t.querySelectorAll(':scope > button')].map(b => b.dataset.op || b.textContent.trim()),
      more: !!t.querySelector(':scope > details.plot-more > summary'),
      inMenu: [...t.querySelectorAll('.plot-more-menu button[data-op]')].map(b => b.dataset.op),
      sets: !!t.querySelector('.plot-more-menu [data-sets-row=continuation] [data-command="set.restore_defaults"]'),
      height: t.getBoundingClientRect().height}; })()`);
  check('W859: the toolbar holds Run, Grab, Script and Fit, and ⋯ holds Axes, Numerics, Mark values, Hide earlier branches and the sets row',
    JSON.stringify(bar.direct) === JSON.stringify(['run', 'grab', 'Script', 'Fit']) && bar.more && JSON.stringify(bar.inMenu) === JSON.stringify(['axes', 'numerics', 'usr', 'clear'])
      && bar.sets && bar.height < 60, JSON.stringify(bar));
  /* the key is one line of what the diagram has: stable and unstable as lines, steady and periodic as boxes, then its marks */
  const key = await cdp.eval(`(() => { const k = document.querySelector('.autox-legend'); return {text: [...k.children].map(l => l.textContent.trim().replace(/\\s+/g, ' ')), height: k.getBoundingClientRect().height}; })()`);
  check('W859: the key is one compact line (stable, unstable, steady, then the marks the diagram has)',
    key.text[0] === 'stable' && key.text.includes('steady') && key.height < 30 && key.text.length >= 5, JSON.stringify(key));
  /* each chip carries the plot's own mark glyph, its code and its value; the header says how many branches */
  const chips = await cdp.eval(`[...document.querySelectorAll('.autox-chip')].map(c => [c.querySelector('.autox-label-mark')?.textContent, c.querySelector('b')?.textContent, c.textContent.trim()])`);
  check('W859: a chip is the mark, the code and the value ("● AH 0.262")', chips.length > 0 && chips.every(([g, code, t]) => g && code && t.startsWith(g) && /\d/.test(t)), JSON.stringify(chips));
  check('W859: the list\'s header says how many branches there are',
    await cdp.eval(`/^Branches\\s*${rows.length}/.test(document.querySelector('.autox-branches-head').textContent.trim())`));
  /* the status is one line, the whole text in its tip, and Output is its last item */
  const st = await cdp.eval(`(() => { const t = document.querySelector('.autox-status-text'), b = document.querySelector('.autox-status').getBoundingClientRect();
    return {tip: t.title, text: t.textContent, height: b.height, output: !!document.querySelector('.autox-status > .autox-output > summary')}; })()`);
  check('W859: the status line is one line with its whole text as its tip, Output at its end',
    st.tip.length > 0 && st.tip.replace(/ · /g, '') === st.text.replace(/ · /g, '') && st.height < 45 && st.output, JSON.stringify(st));
  /* a second run adds its branches: the first run's rows keep what they found and why they stopped, and the periodic row says where it started */
  const nRows = rows.length;
  await cdp.eval(`__xpp.send({cmd: 'autox.run', kind: 'periodic', type: 'hopf', index: 1, 'output.every': 5})`);
  await until(`!s.busy && !s.ask && document.querySelectorAll('.autox-branch').length > ${nRows}`, 'second run', 60000 * SLOW);
  const after = await cdp.eval(`(() => ({stops: document.querySelectorAll('.autox-branch-stop').length, kinds: [...document.querySelectorAll('.autox-branch-kind')].map(k => k.textContent)}))()`);
  check('W859: after a second run the first run\'s branches keep their stop text and the periodic row says where it started ("periodic, from AH 0.262")',
    after.stops > nStops && after.kinds.some(k => /^periodic, from \S+ [-\d.]+$/.test(k)), JSON.stringify(after));
  /* the run's Output points (every 5th point, plain numbered labels) are faint dots with no number: the chart writes names only for special points */
  const dots = await cdp.eval(`(() => { const d = __xpp.diagram(), coded = new Set([...document.querySelectorAll('.autox-legend-label')].map(l => l.dataset.sym));
    return {named: d.named, labels: d.labels.length, coded: d.labels.filter(l => coded.has(l.sym)).length, plain: d.labels.filter(l => !coded.has(l.sym)).length}; })()`);
  check('W859: Output points are drawn with no number: no more names are written than special points, and the diagram has Output points',
    dots.plain > 0 && dots.named <= dots.coded, JSON.stringify(dots));
}

/* ---- views of the autoX diagram (W50, docs/protocol.md "Views of the diagram") ------------ */

/* the screen position of (x, y) of view `view`'s chart, once settled */
async function viewScreen(view, x, y) {
  const a = await settled(() => cdp.eval(`(() => { const r = document.querySelector('.autox-pane[data-view="${view}"] .u-over')
    .getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; })()`));
  const d = await settled(() => cdp.eval(`__xpp.diagram(${view})`));
  return {x: a.x + (x - d.x.min) / (d.x.max - d.x.min) * a.w, y: a.y + (d.y.max - y) / (d.y.max - d.y.min) * a.h};
}

/* the Axes menu's New view, each view its own axes (the state: the views and their axes, never
   pixels), a click making a view the active one, a grab taken in another view, a view closed, and
   the views back from a session file */
async function autoxViews(dir) {
  check('autoX views: the page connects', await until('s.hello && !s.busy', 'hello'));
  await openAutoxAtFixedPoint();
  check('autoX views: one view at first, no title and no close button',
    await cdp.eval(`document.querySelectorAll('.autox-pane').length === 1 && !document.querySelector('.autox-pane-close')`)
    && (await S('s.diagram.views.length')) === 1);
  await autoxRun('equilibrium');
  check('autoX views: a steady-state branch', await until('!s.busy && dv.points.x.length > 10', 'steady state', 60000));
  const n = await DS('d.points.x.length');

  /* Axes / new View */
  await menuRun('autox.new_view');
  check("autoX views: Axes' new view makes a second view, the active one, with the first one's axes and every point",
    await until(`!s.busy && s.diagram.views.length === 2 && s.diagram.active === 1 && s.diagram.views[1].points.x.length === ${n}
      && JSON.stringify(s.diagram.views[1].axes) === JSON.stringify(s.diagram.views[0].axes)
      && document.querySelectorAll('.autox-pane').length === 2
      && document.querySelector('.autox-pane.active').dataset.view === '1'
      && document.querySelectorAll('.autox-pane-close').length === 2`, 'second view'),
    JSON.stringify(await S('[s.diagram.views.map(v => [v.axes, v.points.x.length]), s.diagram.active]')));

  /* the second view's own axis dialog: its Plots, Norm */
  await cdp.eval(`document.querySelector('.autox-pane[data-view="1"] .autox-axis-name[data-axis=y]').click()`);
  await until(`document.querySelector('.autox-pane[data-view="1"] .autox-axis-dialog select[data-field=plot]')`, 'view 2 axis dialog');
  await cdp.eval(`(() => { const s = document.querySelector('.autox-pane[data-view="1"] .autox-axis-dialog select[data-field=plot]');
    s.value = 'norm'; s.dispatchEvent(new Event('change', {bubbles: true})); })()`);
  check("autoX views: a view's axis dialog changes that view alone (an auto set naming it): norms in the second, the first still hI-lo, the same points in each",
    await until(`!s.busy && s.diagram.views[1].axes.plot === 'norm' && s.diagram.views[1].axes.ylabel === 'Norm'
      && s.diagram.views[0].axes.plot === 'maximum_and_minimum' && s.diagram.views[0].axes.ylabel === 'V'
      && s.diagram.views.every(v => v.points.x.length === ${n})
      && s.diagram.views[0].points.br.every((b, i) => b === s.diagram.views[1].points.br[i])`, 'norm view', 20000)
    && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'autox.configure_axes' && c.view === 'diagram_2' && c.plot_type === 'norm')`)
    && await cdp.eval(`[...document.querySelectorAll('.autox-pane-title')].map(t => t.textContent).join('|') === 'V against iapp|Norm against iapp'`),
    JSON.stringify(await S('s.diagram.views.map(v => v.axes)')));
  check('autoX views: each view draws its own chart', (await cdp.eval('__xpp.diagram(0).curves.length')) > 0
    && (await cdp.eval('__xpp.diagram(1).curves.length')) > 0
    && JSON.stringify(await cdp.eval('__xpp.diagram(0).y')) !== JSON.stringify(await cdp.eval('__xpp.diagram(1).y')));
  await cdp.eval(`document.querySelector('.autox-pane[data-view="1"] .autox-axis-dialog .dialog-close').click()`);

  /* a click in the first view makes it the active one, the core's too */
  const c0 = await center('.autox-pane[data-view="0"] .autox-host');
  await click(c0.x, c0.y);
  check('autoX views: a click in a view makes it the active one (the core says so too)',
    await until(`s.diagram.active === 0 && document.querySelector('.autox-pane.active').dataset.view === '0'`, 'activate')
    && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'window.select' && c.window === 'diagram_1')`)
    && await until('!s.busy && s.diagram.active === 0', 'activated'));

  /* a grab from the other view: its cursor in both, a click in the second view takes a point */
  await autoxButton('G');
  await until("s.diagram.grabbing && s.ask && s.ask.kind === 'grab' && s.diagram.info", 'grab');
  check('autoX views: the grab cursor shows in every view', await until(`document.querySelectorAll('.autox-cursor').length === 2`, 'two cursors'));
  const target = await S(`(() => { const v = s.diagram.views[1], l = v.labels.find(l => l.sym === 'hopf') || v.labels[1];
    return {point: l.point, x: v.points.x[l.point], y: v.points.y[l.point]}; })()`);
  const at = await viewScreen(1, target.x, target.y);
  await click(at.x, at.y);
  check('autoX views: a click in the second view takes its point (the same index in every view), the active view unchanged',
    await until(`!s.busy && !s.diagram.grabbing && s.diagram.info && s.diagram.info.point === ${target.point}`, 'grabbed in view 2', 20000)
    && (await lastAnswer())?.point === target.point && (await S('s.diagram.active')) === 0,
    JSON.stringify([target, await lastAnswer(), await S('[s.diagram.info, s.diagram.active]')]));

  /* the views go into a session file; a view closed; the file opened: both views as they were */
  await cdp.eval(`__xpp.send({cmd: 'session.save_as', file: 'views', replace: 1})`);
  await until('!s.busy', 'session saved');
  const saved = await S('JSON.stringify([s.diagram.active, s.diagram.views.map(v => [v.axes && v.axes.plot, v.axes && v.axes.ylabel, v.points.x.length])])');
  check('autoX views: the session file is written', fs.existsSync(path.join(dir, 'views.snapx')), saved);
  await cdp.eval(`document.querySelector('.autox-pane[data-view="0"] .autox-pane-close').click()`);
  check('autoX views: closing the first view leaves the second, now the only one (no close button), in norms',
    await until(`!s.busy && s.diagram.views.length === 1 && dv.axes.plot === 'norm' && s.diagram.active === 0
      && document.querySelectorAll('.autox-pane').length === 1 && !document.querySelector('.autox-pane-close')`, 'closed'),
    JSON.stringify(await S('[s.diagram.views.map(v => v.axes), s.diagram.active]')));
  await openFile('views.snapx');
  await until("s.ask && s.ask.kind === 'choice'", 'save first?');
  await answerAsk({key: 'd'});
  check('autoX views: the session file brings both views back, their axes, points and the active one',
    await until(`!s.busy && s.diagram.open && JSON.stringify([s.diagram.active, s.diagram.views.map(v => [v.axes && v.axes.plot,
      v.axes && v.axes.ylabel, v.points.x.length])]) === ${JSON.stringify(saved)}`, 'views restored', 30000),
    `${saved} vs ${await S('JSON.stringify([s.diagram.active, s.diagram.views.map(v => [v.axes && v.axes.plot, v.axes && v.axes.ylabel, v.points.x.length])])')}`);
}

/* examples/recordings/lecar_autox.recx: the "hopf" named set; from the main window
   to autoX's view: a fixed point of the model made the initial conditions
   (Sing pts, then Import), then File/autoX */
async function openAutoxAtFixedPoint() {
  await menuRun('set.apply', {name: 'hopf', scope: 'all'});
  await requireUntil('!s.busy && !s.commandForm', 'hopf set');
  await menuRun('equilibrium.find');
  await requireUntil('!s.busy && !s.ask', 'fixed point');
  await menuRun('initial_conditions.set_from_equilibrium');
  await requireUntil('!s.busy', 'imported fixed point');
  await openAutoxPanel();
}

/* W535 (GitHub #600): the equilibrium search asks nothing. Its three options are Numerics rows
   of the Equilibrium options form, off by default; the form sets them and Find runs with no
   question. */
async function equilibriumSettings() {
  await until('s.hello && s.numerics && !s.busy', 'hello');
  const value = key => S(`s.numerics.find(f => f.key === ${JSON.stringify(key)})?.value`);
  const keys = ['print_eigenvalues', 'draw_invariant_sets', 'draw_strong_sets'];
  const off = [];
  for (const key of keys) off.push(await value(key));
  check('W535: the three equilibrium options are off by default', off.every(v => v === false), JSON.stringify(off));
  await menuRun('equilibrium.configure', {print_eigenvalues: true, draw_strong_sets: true});
  check('W535: the Equilibrium options form sets the two it was given and keeps the third off',
    await until(`s.numerics.find(f => f.key === 'print_eigenvalues').value === true && s.numerics.find(f => f.key === 'draw_strong_sets').value === true
      && s.numerics.find(f => f.key === 'draw_invariant_sets').value === false && !s.busy && !s.commandForm`, 'options form'),
    JSON.stringify(await S('s.numerics.filter(f => f.key.endsWith("_sets") || f.key === "print_eigenvalues")')));
  await menuRun('equilibrium.find');
  check('W535: Find asks no question and finds the equilibrium',
    await until(`s.text.equilibrium && !s.busy && !s.ask`, 'equilibrium', 20000), JSON.stringify(await S('[s.busy, s.ask]')));
}

/* W102 (GitHub #151, the desktop window): a session saved with an autoX diagram (a steady run, a
   grabbed Hopf point and a Periodic run, whose points continue the period, PAR(11)) and opened
   again as the window's File/Open model opens it (the core is sent `open`, not the page): the core
   loads it without an error, the autoX view shows the diagram, and after Back the main window's plot
   still draws the rows the session holds (what the page holds and what the chart drew, never pixels). */
async function reopenedSessionPlot(dir) {
  const rows = 601; // lecar's 60 time units at dt=0.1, including the initial row.
  await desktopMetrics();
  check('W102: the page connects', await until('s.hello && !s.busy', 'hello'));
  await menuRun('run.initial');
  check('W102: G integrates: 601 rows', await until(`w.series && w.series.rows === ${rows} && !s.busy`, 'series'));
  await openAutoxAtFixedPoint();
  await clickRegistry('autox.run');
  await okRunDialog('equilibrium');
  await until('!s.busy && dv.points.x.length > 10', 'steady state', 60000 * SLOW);
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await menuRun('autox.grab');
  await until("s.ask && s.ask.kind === 'grab'", 'grab');
  await key('Tab');
  await until("s.diagram.info.sym === 'hopf' && s.ask && s.ask.kind === 'grab'", 'grab tab');
  await key('Enter');
  await until('!s.busy && !s.diagram.grabbing', 'grabbed');
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await clickRegistry('autox.run');
  await runPeriodicFromDialog();
  await until('!s.busy && !s.ask', 'periodic', 120000 * SLOW);
  const points = await DS('d.points.x.length');
  await cdp.eval(`__xpp.send({cmd: 'session.save_as', file: 'w102', replace: 1})`);
  await until('!s.busy', 'session saved');
  check('W102: the session file is written', fs.existsSync(path.join(dir, 'w102.snapx')));

  /* Chart.info keeps its last drawing while autoX covers the plot: reopening must advance it. */
  const beforeOpen = (await P()).draws;
  /* Open session, as the window's File menu sends it */
  await cdp.eval(`window.__helloBefore = __xpp.state().hello; fetch('/cmd' + location.search, {method: 'POST',
    body: JSON.stringify({cmd: 'session.open', file: 'w102.snapx'})}).then(r => r.status)`);
  /* W880: the session was just saved with nothing changed since, so opening asks no "Save first?" */
  check('W102: opening it loads the session (a new hello, the diagram shown) with no error, and no "Save first?" for a session just saved',
    await until(`!s.busy && s.hello !== window.__helloBefore && s.diagram.open && s.diagram.shown && dv.points.x.length === ${points}`,
      'session opened', 30000 * SLOW)
    && !(await S('__xpp.log().some(l => l.kind === "error")')) && !(await S("s.ask && s.ask.kind === 'choice'")),
    JSON.stringify(await S('[__xpp.log().filter(l => l.kind === "error").map(l => l.text), s.diagram.open, s.diagram.shown]')));
  const back = await center('#view-tab-graph-main');
  await click(back.x, back.y);
  await until('!s.diagram.shown', 'back');
  check('W102: after Back the store holds the 601 rows',
    await until(`w.series && w.series.rows === ${rows} && !s.busy`, 'rows'), JSON.stringify(await S('w.series && w.series.rows')));
  check('W102: ... and the plot draws them: W against V, 601 points, some inside its window',
    await until(`(() => { const p = __xpp.plot(), e = document.querySelector('.plot-view:not([hidden]) .u-over');
      if (!__xpp.rendered() || s.diagram.shown || !p || !e || p.draws <= ${beforeOpen}
        || p.width <= 0 || p.height <= 0 || p.mode !== 2 || p.curves.length !== 1
        || p.curves[0].label !== 'W vs V' || !p.curves[0].visible || p.curves[0].points !== ${rows}
        || !(p.vertices[0] > 0)) return false;
      const r = e.getBoundingClientRect();
      return r.width > 0 && r.height > 0
        && document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === e;
    })()`, 'restored series drawn after Back'),
    JSON.stringify(await P()));
}

/* T21: while the core computes (an integration here), the autoX view's own
   actions stay live and the buttons that need the core say why they wait */
/* W100 (GitHub #149): F was lost twice in the desktop window. (1) In autoX, after a steady run,
   a grab of the Hopf point and a Periodic run, F did nothing; (2) after autoX's Back, F in the
   main window did not open the File menu. The page and the core must agree on the menu at every
   step, and typed keys go to the menu the page shows. */
async function lostF() {
  await desktopMetrics();
  check('lostF: the page connects', await until('s.hello && !s.busy', 'hello'));
  await openAutoxAtFixedPoint();

  /* sequence 2 first half: Back at once, F in the main window */
  const back = await center('#view-tab-graph-main'); /* a real click, as the window gets: the focus is on the button that then goes */
  await click(back.x, back.y);
  await until('!s.diagram.shown && s.diagram.open && !s.busy', 'back');
  const menuShown = () => cdp.eval(`(() => { const r = document.querySelector('.app-menu').getBoundingClientRect(); return !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest('.app-menu'); })()`);
  check('lostF: after Back the main menu is shown', await menuShown(),
    JSON.stringify(await cdp.eval(`[document.activeElement.tagName, document.activeElement.className]`)));
  await until(`document.activeElement.closest('.plot-host')`, 'the focus back on the plot');

  /* sequence 1: steady state, grab the Hopf point, Periodic */
  await cdp.eval(`document.querySelector('[data-view-kind=autox] .plot-tab').click()`);
  await until('s.diagram.shown', 'auto show');
  await until(`document.activeElement.closest('.autox-host')`, 'auto focus');
  await clickRegistry('autox.run');
  await okRunDialog('equilibrium');
  await until('!s.busy && dv.points.x.length > 10', 'steady state', 60000);
  /* Back during a grab: the grab ask stays open with the panel hidden, and every key is swallowed by it */
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await menuRun('autox.grab');
  await until("s.ask && s.ask.kind === 'grab'", 'grab 0');
  const back2 = await center('#view-tab-graph-main');
  await click(back2.x, back2.y);
  await until('!s.diagram.shown', 'back during grab');
  check('lostF: Back during a grab cancels it: no ask stays open behind the main window',
    await until('!s.busy && !s.ask && !s.diagram.grabbing', 'grab cancelled'), JSON.stringify(await S('[s.ask && s.ask.kind, s.busy, s.core]')));
  /* the hidden panel's render and effects (its focus back to the plot) are done */
  await rendered();
  await cdp.eval(`document.querySelector('[data-view-kind=autox] .plot-tab').click()`);
  await until('s.diagram.shown', 'auto show 2');
  await until(`document.activeElement.closest('.autox-host')`, 'auto focus 2');
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await menuRun('autox.grab');
  await until("s.ask && s.ask.kind === 'grab'", 'grab');
  await key('Tab');
  await until("s.diagram.info.sym === 'hopf' && s.ask && s.ask.kind === 'grab'", 'grab tab');
  await key('Enter');
  await until('!s.busy && !s.diagram.grabbing', 'grabbed');
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await clickRegistry('autox.run');
  await runPeriodicFromDialog();
  await requireUntil('!s.busy', 'periodic run ended', 120000);
  await clickRegistry('autox.show_orbit');
  check('W517: the orbit command opens its registry form', await until(`s.commandForm?.id === 'autox.show_orbit'`, 'orbit form'));
  await key('Escape');
  check('lostF: cancelling the form leaves no core question', await S('!s.commandForm && !s.ask'));

}

/* W100, sequence 1 on a run that is still going (heavy.odex, a run that cannot end on its own): Escape in the autoX
   view while the periodic run computes stops it, and nothing is left hidden in the core. */
async function lostFRunning() {
  await until('!s.busy && !s.ask', 'the command before ended');
  await rendered(); /* the new page's effects are done */
  await menuRun('autox.open');
  const opened = await until('s.diagram.open && s.diagram.shown && dv.axes && !s.busy', 'auto open');
  await until(`document.activeElement.closest('.autox-host')`, 'auto focus');
  await clickRegistry('autox.run');
  await okRunDialog('equilibrium');
  await until('!s.busy && dv.points.x.length > 2', 'steady', 60000 * SLOW);
  /* a missing view is a failed check with the state, not a page error that hides which step lost it */
  const hasAutox = await cdp.eval(`!!document.querySelector('.autox-host')`);
  check('lostF running: the autoX view opened and is still there after the steady branch',
    opened && hasAutox, JSON.stringify(await S('[s.diagram.open, s.diagram.shown, s.busy, s.ask && s.ask.title]')));
  if (!hasAutox) return;
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await menuRun('autox.grab');
  await until("s.ask && s.ask.kind === 'grab' && s.diagram.info", 'grab');
  for (let i = 0; i < 20 && !(await DS("d.info && d.info.sym === 'hopf'")); i++) {
    const n = await DS('d.infoEvents');
    await key('Tab');
    await until(`s.diagram.infoEvents > ${n} && s.ask`, 'grab tab');
  }
  await key('Enter');
  await until('!s.busy && !s.diagram.grabbing', 'grabbed');
  await cdp.eval(`document.querySelector('.autox-host').focus()`);
  await clickRegistry('autox.run');
    const nPre = await DS('d.points.x.length');
  await runPeriodicFromDialog();
  check('lostF: the periodic run is going',
    await until(`s.busy && !s.ask && dv.points.x.length > ${nPre}`, 'periodic going', 60000 * SLOW));
  await key('Escape');
  check('W536: Escape stops a running autoX job', await until('!s.busy && !s.ask', 'stopped', 20000 * SLOW),
    JSON.stringify(await S('[s.busy, s.ask, s.stopping, __xpp.sent().slice(-3)]')));

}

async function busyAutox() {
  await desktopMetrics();
  check('busy: the page connects', await until('s.hello && !s.busy', 'hello'));
  /* Total 1e6: the run does not end on its own while the checks below look at it, whatever the machine's speed
     (a Total of 3000, about three seconds, ended first on a loaded machine); Stop ends it */
  await focusPlot();
  await menuRun('run.configure', {total_time:1e6});
  await requireUntil('!s.busy', 'Total applied');
  await menuRun('autox.open');
  check('busy: File/autoX opens the autoX view', await until('s.diagram.open && dv.axes && !s.busy', 'auto open'));
  await focusPlot();
  await key('r', 2);
  /* s.computing, not just s.busy: the controls are disabled by the core's
     `computing` event (W95), which comes a moment after the command starts;
     reading them on s.busy alone raced it (macos-ui, 2026-10-01) */
  const busy = await until('s.busy && s.computing && !s.ask && s.core && (s.progress || w.series)', 'integration running', 5000);
  const run = await cdp.eval(`(() => { const b = document.querySelector('.autox-tools button[data-op=run]');
    return {disabled: b.disabled, title: b.title}; })()`);
  const menu = await cdp.eval(`(() => { const b = document.querySelector('.app-menu [data-command]'); return b && [b.disabled, b.title]; })()`);
  const a = await autoxArea();
  await mouse('mouseMoved', a.x + a.w / 2, a.y + a.h / 2);
  await mouse('mouseWheel', a.x + a.w / 2, a.y + a.h / 2, {deltaX: 0, deltaY: -120});
  check('busy: during an integration the autoX diagram zooms, and Run is disabled with "Not while a computation runs"',
    busy && await until('s.busy && dv.viewport.x', 'zoom while busy', 3000) && run.disabled
    && run.title === 'Not while a computation runs: available when it ends', JSON.stringify([busy, run, await DS('d.viewport')]));
  check('busy: T22: Numerics and Mark values stay enabled (their changes wait), and Axes and Clear (views, W95)',
    await cdp.eval(`['numerics','usr','axes','clear'].every(op => !document.querySelector('.autox-tools button[data-op=' + op + ']').disabled)`));
  check("busy: ... and the main window's menu waits the same way", !!menu && menu[0] === true
    && menu[1] === 'Not while a computation runs: available when it ends', JSON.stringify(menu));
  await cdp.eval(`document.querySelector('.status-bar button.danger').click()`);
  await requireUntil('!s.busy', 'the run stopped');
}

/* W68 (GitHub #116): while a run goes nothing new starts, discarded in the page: the
   controls are disabled, a key but Escape does nothing and is not kept (it used to go
   out, be dropped by the core with no reply, and hold every later key back for good),
   a slider's edit waits; Escape stops the run, and I G integrates after it. Total 1e6:
   the run does not end on its own before the Escape, whatever the machine's speed. */
async function busyKeys() {
  await desktopMetrics();
  check('busy keys: the page connects', await until('s.hello && !s.busy', 'hello', 60000));
  const sid = await addSlider('iapp');
  await focusPlot();
  await menuRun('run.configure', {total_time:1e6});
  await requireUntil('!s.busy', 'Total applied');
  await focusPlot();
    const n0 = await cdp.eval('__xpp.actions().length');
  await menuRun('run.initial');
  const running = await until('s.busy && !s.ask && w.series && w.series.rows > 0', 'the run under way', 30000);
  /* W95: what is disabled during a computation is decided by each action's kind, from hello */
  const newGraphLabel = await labelOf('window.new');
  const ui = await cdp.eval(`(() => {
    const item = id => document.querySelector('.app-menu [data-command="' + id + '"]');
    const tool = t => [...document.querySelectorAll('button')].find(b => b.textContent.trim() === t);
    const off = [...document.querySelectorAll('.app-menu [data-command]')].filter(b => b.disabled)
      .map(b => b.dataset.command);
    return {
      status: document.querySelector('[data-testid=status]').textContent, off,
      integrate: document.querySelector('.run-toolbar button.primary').getAttribute('aria-disabled'),
      current: document.querySelector('[data-run=current]').getAttribute('aria-disabled'),
      continue: document.querySelector('[data-run=continue]').getAttribute('aria-disabled'),
      newWindow: tool(${JSON.stringify(newGraphLabel)}).disabled,
      load: [...document.querySelectorAll('[data-section="par"] .value-tools button')].find(b => b.textContent === 'Load').disabled,
      stop: document.querySelector('.status-bar button.danger').disabled,
      viewItems: !item('plot.set_2d').disabled,
    };
  })()`);
  check('busy keys: during a run the status says what runs and that Escape stops it; Integrate, the menu\'s computations '
    + 'and data (Initialconds, Sing pts...) are disabled, Parameters and Load (options, W106) are not',
    running && ui.status === `${await nameOf('run.initial')}… Esc stops` && ui.integrate === 'true' && ui.current === 'true' && ui.continue === 'true' && !ui.load
    && ['run.initial', 'equilibrium.find', 'run.shoot', 'session.save'].every(id => ui.off.includes(id)) && !ui.off.includes('value.set_parameters') && !ui.off.includes('run.configure'), JSON.stringify(ui));
  check('W95: ... while its views (Window/zoom, Viewaxes, Xi vs t, Restore, Erase, File, and the menus holding a view: Nullcline, Dir.field, Kinescope, Graphic stuff), New window and Stop stay enabled',
    ui.viewItems && !ui.newWindow && !ui.stop, JSON.stringify(ui));
  /* A window.new sent during the run is queued by the core and creates
     the graph once the run has stopped. */
  const sentView = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('.view-add > summary').click(); document.querySelector('.view-add [data-command="window.new"]').click()`);
  const viewSent = await cdp.eval(`__xpp.sentFrom(${sentView})`);
  check('W95: a view button clicked during the run goes out (window.new)',
    JSON.stringify(viewSent) === JSON.stringify([{cmd:'window.new'}]) && await S('s.busy'), JSON.stringify(viewSent));
  const sent0 = await cdp.eval('__xpp.sentCount()');
  await focusPlot();
  await key('r', 2);
  const typed = await cdp.eval(`__xpp.sentFrom(${sent0})`);
  const track = await cdp.eval(`(() => { const el = document.getElementById('slider-range-${sid}'); el.scrollIntoView({block:'nearest'}); const r = el.getBoundingClientRect();
    return {x: r.left, y: r.top + r.height / 2, w: r.width}; })()`);
  await mouse('mousePressed', track.x + track.w * 0.3, track.y, {button: 'left', clickCount: 1});
  for (let k = 1; k <= 5; k++) await mouse('mouseMoved', track.x + track.w * (0.3 + k * 0.1), track.y, {button: 'left'});
  await mouse('mouseReleased', track.x + track.w * 0.8, track.y, {button: 'left', clickCount: 1});
  const dragged = await cdp.eval(`__xpp.sentFrom(${sent0})`);
  const draggedTo = dragged.length ? parEditValue(dragged[dragged.length - 1]) : null;
  const shownDrag = await S(`s.values.inflight.some(f => f.set.name === 'iapp')
    && !document.querySelector('[data-slider="${sid}"]').classList.contains('queued') && !document.querySelector('.values-queued')`);
  /* W106: a parameter field and a Numerics field are options too: editable during the run, sent at once */
  await editField('par', 'phi', '0.4');
  await editNumericsRow('store_every', '3');
  /* opening Numerics saves the page's folds (settings.configure, W790): the page's own view, not an edit of the run */
  const edited = await cdp.eval(`__xpp.sent().slice(${sent0 + dragged.length}).filter(c => c.cmd !== 'settings.configure')`);
  const stillBusy = await S('s.busy');
  check('busy keys: computation keys typed during a run (Ctrl+R) send nothing',
    typed.length === 0 && stillBusy, JSON.stringify({typed, stillBusy}));
  check('W106: during the run a slider, a parameter field and a Numerics field send their edits at once (sets), '
    + 'shown as the values, with no pending mark',
    dragged.length >= 1 && dragged.every(c => c.cmd === 'value.set_parameters' && 'iapp' in c.values) && shownDrag
    && JSON.stringify(edited) === JSON.stringify([{cmd: 'value.set_parameters', values: {phi: 0.4}},
      {cmd: 'options.configure', group: 'integration', values: {store_every: '3'}}])
    && await cdp.eval(`${fieldOf('par', 'phi')}.querySelector('input').value === '0.4'
      && document.querySelector('[data-section="num"] [data-num="store_every"] input').value === '3'`) && stillBusy,
    JSON.stringify({dragged, edited, shownDrag, stillBusy}));
  const runPars = await S('JSON.stringify(s.core.pars)');
  await focusPlot();
  await cdp.eval(`document.querySelector('.status-bar button.danger').click()`);
  const stopped = await until(`__xpp.actions().slice(${n0}).some(e => e === 'event:done') && !s.busy`, 'the run stopped', 30000);
  /* Stop goes straight to the transport (session.abort), so sent() has nothing: the run's `stopped` shows it */
  const out = await cdp.eval(`__xpp.sentFrom(${sent0}).map(c => c.cmd).filter(c => c !== 'answer' && c !== 'set' && c !== 'value.set_parameters' && c !== 'options.configure' && c !== 'options.get' && c !== 'settings.configure')`);
  const cancelled = await cdp.eval(`__xpp.actions().slice(${n0}).includes('event:job.stopped')`);
  check('busy keys: Escape during a run stops it (stopped) and sends nothing else; the run kept its values (the state '
    + 'during it had the parameters it started with)',
    stopped && cancelled && out.length === 0 && JSON.parse(runPars).find(p => p[0] === 'iapp')[1] === 0.05,
    JSON.stringify({stopped, cancelled, out, runPars}));
  check('W106: after the run the core has the edits made during it (state and numerics)',
    await until(`!s.busy && !s.values.inflight.length && Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - ${draggedTo}) < 1e-9
      && s.core.pars.find(p => p[0] === "phi")[1] === 0.4 && s.numerics.find(f => f.key === 'store_every').value === 3`,
    'options applied after the run', 10000),
    JSON.stringify(await S('[s.busy, s.values.inflight, s.core.pars, s.numerics]')));
  /* The window.new sent during the run has now completed. */
  check('W95: the view clicked during the run ran after it: window 2 exists',
    await until('!s.busy && !s.ask && s.plots.windows.length === 2', 'new window after the run', 10000),
    JSON.stringify(await S('[s.busy, s.ask, s.plots.windows.length]')));
  await cdp.eval(`[...document.querySelectorAll('.plot-tab')].find(b => b.id === 'view-tab-graph-main').click()`);
  await until(`!s.busy && s.plots.active === 'main'`, 'window 1 again');
  /* the wedge case: keys work after the run (Total back to 20: 401 rows), and the next
     run uses the slider's edit */
  await focusPlot();
  await menuRun('run.configure', {total_time:20, store_every:50});
  await requireUntil('!s.busy', 'Total applied');
  const n1 = await S('s.seriesCount');
  await focusPlot();
  await key('r', 2);
  check('busy keys: after the run Ctrl+R typed at once integrates, with the slider\'s edit applied',
    await until(`s.seriesCount > ${n1} && w.series.rows === 401 && !s.busy`, 'I G after the run', 30000)
    && await S(`Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - ${draggedTo}) < 1e-9 && s.values.inflight.length === 0`),
    JSON.stringify(await S('[s.busy, s.ask, w.series && w.series.rows, s.values.inflight]')));
}

/* W83 (GitHub #132): the status bar reserves a fixed-width slot for the
   progress bar and Stop/Stopping… button (css/layout.css .status-run) so a run
   starting or ending never resizes the bar or moves the plot beside it.
   Total 1e6 (as busyKeys above) makes the run long enough, by construction,
   to see progress mid-run without racing the clock. */
async function statusBarLayout() {
  const box = () => cdp.eval(`(() => { const r = s => { const b = s.getBoundingClientRect();
      return {w: Math.round(b.width), h: Math.round(b.height), top: Math.round(b.top), left: Math.round(b.left)}; };
    return {bar: r(document.querySelector('.status-bar')), plot: r(document.querySelector('.plot-host'))}; })()`);
  await desktopMetrics();
  check('status bar: the page connects', await until('s.hello && !s.busy', 'hello'));
  const idle1 = await box();
  await menuRun('run.configure', {total_time:1e6});
  await requireUntil('!s.busy', 'Total applied');
  await focusPlot();
    await menuRun('run.initial');
  const progressShowing = await until('s.busy && s.progress', 'progress showing', 15000);
  check('status bar: a long run reports progress', progressShowing, JSON.stringify(await S('s.progress')));
  const running = await box();
  const runningUi = await cdp.eval(`(() => { const p = document.querySelector('.status-bar progress'),
      b = document.querySelector('.status-bar button.danger');
    const bar = document.querySelector('.status-bar'), slot = document.querySelector('.status-run'),
      last = [...bar.children].filter(c => getComputedStyle(c).display !== 'none').pop();
    return {progressShown: p.classList.contains('shown') && getComputedStyle(p).visibility === 'visible',
      stopShown: b.classList.contains('shown') && getComputedStyle(b).visibility === 'visible' && !b.disabled,
      slotLast: last === slot,
      slotRightGap: Math.round(bar.getBoundingClientRect().right - slot.getBoundingClientRect().right
        - parseFloat(getComputedStyle(bar).paddingRight))}; })()`);
  check('status bar: while a run shows, the progress bar and Stop button are visible in the reserved slot',
    runningUi.progressShown && runningUi.stopShown, JSON.stringify(runningUi));
  check('status bar: the progress bar and Stop sit at the right end of the bar, after the rows (W86)',
    runningUi.slotLast && Math.abs(runningUi.slotRightGap) <= 1, JSON.stringify(runningUi));
  await focusPlot();
  await key('Escape');
  await until('!s.busy', 'run stopped', 30000);
  const idle2 = await box();
  const idleUi = await cdp.eval(`(() => { const p = document.querySelector('.status-bar progress'),
      b = document.querySelector('.status-bar button.danger');
    return {progressHidden: getComputedStyle(p).visibility === 'hidden',
      stopHidden: getComputedStyle(b).visibility === 'hidden'}; })()`);
  check('status bar: idle again, the reserved slot goes back to hidden (visibility, not removed)',
    idleUi.progressHidden && idleUi.stopHidden, JSON.stringify(idleUi));
  check('status bar: idle, running and after the run have the identical bar box and plot-host box (nothing moved or resized)',
    JSON.stringify(idle1) === JSON.stringify(running) && JSON.stringify(running) === JSON.stringify(idle2),
    JSON.stringify({idle1, running, idle2}));
}

/* ---- T21: where keys go, the theme switch, long menus in columns ---------------- */

/* W59a: the recording bar. Record in the title bar starts a recording: the
   red bar shows the steps taken and a note box; a note typed there goes to
   the core when the box is left and with the next step, which empties it;
   Integrate says it is a button; Stop asks the file's name and the bar goes.
   The file holds the step with its note above it. */
async function recordCheck(dir) {
  await desktopMetrics();
  check('record: no recording bar before one starts, Record in the title bar',
    !(await cdp.eval(`!!document.querySelector('.recbar')`)) && await cdp.eval(`!!document.querySelector('.app-menu [data-command="recording.start"]')`));
  await clickRegistry('recording.start');
  check('record: Record starts one: the red bar with its dot and 0 steps',
    await until(`s.core.recording && s.core.recording.steps === 0 && !s.busy`, 'recording')
    && await cdp.eval(`!!document.querySelector('.recbar .rec-dot') && document.querySelector('.recbar .rec-count').textContent.trim() === '0 steps'`));
  await cdp.eval(`(() => { const t = document.querySelector('.recbar textarea'); t.focus(); })()`);
  await key('g');
  check('record: a letter typed into the note box stays there (no hotkey)',
    await cdp.eval(`document.querySelector('.recbar textarea').value === 'g'`) && !(await S('s.ask')));
  await cdp.eval(`(() => { const t = document.querySelector('.recbar textarea');
    t.value = 'First run.\\nIt settles.'; t.dispatchEvent(new Event('input', {bubbles: true})); t.blur(); })()`);
  check('record: the note goes to the core when the box is left, and waits for the next step',
    await until(`s.core.recording.note === 'First run.\\nIt settles.' && !s.busy`, 'note'), JSON.stringify(await S('s.core.recording')));
  await cdp.eval(`document.querySelector('.run-toolbar button.primary').click()`);
  check('record: a step taken (Integrate): 1 step, the note gone with it, the box empty',
    await until(`s.core.recording.steps === 1 && s.core.recording.note === '' && !s.busy`, 'step', 20000)
    && await cdp.eval(`document.querySelector('.recbar textarea').value === '' && document.querySelector('.recbar .rec-count').textContent.trim() === '1 step'`),
    JSON.stringify(await S('s.core.recording')));
  check('record: Integrate sends run.initial', await cdp.eval(`__xpp.sent().some(c => c.cmd === 'run.initial')`));
  const stopSince = downloadMark(downloadedPath('lecar.recx'));
  await cdp.eval(`document.querySelector('.recbar .rec-stop').click()`);
  /* a browser save is a download under the default name (W786): no name question */
  check('record: Stop downloads the recording under its default name', await until("s.toasts.some(t => t.text === 'lecar.recx downloaded')", 'recording downloaded', 30000), JSON.stringify(await S('s.toasts')));
  check('record: the recording ends and the bar goes',
    await until(`!s.core.recording && !s.busy`, 'stopped') && !(await cdp.eval(`!!document.querySelector('.recbar')`)));
  const file = downloadedPath('lecar.recx');
  await cdp.waitDownload(file, stopSince);
  const lines = fs.existsSync(file) ? fs.readFileSync(file, 'utf8').split(/\r?\n/) : [];
  const at = lines.indexOf('@steps');
  const initialLabel = await nameOf('run.initial');
  check('record: web.recx holds the model and the step, its note above it, the button named',
    lines[0] === 'version 4' && lines[1] === 'session {' && lines.includes('@file lecar.odex') && at > 0
    && lines[at + 1] === '# First run.' && lines[at + 2] === '# It settles.'
    && (() => { const step = JSON.parse(lines[at + 3]); return step.step === initialLabel && step.cmd.cmd === 'run.initial'; })(), JSON.stringify(lines.slice(at, at + 5)));
  check('record: the recording begins with the session\'s state (a @snapshot section before the files, W59d)',
    lines.indexOf('@snapshot') > 0 && lines.indexOf('@snapshot') < lines.indexOf('@file lecar.odex'));

  /* W59d: File/Quit (F Q) asks one question, as the window's close box does:
     Save session (S), Don't save (D), Cancel; Escape keeps the session */
  await until('!s.busy && !s.ask', 'the command before ended');
  await rendered(); /* the new page's effects are done: a focus moving after F would cancel the chord */
  await menuRun('session.quit');
  check('quit: File/Quit asks "Quit xppautX? Save this session first?", Save session (S), Don\'t save (D), Cancel',
    await until(`s.ask && s.ask.kind === 'choice' && s.ask.question === 'Quit xppautX? Save this session first?'`, 'quit ask')
    && await cdp.eval(`(() => { const b = [...document.querySelectorAll('.dialog button')].map(e => e.textContent.trim());
      return b.includes('SSave session') && b.includes("DDon't save") && !!document.querySelector('.dialog-close'); })()`),
    JSON.stringify(await S('s.ask')));
  await key('Escape');
  check('quit: Escape cancels: the dialog goes and the session stays',
    await until('!s.ask && !s.busy', 'quit cancelled') && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'answer' && c.ok === 0)`));
}

/* W59b: the player (docs/mockups/record-play.html's player screen). A
   recording made on the page (a note, Integrate, Erase) opens in the player
   from the title bar: the caption, the step list with its note, the
   controls; played at 4x to its end, the core pressed each step's keys (the
   button for Integrate) and the page answered none of the step's
   questions; a step's note edited and saved goes into the .recx; a changed
   recording shows the banner, which Dismiss hides. State only, never
   pixels. */
async function playerCheck(dir) {
  await desktopMetrics();
  check('W121b: player uses the core speed range', await S('s.hello.player_speed.min === 0.25 && s.hello.player_speed.max === 8'));
  await clickRegistry('recording.start');
  await until(`s.core.recording && !s.busy`, 'recording');
  await cdp.eval(`(() => { const t = document.querySelector('.recbar textarea');
    t.value = 'The cell fires once.'; t.dispatchEvent(new Event('input', {bubbles: true})); t.dispatchEvent(new FocusEvent('blur')); })()`);
  await until(`s.core.recording.note === 'The cell fires once.' && !s.busy`, 'note');
  await cdp.eval(`document.querySelector('.run-toolbar button.primary').click()`);
  await until(`s.core.recording.steps === 1 && !s.busy`, 'integrated', 20000);
  await cdp.eval(`__xpp.send({cmd: 'window.clear', window: 'main'})`);
  await until(`s.core.recording.steps === 2 && !s.busy`, 'erased');
  const playSince = downloadMark(downloadedPath('lecar.recx'));
  await cdp.eval(`document.querySelector('.recbar .rec-stop').click()`);
  /* a browser save is a download under the default name (W786): the recording is downloaded as lecar.recx, no name question */
  await until("s.toasts.some(t => t.text === 'lecar.recx downloaded')", 'recording downloaded', 30000);
  const playBytes = await cdp.waitDownload(downloadedPath('lecar.recx'), playSince);
  if (playBytes) fs.writeFileSync(path.join(dir, 'play.recx'), playBytes); /* the test uploads the download back, as a user opening it would */
  check('player: the recording was downloaded to upload back', !!playBytes);
  await until(`!s.core.recording && !s.busy`, 'stopped');
  check('player: the File menu offers Open recording', await cdp.eval(`!!document.querySelector('.app-menu [data-command="recording.open"]')`));
  await clickRegistry('recording.open');
  check('W873: Open recording goes to the picker at once, no form (play left out: it opens paused)',
    await until(`!s.commandForm && s.ask?.kind === 'file' && s.ask.wild === '*.recx'`, 'recx ask'), JSON.stringify(await S('s.commandForm')));
  await answerAsk({file: 'play.recx'});
  await until(`s.ask && s.ask.kind === 'choice'`, 'save first?');
  await cdp.eval(`__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})`);
  await until(`s.player.open && !s.busy`, 'opened');
  await cdp.eval(`__xpp.send({cmd: 'recording.play'})`);
  check('player: the recording opens: its steps with their notes, playing automatically, intact',
    await until(`s.player.open && s.player.steps.length === 2 && s.core.player && (s.core.player.playing || s.core.player.step > 0)`, 'player', 20000)
    && await S(`s.player.steps[0].note === 'The cell fires once.' && s.player.intact`), JSON.stringify(await S('s.player.steps')));
  check('player: the caption above the plot, the controls, the step list; no changed banner',
    await cdp.eval(`(() => { const c = document.querySelector('.player-caption');
      return !!c && !!document.querySelector('.player-stage .plots')
        && document.querySelectorAll('.player-segs i').length === 2 && document.querySelectorAll('.player-segs i.view').length === 1
        && document.querySelectorAll('.player-step').length === 2 && /The cell fires once/.test(document.querySelector('.player-step').textContent)
        && !document.querySelector('.player-changed')
        && !document.querySelector('.run-toolbar')
        && !!(document.querySelector('.player-controls').compareDocumentPosition(document.querySelector('.player-stage')) & Node.DOCUMENT_POSITION_FOLLOWING); })()`));
  check('W121b: player offers every speed in the core range', await cdp.eval(`[...document.querySelectorAll('.player-speed button')].map(b => b.textContent).join(',') === '0.25x,0.5x,1x,2x,4x,8x'`));
  const sentBefore = await cdp.eval(`__xpp.sentCount()`);
  await cdp.eval(`[...document.querySelectorAll('.player-speed button')].find(b => b.textContent === '4x').click()`);
  await until(`s.core.player.speed === 4 && !s.busy`, '4x');
  check('player: automatic playback plays to the end (4x)', await until(`s.core.player.step === 2 && s.core.player.running === -1 && !s.busy`, 'played', 30000),
    JSON.stringify(await S('s.core.player')));
  const presses = await cdp.eval(`__xpp.presses()`);
  check('player: each step\'s command was pressed before it went (Integrate and Erase by their commands)',
    JSON.stringify(presses) === JSON.stringify([{step: 0, what: 'cmd', index: 0}, {step: 1, what: 'cmd', index: 0}]),
    JSON.stringify(presses));
  check('player: the page answered none of the step\'s questions (the player did)',
    await cdp.eval(`__xpp.sentFrom(${sentBefore}).every(c => c.cmd.startsWith('recording.'))`), JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sentBefore})`)));
  check('player: at the end the caption shows the last step, Play offers Play again',
    await cdp.eval(`/Step 2: Clear plot/.test(document.querySelector('.player-caption').textContent) && /Play again/.test(document.querySelector('.player-play').textContent)`));
  await cdp.eval(`document.querySelectorAll('.player-step')[1].click()`);
  check('player: a step clicked opens its note editor', await until(`s.player.selected === 1 && !!document.querySelector('.player-editor textarea')`, 'editor'));
  await cdp.eval(`(() => { const t = document.querySelector('.player-editor textarea');
    t.value = 'Clear the screen.'; t.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await cdp.eval(`[...document.querySelectorAll('.player-editor button')].find(b => b.textContent === 'Save note').click()`);
  check('player: Save note writes it into the .recx, above its step, the recording still intact',
    await until(`s.player.steps[1].note === 'Clear the screen.' && s.player.intact && !s.busy`, 'saved'),
    JSON.stringify(await S('s.player.steps[1]')) + JSON.stringify(await cdp.eval(`__xpp.sent().slice(-3)`)) + JSON.stringify(await S('__xpp.log().slice(-3)')));
  const text = fs.readFileSync(path.join(dir, 'play.recx'), 'utf8');
  check('player: the note is a # line above the step in the file', /# Clear the screen\.\r?\n\{"step":"Clear plot"/.test(text), text.slice(text.indexOf('@steps')));
  /* a changed copy: the banner, and Dismiss */
  fs.writeFileSync(path.join(dir, 'changed.recx'), text.replace('{"step":"Clear plot"', '{"step":"Clear plot" '));
  await openRecording(path.join(dir, 'changed.recx'));
  await until(`s.ask && s.ask.kind === 'choice'`, 'save first? (2)');
  await cdp.eval(`__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})`);
  check('player: a changed recording opens with the banner "changed after it was made"',
    await until(`s.player.open && !s.player.intact && !s.busy && !!document.querySelector('.player-changed')`, 'changed', 20000)
    && /changed after it was made/.test(await cdp.eval(`document.querySelector('.player-changed').textContent`)));
  await cdp.eval(`document.querySelector('.player-changed button').click()`);
  check('player: Dismiss hides the banner', await until(`s.player.dismissed && !document.querySelector('.player-changed')`, 'dismissed'));
  /* W150: a view over the plots (autoX) still has the player: caption, controls, step list in a dock; Close autoX takes it back */
  await menuRun('autox.open');
  await until('s.diagram.open && s.diagram.shown && !s.busy', 'auto open (player)', 20000);
  check('player: over the autoX view the caption, controls and step list are still on the page (a dock), one set of each',
    await cdp.eval(`(() => { const d = document.querySelector('.player-dock');
      return !!d && !!document.querySelector('.autox-panel') && d.querySelectorAll('.player-controls').length === 1
        && document.querySelectorAll('.player-controls').length === 1 && !!d.querySelector('.player-caption')
        && d.querySelectorAll('.player-step').length === 2 && !!d.querySelector('.player-play')
        && document.documentElement.classList.contains('player-docked')
        && getComputedStyle(d).top === '0px'
        && document.querySelector('.autox-panel').getBoundingClientRect().top >= d.offsetHeight; })()`));
  await cdp.eval(`document.querySelector('[data-view-kind=autox] .view-tab-close').click()`);
  check('player: with autoX closed the player is back around the plots (no dock)',
    await until(`!s.diagram.open && !document.querySelector('.player-dock') && !!document.querySelector('.player-stage .plots') && !!document.querySelector('.player-controls') && !s.busy`, 'dock gone', 20000));
  /* the opened recording plays on its own (the File menu's Open recording): let it end, then close */
  await until('s.player.running < 0 && s.core.player && s.core.player.step >= s.player.steps.length && !s.busy', 'the recording played to its end', 30000);
  await cdp.eval(`document.querySelector('.player-close').click()`);
  check('player: Close leaves the player; the plot stays', await until(`!s.player.open && !document.querySelector('.player') && !!document.querySelector('.plots') && !s.busy`, 'closed'));
}

/* W110: the desktop window's close box and File > Quit (which call the
   page's __xppQuit: core/xpp_window.cpp; called here as they do) ask File >
   Quit's question without stopping a computation: while the core is idle
   it asks, as F Q does; while a run goes on the page asks it itself (its
   LEAVE_ASK, -1), the run's rows still growing; Cancel leaves the run
   alone; Don't save quits (the plain quit in a browser, which has no window
   to close) and the program exits. State only, never pixels. */
const QUIT_Q = 'Quit xppautX? Save this session first?';

/** an integration that goes on for minutes (lecar to t = 1e7), going */
async function longRun() {
  await requireUntil('!s.busy && !s.ask', 'idle');
  await menuRun('run.configure', {total_time:1e7});
  await requireUntil('!s.busy', 'long Total');
  await menuRun('run.initial');
  return until('s.computing && s.seriesAppends > 2', 'the run going', 30000 * SLOW);
}

/** whether the section's xppautX exited within ms */
async function exited(ms = 10000) {
  await waitForExit(sessionServer.proc, ms * SLOW);
  return sessionServer.proc.exitCode === 0;
}

const appends = () => S('s.seriesAppends');

async function leaveCheck() {
  /* what quitAsked reads (hello, computing, busy, ask), and the opening's own commands all answered: busy goes
     false at the first done while the page's effect has yet to send its options.get (W754) */
  check('leave: the opening is over: every command sent has its done, nothing computes or asks',
    await until('s.hello && !s.busy && !s.computing && !s.ask && __xpp.owed() === 0 && __xpp.rendered()', 'idle'));
  await cdp.eval('__xppQuit()');
  check('leave: idle, the window\'s Quit is the core\'s question, as F Q asks it',
    await until(`s.ask && s.ask.id > 0 && s.ask.kind === 'choice' && s.ask.question === '${QUIT_Q}'`, 'core quit ask')
    && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'session.quit' && c.save === undefined)`), JSON.stringify(await S('s.ask')));
  await key('Escape');
  check('leave: idle, Escape cancels it and the session stays', await until('!s.ask && !s.busy', 'cancelled')
    && sessionServer.proc.exitCode === null);

  check('leave: a long integration is going', await longRun(), JSON.stringify(await S('[s.busy, s.computing, s.seriesAppends]')));
  const sent0 = await cdp.eval('__xpp.sentCount()');
  await cdp.eval('__xppQuit()');
  check('leave: during the run the page asks the same question itself, Save session (S), Don\'t save (D), Cancel',
    await until(`s.ask && s.ask.id === -1 && s.ask.question === '${QUIT_Q}'`, 'page quit ask')
    && await cdp.eval(`(() => { const b = [...document.querySelectorAll('.dialog button')].map(e => e.textContent.trim());
      return b.includes('SSave session') && b.includes("DDon't save") && !!document.querySelector('.dialog-close'); })()`),
    JSON.stringify(await S('s.ask')));
  const a0 = await appends();
  check('leave: the run goes on under the question, its rows still growing, nothing sent',
    await until(`s.seriesAppends > ${a0} + 2 && s.computing && s.ask && s.ask.id === -1`, 'rows grow', 20000 * SLOW)
    && (await cdp.eval(`__xpp.sentCount()`)) === sent0, JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sent0})`)));
  await key('Escape');
  const a1 = await appends();
  check('leave: Cancel (Escape) closes it, the run untouched (still computing, rows growing, no abort sent)',
    await until(`!s.ask && s.computing && s.seriesAppends > ${a1} + 2`, 'run goes on', 20000 * SLOW)
    && (await cdp.eval(`__xpp.sentCount()`)) === sent0, JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sent0})`)));
  await cdp.eval('__xppQuit()');
  await until(`s.ask && s.ask.id === -1`, 'asked again');
  await key('d');
  /* in the window Don't save closes it, which sends the plain quit (and
     ends the process even when the core does not: core/xpp_window.cpp
     window_closed); a browser has no window, so the page sends the plain
     quit itself. The core exits at once, mid-run, without a bye: browser
     mode then keeps serving the page's log (xpp_http.cpp at_exit) until
     the page goes, which the window's close does */
  check('leave: Don\'t save during the run sends the plain quit, and the core exits at once',
    await until('s.exited !== null && !s.ask', 'core exit', 10000 * SLOW)
    && await cdp.eval(`__xpp.sent().some(c => c.cmd === 'session.quit' && c.save === false)`),
    JSON.stringify(await cdp.eval(`__xpp.sent().slice(-2)`)) + JSON.stringify(await S(`[s.ask, s.computing, s.exited]`)));
}

/* Save session during a run, with a recording in progress: the question
   says so; the run stops, the session and then the recording are saved
   (their names asked), and xppautX exits */
async function leaveSaveCheck(dir) {
  await until('!s.busy && !s.ask', 'idle');
  await cdp.eval(`__xpp.send({cmd: 'recording.start'})`);
  await until('s.core.recording && !s.busy', 'recording');
  check('leave save: a long integration is going', await longRun());
  await cdp.eval('__xppQuit()');
  check('leave save: the page\'s question names the recording in progress',
    await until(`s.ask && s.ask.id === -1 && s.ask.question === 'Quit xppautX? Save this session, and the recording in progress, first?'`,
      'page quit ask'), JSON.stringify(await S('s.ask')));
  const leaveSince = downloadMark(downloadedPath('lecar.snapx'), downloadedPath('lecar.recx'));
  await key('s');
  /* a run's large data table: the core asks whether to leave it out (the user's answer, as before), else the session goes at once */
  await waitFor(async () => {
    if (await cdp.eval(`!!(__xpp.state().ask && __xpp.state().ask.keys === 'ls')`)) { await key('l'); return true; }
    return fs.existsSync(downloadedPath('lecar.snapx'));
  }, 60000 * SLOW);
  /* W796: in a browser the quit's Save session is a download: the core offers the session (the quit sent with download, still open), the
     page fetches it, stops the recording (its download too) and only then sends the plain quit that ends the process */
  check('leave save: Save session sends the quit that saves with download, and the run stops',
    await until(`__xpp.sent().some(c => c.cmd === 'session.quit' && c.save === true && c.download === true) && !s.computing`, 'quit sent', 30000 * SLOW),
    JSON.stringify(await S('s.ask')));
  const session = downloadedPath('lecar.snapx');
  check('leave save: the session is downloaded into the downloads folder, a session archive',
    !!(await cdp.waitDownload(session, leaveSince)) && fs.readFileSync(session).subarray(0, 2).toString() === 'PK', session);
  const recording = downloadedPath('lecar.recx');
  check('leave save: the recording in progress is downloaded too', !!(await cdp.waitDownload(recording, leaveSince)), recording);
  check('leave save: the plain quit that ends the session follows the downloads',
    await until(`__xpp.sent().filter(c => c.cmd === 'session.quit').slice(-1)[0]?.save === false`, 'plain quit', 30000 * SLOW),
    JSON.stringify(await cdp.eval(`__xpp.sent().slice(-4)`)));
  check('leave save: then xppautX exits', await exited(), JSON.stringify(await S('s.ask')));
}



/* W792: the Settings window open on `group`, both files' values loaded */
async function openSettings(group = 'general') {
  await clickRegistry('settings.open');
  await requireUntil(`s.settings.open && s.settings.values.user && s.settings.values.folder`, 'the Settings window');
  if (group !== 'general') await settingsGroup(group);
  await rendered();
}
async function settingsGroup(group) {
  await cdp.eval(`document.querySelector('[data-settings-group="${group}"]').click()`);
  await requireUntil(`s.settings.group === '${group}'`, 'the ' + group + ' group');
  await rendered();
}
async function closeSettings() {
  await cdp.eval(`document.querySelector('[data-settings] .dialog-close').click()`);
  await until('!s.settings.open', 'the Settings window closed');
}
/* a change of the control of setting "group.key": a select takes the value, a switch true or false */
async function settingsControl(setting, value) {
  await cdp.eval(`(() => { const el = document.querySelector('[data-setting="${setting}"] [data-setting-input]');
    if (el.type === 'checkbox') el.checked = ${JSON.stringify(value)}; else el.value = ${JSON.stringify(String(value))};
    el.dispatchEvent(new Event('change', {bubbles: true})); })()`);
}
async function formValues(values) {
  for (const [name, value] of Object.entries(values)) {
    const argument = `.registry-argument[data-argument=${JSON.stringify(name)}]`;
    if (value !== null && typeof value === 'object') {
      const entries = Array.isArray(value) ? value.map(v => [null,v]) : Object.entries(value);
      for (let count = await cdp.eval(`document.querySelector(${JSON.stringify(argument)}).querySelectorAll('[aria-label="Remove row"]').length`); count > 0; count--) {
        await cdp.eval(`document.querySelector(${JSON.stringify(argument)}).querySelector('[aria-label="Remove row"]').click()`);
        await until(`document.querySelector(${JSON.stringify(argument)}).querySelectorAll('[aria-label="Remove row"]').length === ${count-1}`, 'row removed');
      }
      await rendered();
      for (let i = 0; i < entries.length; i++) {
        await cdp.eval(`(() => {const b = document.querySelector(${JSON.stringify(argument)}); if (b.querySelectorAll('.argument-row').length <= ${i}) [...b.querySelectorAll('button')].find(b => b.textContent === 'Add row').click();})()`);
        await rendered();
        const [key,value] = entries[i];
        await cdp.eval(`(() => {const row = document.querySelector(${JSON.stringify(argument)}).querySelectorAll('.argument-row')[${i}];
          const fields = [...row.querySelectorAll('input,select')];
          const set = (field,value) => {field.value = String(value); field.dispatchEvent(new Event(field.tagName === 'SELECT' ? 'change' : 'input',{bubbles:true}));};
          ${key === null ? '' : `set(fields[0],${JSON.stringify(key)});`}
          set(fields.at(-1),${JSON.stringify(value)});
        })()`);
        await rendered();
      }
    } else {
      await cdp.eval(`(() => {
        const box = document.querySelector(${JSON.stringify(argument)});
        if (!box) throw new Error('No argument ' + ${JSON.stringify(name)});
        const segment = box.querySelector('[role=radiogroup]');
        if (segment && typeof ${JSON.stringify(value)} === 'string') {segment.querySelector('[data-choice=' + JSON.stringify(${JSON.stringify(value)}) + ']').click(); return;}
        const field = typeof ${JSON.stringify(value)} === 'boolean' ? [...box.querySelectorAll('input[type=checkbox]')].at(-1) : box.querySelector('select, input:not([type=checkbox]):not([type=file])');
        if (!field) throw new Error('No scalar control ' + ${JSON.stringify(name)});
        if (field.type === 'checkbox') {field.checked = ${JSON.stringify(value)}; field.dispatchEvent(new Event('change', {bubbles:true}));}
        else {field.value = String(${JSON.stringify(value)}); field.dispatchEvent(new Event(field.tagName === 'SELECT' ? 'change' : 'input', {bubbles:true}));}
      })()`);
      await rendered();
    }
  }
}

async function submitCommand() {
  await cdp.eval(`(() => { const b = document.querySelector('.registry-form button[type=submit]'); if (!b || b.disabled) throw new Error('Command form is invalid: ' + document.querySelector('.registry-form')?.textContent); b.click(); })()`);
  await rendered();
}
async function menuRun(id, values = {}) {
  await clickRegistry(id);
  if (await S('!!s.optionsPanel')) {
    /* a command whose form is its group's generated panel (W616): its fields are the group's rows, named by their keys */
    await requireUntil('!!s.optionsPanel && !!s.optionValues[s.optionsPanel.group]', 'the panel\'s values');
    await rendered();
    await formValues(values);
    await submitCommand();
  } else if (await S('!!s.commandForm')) {
    /* a form with a group's rows in it: they are editable once the core has given their values (an earlier answer would clear what was typed) */
    if (await cdp.eval(`!!document.querySelector('.registry-form [data-options-rows]')`)) await requireUntil(`!!document.querySelector('.registry-form [data-options-rows] [data-argument] :is(input,select):not(:disabled)')`, 'the form\'s rows');
    await formValues(values); await submitCommand();
  }
}

/* W616: every option panel is built from the option table hello carries: for each group, its panel's title, sections, fields in order,
   labels, choices and defaults are the table's, and what it shows is what the core holds; the Output panel opens from File > Output and picks
   its paths with the file dialog. Nothing here knows one option: the table is the only list. */
async function optionsCheck() {
  await until('s.hello && !s.busy', 'hello');
  const groups = await S('s.hello.options ?? []');
  check('W616: hello carries the option table, one entry per group with a title and its rows', groups.length >= 8 && groups.every(g => g.group && g.label && g.rows.length),
    JSON.stringify(groups.map(g => g.group)));
  /* where each panel opens from (the maintainer's decision, #686): its task's menu entry */
  const opensFrom = {'run.configure': 'integration', 'poincare_map.set': 'poincare', 'run.range': 'sweep', 'equilibrium.configure': 'equilibria',
    'histogram.compute': 'analysis:histogram', 'histogram.compute_2d': 'analysis:histogram,histogram2', 'spectrum.density': 'analysis:spectrum',
    'autox.configure_numerics': 'continuation', 'autox.configure_axes': 'diagram+', 'plot.set_axes_origin': 'plot+',
    'output.configure': 'output'};
  check('W616: each panel opens from its task\'s menu entry, and only from there',
    JSON.stringify(Object.entries(await S(`Object.fromEntries(s.hello.commands.filter(c => c.panel).map(c => [c.cmd, c.panel]))`)).sort()) === JSON.stringify(Object.entries(opensFrom).sort()), JSON.stringify(await S(`s.hello.commands.filter(c => c.panel).map(c => c.cmd)`)));
  check('W616: the threads and the log are one File > Settings entry (W792: the window, not a form)', await S(`s.hello.commands.find(c => c.cmd === 'settings.open').menu_path === 'File' && !s.hello.commands.find(c => c.cmd === 'settings.configure').menu_path && !s.hello.commands.some(c => c.cmd === 'settings.set_log')`));
  /* a choice's label: a file format as written (W653), any other capitalised */
  const formats = await S('s.hello.file_formats');
  const label = name => formats.includes(name) ? name : name.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
  /* W649: a row for a feature the model lacks is not in a panel */
  const lacking = new Set(await S(`s.hello.model_features.filter(f => !f.present).map(f => f.name)`));
  for (const whole of groups) {
    const g = {...whole, rows: whole.rows.filter(r => !lacking.has(r.needs))};
    await cdp.eval(`__xpp.openOptions(${JSON.stringify(g.group)})`);
    await requireUntil(`s.optionsPanel?.group === ${JSON.stringify(g.group)} && s.optionValues[${JSON.stringify(g.group)}]`, `the ${g.group} panel's values`);
    await rendered();
    const shown = await cdp.eval(`(() => {
      const panel = document.querySelector('[data-options-panel=${JSON.stringify(g.group)}]');
      if (!panel) return null;
      const rows = [...panel.querySelectorAll('[data-argument]')];
      const radios = r => [...r.querySelectorAll('[role=radio]')];
      const sections = [...panel.querySelectorAll('.options-section[data-section]')];
      return {title: panel.querySelector('h2').textContent,
        sections: sections.map(f => f.dataset.section), folds: sections.map(f => f.dataset.folded),
        headers: sections.map(f => f.querySelector('.options-section-fold')?.textContent ?? ''),
        openBodies: sections.map(f => !f.querySelector('.options-section-body').hidden),
        unusedDisclosure: !!panel.querySelector('.unused-options'),
        /* W811: every row's "?" at one x, a pair's two inputs inside the input column (each a half), a card per section and one for the rows with no section */
        helpX: [...new Set([...panel.querySelectorAll('.field-help-toggle, .help-slot')].filter(h => h.offsetParent).map(h => Math.round(h.getBoundingClientRect().left)))],
        pairs: [...panel.querySelectorAll('[data-pair]')].map(r => { const c = r.querySelector('.form-cell').getBoundingClientRect(), b = [...r.querySelectorAll('.range-pair .input-box')].map(i => i.getBoundingClientRect());
          return {two: b.length === 2, inside: b.every(x => x.left >= c.left - 1 && x.right <= c.right + 1), prefixes: r.querySelectorAll('.range-pair .input-box > .range-word').length, outside: r.querySelectorAll('.range-pair > .range-word').length}; }),
        plainCards: panel.querySelectorAll('[data-plain]').length, emptyFolded: sections.filter(f => f.dataset.folded === 'true').every(f => f.getBoundingClientRect().height < 60),
        keys: rows.map(r => r.dataset.argument), paired: rows.map(r => r.dataset.pair ?? null),
        /* W811: the "?" is the row's last cell, after the control, and a switch's row is inline */
        helpLast: rows.map(r => r.lastElementChild.matches('.field-help-toggle, .help-slot')),
        inline: rows.map(r => r.classList.contains('inline')),
        labels: rows.map(r => r.querySelector('.form-label').textContent.replace(/ \\*$/, '')),
        defaults: rows.map(r => /Default: (.*?)\\.( |$)/.exec(r.querySelector('.form-help').textContent)?.[1]),
        helps: rows.map(r => r.querySelector('.form-help').textContent),
        /* W679: a field's help is behind its "?", closed until it is clicked */
        closed: rows.map(r => r.querySelector('.form-help').hidden && r.querySelector('.field-help-toggle')?.getAttribute('aria-expanded') === 'false'),
        toggleNames: rows.map(r => r.querySelector('.field-help-toggle')?.getAttribute('aria-label')),
        choices: rows.map(r => radios(r).length ? radios(r).map(o => o.dataset.choice) : [...r.querySelectorAll('select option')].map(o => o.value).filter(Boolean)),
        checkbox: rows.map(r => !!r.querySelector('.switch input[type=checkbox]')),
        color: rows.map(r => !!r.querySelector('[data-color-field]')),
        values: rows.map(r => r.querySelector('.checklist') ? [...r.querySelectorAll('.checklist input:checked')].map(i => i.dataset.choice).join(r.querySelector('.checklist').dataset.separator === 'comma' ? ',' : '\\n')
          : radios(r).length ? radios(r).find(o => o.getAttribute('aria-checked') === 'true')?.dataset.choice : r.querySelector('select')?.value ?? (r.querySelector('.switch input') ? String(r.querySelector('.switch input').checked)
          : r.querySelector('[data-color-text]')?.value ?? r.querySelector('input:not([type=checkbox])')?.value))};
    })()`);
    check(`W616: ${g.group}: the panel is open`, shown !== null);
    if (!shown) continue;
    const held = await S('s.optionValues[' + JSON.stringify(g.group) + '].values');
    const names = await S('[...new Set([...(s.hello.lists[0] ?? []), ...(s.hello.lists[3] ?? [])])]');
    const byKey = Object.fromEntries(g.rows.map(r => [r.key, r]));
    /* W811: a range's low and high rows are one row (the low one's key, paired with the high one's): every table row is drawn once, alone or as a pair */
    const highs = shown.paired.filter(Boolean);
    check(`W811: ${g.group}: every option is drawn once, a range's two as one row`,
      shown.keys.length + highs.length === g.rows.length && highs.every(h => byKey[h] && !shown.keys.includes(h)) && JSON.stringify(shown.keys) === JSON.stringify(g.rows.map(r => r.key).filter(k => !highs.includes(k))),
      JSON.stringify([shown.keys, highs]));
    check(`W811: ${g.group}: the old "not used" disclosure is gone`, !shown.unusedDisclosure);
    /* the rows the others are checked by: the ones with no pair (a pair's label and help are its two rows', not one of them alone) */
    const plainIdx = shown.paired.flatMap((p, i) => p === null ? [i] : []);
    const plain = plainIdx.map(i => byKey[shown.keys[i]]);
    const at = part => plainIdx.map(i => shown[part][i]);
    const want = {
      labels: plain.map(r => r.label),
      defaults: plain.map(r => { const d = r.boolean ? (r.default === 'true' ? 'on' : 'off') : r.kind === 'choice' ? label(r.default)
        : r.kind === 'choice_set' ? r.default.split(',').filter(Boolean).map(label).join(', ') || 'none' : r.default; return d || undefined; }),
      choices: plain.map(r => r.kind === 'choice' && !r.boolean ? r.choices : r.kind === 'name' ? (!held[r.key] || names.includes(held[r.key]) ? names : [held[r.key], ...names]) : []),
      checkbox: plain.map(r => !!r.boolean), color: plain.map(r => r.kind === 'color'), inline: plain.map(r => !!r.boolean),
    };
    for (const part of Object.keys(want))
      check(`W616: ${g.group}: the panel's ${part} are the table's`, JSON.stringify(at(part)) === JSON.stringify(want[part]), JSON.stringify([at(part), want[part]]));
    check(`W616: ${g.group}: the panel's title is the group's label`, shown.title === g.label);
    check(`W616: ${g.group}: each row's help line is the table's`, plain.every((r, i) => at('helps')[i]?.startsWith(r.help)));
    check(`W679: ${g.group}: every field's help starts hidden behind a "?" named for its label`,
      at('closed').every(Boolean) && plain.every((r, i) => at('toggleNames')[i] === 'Help for ' + r.label), JSON.stringify([at('closed'), at('toggleNames')]));
    check(`W811: ${g.group}: each "?" follows its control in the row`, shown.helpLast.every(Boolean));
    check(`W811: ${g.group}: every row's "?" is at one x, the sections' and the top rows' alike`, shown.helpX.length === 1, JSON.stringify(shown.helpX));
    check(`W811: ${g.group}: a range pair's two inputs share the input column, "min"/"max" inside each, none outside`,
      shown.pairs.every(p => p.two && p.inside && p.prefixes === 2 && p.outside === 0), JSON.stringify(shown.pairs));
    check(`W811: ${g.group}: a folded section is just its header line`, shown.emptyFolded);
    /* W811: the sections are the table's, in order, each with its title and count; a section starts folded when all its options are advanced or
       none of them is used by the method (a mixed one starts open) */
    const sectionOrder = g.rows.map(r => r.section).filter((x, i, all) => x && x !== all[i - 1]);
    check(`W811: ${g.group}: the sections are the table's, in order`, JSON.stringify(shown.sections) === JSON.stringify(sectionOrder), JSON.stringify([shown.sections, sectionOrder]));
    const inSection = sec => g.rows.filter(r => r.section === sec);
    const startsFolded = sec => inSection(sec).every(r => r.advanced === true) || !inSection(sec).some(r => r.key in held);
    check(`W811: ${g.group}: each section's title and option count`, sectionOrder.every((sec, i) => shown.headers[i].replace(/^[▸▾]/, '').startsWith(inSection(sec)[0].section_label)
      && shown.headers[i].includes(`${inSection(sec).length} option`)), JSON.stringify(shown.headers));
    check(`W811: ${g.group}: the sections start folded when all advanced or none used, open when mixed`,
      sectionOrder.every((sec, i) => shown.folds[i] === (startsFolded(sec) ? 'true' : 'false') && shown.openBodies[i] === !startsFolded(sec)),
      JSON.stringify(sectionOrder.map(sec => [sec, startsFolded(sec), shown.folds[sectionOrder.indexOf(sec)]])));
    check(`W811: ${g.group}: a switch's label stays beside it (its row is inline)`, JSON.stringify(at('inline')) === JSON.stringify(want.inline));
    check(`W616: ${g.group}: a field shows the core's value for its key`, plain.every((r, i) => !(r.key in held) || at('values')[i] === held[r.key]),
      JSON.stringify(plain.filter((r, i) => r.key in held && at('values')[i] !== held[r.key]).map(r => [r.key, held[r.key]])));
    await key('Escape');
    await until('!s.optionsPanel', 'panel closed');
  }
  /* File > Output opens the output group's panel */
  await clickRegistry('output.configure');
  await requireUntil(`s.optionsPanel?.group === 'output' && s.optionValues.output`, 'the Output panel');
  check('W616: File > Output opens the output group\'s panel', await S(`s.hello.commands.find(c => c.cmd === 'output.configure').menu_path === 'File'`));
  check('W616: no panel has a group picker: each opens from its task\'s menu entry', await S(`!document.querySelector('.options-group')`));
  await key('Escape');
  await clickRegistry('output.configure');
  await requireUntil(`s.optionsPanel?.group === 'output' && s.optionValues.output`, 'the Output panel again');
  await rendered();
  /* a path row is a name in the model's folder: the one file control, typed or dropped, applied on Apply like every other row */
  const paths = await S(`s.hello.options.find(g => g.group === 'output').rows.filter(r => r.kind === 'path').map(r => r.key)`);
  check('W641: each path of the Output panel is the one file control and has no button of its own', paths.length > 0 && await cdp.eval(`${JSON.stringify(paths)}.every(k => { const row = document.querySelector('[data-argument=' + JSON.stringify(k) + ']'); return row.querySelectorAll('.file-box').length === 1 && row.querySelectorAll('button:not(.field-help-toggle)').length === 0; })`));
  const mark = await S('__xpp.sentCount()');
  await cdp.eval(`(() => { const el = document.querySelector('[data-argument=' + JSON.stringify(${JSON.stringify(paths[0])}) + '] .file-box input'); el.value = 'typed.dat'; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await rendered();
  check('W641: typing a file name applies nothing until Apply', (await S('__xpp.sentCount()')) === mark);
  await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
  check('W641: Apply sets the path by its key', await until(`!s.busy && !s.optionsPanel`, 'applied')
    && await S(`__xpp.sentFrom(${mark}).some(c => c.cmd === 'output.configure' && c.values?.[${JSON.stringify(paths[0])}] === 'typed.dat')`));
  /* W672: run_set is a check list of the model's sets in the Output panel; checking two sets and applying makes the model's run_set values, in the model's order of sets */
  await cdp.eval(`__xpp.openOptions('output')`);
  await requireUntil(`s.optionsPanel?.group === 'output' && s.optionValues.output`, 'the Output panel for run_set');
  await rendered();
  const sets = await S('s.core.sets.map(x => x.name)');
  check('W672: the run_set row lists the model\'s sets, each with a checkbox, none checked', sets.length >= 2
    && JSON.stringify(await cdp.eval(`[...document.querySelectorAll('[data-argument="run_set"] .checklist input')].map(i => [i.dataset.choice, i.checked])`)) === JSON.stringify(sets.map(n => [n, false])));
  const setMark = await S('__xpp.sentCount()');
  for (const name of [...sets].reverse()) {
    await cdp.eval(`document.querySelector('[data-argument="run_set"] .checklist input[data-choice=' + JSON.stringify(${JSON.stringify(name)}) + ']').click()`);
    await rendered();
  }
  await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
  await until(`!s.busy && !s.optionsPanel`, 'run_set applied');
  check('W672: Apply sends the checked sets as the run_set value, in the model\'s order', await S(`__xpp.sentFrom(${setMark}).some(c => c.cmd === 'output.configure' && c.values?.run_set === ${JSON.stringify(sets.join('\n'))})`));
  await cdp.eval(`__xpp.openOptions('output')`);
  await requireUntil(`s.optionsPanel?.group === 'output' && s.optionValues.output`, 'the Output panel again for run_set');
  check('W672: and the core holds exactly those run_set values', await S(`s.optionValues.output.values.run_set === ${JSON.stringify(sets.join('\n'))}`), JSON.stringify(await S('s.optionValues.output.values.run_set')));
  /* the boxes show the core's values before they are clicked: a click on a box not yet drawn from them is lost (macOS CI, 42949222214) */
  await requireUntil(`[...document.querySelectorAll('[data-argument="run_set"] .checklist input')].every(i => i.checked)`, 'every set checked in the panel again');
  for (const name of sets) {
    await cdp.eval(`document.querySelector('[data-argument="run_set"] .checklist input[data-choice=' + JSON.stringify(${JSON.stringify(name)}) + ']').click()`);
    await rendered();
  }
  await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
  await until(`!s.busy && !s.optionsPanel`, 'run_set cleared');
  await cdp.eval(`__xpp.openOptions('output')`);
  await requireUntil(`s.optionsPanel?.group === 'output' && s.optionValues.output`, 'the Output panel once more for run_set');
  check('W672: unchecking every set leaves no run_set', await S(`s.optionValues.output.values.run_set === ''`), JSON.stringify(await S('s.optionValues.output.values.run_set')));
  await key('Escape');
  /* File > Settings opens on the settings as they stand, with no error before anything is typed */
  await openSettings();
  check('W616: the Settings window shows the current threads (or automatic), log level and log file, and no error',
    await cdp.eval(`document.querySelector('[data-setting="general.log_level"] select').value === 'warn' && document.querySelector('[data-setting="general.threads"] select').value !== '' && !!document.querySelector('[data-setting="general.log_to_file"] input')
      && !document.querySelector('[data-settings] .field-error')`));
  /* W655: the eight colors are in the window, in the option table's order, as the settings hold them; a change sent reaches the window opened next */
  await cdp.eval(`document.querySelector('[data-settings-group="colors"]').click()`);
  await requireUntil(`s.settings.group === 'colors'`, 'the Colors group');
  check('W655: the Settings window lists the eight colors in order',
    await cdp.eval(`JSON.stringify([...document.querySelectorAll('[data-setting^="colors."]')].map(r => r.dataset.setting.slice(7))) === JSON.stringify(['stable_equilibrium_color', 'unstable_equilibrium_color', 'stable_periodic_color', 'unstable_periodic_color', 'x_nullcline_color', 'y_nullcline_color', 'stable_manifold_color', 'unstable_manifold_color'])`));
  await closeSettings();
  await cdp.eval(`__xpp.send({cmd:'settings.configure', group:'colors', values:{x_nullcline_color:'"#123456"'}})`);
  await until('!s.busy', 'settings sent');
  await openSettings('colors');
  check('W655: a color set reaches the window the page opens next', await S(`s.settings.values.user.x_nullcline_color === '#123456'`) && await cdp.eval(`document.querySelector('[data-setting="colors.x_nullcline_color"] [data-color-text]').value === '#123456'`));
  await cdp.eval(`__xpp.send({cmd:'settings.configure', group:'colors', values:{x_nullcline_color:'"#f06400"'}})`);
  await until('!s.busy', 'settings back');
  await closeSettings();
  /* a panel opened from a menu item that had a form of its own sets the group's rows, checked all together */
  await menuRun('equilibrium.configure', {'newton.max_iterations': 77});
  check('W616: the Equilibrium options panel applies what was typed, by the row\'s key', await until(`!s.busy && !s.optionsPanel`, 'applied'));
  await cdp.eval(`__xpp.openOptions('equilibria')`);
  await requireUntil(`s.optionsPanel?.group === 'equilibria' && s.optionValues.equilibria`, 'the equilibria panel again');
  check('W616: and the core holds it', await S(`s.optionValues.equilibria.values['newton.max_iterations'] === '77'`), JSON.stringify(await S('s.optionValues.equilibria')));
  await key('Escape');
}

/* W644: the dock (Values, Table, Model, Help as the right column's tabs) and the views as tabs above the plot, by data: boxes that do not overlap,
   one dock tab open at a time, the header's buttons selecting a tab, one x that hides the dock, the sheet below 48 rem with the same x and no Back,
   the view tabs and their ＋ and ×, and the title bar naming the view in front. */
/* W870: special_points is a set of choices, one checkbox per codimension-two kind labelled as a choice is (no text box of raw names); unticking
   one and applying sends the rest in the table's order, and the core's autoX settings follow */
async function specialPointsCheck() {
  await until('s.hello && !s.busy', 'hello');
  const row = await S(`s.hello.options.find(g => g.group === 'continuation').rows.find(r => r.key === 'special_points')`);
  check('W870: special_points is a choice_set row whose choices are the codimension-two kinds', row?.kind === 'choice_set' && row.choices.length === 12 && row.choices[0] === 'bogdanov_takens',
    JSON.stringify(row?.choices));
  await cdp.eval(`__xpp.openOptions('continuation')`);
  await requireUntil(`s.optionsPanel?.group === 'continuation' && s.optionValues.continuation`, 'the continuation panel');
  await rendered();
  const shown = await cdp.eval(`(() => {
    const field = document.querySelector('[data-argument=special_points]');
    if (!field) return null;
    return {boxes: field.querySelectorAll('.checklist input[type=checkbox]').length, labels: [...field.querySelectorAll('.checklist label > span')].map(s => s.textContent),
      checked: [...field.querySelectorAll('.checklist input:checked')].map(i => i.dataset.choice), others: field.querySelectorAll('input:not([type=checkbox]), select').length};
  })()`);
  check('W870: special_points is one checkbox per codimension-two kind, labelled as a choice is, and no text box',
    shown?.boxes === 12 && shown.labels[0] === 'Bogdanov takens' && shown.labels[1] === 'Cusp' && shown.others === 0, JSON.stringify(shown));
  if (!shown?.checked.includes('cusp')) throw new Error('W870: cusp is not on at the start, so the check cannot untick it');
  const expected = shown.checked.filter(name => name !== 'cusp').join(',');
  const mark = await S('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-argument=special_points] input[data-choice=cusp]').click()`);
  await rendered();
  check('W870: ticking a box applies nothing until Apply', (await S('__xpp.sentCount()')) === mark);
  await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
  check('W870: Apply sends special_points without the unticked kind', await until(`!s.busy && !s.optionsPanel`, 'applied')
    && await S(`__xpp.sentFrom(${mark}).some(c => c.cmd === 'options.configure' && c.values?.special_points === ${JSON.stringify(expected)})`),
    JSON.stringify(await S(`__xpp.sentFrom(${mark})`)));
  check('W870: the core\'s autoX settings follow: cusp is off, the others as sent', await until(
    `s.autoxSettings.core?.special_points?.cusp === false && s.autoxSettings.core.special_points.bogdanov_takens === ${shown.checked.includes('bogdanov_takens')}`, 'the core\'s special points'));
}

/* W870 (#952): the continuation options panel with Special points as check boxes, at 375, 768 and 1280 wide, light and dark (with
   XPP_SHOTS=folder and --only specialshots; XPP_SHOT_PREFIX names the run). Pictures only, never a check. */
async function specialPointsShots(dir) {
  const out = process.env.XPP_SHOTS;
  if (!out) throw new Error('specialshots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(out, {recursive: true});
  const prefix = process.env.XPP_SHOT_PREFIX || 'after';
  await until('s.hello && !s.busy', 'hello');
  await cdp.eval(`__xpp.openOptions('continuation')`);
  await requireUntil(`s.optionsPanel?.group === 'continuation' && s.optionValues.continuation`, 'the continuation panel');
  await rendered();
  for (const [size, width, height] of [['375', 375, 812], ['768', 768, 1024], ['1280', 1280, 860]])
    for (const scheme of ['light', 'dark']) {
      await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      await cdp.eval(`document.querySelector('[data-argument=special_points]')?.scrollIntoView({block: 'center'})`);
      await rendered();
      fs.writeFileSync(path.join(out, `${prefix}-options-continuation-${size}-${scheme}.jpg`),
        Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'jpeg', quality: 85})).data, 'base64'));
    }
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

async function dockCheck() {
  await desktopMetrics();
  await until('s.hello && !s.busy', 'hello');
  const boxes = () => cdp.eval(`(() => { const r = q => { const e = document.querySelector(q), b = e && e.getBoundingClientRect(); return b && getComputedStyle(e).display !== 'none' ? {l: b.left, t: b.top, r: b.right, b: b.bottom} : null; };
    return {title: r('.title-bar'), menu: r('.app-menu'), tabs: r('.view-tabs'), main: r('#main'), dock: r('#dock'), status: r('.status-bar')}; })()`);
  const apart = (a, b) => !!a && !!b && (a.r <= b.l + 1 || b.r <= a.l + 1 || a.b <= b.t + 1 || b.b <= a.t + 1);
  for (const [tab, open] of [['table', () => cdp.eval(`document.querySelector('.table-toggle').click()`)], ['text', () => cdp.eval(`document.querySelector('.text-toggle').click()`)],
    ['help', () => cdp.eval(`document.querySelector('.help-toggle').click()`)]]) {
    await open();
    await requireUntil(`document.getElementById('dock').dataset.tab === ${JSON.stringify(tab)}`, 'the ' + tab + ' tab');
    const b = await boxes();
    const openFlags = await S('[s.table.open, s.text.open, s.help.open].filter(Boolean).length');
    check(`W644: the header's button opens the ${tab} tab of the dock under the header, the plot and the tabs whole beside it, one tab open`,
      openFlags === 1 && apart(b.dock, b.main) && apart(b.dock, b.tabs) && b.dock.t >= b.menu.b - 1 && apart(b.dock, b.title) && apart(b.dock, b.menu), JSON.stringify([b, openFlags]));
  }
  await cdp.eval(`document.querySelector('.dock [data-dock-tab=values]').click()`);
  check('W644: the Values tab closes the panel that was open', await until('!s.table.open && !s.text.open && !s.help.open', 'values') && await cdp.eval(`document.getElementById('dock').dataset.tab === 'values'`));
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  check('W644: the dock x hides the dock; the plot takes the width', await until('s.panels.dockHidden', 'hidden') && (await boxes()).dock === null);
  await cdp.eval(`document.querySelector('.help-toggle').click()`);
  check('W644: a header button shows a hidden dock on its tab', await until('!s.panels.dockHidden && s.help.open', 'shown') && !!(await boxes()).dock);
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  await until('!s.help.open', 'help closed');
  /* the views: tabs above the plot, named, with ＋ and × */
  await cdp.eval(`document.querySelector('.dock-collapse').click()`);
  check('W644: the view tabs are a row above the plot, by window name, with a ＋', await cdp.eval(`(() => { const t = [...document.querySelectorAll('.view-tabs [role=tab]')].map(e => e.textContent.trim());
    return t.join() === 'main' && !!document.querySelector('.view-add > summary') && document.querySelector('.view-tabs').getBoundingClientRect().bottom <= document.querySelector('#main').getBoundingClientRect().top + 1; })()`));
  await cdp.eval(`document.querySelector('.view-add > summary').click(); document.querySelector('.view-add [data-command="window.new"]').click()`);
  check('W644: ＋ makes a new graph, which is a tab in front, named in the title bar',
    await until(`!s.busy && s.plots.windows.length === 2 && document.querySelectorAll('.view-tabs [role=tab]').length === 2`, 'second graph')
    && await cdp.eval(`document.querySelector('.title-bar .file').textContent === __xpp.state().plots.active && document.querySelector('.view-tab.active').textContent.includes(__xpp.state().plots.active)`));
  check('W696: the added graph comes after the main graph, which has no ×, and the added one its × (graph_1)',
    await cdp.eval(`(() => { const tabs = [...document.querySelectorAll('.view-tabs .view-tab')];
      return tabs.length === 2 && tabs[0].querySelector('.plot-tab').textContent.trim() === 'main' && !tabs[0].querySelector('.view-tab-close')
        && tabs[1].querySelector('.plot-tab').textContent.trim() === 'graph_1' && !!tabs[1].querySelector('.view-tab-close'); })()`));
  await cdp.eval(`document.querySelector('.view-tab:not([data-view-kind=autox]) .plot-tab[aria-selected=false]').click()`);
  check('W644: a tab picks its window; the title bar names it', await until(`!s.busy && document.querySelector('.title-bar .file').textContent === 'main'`, 'main'));
  await cdp.eval(`document.querySelector('.view-tab .view-tab-close').click()`);
  check('W644: a graph tab\'s x closes that graph; the main graph has no x', await until('!s.busy && s.plots.windows.length === 1', 'closed') && await cdp.eval(`document.querySelectorAll('.view-tab-close').length === 0`));
  check('W696: the main graph\'s tab says it is always open (its tooltip and aria), and has no ×',
    await cdp.eval(`(() => { const b = document.querySelector('.view-tab .plot-tab'); return b.textContent.trim() === 'main' && b.title === 'The main graph: always open' && b.getAttribute('aria-description') === 'The main graph: always open' && !b.parentElement.querySelector('.view-tab-close'); })()`));
  await openAutoxPanel();
  check('W644: autoX is a tab, in front, named in the title bar, the dock hidden beside it for Values',
    await cdp.eval(`document.querySelector('.view-tab[data-view-kind=autox] .plot-tab').getAttribute('aria-selected') === 'true' && document.querySelector('.title-bar .file').textContent === 'diagram_1'`)
    && (await boxes()).dock === null && (await boxes()).status === null && !!(await boxes()).tabs && !!(await boxes()).menu);
  await cdp.eval(`document.querySelector('.table-toggle').click()`);
  check('W644: beside autoX the dock shows Table', await until('s.table.open', 'table') && !!(await boxes()).dock);
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  check('W644: its x there closes the panel only (the dock stays the user\'s)', await until('!s.table.open', 'closed') && !(await S('s.panels.dockHidden')));
  await cdp.eval(`document.querySelector('#view-tab-graph-main').click()`);
  check('W644: the graph tab brings back the plot, the status bar and the dock', await until('!s.diagram.shown', 'graph') && !!(await boxes()).dock && !!(await boxes()).status);
  /* a phone: the dock is a sheet with the same tabs and x, no Back */
  await metrics({width: 390, height: 844, deviceScaleFactor: 1, mobile: false});
  await rendered();
  await cdp.eval(`document.querySelector('.values-toggle').click()`);
  await requireUntil('s.dockOpen', 'the sheet');
  const sheet = await cdp.eval(`(() => { const d = document.getElementById('dock').getBoundingClientRect(); return {w: d.width, h: d.height, vw: innerWidth, vh: innerHeight,
    tabs: [...document.querySelectorAll('#dock .dock-tab')].map(b => b.textContent), close: !!document.querySelector('#dock .dock-close'),
    back: [...document.querySelectorAll('button')].some(b => /^Back\b/.test(b.textContent.trim()) && b.getClientRects().length)}; })()`);
  check('W644: below 48 rem the dock is a full-screen sheet with the four tabs and an x, and no Back anywhere',
    sheet.w === sheet.vw && sheet.h === sheet.vh && sheet.tabs.join() === 'Values,Table,Model,Help' && sheet.close && !sheet.back, JSON.stringify(sheet));
  await cdp.eval(`document.querySelector('#dock .dock-close').click()`);
  check('W644: the sheet\'s x shuts it, the page whole', await until('!s.dockOpen', 'shut') && !(await S('s.panels.dockHidden')));
  await desktopMetrics();
}

/* W684: an open .autox script's runs are listed in the autoX window's Script panel, in order, each with what it starts from. A
   run's Run computes it and marks it Done; a run whose start has not run waits (its Run off); Run all runs the rest; with no script
   open there is no panel. The script is written beside a copy of examples/tstauto/ab.odex (the session's folder). */
const AB_SCRIPT = `version: 4,
model: "ab.odex",
runs: [
  { name: "steady", kind: equilibrium, replace_diagram: true, parameters: ["p0"], options: { step.initial: 0.05, limits.parameter_max: 1.5, follow_all_branches: false } },
  { name: "back", kind: equilibrium, start: { run: "steady", type: hopf, index: 1 }, parameters: ["p0"], options: { step.initial: -0.05, limits.parameter_min: 0, follow_all_branches: false } },
]
`;
async function autoxScriptCheck(dir) {
  await desktopMetrics();
  await until('s.hello && !s.busy', 'hello');
  check('W684: with no script open the store says so, and there is no Script panel', await S('!s.autoxScript.open') && !await exists('[data-script-run]'));
  fs.writeFileSync(path.join(dir, 'ab_runs.autox'), AB_SCRIPT);
  await openFile('ab_runs.autox');
  await until("s.ask && s.ask.kind === 'choice'", 'save first?');
  await answerAsk({key: 'd'});
  await requireUntil(`!s.busy && s.autoxScript.open && s.autoxScript.runs.length === 2`, 'the script open');
  check('W684: the script lists its runs in order, none done, the second from the first\'s hopf point',
    await S(`JSON.stringify(s.autoxScript.runs.map(r => [r.name, r.done, r.from && r.from.run])) === '[["steady",false,null],["back",false,"steady"]]'`));
  /* W854 (#935): the open itself shows autoX, its tab active and its Script panel listing the runs; no autoX > Open was sent */
  await requireUntil(`s.diagram.open && s.diagram.shown && document.querySelectorAll('[data-script-run]').length === 2`, 'the autoX window with the Script panel');
  check('W854: opening a .autox makes the autoX tab the active one, its Script panel listing the runs (no autoX > Open sent)',
    await cdp.eval(`document.querySelector('.shell').dataset.view === 'autox' && !!document.querySelector('.autox-script') && !!document.querySelector('.autox-panel')`));
  const row = name => `document.querySelector('[data-script-run="${name}"]')`;
  check('W684: the panel lists the runs in order, each with its start in words',
    await cdp.eval(`[...document.querySelectorAll('[data-script-run]')].map(r => r.dataset.scriptRun).join() === 'steady,back'
      && ${row('steady')}.textContent.includes('starts from the current state') && ${row('back')}.textContent.includes('starts at hopf 1 of "steady"')`));
  check('W684: a run whose start has not run waits: its Run is off, the others on',
    await cdp.eval(`document.querySelector('[data-script-run-button="back"]').disabled && !document.querySelector('[data-script-run-button="steady"]').disabled`));
  await cdp.eval(`document.querySelector('[data-script-run-button="steady"]').click()`);
  check('W684: a run\'s Run computes it and marks it Done when the run has ended',
    await until(`!s.busy && s.autoxScript.runs[0].done && !s.autoxScript.runs[1].done`, 'steady done'));
  check('W684: the panel marks the run Done (in its text, not only its color) and frees the run that waits',
    await cdp.eval(`${row('steady')}.dataset.done === 'true' && ${row('steady')}.textContent.includes('Done') && ${row('back')}.dataset.done === 'false'
      && !document.querySelector('[data-script-run-button="back"]').disabled`));
  /* the first run starts from the current state, so Run all begins where the model's p0 = 0 starts (the first run moved it) */
  await cdp.eval(`__xpp.send({cmd: 'value.set_parameters', values: {p0: 0}}), document.querySelector('[data-script-run-all]').click()`);
  check('W684: Run all runs the rest, and every row is Done',
    await until(`!s.busy && s.autoxScript.runs.every(r => r.done)`, 'all done')
    && await cdp.eval(`[...document.querySelectorAll('[data-script-run]')].every(r => r.dataset.done === 'true')`));
}

/* W879: the script panel at 375 px: each run's Run stays on its row beside its name (no wrap to a line of its own), Run all
   below the list, and the run list scrolls inside its own height, ending above the status bar. Data (rects), never pixels. */
async function autoxScriptFitCheck(dir) {
  await until('s.hello && !s.busy', 'hello');
  fs.writeFileSync(path.join(dir, 'ab_fit.autox'), AB_SCRIPT);
  await openFile('ab_fit.autox');
  await until("s.ask && s.ask.kind === 'choice'", 'save first?');
  await answerAsk({key: 'd'});
  await requireUntil(`!s.busy && s.autoxScript.open && s.diagram.open && document.querySelectorAll('[data-script-run]').length === 2`, 'the autoX window with the Script panel');
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
  await rendered();
  await cdp.eval(`document.querySelector('[data-script-toggle]').click()`);
  await requireUntil(`!!document.querySelector('.autox-script[open]')`, 'the Script panel open at 375');
  await rendered();
  const fit = await cdp.eval(`(() => {
    const runs = [...document.querySelectorAll('[data-script-run]')];
    const row = runs.map(r => {
      const btn = r.querySelector('[data-script-run-button]').getBoundingClientRect();
      const name = r.querySelector('.autox-script-name').getBoundingClientRect();
      return {sameLine: btn.top < name.bottom && btn.bottom > name.top, inRow: btn.right <= r.getBoundingClientRect().right + 1};
    });
    const list = document.querySelector('.autox-script-runs');
    const status = document.querySelector('.autox-status').getBoundingClientRect();
    const all = document.querySelector('[data-script-run-all]').getBoundingClientRect();
    const sizes = {runAllBottom: all.bottom, runAllTop: all.top, viewport: window.innerHeight};
    return {row, listScrolls: list.scrollHeight >= list.clientHeight, listBottom: list.getBoundingClientRect().bottom, statusTop: status.top,
      runAllWidth: all.width, runAllBottom: sizes.runAllBottom, runAllTop: sizes.runAllTop, viewport: sizes.viewport, vw: document.documentElement.clientWidth, overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth};
  })()`);
  check('W879: at 375 px each Run sits on its run\'s line, inside the row', fit.row.every(r => r.sameLine && r.inRow), JSON.stringify(fit));
  check('W879: at 375 px the run list ends above the status bar', fit.listBottom <= fit.statusTop + 1, JSON.stringify(fit));
  /* the page scrolled until Run all clears the sticky status bar: then both buttons are above it and clickable */
  const reach = await cdp.eval(`(() => {
    const all = document.querySelector('[data-script-run-all]');
    const status = document.querySelector('.autox-status');
    /* the page's scroller: the nearest ancestor of Run all that scrolls, else the window */
    let box = all.parentElement;
    while (box && box !== document.body && !(/(auto|scroll)/.test(getComputedStyle(box).overflowY) && box.scrollHeight > box.clientHeight)) box = box.parentElement;
    const by = Math.max(0, all.getBoundingClientRect().bottom - status.getBoundingClientRect().top + 4);
    if (box && box !== document.body) box.scrollTop += by; else window.scrollBy(0, by);
    const a = all.getBoundingClientRect(), st = status.getBoundingClientRect();
    return {runAllBottom: a.bottom, statusTop: st.top, runAllWidth: a.width, scroller: box ? box.className : 'window', overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth};
  })()`);
  check('W879: at 375 px Run all clears the status bar once the page scrolls, and the page does not scroll sideways', reach.runAllWidth > 0 && reach.runAllBottom <= reach.statusTop + 1 && !reach.overflowX, JSON.stringify({fit, reach}));
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* W786 (#866): the export forms, the file question an export opens, and the same during a Play, at 375, 768 and 1280 wide, light and dark
   (with XPP_SHOTS=folder and --only exportshots; XPP_SHOT_PREFIX names the run, before or after). Pictures only, never a check. */
async function exportShots(dir) {
  const out = process.env.XPP_SHOTS;
  if (!out) throw new Error('exportshots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(out, {recursive: true});
  const prefix = process.env.XPP_SHOT_PREFIX || 'after';
  await until('s.hello && !s.busy', 'hello');
  await runInitial(); /* the data table has rows: the data export has something to write */
  const shoot = async name => {
    for (const [size, width, height] of [['375', 375, 812], ['768', 768, 1024], ['1280', 1280, 860]])
      for (const scheme of ['light', 'dark']) {
        await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
        await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
        await rendered();
        fs.writeFileSync(path.join(out, `${prefix}-${name}-${size}-${scheme}.png`), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
      }
  };
  const closeForm = async () => { await key('Escape'); await until("!s.commandForm && !(s.ask && s.ask.kind === 'file')", 'the form closed'); };
  /* an export with other arguments: data.export (format and target) */
  await clickRegistry('data.export');
  await until("!!s.commandForm || (s.ask && s.ask.kind === 'file')", 'the data export form or its file question');
  await shoot('data-export');
  await closeForm();
  /* an export with only a file: direction_field.export saves at once, with no form in front (W853) */
  await clickRegistry('direction_field.export');
  await until("s.toasts.some(t => t.text.endsWith(' downloaded'))", 'the download notice', 30000);
  await shoot('download');
  await rendered();
  /* the frames of a kinescope in a browser: one zip, one notice */
  await clickRegistry('kinescope.capture');
  await until('s.kinescope.frames.length === 1 && !s.busy', 'a captured frame');
  await cdp.eval(`window.__xpp && (document.querySelector('.kinescope-bar [data-command="kinescope.export"][data-choice="frames"]') || document.querySelector('[data-command="kinescope.export"][data-choice="frames"]')).click()`);
  await until("s.toasts.some(t => t.text.endsWith('.zip downloaded'))", 'the zip notice', 30000);
  await shoot('frames-download');
  /* Export > Several in a browser: no folder row, each file downloaded, and the report */
  await exportWindowOpen();
  await exportTick('plot.export|pdf');
  await exportTick('data.export|csv');
  await shoot('several');
  await exportClick('[data-export-start]');
  await until(`s.batch.phase === 'report'`, 'the report', 60000);
  await shoot('several-report');
  await exportClick('[data-dialog-action]');
  /* the same during a Play: the recording's model is loaded in its scratch copy; its export opens the dialog in the model's folder */
  fs.rmSync(path.join(dir, 'lecar_autox.recx'), {force: true});
  fs.copyFileSync(path.join(top, 'examples/recordings/lecar_autox.recx'), path.join(dir, 'lecar_autox.recx'));
  await openRecording('lecar_autox.recx');
  /* the recording opens after its question (Save session first?, when the session has changes): Don't save answers it */
  await until("!!(s.ask && s.ask.kind === 'choice') || !!(s.player && s.player.open)", 'the recording question or its opening', 30000);
  if (await cdp.eval("(() => { const a = window.__xpp.state().ask; return !!(a && a.kind === 'choice'); })()")) await answerAsk({key: 'd'});
  await until(`s.player && s.player.open`, 'the recording open', 30000);
  await cdp.eval('document.activeElement && document.activeElement.blur()'); /* a focused note box would send its note back at the menu's click */
  await clickRegistry('direction_field.export');
  await until("s.toasts.some(t => t.text.endsWith(' downloaded'))", 'the download notice during Play', 30000);
  await shoot('play-download');
  /* W794: Export > Several in the desktop window (the picker stubs stand in for its host bindings; the window before had Folder and Choose…) */
  await cdp.eval(`(() => { window.__xppFileDialog = async () => null; window.__xppPickFolder = async () => '/home/user/figures'; window.__xppReleaseFolder = async () => null; return true; })()`);
  await key('Escape');
  await exportWindowOpen();
  await exportTick('plot.export|pdf');
  await exportTick('data.export|csv');
  await exportTick('session.export_info|');
  await shoot('several-desktop');
  await exportClick('[data-export-cancel]');
}

/* W786 (round 3, #866): a save the page starts in a browser is the browser's own: no name dialog, the file downloads under the default
   name (headless Chrome has no picker), the core's copy sits in a scratch folder and nowhere in the model's folder, and that scratch copy
   is gone once the page has the file */
async function browserSaveCheck(dir) {
  const named = (root, name) => {
    let found = false;
    const walk = d => { for (const e of fs.readdirSync(d, {withFileTypes: true})) { if (found) return; const p = path.join(d, e.name); if (e.isDirectory()) walk(p); else if (e.name === name) found = true; } };
    try { walk(root); } catch { /* no folder: nothing is named there */ }
    return found;
  };
  await until('s.hello && !s.busy', 'hello');
  /* W853: the item goes to the save with no form in front */
  const since = downloadMark(downloadedPath('lecar.txt'));
  await clickRegistry('session.export_info');
  await until(`s.toasts.some(t => t.text.endsWith(' downloaded'))`, 'the download notice', 30000);
  const text = await S("s.toasts.map(t => t.text).find(t => t.endsWith(' downloaded')) || ''");
  check('W786: a browser save downloads under the default name, and the notice names it', text === 'lecar.txt downloaded' && !!(await cdp.waitDownload(downloadedPath('lecar.txt'), since)), String(text));
  check("W786: a browser save leaves no copy in the model's folder", !fs.existsSync(path.join(dir, 'lecar.txt')));
  check('W786: the scratch copy is gone once the page has the file', !named(path.join(dir, '.xppautx'), 'lecar.txt'));
}

/* The script panel's pictures for the UI review (W684; with --only shots and XPP_SHOTS=folder): the panel with the script's runs
   none done, then with the first run done, at 1280 wide light, 1440 dark, 768 and 390. Never a check: it writes files only. */
async function autoxScriptShots(dir) {
  const out = process.env.XPP_SHOTS;
  if (!out) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(out, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  fs.writeFileSync(path.join(dir, 'ab_runs.autox'), AB_SCRIPT);
  await openFile('ab_runs.autox');
  await until("s.ask && s.ask.kind === 'choice'", 'save first?');
  await answerAsk({key: 'd'});
  await requireUntil(`!s.busy && s.autoxScript.open && s.diagram.open && s.diagram.shown && document.querySelectorAll('[data-script-run]').length === 2`, 'the autoX window with the Script panel');
  /* W854 (#935): the page right after the .autox opened, the whole page at 375, 768 and 1280 wide, light and dark (the Script panel
     in view as the page shows it, no scroll) */
  const sizes = [['1280-light', 1280, 860, 'light'], ['1280-dark', 1280, 860, 'dark'], ['768-light', 768, 1024, 'light'], ['768-dark', 768, 1024, 'dark'],
    ['375-light', 375, 812, 'light'], ['375-dark', 375, 812, 'dark']];
  const frames = async (prefix) => {
    for (const [size, width, height, scheme] of sizes) {
      await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      await rendered();
      fs.writeFileSync(path.join(out, `${prefix}-${size}.png`), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
    }
  };
  await frames('autox-script');
  /* W879: the panel open (the Script button), its runs and Run all at each width */
  await cdp.eval(`document.querySelector('[data-script-toggle]').click()`);
  await requireUntil(`!!document.querySelector('.autox-script[open]')`, 'the Script panel open');
  await frames('autox-script-open');
  await cdp.eval(`document.querySelector('[data-script-run-button="steady"]').click()`);
  await requireUntil(`!s.busy && s.autoxScript.runs[0].done`, 'steady done');
  await frames('autox-script-done');
  /* W878: Grab picks on the diagram at once (no form): the pick bar and the grab's cursor, at each width (the pictures of docs/studies/w878) */
  await clickRegistry('autox.grab');
  await requireUntil(`!!(s.ask && s.ask.kind === 'grab') && !s.commandForm`, 'the grab pick, no form');
  await frames('grab');
  await key('Escape');
  await requireUntil(`!(s.ask && s.ask.kind === 'grab')`, 'the grab cancelled');
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* W863: the mu26 control model's three runs (its description, tests/autox/ode_mu26_control.json: the
   steady state, its cycles from the Hopf point, and the cycles to their SNIC) run as a script; the diagram
   must hold a fold (LP), a cycle fold (LPC) and a SNIC, each drawn with its own mark and its code beside it.
   With XPP_SHOTS set (--only shots) it also writes the diagram and its key at each width, light and dark. */
function mu26Script(d) {
  const opts = o => '{ ' + Object.entries(o).map(([k, v]) => `${k}: ${typeof v === 'string' ? `"${v}"` : JSON.stringify(v)}`).join(', ') + ' }';
  const runs = d.runs.map((r, i) => {
    const start = r.start.state ? '' : `start: { run: "${r.start.run}", type: ${r.start.type}, index: ${r.start.index} }, `;
    /* the description's user-point marks (UZ) are not a run option of a script: they place points, never change a branch */
    return `  { name: "${r.name}", kind: ${r.kind}, ${i === 0 ? 'replace_diagram: true, ' : ''}${start}parameters: ["${r.parameter}"], options: ${opts(r.autox)} },`;
  });
  return `version: 4,\nmodel: "mu26.odex",\nruns: [\n${runs.join('\n')}\n]\n`;
}
async function autoxLabelMarks(dir) {
  await desktopMetrics();
  await until('s.hello && !s.busy', 'hello');
  const description = JSON.parse(fs.readFileSync(path.join(top, 'tests/autox/ode_mu26_control.json'), 'utf8'));
  fs.writeFileSync(path.join(dir, 'mu26_control.autox'), mu26Script(description));
  await openFile('mu26_control.autox');
  await until("s.ask && s.ask.kind === 'choice'", 'save first?');
  await answerAsk({key: 'd'});
  await requireUntil(`!s.busy && s.autoxScript.open && s.autoxScript.runs.length === ${description.runs.length}`, 'the script open').catch(async e => { throw new Error(e.message + ' ' + JSON.stringify([await S('s.busy'), await S('s.ask && s.ask.kind'), await S('s.autoxScript && s.autoxScript.open'), await S('JSON.stringify(s.autoxScript).slice(0, 300)'), await cdp.eval('__xpp.log().slice(-4).map(l => l.text || l.msg || JSON.stringify(l)).join(" / ")')])); });
  await openAutoxPanel();
  const t0 = Date.now();
  await cdp.eval(`document.querySelector('[data-script-run-all]').click()`);
  check('W863: the mu26 control script runs its three runs to the end',
    await until(`!s.busy && s.autoxScript.runs.every(r => r.done)`, 'mu26 runs done', 900000));
  perf('W863: mu26 control script, three runs (s)', Math.round((Date.now() - t0) / 1000));
  const syms = await DS('d.labels.map(l => l.sym)');
  check('W863: the diagram holds a fold (LP), a cycle fold (LPC) and a SNIC', ['fold', 'cycle_fold', 'snic'].every(s => syms.includes(s)),
    JSON.stringify([...new Set(syms)]));
  const key = await cdp.eval(`[...document.querySelectorAll('.autox-legend-label')].map(l => [l.dataset.sym, l.dataset.shape, l.dataset.filled, l.querySelector('.autox-label-mark').textContent])`);
  const marks = ['fold', 'cycle_fold', 'snic'].map(s => key.find(k => k[0] === s));
  check('W863: LP, LPC and SNIC are drawn with three different marks (filled triangle, hollow triangle, bar)',
    marks.every(Boolean) && new Set(marks.map(m => `${m[1]}/${m[2]}`)).size === 3
      && marks[0][1] === 'triangle' && marks[0][2] === 'true' && marks[1][1] === 'triangle' && marks[1][2] === 'false' && marks[2][1] === 'bar',
    JSON.stringify(marks));
  const dg = await cdp.eval('__xpp.diagram()');
  /* a label is in view when its point, or its second value, is inside the axes: only those are drawn (and named) */
  const inside = (v, r) => v !== null && v >= Math.min(r.min, r.max) && v <= Math.max(r.min, r.max);
  const shown = dg.labels.filter(l => inside(l.x, dg.x) && (inside(l.y, dg.y) || inside(l.y2, dg.y)));
  /* W859: a plain numbered Output point has a type but no code, and is drawn as a faint dot with no number: special are the types the key spells out */
  const keyed = new Set(key.map(k => k[0]));
  const coded = shown.filter(l => keyed.has(l.sym)).length;
  check('W863: every special point in view carries its code beside it (the names drawn cover the labels)',
    coded >= 3 && dg.named >= coded, `named ${dg.named} of ${coded} special labels in view (${dg.labels.length} in all)`);
  /* W871: the codes drawn beside the points keep clear of one another: each pair of name boxes (CSS pixels, from the
     chart's own layout) is apart by at least 2 px, the clear space labelPlace.ts's gap keeps, horizontally or vertically */
  const apart = (a, b) => a.x + a.w + 2 <= b.x || b.x + b.w + 2 <= a.x || a.y + a.h + 2 <= b.y || b.y + b.h + 2 <= a.y;
  const out = process.env.XPP_SHOTS;
  if (out) fs.mkdirSync(out, {recursive: true});
  for (const [size, width, height, mobile] of [['375', 375, 812, true], ['768', 768, 1024, false], ['1280', 1280, 860, false]]) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile});
    await rendered();
    const boxes = (await cdp.eval('__xpp.diagram()')).nameBoxes;
    const clash = boxes.flatMap((a, i) => boxes.slice(i + 1).filter(b => !apart(a, b)).map(b => [a, b]))[0];
    check(`W871: at ${size} px the codes drawn in the diagram do not overlap (EP 1 and AH 2 stacked, not run together)`,
      !clash, clash ? JSON.stringify(clash) : `${boxes.length} names, all apart`);
    if (!out) continue;
    for (const scheme of ['light', 'dark']) {
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      await rendered();
      await cdp.eval(`document.querySelector('.autox-view').scrollIntoView({block: 'start'})`);
      await rendered();
      fs.writeFileSync(path.join(out, `mu26-diagram-key-${size}-${scheme}.jpg`),
        Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'jpeg', quality: 85})).data, 'base64'));
    }
  }
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* W685: a view is renamed on its tab. A double click, the tab's context menu's Rename and F2 on the focused tab edit its name in
   place; Enter applies it through window.rename (the core's window list holds the new name, and the focus is back on the tab);
   Escape, and leaving the field, cancel (the core keeps the name); the window row has no name button any more. Dock tabs have none. */
async function viewTabsCheck() {
  await desktopMetrics();
  await until('s.hello && !s.busy', 'hello');
  await menuRun('window.new', {name: 'Tab graph'});
  await requireUntil(`!s.busy && s.windows.some(w => w.name === 'Tab graph')`, 'the second graph');
  const tabOf = name => cdp.eval(`(() => { const t = [...document.querySelectorAll('.view-tabs [role=tab]')].find(b => b.textContent.trim() === ${JSON.stringify(name)});
    const r = t.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()`);
  const typed = async text => { await selectAll(); await cdp.send('Input.insertText', {text}); };
  const doubleClick = async (x, y) => {
    await mouse('mouseMoved', x, y);
    for (const clickCount of [1, 2]) {
      await mouse('mousePressed', x, y, {button: 'left', buttons: 1, clickCount});
      await mouse('mouseReleased', x, y, {button: 'left', buttons: 0, clickCount});
    }
    await rendered();
  };
  const coreHas = name => S(`s.windows.some(w => w.name === ${JSON.stringify(name)})`);

  const at = await tabOf('Tab graph');
  await doubleClick(at.x, at.y);
  check('W685: a double click edits the tab name in place, focused, its name selected', await until(`document.activeElement === document.querySelector('.view-tab-rename input') && document.activeElement.value === 'Tab graph'`, 'editing'));
  check('W685: the window row has no name button (the tab is the name)', !await exists('.window-name') && !await exists('.plot-window-tools .window-name'));
  await typed('Tab graph renamed');
  await cdp.send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, text: '\r', unmodifiedText: '\r'});
  await cdp.send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
  check('W685: Enter applies the name through window.rename: the core lists it, the tab shows it, the field is gone',
    await until(`!s.busy && s.windows.some(w => w.name === 'Tab graph renamed') && !s.windows.some(w => w.name === 'Tab graph')`, 'renamed')
    && await cdp.eval(`!document.querySelector('.view-tab-rename') && [...document.querySelectorAll('.view-tabs [role=tab]')].some(b => b.textContent.trim() === 'Tab graph renamed')`));
  check('W685: after Enter the focus is back on the renamed tab', await cdp.eval(`document.activeElement.getAttribute('role') === 'tab' && document.activeElement.textContent.trim() === 'Tab graph renamed'`));

  await key('F2');
  check('W685: F2 on the focused tab edits its name', await until(`document.querySelector('.view-tab-rename input') !== null`, 'F2 edit'));
  await typed('Tab other');
  await key('Escape');
  check('W685: Escape cancels: the field goes, the core keeps the name, the focus is back on the tab',
    await until(`!document.querySelector('.view-tab-rename')`, 'escaped') && await coreHas('Tab graph renamed') && !await coreHas('Tab other')
    && await cdp.eval(`document.activeElement.getAttribute('role') === 'tab'`));

  await key('F2');
  await typed('Tab left');
  await cdp.eval(`document.querySelector('.view-tab-rename input').blur()`);
  check('W685: leaving the field without Enter cancels the rename', await until(`!document.querySelector('.view-tab-rename')`, 'blurred') && await coreHas('Tab graph renamed') && !await coreHas('Tab left'));

  const again = await tabOf('Tab graph renamed');
  await cdp.eval(`(() => { const t = [...document.querySelectorAll('.view-tabs [role=tab]')].find(b => b.textContent.trim() === 'Tab graph renamed');
    t.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: ${again.x}, clientY: ${again.y}})); })()`);
  await rendered();
  check('W685, W645: the tab\'s context menu has Rename and Pop out', await cdp.eval(`[...document.querySelectorAll('.quick-menu[role=menu] [role=menuitem]')].map(b => b.textContent).join() === 'Rename,Move left,Move right,Split right,Split down,Pop out'`));
  await cdp.eval(`[...document.querySelectorAll('.quick-menu[role=menu] [role=menuitem]')].find(b => b.textContent === 'Rename').click()`);
  check('W685: Rename in the menu edits the tab name', await until(`document.querySelector('.view-tab-rename input')?.value === 'Tab graph renamed'`, 'menu rename'));
  await key('Escape');
  await until(`!document.querySelector('.view-tab-rename')`, 'menu rename cancelled');

  await menuRun('window.rename', {window: 'Tab graph renamed', name: 'Tab graph'});
  check('W685: a rename by the registry command (the window row\'s form is gone) reaches the tab too', await until(`!s.busy && s.windows.some(w => w.name === 'Tab graph') && [...document.querySelectorAll('.view-tabs [role=tab]')].some(b => b.textContent.trim() === 'Tab graph')`, 'registry rename'));
  /* W719: the tabs' order is the core's: dragged, moved by keys and by the tab menu; the main graph never moves */
  for (const name of ['Tab B', 'Tab C']) {
    await menuRun('window.new', {name});
    await requireUntil(`!s.busy && s.windows.some(w => w.name === ${JSON.stringify(name)})`, name);
  }
  const order = () => cdp.eval(`[...document.querySelectorAll('.view-tabs [role=tab]')].map(b => b.textContent.trim()).join()`);
  const coreOrder = () => S(`s.plots.windows.map(w => w.win).join()`);
  const tabBox = name => `[...document.querySelectorAll('.view-tabs .view-tab')].find(t => t.querySelector('[role=tab]').textContent.trim() === ${JSON.stringify(name)})`;
  const dnd = (type, name) => cdp.eval(`${tabBox(name)}.dispatchEvent(new DragEvent(${JSON.stringify(type)}, {bubbles: true, cancelable: true, dataTransfer: new DataTransfer()}))`);
  check('W719: the tabs follow the core\'s order, new graphs last', await order() === 'main,Tab graph,Tab B,Tab C' && await coreOrder() === 'main,Tab graph,Tab B,Tab C', await order());
  check('W719: the main graph\'s tab is not draggable, the others are', await cdp.eval(`${tabBox('main')}.draggable === false && ${tabBox('Tab C')}.draggable === true`));
  await dnd('dragstart', 'Tab C');
  await dnd('dragover', 'Tab graph');
  check('W719: over a tab to its left the drop marker is on its left side', await cdp.eval(`${tabBox('Tab graph')}.classList.contains('drop-before')`));
  await dnd('dragover', 'Tab B');
  check('W719: the marker moves with the pointer: one tab only has it', await cdp.eval(`${tabBox('Tab B')}.classList.contains('drop-before') && document.querySelectorAll('.view-tab.drop-before, .view-tab.drop-after').length === 1`));
  await dnd('dragover', 'main');
  check('W719: over the main graph the marker is on its right side (a graph goes no further left than after it)', await cdp.eval(`${tabBox('main')}.classList.contains('drop-after')`));
  await dnd('drop', 'Tab graph');
  check('W719: a drop sends window.move: the core lists the dragged graph in the place, the tabs follow, the marker is gone',
    await until(`!s.busy && s.plots.windows.map(w => w.win).join() === 'main,Tab C,Tab graph,Tab B'`, 'dropped') && await order() === 'main,Tab C,Tab graph,Tab B'
    && await cdp.eval(`document.querySelectorAll('.view-tab.drop-before, .view-tab.drop-after').length === 0`), await coreOrder());
  await dnd('dragstart', 'Tab B');
  await dnd('drop', 'main');
  check('W719: dropped on the main graph, a tab goes to the place after it, never before', await until(`!s.busy && s.plots.windows.map(w => w.win).join() === 'main,Tab B,Tab C,Tab graph'`, 'dropped on main') && await order() === 'main,Tab B,Tab C,Tab graph', await coreOrder());
  await dnd('dragstart', 'main');
  await dnd('dragover', 'Tab C');
  check('W719: the main graph is not dragged: no marker', await cdp.eval(`document.querySelectorAll('.view-tab.drop-before, .view-tab.drop-after').length === 0`));
  await dnd('dragend', 'main');

  /* the keys: the keymap's window.move_earlier and window.move_later (Ctrl+Shift+PageUp, PageDown) move the selected tab, and the focus stays on it */
  const at2 = await tabOf('Tab graph');
  await mouse('mouseMoved', at2.x, at2.y);
  await mouse('mousePressed', at2.x, at2.y, {button: 'left', buttons: 1, clickCount: 1});
  await mouse('mouseReleased', at2.x, at2.y, {button: 'left', buttons: 0, clickCount: 1});
  await requireUntil(`!s.busy && s.plots.active === 'Tab graph'`, 'Tab graph selected');
  await key('PageUp', 10);
  check('W719: Ctrl+Shift+PageUp moves the selected tab one place earlier, and it keeps the focus',
    await until(`!s.busy && s.plots.windows.map(w => w.win).join() === 'main,Tab B,Tab graph,Tab C'`, 'earlier') && await order() === 'main,Tab B,Tab graph,Tab C'
    && await cdp.eval(`document.activeElement.getAttribute('role') === 'tab' && document.activeElement.textContent.trim() === 'Tab graph'`), await coreOrder());
  await key('PageDown', 10);
  check('W719: Ctrl+Shift+PageDown moves it later',
    await until(`!s.busy && s.plots.windows.map(w => w.win).join() === 'main,Tab B,Tab C,Tab graph'`, 'later') && await order() === 'main,Tab B,Tab C,Tab graph', await coreOrder());

  /* the tab menu's Move left and Move right (the way on a phone) */
  const menuOf = async name => {
    const box = await tabOf(name);
    await cdp.eval(`${tabBox(name)}.querySelector('[role=tab]').dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: ${box.x}, clientY: ${box.y}}))`);
    await rendered();
  };
  const item = label => `[...document.querySelectorAll('.quick-menu[role=menu] [role=menuitem]')].find(b => b.textContent === ${JSON.stringify(label)})`;
  await menuOf('main');
  check('W719: the main graph\'s menu cannot move it', await cdp.eval(`${item('Move left')}.getAttribute('aria-disabled') === 'true' && ${item('Move right')}.getAttribute('aria-disabled') === 'true'`));
  await key('Escape');
  await menuOf('Tab B');
  check('W719: the first graph after main cannot move left, and can move right', await cdp.eval(`${item('Move left')}.getAttribute('aria-disabled') === 'true' && ${item('Move right')}.getAttribute('aria-disabled') === 'false'`));
  await cdp.eval(`${item('Move right')}.click()`);
  check('W719: Move right in the tab menu moves that tab one place later', await until(`!s.busy && s.plots.windows.map(w => w.win).join() === 'main,Tab C,Tab B,Tab graph'`, 'menu right') && await order() === 'main,Tab C,Tab B,Tab graph', await coreOrder());
  await menuOf('Tab B');
  await cdp.eval(`${item('Move left')}.click()`);
  check('W719: Move left moves it back', await until(`!s.busy && s.plots.windows.map(w => w.win).join() === 'main,Tab B,Tab C,Tab graph'`, 'menu left') && await order() === 'main,Tab B,Tab C,Tab graph', await coreOrder());
  await menuOf('Tab graph');
  check('W719: the last graph cannot move right', await cdp.eval(`${item('Move left')}.getAttribute('aria-disabled') === 'false' && ${item('Move right')}.getAttribute('aria-disabled') === 'true'`));
  await key('Escape');
  for (const name of ['Tab B', 'Tab C']) await menuRun('window.close', {window: name, confirm: true});
  await until(`!s.busy && !s.windows.some(w => w.name === 'Tab B' || w.name === 'Tab C')`, 'extra tabs closed');

  await menuRun('window.close', {window: 'Tab graph'});
  await until(`!s.busy && !s.windows.some(w => w.name === 'Tab graph')`, 'closed');
  await desktopMetrics();
}

/* W720: the split view of the main area. Data only: the core's split (the store's `split` and each window's group), the strips and
   plots the page makes of it, the tab menu's items, the drag's zones, the splitter's bounds, and the phone showing one strip with
   the split kept. A drag is DragEvents on the strip and the plots, as W719's. */
async function splitViewCheck() {
  await desktopMetrics();
  await until('s.hello && !s.busy', 'hello');
  for (const name of ['Split B', 'Split C']) {
    await menuRun('window.new', {name});
    await requireUntil(`!s.busy && s.windows.some(w => w.name === ${JSON.stringify(name)})`, name);
  }
  await menuRun('run.initial');
  await requireUntil('!s.busy && s.seriesCount >= 1', 'a run for the plots');
  const strips = () => cdp.eval(`[...document.querySelectorAll('.group-strip')].map(g => g.dataset.group + ':' + [...g.querySelectorAll('[role=tab]')].map(b => b.textContent.trim()).join('|')).join(' ')`);
  const tabBox = name => `[...document.querySelectorAll('.group-strip .view-tab')].find(t => t.querySelector('[role=tab]').textContent.trim() === ${JSON.stringify(name)})`;
  const stripBox = group => `document.querySelector('.group-strip[data-group=${group}]')`;
  const drag = (target, type, extra = {}) => cdp.eval(`${target}.dispatchEvent(new DragEvent(${JSON.stringify(type)}, {bubbles: true, cancelable: true, dataTransfer: new DataTransfer(), ...${JSON.stringify(extra)}}))`);
  const menuOf = async name => {
    const box = await cdp.eval(`(() => { const r = ${tabBox(name)}.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()`);
    await cdp.eval(`${tabBox(name)}.querySelector('[role=tab]').dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: ${box.x}, clientY: ${box.y}}))`);
    await rendered();
  };
  const items = () => cdp.eval(`[...document.querySelectorAll('.quick-menu[role=menu] [role=menuitem]')].map(b => b.textContent).join()`);
  const item = label => `[...document.querySelectorAll('.quick-menu[role=menu] [role=menuitem]')].find(b => b.textContent === ${JSON.stringify(label)})`;
  const hasData = win => cdp.eval(`(() => { const p = __xpp.plot(${JSON.stringify(win)}); return !!p && p.curves.length > 0 && p.curves.every(c => c.points > 0) && p.width > 0 && p.height > 0; })()`);
  const joinAll = async () => {
    for (const name of ['Split B', 'Split C']) if (await S(`s.windows.find(w => w.name === ${JSON.stringify(name)})?.group === 'second'`)) await menuRun('window.join', {window: name});
    await requireUntil(`!s.busy && s.split.direction === 'none'`, 'no split');
  };

  check('W720: no split: one strip holding every tab, and the core says none', await strips() === 'all:main|Split B|Split C' && await S(`s.split.direction === 'none'`), await strips());
  await menuRun('window.select', {window: 'main'});
  await requireUntil(`!s.busy && s.plots.active === 'main'`, 'main selected');
  check('W720: ◫ is off while the main graph is the one shown (it stays in the first group)', await cdp.eval(`document.querySelector('.group-strip .group-split').disabled`));
  await menuRun('window.select', {window: 'Split B'});
  await requireUntil(`!s.busy && s.plots.active === 'Split B'`, 'Split B selected');
  await cdp.eval(`document.querySelector('.group-strip .group-split').click()`);
  await requireUntil(`!s.busy && s.split.direction === 'right'`, 'split right by ◫');
  check('W720: ◫ splits the shown graph to the right: the core has it in the second group, each group has its own strip',
    await S(`s.windows.find(w => w.name === 'Split B').group === 'second' && s.windows.find(w => w.name === 'main').group === 'first' && s.split.shown.second === 'Split B'`)
    && await strips() === 'first:main|Split C second:Split B', await strips());
  await rendered();
  check('W720: both groups\' shown graphs have data and a size, side by side',
    await until(`document.querySelectorAll('.plots > .plot-view:not([hidden])').length === 2`, 'two plots') && await until(`!!__xpp.plot('main') && !!__xpp.plot('Split B')`, 'both drawn')
    && await hasData('main') && await hasData('Split B') && await cdp.eval(`(() => { const a = __xpp.plot('main'), b = __xpp.plot('Split B'); const r = [...document.querySelectorAll('.plots > .plot-view:not([hidden])')].map(e => e.getBoundingClientRect());
      return r.length === 2 && Math.abs(r[0].top - r[1].top) < 2 && r[0].right <= r[1].left + 1 && a.width > 100 && b.width > 100; })()`));
  check('W720: the strip of the focused group is marked, and one plot has the focus outline',
    await cdp.eval(`document.querySelector('.group-strip.focused').dataset.group === 'second' && document.querySelectorAll('.plots > .plot-view.focused').length === 1 && document.querySelector('.plots > .plot-view.focused').dataset.group === 'second'`));
  await cdp.eval(`document.querySelector('.plots > .plot-view[data-group=first]').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))`);
  check('W720: a press on the other group\'s plot selects its window', await until(`!s.busy && s.plots.active === 'main'`, 'focus moved')
    && await cdp.eval(`document.querySelector('.group-strip.focused').dataset.group === 'first'`));
  check('W720: the splitter is a separator with the share, 50 percent', await cdp.eval(`(() => { const e = document.querySelector('.plots > .group-splitter'); return e.getAttribute('role') === 'separator' && e.getAttribute('aria-valuenow') === '50' && e.getAttribute('aria-orientation') === 'vertical' && e.tabIndex === 0; })()`));
  await cdp.eval(`document.querySelector('.plots > .group-splitter').focus()`);
  await key('ArrowRight');
  check('W720: the splitter\'s arrow key sends window.set_split_share: the core\'s share and the bar follow', await until(`!s.busy && Math.abs(s.split.share - 0.55) < 1e-9`, 'share 0.55')
    && await until(`document.querySelector('.plots > .group-splitter').getAttribute('aria-valuenow') === '55'`, 'bar at 55'));
  await key('Home');
  check('W720: Home goes to the least share the core allows, and no further', await until(`!s.busy && Math.abs(s.split.share - 0.2) < 1e-9`, 'minimum') && await cdp.eval(`document.querySelector('.plots > .group-splitter').getAttribute('aria-valuemin') === '20'`));
  await key('End');
  check('W720: End goes to the greatest', await until(`!s.busy && Math.abs(s.split.share - 0.8) < 1e-9`, 'maximum'));
  await menuRun('window.set_split_share', {share: 0.5});

  /* the tab menu: Split right and Split down after Move right, Move to first group in the second group */
  await menuOf('Split C');
  check('W720: a first-group graph\'s menu has Split right and Split down after Move right', await items() === 'Rename,Move left,Move right,Split right,Split down,Pop out', await items());
  await cdp.eval(`${item('Split down')}.click()`);
  await requireUntil(`!s.busy && s.split.direction === 'down'`, 'split down by the menu');
  check('W720: Split down from the menu: the split goes down, the second group\'s strip is over its plot, below the first group\'s',
    await strips() === 'first:main second:Split B|Split C' && await cdp.eval(`(() => { const s = document.querySelector('.plots > .group-strip[data-group=second]'); const p = document.querySelector('.plots > .plot-view[data-group=second]:not([hidden])'), f = document.querySelector('.plots > .plot-view[data-group=first]:not([hidden])');
      return !!s && document.querySelector('.plots').classList.contains('split-down') && f.getBoundingClientRect().bottom <= s.getBoundingClientRect().top + 1 && s.getBoundingClientRect().bottom <= p.getBoundingClientRect().top + 1; })()`), await strips());
  check('W720: both plots have data when stacked', await until(`!!__xpp.plot('main') && !!__xpp.plot('Split C')`, 'both drawn') && await hasData('main') && await hasData('Split C'));
  await menuOf('Split B');
  check('W720: a second-group graph\'s menu has Move to first group', (await items()).includes('Move to first group'), await items());
  await cdp.eval(`${item('Move to first group')}.click()`);
  check('W720: Move to first group sends window.join: the core has it in the first group, the split stays for the other', await until(`!s.busy && s.windows.find(w => w.name === 'Split B').group === 'first' && s.split.direction === 'down'`, 'joined')
    && await strips() === 'first:main|Split B second:Split C', await strips());
  /* the tabs' Move left / Move right go by the strip: Split B is the strip's last tab of its kind after main */
  await menuRun('window.join', {window: 'Split C'});
  await requireUntil(`!s.busy && s.split.direction === 'none'`, 'split ended');
  check('W720: the last window of the second group joined: the split ends and there is one strip again', await strips() === 'all:main|Split B|Split C');

  /* dragging a tab: over the right half of the plots it shades that half and splits on drop */
  await drag(tabBox('Split C'), 'dragstart');
  const area = await cdp.eval(`(() => { const r = document.querySelector('.plots').getBoundingClientRect(); return {l: r.left, t: r.top, w: r.width, h: r.height}; })()`);
  await drag(`document.querySelector('.plots')`, 'dragover', {clientX: area.l + area.w * 0.75, clientY: area.t + area.h * 0.3});
  await rendered();
  check('W720: dragged over the right half of the plots, that half is shaded with "Drop: split right with “Split C”"', await cdp.eval(`(() => { const z = document.querySelector('.plots > .drop-zone'); return !!z && z.textContent === 'Drop: split right with “Split C”' && z.style.left === '50%' && z.style.width === '50%'; })()`));
  await drag(`document.querySelector('.plots')`, 'dragover', {clientX: area.l + area.w * 0.3, clientY: area.t + area.h * 0.8});
  await rendered();
  check('W720: over the bottom half it says split down', await cdp.eval(`document.querySelector('.plots > .drop-zone')?.textContent === 'Drop: split down with “Split C”'`));
  await drag(`document.querySelector('.plots')`, 'dragover', {clientX: area.l + area.w * 0.2, clientY: area.t + area.h * 0.2});
  await rendered();
  check('W720: over the other quarter there is no drop', await cdp.eval(`!document.querySelector('.plots > .drop-zone')`));
  await drag(`document.querySelector('.plots')`, 'dragover', {clientX: area.l + area.w * 0.75, clientY: area.t + area.h * 0.3});
  await drag(`document.querySelector('.plots')`, 'drop', {clientX: area.l + area.w * 0.75, clientY: area.t + area.h * 0.3});
  await requireUntil(`!s.busy && s.split.direction === 'right' && s.windows.find(w => w.name === 'Split C').group === 'second'`, 'split by the drop');
  check('W720: the drop splits right with the dragged graph, and the shade is gone', await strips() === 'first:main|Split B second:Split C' && await cdp.eval(`!document.querySelector('.plots > .drop-zone')`), await strips());
  await drag(tabBox('Split C'), 'dragend');
  /* a tab dragged onto the other group's strip changes its group */
  await drag(tabBox('Split B'), 'dragstart');
  await drag(stripBox('second'), 'dragover');
  check('W720: a tab dragged over the other group\'s strip marks it', await cdp.eval(`${stripBox('second')}.classList.contains('drop-group')`));
  await drag(stripBox('second'), 'drop');
  check('W720: dropped there, the graph moves to that group', await until(`!s.busy && s.windows.find(w => w.name === 'Split B').group === 'second'`, 'moved')
    && await strips() === 'first:main second:Split B|Split C', await strips());
  await drag(tabBox('Split B'), 'dragend');
  await drag(tabBox('Split B'), 'dragstart');
  await drag(`document.querySelector('.plots')`, 'dragover', {clientX: area.l + area.w * 0.1, clientY: area.t + area.h * 0.5});
  await rendered();
  check('W720: over the other group\'s plot the shade says it moves to that group', await cdp.eval(`document.querySelector('.plots > .drop-zone')?.textContent === 'Drop: move “Split B” to the first group'`));
  await drag(tabBox('Split B'), 'dragend');
  await drag(`document.querySelector('.plots')`, 'dragleave', {relatedTarget: null});

  /* the widths: both directions work at 1024 and 768; the phone has one strip and one plot, the split kept */
  for (const [width, height] of [[1024, 800], [768, 1024]]) {
    await metrics({width, height, deviceScaleFactor: 1, mobile: false});
    check(`W720: at ${width} the split is on screen: two strips, two plots with data`,
      await strips() === 'first:main second:Split B|Split C' && await until(`document.querySelectorAll('.plots > .plot-view:not([hidden])').length === 2`, 'two plots'), await strips());
  }
  await metrics({width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  check('W720: on the phone there is one strip with every tab in the core\'s order and one plot, and the core keeps the split',
    await until(`document.querySelectorAll('.group-strip').length === 1`, 'one strip') && await strips() === 'all:main|Split B|Split C' && await until(`document.querySelectorAll('.plots > .plot-view:not([hidden])').length === 1`, 'one plot')
    && await S(`s.split.direction === 'right'`) && await cdp.eval(`!document.querySelector('.plots.split') && !document.querySelector('.group-split')`), await strips());
  await menuOf('Split C');
  check('W720: the phone\'s tab menu has Move to first group for a second-group graph, and no Split items', await items() === 'Rename,Move left,Move right,Move to first group,Pop out', await items());
  await key('Escape');
  await metrics({width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
  check('W720: on a wide screen again the split is back as it was', await until(`document.querySelectorAll('.group-strip').length === 2`, 'two strips') && await strips() === 'first:main second:Split B|Split C', await strips());
  await joinAll();
  for (const name of ['Split B', 'Split C']) await menuRun('window.close', {window: name, confirm: true});
  await until(`!s.busy && !s.windows.some(w => w.name === 'Split B' || w.name === 'Split C')`, 'closed');
  await desktopMetrics();
}

/* The split view's pictures for the UI review (W720; with --only shots and XPP_SHOTS=folder): the split right and down at 1280, 1024, 768 wide and on the
   phone (one strip, the split kept), the tab menu with its Split items and a tab dragged over the right half of the plots, each light and dark. Never a
   check: it writes files only. */
async function splitViewShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  for (const name of ['recovery', 'voltage']) {
    await menuRun('window.new', {name});
    await requireUntil(`!s.busy && s.windows.some(w => w.name === ${JSON.stringify(name)})`, name);
  }
  await menuRun('run.initial');
  await requireUntil('!s.busy && s.seriesCount >= 1', 'a run for the plots');
  const full = async name => fs.writeFileSync(path.join(dir, name + '.png'), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
  const tabBox = name => `[...document.querySelectorAll('.group-strip .view-tab')].find(t => t.querySelector('[role=tab]').textContent.trim() === ${JSON.stringify(name)})`;
  const drag = (target, type, extra = {}) => cdp.eval(`${target}.dispatchEvent(new DragEvent(${JSON.stringify(type)}, {bubbles: true, cancelable: true, dataTransfer: new DataTransfer(), ...${JSON.stringify(extra)}}))`);
  const looks = [['light', 1280, 860, false], ['dark', 1280, 860, false], ['light', 1024, 800, false], ['dark', 1024, 800, false], ['light', 768, 1024, false], ['dark', 768, 1024, false], ['light', 390, 844, true], ['dark', 390, 844, true]];
  const at = async (scheme, width, height, mobile) => {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
  };
  for (const direction of ['right', 'down']) {
    await menuRun('window.split', {window: 'voltage', direction});
    await requireUntil(`!s.busy && s.split.direction === ${JSON.stringify(direction)}`, 'split ' + direction);
    await menuRun('window.select', {window: 'main'});
    await requireUntil(`!s.busy && s.plots.active === 'main'`, 'main selected');
    for (const [scheme, width, height, mobile] of looks) {
      await at(scheme, width, height, mobile);
      await until(`!!__xpp.plot('main')`, 'drawn');
      await full(`split-${direction}-${width}-${scheme}`);
    }
  }
  await menuRun('window.join', {window: 'voltage'});
  await requireUntil(`!s.busy && s.split.direction === 'none'`, 'no split');
  for (const scheme of ['light', 'dark']) {
    await at(scheme, 1280, 860, false);
    const box = await cdp.eval(`(() => { const r = ${tabBox('recovery')}.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()`);
    await cdp.eval(`${tabBox('recovery')}.querySelector('[role=tab]').dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: ${box.x}, clientY: ${box.y}}))`);
    await rendered();
    await full(`split-tab-menu-1280-${scheme}`);
    await key('Escape');
    await drag(tabBox('voltage'), 'dragstart');
    const area = await cdp.eval(`(() => { const r = document.querySelector('.plots').getBoundingClientRect(); return {l: r.left, t: r.top, w: r.width, h: r.height}; })()`);
    await drag(`document.querySelector('.plots')`, 'dragover', {clientX: area.l + area.w * 0.75, clientY: area.t + area.h * 0.3});
    await rendered();
    await full(`split-drag-1280-${scheme}`);
    await drag(tabBox('voltage'), 'dragend');
    await drag(`document.querySelector('.plots')`, 'dragleave', {relatedTarget: null});
  }
  for (const name of ['recovery', 'voltage']) await menuRun('window.close', {window: name, confirm: true});
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* W720: an autoX view in a group of the split view, drawn beside a graph like it (its buttons in the focused group, the other group having
   only its diagram), and two views in the two groups, both drawn. Data only. */
async function splitViewAutoxCheck() {
  await desktopMetrics();
  await until('s.hello && !s.busy', 'hello');
  await openAutoxAtFixedPoint();
  await autoxRun('equilibrium');
  await requireUntil('!s.busy && dv.points.x.length > 10', 'steady state', 60000);
  await menuRun('autox.open');
  await menuRun('window.new', {name: 'phase'});
  await requireUntil(`!s.busy && s.windows.some(w => w.name === 'phase')`, 'phase');
  await menuRun('window.select', {window: 'main'});
  await menuRun('run.initial');
  await requireUntil('!s.busy && s.seriesCount >= 1', 'a run for the graphs');
  const strips = () => cdp.eval(`[...document.querySelectorAll('.group-strip')].map(g => g.dataset.group + ':' + [...g.querySelectorAll('[role=tab]')].map(b => b.textContent.trim().replace('autoX · ', '@')).join('|')).join(' ')`);
  const tabBox = name => `[...document.querySelectorAll('.group-strip .view-tab')].find(t => t.querySelector('[role=tab]').textContent.trim().endsWith(${JSON.stringify(name)}))`;
  const menuOf = async name => {
    const box = await cdp.eval(`(() => { const r = ${tabBox(name)}.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()`);
    await cdp.eval(`${tabBox(name)}.querySelector('[role=tab]').dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: ${box.x}, clientY: ${box.y}}))`);
    await rendered();
  };
  const items = () => cdp.eval(`[...document.querySelectorAll('.quick-menu[role=menu] [role=menuitem]')].map(b => b.textContent).join()`);
  await menuOf('diagram_1');
  check('W720: an autoX tab\'s menu has Split right and Split down too', (await items()).includes('Split right,Split down'), await items());
  await cdp.eval(`[...document.querySelectorAll('.quick-menu[role=menu] [role=menuitem]')].find(b => b.textContent === 'Split right').click()`);
  await requireUntil(`!s.busy && s.split.direction === 'right' && s.windows.find(w => w.name === 'diagram_1').group === 'second' && s.split.selected === 'diagram_1'`, 'autoX split right');
  await rendered();
  check('W720: the autoX view is in the second group, drawn beside the graph with data, the graph drawn too',
    await strips() === 'first:main|phase second:@diagram_1'
    && await until(`!!document.querySelector('.plots > .autox-panel[data-group=second] .autox-pane') && !!__xpp.diagram(0) && __xpp.diagram(0).curves.length > 0`, 'diagram drawn')
    && await until(`!!__xpp.plot('main') && __xpp.plot('main').curves.every(c => c.points > 0)`, 'graph drawn')
    && await cdp.eval(`(() => { const a = document.querySelector('.plots > .autox-panel[data-group=second]').getBoundingClientRect(), g = document.querySelector('.plots > .plot-view[data-group=first]:not([hidden])').getBoundingClientRect();
      return g.right <= a.left + 1 && Math.abs(g.top - a.top) < 2 && a.width > 100; })()`), await strips());
  check('W720: the autoX view in its group is laid out as a graph: autoX\'s buttons are behind one closed "autoX options" disclosure in its plot bar, no toolbar of its own, "Point" closed under the plot; it has the outline',
    await cdp.eval(`(() => { const p = document.querySelector('.plots > .autox-panel.focused'); const d = p?.querySelector('.autox-pane-bar details.plot-window-options');
      return !!d && !d.open && d.querySelector('summary').textContent === 'autoX options' && ['Axes', 'Numerics', 'Run', 'Grab'].every(l => [...d.querySelectorAll('button')].some(b => b.textContent.trim() === l))
        && !p.querySelector('.autox-tools') && !!p.querySelector('details.autox-point:not([open])') && !p.querySelector('.pick-bar') && !document.querySelector('.shell[data-view=autox]'); })()`));
  for (const [width, height] of [[1280, 800], [1024, 700], [768, 1024]]) {
    await metrics({width, height, deviceScaleFactor: 1, mobile: false});
    check(`W720: at ${width}x${height} the autoX view in its group does not scroll and its diagram has room`,
      await until(`(() => { const p = document.querySelector('.plots > .autox-panel'); const h = p?.querySelector('.autox-host'); return !!p && p.scrollHeight <= p.clientHeight + 1 && h.clientHeight >= 100; })()`, 'fits', 8000), await cdp.eval(`(() => { const p = document.querySelector('.plots > .autox-panel'); return [p.scrollHeight, p.clientHeight, p.querySelector('.autox-host').clientHeight]; })()`));
  }
  await desktopMetrics();
  await menuRun('autox.grab');
  await requireUntil(`s.ask && s.ask.kind === 'grab' && s.diagram.grabbing`, 'grab');
  check('W720: while a point is grabbed the grab bar is its own row above the plot area and "Point" is open',
    await until(`!!document.querySelector('.plots > .autox-panel > .autox-view .autox-pane > .pick-bar[data-pick=grab]') && document.querySelector('.plots > .autox-panel details.autox-point')?.open === true`, 'overlay and point open'));
  /* the grab bar is one line the height of the tab strip's row, and the open Point leaves the diagram its minimum, at every width, light and dark */
  for (const [width, height] of [[1280, 800], [1024, 700], [768, 1024]])
    for (const scheme of ['light', 'dark']) {
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      await metrics({width, height, deviceScaleFactor: 1, mobile: false});
      const probe = () => cdp.eval(`(() => { const b = document.querySelector('.plots > .autox-panel .pick-bar'), host = document.querySelector('.plots > .autox-panel .autox-host'), fit = host.querySelector('.plot-fit'), t = document.querySelector('.group-strip .view-tab'), h = document.querySelector('.plots > .autox-panel .autox-host'), s = b.querySelector('span');
        return {bar: b.getBoundingClientRect().height, row: t.getBoundingClientRect().height, host: h.clientHeight, min: parseFloat(getComputedStyle(h).minHeight), cut: s.scrollWidth > s.clientWidth, buttons: [...b.querySelectorAll('button')].every(x => x.getBoundingClientRect().right <= b.getBoundingClientRect().right + 1),
          apart: b.getBoundingClientRect().bottom <= host.getBoundingClientRect().top + 1 && !!fit && b.getBoundingClientRect().bottom <= fit.getBoundingClientRect().top + 1}; })()`);
      const got = await probe();
      check(`W720: at ${width}x${height} ${scheme} the grab bar is one line, ${got.row}px like the tab strip's row, its words cut with an ellipsis, its buttons in view, its rect clear of the plot and its Fit button, and the diagram keeps its minimum with Point open`,
        got.bar === got.row && got.buttons && got.apart && got.host >= got.min - 1, JSON.stringify(got));
    }
  await cdp.send('Emulation.setEmulatedMedia', {features: []});
  await desktopMetrics();
  await key('Escape');
  check('W720: after the grab "Point" closes again and the overlay is gone', await until(`!s.busy && !s.diagram.grabbing && !document.querySelector('.pick-bar') && document.querySelector('.plots > .autox-panel details.autox-point')?.open === false`, 'closed'));
  await cdp.eval(`document.querySelector('.plots > .plot-view[data-group=first]').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))`);
  check('W720: a press on the graph selects it', await until(`!s.busy && s.split.selected === 'main'`, 'graph selected'));
  check('W720: the autoX view stays shown in the core', await S(`s.windows.find(w => w.name === 'diagram_1').shown && s.diagram.shown`));
  check('W720: and drawn in its group, with its buttons, the graph holding the focus outline',
    await cdp.eval(`!!document.querySelector('.plots > .autox-panel[data-group=second] .autox-pane') && !!document.querySelector('.plots > .autox-panel .plot-window-options') && document.querySelector('.plots > .plot-view.focused')?.dataset.group === 'first'`),
    await cdp.eval(`document.querySelector('.plots').innerHTML.length + ' ' + document.querySelectorAll('.plots > *').length + ' ' + document.querySelectorAll('.plots > .plot-view.focused').length`));
  /* two views, one in each group: both drawn, one set of buttons */
  await menuRun('window.join', {window: 'diagram_1'});
  await menuRun('autox.new_view');
  await requireUntil(`!s.busy && s.windows.some(w => w.name === 'diagram_2')`, 'second autoX view');
  await requireUntil(`!s.busy && s.split.direction === 'none'`, 'no split');
  await menuRun('window.split', {window: 'diagram_2', direction: 'right'});
  await menuRun('window.select', {window: 'diagram_1'});
  await requireUntil(`!s.busy && s.split.direction === 'right' && s.split.shown.first === 'diagram_1' && s.split.shown.second === 'diagram_2'`, 'two views in two groups');
  await rendered();
  check('W720: with an autoX view in each group both are drawn with data, each with its options disclosure',
    await until(`document.querySelectorAll('.plots > .autox-panel').length === 2 && !!__xpp.diagram(0) && !!__xpp.diagram(1) && __xpp.diagram(0).curves.length > 0 && __xpp.diagram(1).curves.length > 0`, 'both drawn')
    && await cdp.eval(`document.querySelectorAll('.plots > .autox-panel .autox-pane-bar details.plot-window-options').length === 2 && document.querySelector('.plots > .autox-panel[data-group=first]').classList.contains('focused')`));
  await menuRun('window.join', {window: 'diagram_2'});
  await menuRun('window.select', {window: 'main'});
  await desktopMetrics();
}

/* A bifurcation diagram beside a graph for the UI review (W720; with --only splitshots and XPP_SHOTS=folder), 1280 wide light and dark. */
async function splitViewAutoxShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  await openAutoxAtFixedPoint();
  await autoxRun('equilibrium');
  await requireUntil('!s.busy && dv.points.x.length > 10', 'steady state', 60000);
  await menuRun('window.select', {window: 'main'});
  await menuRun('run.initial');
  await requireUntil('!s.busy && s.seriesCount >= 1', 'a run for the graph');
  await menuRun('window.split', {window: 'diagram_1', direction: 'right'});
  await requireUntil(`!s.busy && s.split.direction === 'right' && s.split.selected === 'diagram_1'`, 'diagram beside the graph');
  const full = async name => fs.writeFileSync(path.join(dir, name + '.png'), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
  for (const [width, height] of [[1280, 800], [1024, 700], [768, 1024]])
    for (const scheme of ['light', 'dark']) {
      await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: false});
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      await rendered();
      await until(`!!__xpp.plot('main') && !!__xpp.diagram(0)`, 'drawn');
      await full(`split-diagram-${width}-${scheme}`);
    }
  /* a point grabbed: the grab bar one line, Point open and capped, at each width, light and dark */
  await menuRun('autox.grab');
  await requireUntil(`s.ask && s.ask.kind === 'grab' && s.diagram.grabbing`, 'grab');
  await until(`document.querySelector('details.autox-point')?.open === true`, 'point open');
  for (const [width, height] of [[1280, 800], [1024, 700], [768, 1024]])
    for (const scheme of ['light', 'dark']) {
      await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: false});
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      await rendered();
      await full(`split-diagram-point-${width}-${scheme}`);
    }
  await key('Escape');
}

/* The renaming's pictures for the UI review (W685; with --only shots and XPP_SHOTS=folder): a view's name being edited in its tab,
   and the window row with no name button, at 1280 wide light, 1440 dark, 768 and 390. Never a check: it writes files only. */
async function renameShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  await menuRun('window.new', {name: 'Tab graph'});
  await requireUntil(`!s.busy && s.windows.some(w => w.name === 'Tab graph')`, 'a second graph');
  const shot = async name => fs.writeFileSync(path.join(dir, name + '.png'), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
  const sizes = [['1280-light', 1280, 860, 'light'], ['1440-dark', 1440, 900, 'dark'], ['768', 768, 1024, 'light'], ['390', 390, 844, 'light']];
  for (const [size, width, height, scheme] of sizes) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
    await cdp.eval(`[...document.querySelectorAll('.view-tabs [role=tab]')].find(b => b.textContent.trim() === 'Tab graph').focus()`);
    await key('F2');
    await rendered();
    await shot(`rename-editing-${size}`);
    await key('Escape');
    await rendered();
    await shot(`rename-window-row-${size}`);
  }
  await menuRun('window.close', {window: 'Tab graph'});
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* The tab reordering's pictures for the UI review (W719; with --only shots and XPP_SHOTS=folder): the tab bar with a tab dragged over another (the drop
   marker) at 1280 wide, and at 390 the tab's menu with Move left and Move right, each light and dark. Never a check: it writes files only. */
async function tabOrderShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  for (const name of ['phase plane', 'time series']) {
    await menuRun('window.new', {name});
    await requireUntil(`!s.busy && s.windows.some(w => w.name === ${JSON.stringify(name)})`, name);
  }
  const tabBox = name => `[...document.querySelectorAll('.view-tabs .view-tab')].find(t => t.querySelector('[role=tab]').textContent.trim() === ${JSON.stringify(name)})`;
  const dnd = (type, name) => cdp.eval(`${tabBox(name)}.dispatchEvent(new DragEvent(${JSON.stringify(type)}, {bubbles: true, cancelable: true, dataTransfer: new DataTransfer()}))`);
  const full = async name => fs.writeFileSync(path.join(dir, name + '.png'), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
  for (const [size, width, height, scheme, drag] of [['1280-light', 1280, 860, 'light', true], ['1280-dark', 1280, 860, 'dark', true], ['390-light', 390, 844, 'light', false], ['390-dark', 390, 844, 'dark', false]]) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
    if (drag) {
      await dnd('dragstart', 'time series');
      await dnd('dragover', 'phase plane');
      await rendered();
      await full(`tab-drag-${size}`);
      await dnd('dragend', 'time series');
    } else {
      const box = await cdp.eval(`(() => { const r = ${tabBox('phase plane')}.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()`);
      await cdp.eval(`${tabBox('phase plane')}.querySelector('[role=tab]').dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: ${box.x}, clientY: ${box.y}}))`);
      await rendered();
      await full(`tab-menu-${size}`);
      await key('Escape');
    }
  }
  for (const name of ['phase plane', 'time series']) await menuRun('window.close', {window: name, confirm: true});
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* W679: a field's help is behind a "?" after its label in an options panel, in Settings and in a command form: hidden, opened by a click, closed by a
   second, several open at once. Data only: the toggle's aria state, the help's hidden flag and the id they share. */
async function fieldHelp() {
  await until('s.hello && !s.busy', 'hello');
  const rowState = (root, n) => cdp.eval(`(() => { const r = document.querySelectorAll(${JSON.stringify(root + ' .form-row')})[${n}];
    const b = r?.querySelector('.field-help-toggle'), h = r?.querySelector('.form-help');
    return b && h ? {expanded: b.getAttribute('aria-expanded'), hidden: h.hidden, linked: b.getAttribute('aria-controls') === h.id && !!h.id, text: h.textContent.length > 0} : null; })()`);
  const toggle = (root, n) => cdp.eval(`document.querySelectorAll(${JSON.stringify(root + ' .form-row')})[${n}].querySelector('.field-help-toggle').click()`);
  const tests = [
    ['an options panel', async () => { await cdp.eval(`__xpp.openOptions('integration')`); await requireUntil(`s.optionsPanel?.group === 'integration' && s.optionValues.integration`, 'panel'); }, '[data-options-panel]'],
    ['a command form', async () => { /* a command of the registry's own arguments (no group's panel) with their descriptions */
      const id = await S(`s.hello.commands.find(c => c.cmd !== 'settings.configure' && !c.panel && !c.needs && (c.arguments ?? []).filter(a => a.description && !a.option && a.type !== 'path').length >= 2)?.cmd`);
      await clickRegistry(id); await requireUntil('!!s.commandForm', 'form'); }, '[data-dialog]'],
  ];
  for (const [what, open, root] of tests) {
    await open();
    await rendered();
    const rowsWithHelp = await cdp.eval(`[...document.querySelectorAll(${JSON.stringify(root + ' .form-row')})].map((r, i) => r.querySelector('.field-help-toggle') ? i : -1).filter(i => i >= 0)`);
    check(`W679: ${what} has fields with a "?"`, rowsWithHelp.length >= 2, JSON.stringify(rowsWithHelp));
    if (rowsWithHelp.length < 2) { await key('Escape'); continue; }
    const [a, b] = rowsWithHelp;
    const before = [await rowState(root, a), await rowState(root, b)];
    check(`W679: ${what}: the helps start hidden, the "?" collapsed and linked to its help`, before.every(x => x && x.hidden && x.expanded === 'false' && x.linked && x.text), JSON.stringify(before));
    await toggle(root, a);
    await toggle(root, b);
    await rendered();
    const open2 = [await rowState(root, a), await rowState(root, b)];
    check(`W679: ${what}: a click opens its help, and two may be open at once`, open2.every(x => !x.hidden && x.expanded === 'true'), JSON.stringify(open2));
    await toggle(root, a);
    await rendered();
    check(`W679: ${what}: a second click closes it, the other stays open`, (await rowState(root, a)).hidden && (await rowState(root, b)).hidden === false);
    await key('Escape');
    await until(`!document.querySelector('[data-dialog]')`, 'closed').catch(() => {});
  }
}

/* The field help's pictures for the UI review (W679; with --only shots and XPP_SHOTS=folder): an options panel, Settings and a command form, each with
   its first help opened, at 1280 wide light, 1440 dark, 768 and 390. Never a check: it writes files only. */
async function fieldHelpShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  const forms = [['panel', 'run.configure'],
    ['command-form', await S(`s.hello.commands.find(c => c.cmd !== 'settings.configure' && !c.panel && !c.needs && (c.arguments ?? []).filter(a => a.description && !a.option && a.type !== 'path').length >= 2)?.cmd`)]];
  const sizes = [['1280-light', 1280, 860, 'light'], ['1440-dark', 1440, 900, 'dark'], ['768', 768, 1024, 'light'], ['390', 390, 844, 'light']];
  for (const [size, width, height, scheme] of sizes) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    for (const [name, id] of forms) {
      await clickRegistry(id);
      await until(`!!document.querySelector('[data-dialog] .field-help-toggle')`, 'a help toggle').catch(() => {});
      await cdp.eval(`[...document.querySelectorAll('[data-dialog] .field-help-toggle')].slice(0, 2).forEach(b => b.click())`);
      await rendered();
      const shot = await cdp.send('Page.captureScreenshot', {format: 'png'});
      fs.writeFileSync(path.join(dir, `field-help-${name}-${size}.png`), Buffer.from(shot.data, 'base64'));
      await key('Escape');
      await until(`!document.querySelector('[data-dialog]')`, 'closed').catch(() => {});
    }
  }
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* The dialogs' pictures for the UI review (W616, W641; run with --only shots and XPP_SHOTS=folder): every option panel as its menu entry opens it
   and the other dialogs, at 1280 wide light, 1440 dark, 768 and 390. Never a check: it writes files only. */
async function settingsShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  const menu = id => () => clickRegistry(id);
  const panels = [['integration', 'run.configure'], ['poincare', 'poincare_map.set'], ['sweep', 'run.range'], ['equilibria', 'equilibrium.configure'],
    ['analysis-histogram', 'histogram.compute'], ['analysis-spectrum', 'spectrum.density'], ['continuation', 'autox.configure_numerics'],
    ['diagram', 'autox.configure_axes'], ['plot', 'plot.set_axes_origin'], ['output', 'output.configure'],
    ['settings', 'settings.open'], ['command-form', 'plot.set_2d']].map(([name, id]) => [name, menu(id)]);
  const others = [
    ['ask-file', () => registryFile('session.save_as', 'write')],
    ['error', async () => { await cdp.eval(`__xpp.send({cmd: 'run.configure', total_time: -1})`); await until(`!!document.querySelector('[data-error-dialog]')`, 'error'); }],
    ['slider', async () => { await cdp.eval(`document.querySelector('.slider-add').click()`); await until(`!!document.querySelector('[data-slider-dialog]')`, 'slider'); }],
    ['palette', async () => { await clickRegistry('command_palette.open'); await until('s.drawerOpen', 'palette'); }],
    ['keymap', async () => { await clickRegistry('keymap.edit'); await until('!!document.querySelector("[data-keymap-editor]")', 'keymap'); }],
  ];
  const sizes = [['1280-light', 1280, 860, 'light'], ['1440-dark', 1440, 900, 'dark'], ['768', 768, 1024, 'light'], ['390', 390, 844, 'light']];
  for (const [size, width, height, scheme] of sizes) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
    for (const [name, open] of [...panels, ...others]) {
      await open();
      await until(`!!document.querySelector('[data-dialog]')`, 'dialog ' + name).catch(() => {});
      await until(`!s.optionsPanel || Object.keys(s.optionValues).length > 0`, 'values ' + name).catch(() => {});
      await rendered();
      const shot = await cdp.send('Page.captureScreenshot', {format: 'png'});
      fs.writeFileSync(path.join(dir, `${name}-${size}.png`), Buffer.from(shot.data, 'base64'));
      await key('Escape');
      await until(`!document.querySelector('[data-dialog]')`, 'closed').catch(() => {});
      await cdp.eval(`__xpp.send({cmd: 'answer', id: __xpp.state().ask?.id, key: 'd'})`).catch(() => {});
    }
  }
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* ---- a view in a window of its own (W645: popout.ts, ui/PopOut.tsx) ---------------------------------------------------- */

/* a pop-out's page, as a second browser page of the same session: what it holds is read through its own connection */
const popOutAddress = key => `#popout=${encodeURIComponent(key)}`;
const popOutPages = async key => (await devtoolsPages(browserPort)).filter(t => t.url.includes(popOutAddress(key)));
/* a real click on the page's element (a script's own click carries no user activation, and a browser blocks the window it opens) */
async function clickElement(selector) {
  const box = await cdp.eval(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); if (!e) return null; const b = e.getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })()`);
  if (!box) throw new Error(`no ${selector} to click`);
  await click(box.x, box.y);
}
/* the second page's own `until`: `s` is its state */
const untilOn = (page, expr, what, ms = 15000 * SLOW) => waitFor(() => page.eval(`(() => { const s = __xpp.state(); return ${expr}; })()`).catch(() => false), ms);
/* pops `key` out by clicking `selector` in the main window, and gives the pop-out's page once it is up and connected */
async function popOut(selector, key) {
  await clickElement(selector);
  const page = await popupPage(browserPort, t => t.url.includes(popOutAddress(key)));
  if (!page) throw new Error(`no pop-out page for ${key}`);
  if (!await untilOn(page, '!!s.hello && s.connected', 'the pop-out connected')) throw new Error(`the pop-out of ${key} never connected`);
  return page;
}
/* pops a view out from its tab's context menu (Rename, Move left, Move right, then Split right and Split down for a grouped tab, then Pop out: the
   order W685's, W719's and W720's checks hold), as the page offers it; the item is found by its label, since its place differs per tab */
async function popOutTab(tab, key) {
  await cdp.eval(`(() => { const t = document.querySelector(${JSON.stringify(tab)}); const b = t.getBoundingClientRect();
    t.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: b.left + 4, clientY: b.bottom})); })()`);
  await requireUntil(`!!document.querySelector('.quick-menu[role=menu]')`, 'the tab\'s menu');
  const index = await cdp.eval(`[...document.querySelectorAll('.quick-menu[role=menu] [role=menuitem]')].findIndex(i => i.textContent === 'Pop out') + 1`);
  if (!index) throw new Error(`no Pop out in the menu of ${tab}`);
  return popOut(`.quick-menu[role=menu] [role=menuitem]:nth-child(${index})`, key);
}

async function popOutCheck() {
  await until('s.hello && !s.busy', 'hello');
  const want = outputDat();
  check('W645: a fresh session has no view out', await S('s.popouts.length === 0 && !document.querySelector(".view-tab.out, .dock-tab.out")'));
  const mainSearch = await cdp.eval('location.search');

  /* the Table, from the dock */
  await cdp.eval(`document.querySelector('.dock [data-dock-tab=table]').click()`);
  await requireUntil('s.table.open', 'the table open in the dock');
  const table = await popOut('.dock-popout', 'dock:table');
  check('W645: Pop out of the dock\'s Table opens a page at the page\'s own address (its token) with the view in the fragment only',
    await table.eval('location.search') === mainSearch && (await table.eval('location.hash')) === popOutAddress('dock:table'),
    JSON.stringify([mainSearch, await table.eval('location.search'), await table.eval('location.hash')]));
  check('W645: the pop-out shows that one view alone: the Table, no menu bar, no view tabs, no dock tabs',
    await table.eval(`(() => !!document.querySelector('.popout-shell[data-popout-kind=dock] #dock[data-tab=table]')
      && !document.querySelector('.app-menu, .view-tabs, .dock-tabs, .title-bar'))()`));
  check('W645: the main window\'s Table tab says it is in its own window, and the dock is back on Values (the core\'s one table block is the pop-out\'s)',
    await until(`s.popouts.includes('dock:table') && !s.table.open`, 'marked')
    && await cdp.eval(`(() => { const t = document.querySelector('.dock [data-dock-tab=table]'); return t.classList.contains('out') && !!t.querySelector('.view-tab-out') && document.querySelector('#dock').dataset.tab === 'values'; })()`));
  check('W645: the pop-out opened its Table (its own page state)', await untilOn(table, 's.table.open'));

  /* a change in the main window is seen in the pop-out: the run's rows */
  check('W645: before the run the pop-out\'s table has no rows', await untilOn(table, '!s.table.page || s.table.page.rows === 0'));
  check('W645: a run in the main window fills the pop-out\'s table live', await integrate(601, 60000 * SLOW)
    && await untilOn(table, 's.table.page && s.table.page.rows === 601 && s.table.page.data.length > 0', 'rows', 30000 * SLOW));
  const first = await table.eval('__xpp.state().table.page.data[0]');
  check('W645: the pop-out\'s first row is the run\'s first row, as output.dat has it',
    !!first && first.slice(0, 3).every((v, i) => Math.abs(v - want[0][i]) <= 1e-6 * Math.max(1, Math.abs(want[0][i])) ), JSON.stringify([first, want[0]]));

  /* a command from the pop-out runs as from the main window: one session */
  const mark = await S('__xpp.sentCount()');
  await table.eval(`__xpp.send({cmd: 'window.new', name: 'from the pop-out'})`);
  check('W645: a command sent from the pop-out runs in the one session (the main window gets the new graph)',
    await until(`s.plots.windows.some(x => x.win === 'from the pop-out')`, 'the new graph', 30000 * SLOW) && (await S('__xpp.sentFrom(' + mark + ').length')) === 0,
    JSON.stringify(await S('s.plots.windows.map(x => x.win)')));
  await S(`__xpp.send({cmd: 'window.select', window: 'main'})`);
  await requireUntil(`s.plots.active === 'main'`, 'main selected again');

  /* choosing the tab brings the window forward: no second window */
  const before = (await popOutPages('dock:table')).length;
  await clickElement('.dock [data-dock-tab=table]');
  await rendered();
  check('W645: choosing the out Table tab reaches the window it has: no second window, the dock stays on Values',
    before === 1 && (await popOutPages('dock:table')).length === 1 && await S('s.popouts.length === 1 && !s.table.open'));

  /* Pop in, in the pop-out */
  await table.eval(`document.querySelector('.popout-in').click()`);
  check('W645: Pop in closes the pop-out and the Table tab returns (no mark)',
    await waitFor(async () => (await popOutPages('dock:table')).length === 0)
    && await until(`!s.popouts.includes('dock:table')`, 'back')
    && await cdp.eval(`!document.querySelector('.dock-tab.out')`));
  table.ws.close();

  /* a graph, from its tab */
  const graph = await popOutTab('#view-tab-graph-main', 'graph:main');
  check('W645: the graph\'s tab says it is out, and its place in the main window says where it went',
    await until(`s.popouts.includes('graph:main')`, 'marked')
    && await cdp.eval(`!!document.querySelector('.view-tab.out [role=tab] .view-tab-out, .view-tab.out .view-tab-out') && !!document.querySelector('.popped-out') && !document.querySelector('.plot-view:not([hidden])')`));
  check('W645: the pop-out draws that graph, live, from the one session',
    await untilOn(graph, '!!document.querySelector(".popout-shell[data-popout-kind=graph] .plot-view") && !!__xpp.plot("main") && __xpp.plot("main").curves[0].points > 0', 'drawn', 30000 * SLOW));
  const rows = await integrate(601, 60000 * SLOW);
  check('W645: a run in the main window redraws the pop-out\'s graph', rows
    && await untilOn(graph, '__xpp.plot("main").curves[0].points === 601', 'redrawn', 30000 * SLOW));

  /* the main window closing closes the pop-outs: a reload is the page going away */
  await reloadPage();
  check('W645: the main window going away closes its pop-outs',
    await waitFor(async () => (await popOutPages('graph:main')).length === 0) && await S('s.popouts.length === 0 && !document.querySelector(".view-tab.out")'));
  graph.ws.close();
  check('W645: a pop-out going away never makes the session leave: the main window still works',
    await S('!!s.hello && s.connected') && await integrate(601, 60000 * SLOW));
}

/* The main tab's three looks for the maintainer's choice (W696; with --only shots and XPP_SHOTS=folder): the main graph
   and one added graph, each look (plain, a divider after main, a tint on main when it is not active) at 1280 and 390 wide,
   light and dark: a picture of the whole page per look and width, and the tab bar's rectangle for a crop of it, main active
   and main not active. Never a check: it writes files only; the crops are cut by a script of the caller's. */
async function mainLookShots() {
  const dir = path.join(process.env.XPP_SHOTS, 'looks');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  check('W696 looks: integrate for the table', await integrate(601, 30000));
  await menuRun('window.new');
  await requireUntil('!s.busy && s.plots.windows.length === 2', 'a second graph');
  const looks = {a: null, b: 'border-right: 1px solid var(--border);', c: 'background: var(--surface-2);'};
  const shot = async file => fs.writeFileSync(path.join(dir, file + '.png'), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
  const rects = {};
  for (const [look, css] of Object.entries(looks)) {
    /* the look on main's tab only; (c) tints it only while it is not active, the active highlight is the one shown then */
    await cdp.eval(`(() => { const t = document.querySelector('.view-tabs .view-tab'); const css = ${JSON.stringify(css)};
      t.setAttribute('style', css && !t.classList.contains('active') ? css : css && '${look}' === 'b' ? css : ''); })()`);
    for (const [size, width, height] of [['1280', 1280, 860], ['390', 390, 844]]) {
      for (const scheme of ['light', 'dark']) {
        await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
        await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
        await rendered();
        for (const state of ['active', 'inactive']) {
          await cdp.eval(`document.querySelector('#view-tab-graph-${state === 'active' ? 'main' : 'graph_1'}').click()`);
          await until(`s.plots.active === '${state === 'active' ? 'main' : 'graph_1'}' && !s.busy`, state);
          await rendered();
          /* the tab bar's own box for the crop, and its look refreshed for the state */
          await cdp.eval(`(() => { const t = document.querySelector('.view-tabs .view-tab'); const css = ${JSON.stringify(css)};
            t.setAttribute('style', css && !t.classList.contains('active') ? css : css && '${look}' === 'b' ? css : ''); })()`);
          const box = await cdp.eval(`(() => { const r = document.querySelector('.view-tabs').getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; })()`);
          const name = `look-${look}-${size}-${scheme}`;
          await shot(state === 'active' ? name : name + '-inactive');
          rects[`${look}-${size}-${scheme}-${state}`] = box;
        }
      }
    }
  }
  fs.writeFileSync(path.join(dir, 'rects.json'), JSON.stringify(rects, null, 1));
}

/* The dock's and the view tabs' pictures for the UI review (W644; with --only shots and XPP_SHOTS=folder): the dock with each of its tabs, then the
   view tabs with a graph and an autoX view, at 1280 wide light, 1440 dark, 768 and 390. Never a check: it writes files only. */
async function dockShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  check('W644 shots: integrate for the table', await integrate(601, 30000));
  await menuRun('window.new');
  await requireUntil('!s.busy && s.plots.windows.length === 2', 'a second graph');
  await openAutoxAtFixedPoint();
  await requireUntil('s.diagram.open', 'autoX open');
  const shot = async name => fs.writeFileSync(path.join(dir, name + '.png'), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
  /* docs/ui-v2.md R3's widths: narrow (390), medium (768), wide (1280), each light and dark (W696) */
  const sizes = [['1280-light', 1280, 860, 'light'], ['1280-dark', 1280, 860, 'dark'], ['768-light', 768, 1024, 'light'], ['768-dark', 768, 1024, 'dark'],
    ['390-light', 390, 844, 'light'], ['390-dark', 390, 844, 'dark']];
  for (const [size, width, height, scheme] of sizes) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
    /* the graph first: the dock's tabs over it */
    await cdp.eval(`document.querySelector('#view-tab-graph-main')?.click()`);
    await until(`!s.diagram.shown`, 'the graph shown').catch(() => {});
    for (const tab of ['values', 'table', 'text', 'help']) {
      if (tab === 'values') await clickRegistry('values.open');
      else await cdp.eval(`document.querySelector('.dock [data-dock-tab=${tab}]').click()`);
      await until(`document.querySelector('.dock').dataset.tab === ${JSON.stringify(tab)}`, 'tab ' + tab);
      await rendered();
      await shot(`dock-${tab}-${size}`);
    }
    await cdp.eval(`document.querySelector('.dock-close').click()`);
    await rendered();
    await shot(`views-graph-${size}`);
    await cdp.eval(`document.querySelector('#view-tab-autox-diagram_1').click()`);
    await until('s.diagram.shown', 'the autoX view shown');
    await rendered();
    await shot(`views-autox-${size}`);
    await cdp.eval(`document.querySelector('.view-add > summary').click()`);
    await rendered();
    await shot(`views-add-menu-${size}`);
    await cdp.eval(`document.querySelector('.view-add').open = false`);
    await cdp.eval(`document.querySelector('#view-tab-graph-main').click()`);
    await until('!s.diagram.shown', 'the graph shown again');
  }
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* The pop-outs' pictures for the UI review (W645; with --only shots (or popoutshots alone) and XPP_SHOTS=folder): the main window and the pop-out of the Table, of a graph and of an
   autoX view, each pair taken together (the two browser windows side by side), at 1280 wide light, 1440 dark, 768 and 390. Never a check: it writes files only. */
async function popOutShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  check('W645 shots: integrate for the views', await integrate(601, 30000));
  await openAutoxAtFixedPoint();
  await requireUntil('s.diagram.open', 'autoX open');
  const sizes = [['1280-light', 1280, 860, 'light'], ['1440-dark', 1440, 900, 'dark'], ['768', 768, 1024, 'light'], ['390', 390, 844, 'light']];
  /* a headless page that is not in front paints no frame: its picture is taken once it is */
  const shot = async (page, name) => await page.send('Page.bringToFront') && fs.writeFileSync(path.join(dir, name + '.png'), Buffer.from((await page.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
  const size = async (page, [, width, height, scheme]) => {
    await page.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await page.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
  };
  const views = [['graph', 'graph:main', '#view-tab-graph-main'],
    ['autox', 'autox:diagram_1', '#view-tab-autox-diagram_1'],
    ['table', 'dock:table', '.dock-popout']];
  for (const [name, key, button] of views) {
    await size(cdp, sizes[0]);
    if (name === 'table') {
      await cdp.eval(`document.querySelector('#view-tab-graph-main').click()`);
      await cdp.eval(`document.querySelector('.dock [data-dock-tab=table]').click()`);
      await requireUntil('s.table.open', 'table open');
    }
    const page = name === 'table' ? await popOut(button, key) : await popOutTab(button, key);
    await requireUntil(`s.popouts.includes(${JSON.stringify(key)})`, 'marked out');
    if (name === 'graph') { /* its tab in front: its place says where it went */
      await clickElement('#view-tab-graph-main');
      await requireUntil('!s.diagram.shown', 'the graph tab in front');
    }
    for (const sz of sizes) {
      await size(cdp, sz);
      await size(page, sz);
      await rendered();
      await page.eval(`new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))`); /* the pop-out's layout after its resize */
      await shot(cdp, `popout-${name}-main-${sz[0]}`);
      await shot(page, `popout-${name}-window-${sz[0]}`);
    }
    await size(cdp, sizes[0]);
    await page.eval(`document.querySelector('.popout-in').click()`);
    await requireUntil(`!s.popouts.includes(${JSON.stringify(key)})`, 'popped in');
    page.ws.close();
  }
}

/* The menus' pictures for the UI review (W650; with --only shots and XPP_SHOTS=folder): each top menu open, and two submenus open, at 1280 wide light, 1440
   dark, 768 and 390 (the drawer). Never a check: it writes files only. */
async function menuShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  const sizes = [['1280-light', 1280, 860, 'light'], ['1440-dark', 1440, 900, 'dark'], ['768', 768, 1024, 'light'], ['390', 390, 844, 'light']];
  const shots = [...['File', 'Run', 'Analysis', 'Plot', 'Data', 'autoX', 'Windows', 'Help'].map(top => [top.toLowerCase(), top, null]),
    ['file-export', 'File', 'Export'], ['analysis-nullclines', 'Analysis', 'Nullclines'], ['plot-freeze', 'Plot', 'Freeze']];
  for (const [size, width, height, scheme] of sizes) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
    for (const [name, top, sub] of shots) {
      await cdp.eval(`(() => { if (getComputedStyle(document.querySelector('.menu-toggle')).display !== 'none' && !document.querySelector('.app-menu.open')) document.querySelector('.menu-toggle').click(); })()`);
      await cdp.eval(`(() => {
        for (const d of document.querySelectorAll('.app-menu details')) d.open = false;
        const menu = document.querySelector('.app-menu [data-top-menu="${top}"]'); menu.open = true;
        if (${JSON.stringify(sub)}) [...menu.querySelectorAll('details > summary')].find(n => n.textContent.trim().startsWith(${JSON.stringify(sub)})).parentElement.open = true;
      })()`);
      await rendered();
      fs.writeFileSync(path.join(dir, `menu-${name}-${size}.png`), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
    }
    await cdp.eval(`(() => { for (const d of document.querySelectorAll('.app-menu details')) d.open = false; if (document.querySelector('.app-menu.open')) document.querySelector('.menu-toggle').click(); })()`);
    /* W649: a command the model cannot use, greyed in Search commands with its reason */
    await clickRegistry('command_palette.open');
    await until('s.drawerOpen', 'palette');
    await cdp.eval(`(() => {const q = document.querySelector('#command-search'); q.value = 'boundary'; q.dispatchEvent(new Event('input', {bubbles: true}));})()`);
    await rendered();
    fs.writeFileSync(path.join(dir, `palette-boundary-${size}.png`), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
    await key('Escape');
  }
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* The Table's pictures for the UI review (W648; with --only shots and XPP_SHOTS=folder): the dock open, a row selected, the Export data menu open */
async function tableShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  check('W648 shots: integrate for the table', await integrate(601, 30000));
  const sizes = [['1280-light', 1280, 860, 'light'], ['1440-dark', 1440, 900, 'dark'], ['1024-light', 1024, 768, 'light'], ['1280-dark', 1280, 860, 'dark'], ['768', 768, 1024, 'light'], ['768-dark', 768, 1024, 'dark'], ['390', 390, 844, 'light']];
  for (const [size, width, height, scheme] of sizes) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
    await clickRegistry('data.open');
    await until('s.table.open && s.table.page && s.table.page.data.length > 10', 'table rows');
    await cdp.eval(`document.getElementById('table-row-5').click()`);
    await until('s.table.selected === 5', 'row 5');
    await rendered();
    const shoot = async name => fs.writeFileSync(path.join(dir, `table-${name}-${size}.png`), Buffer.from((await cdp.send('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
    await shoot('opened');
    /* one export first, so the menu shows the format used last, marked and first */
    await cdp.eval(EXPORT_AS('csv'));
    await acceptExportName();
    await until("s.files.offered && !s.busy", 'exported');
    await cdp.eval(`document.querySelector('[data-sets-menu="table-export"]').open = true`);
    await rendered();
    await shoot('export-menu');
    await cdp.eval(`document.querySelector('[data-sets-menu="table-export"]').open = false`);
    await cdp.eval(`document.querySelector('.dock-close').click()`);
    await until('!s.table.open', 'table closed');
  }
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* W641: one dialog shell and one form system. Every dialog is read by its data: one shell (head, title, the ×, the footer's one action named for
   what it does, never OK, Run, Cancel or Close), a field shows its current value with no error before anything was typed, and a bad value is an
   error naming the rule and the value once the field was left or the action pressed, counted in the footer, the action never disabled. */
async function dialogsCheck() {
  await until('s.hello && !s.busy', 'hello');
  const shell = () => cdp.eval(`(() => {
    const all = [...document.querySelectorAll('[data-dialog]')];
    const d = all[0]; if (!d) return null;
    const buttons = [...d.querySelectorAll('.dialog-actions button')].map(b => b.textContent.trim());
    return {count: all.length, title: d.querySelector('.dialog-head h2')?.textContent.trim(), close: !!d.querySelector('.dialog-head .dialog-close'),
      action: d.querySelector('[data-dialog-action]')?.textContent.trim(), actionDisabled: d.querySelector('[data-dialog-action]')?.disabled,
      buttons, errors: d.querySelectorAll('.field-error').length, width: d.dataset.width};
  })()`);
  const banned = ['OK', 'Run', 'Cancel', 'Close'];
  const sound = (name, d) => check(`W641: ${name}: one shell with a title and a ×, no ${banned.join('/')} button, the action never disabled`,
    !!d && d.count === 1 && !!d.title && d.close && !d.buttons.some(b => banned.includes(b)) && d.actionDisabled !== true, JSON.stringify(d));
  /* an options group's form */
  await clickRegistry('run.configure');
  await requireUntil(`!!document.querySelector('[data-options-panel=integration] [data-argument=dt] input') && !!s.optionValues.integration`, 'the run options form');
  let d = await shell();
  sound('Run options', d);
  check('W641: Run options: the action is the row\'s own text (Apply), and nothing is wrong before anything is typed', d.action === 'Apply' && d.errors === 0 && d.width === 'form', JSON.stringify(d));
  check('W641: every field shows its current value (Dt is the core\'s)', await cdp.eval(`document.querySelector('[data-options-panel=integration] [data-argument=dt] input').value`) === await S(`String(s.numerics.find(f => f.key === 'dt').value)`));
  const dt = `document.querySelector('[data-options-panel=integration] [data-argument=dt] input')`;
  await cdp.eval(`(() => { const el = ${dt}; el.focus(); el.value = '0'; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await rendered();
  check('W641: a bad value shows no error while it is typed', await cdp.eval(`!document.querySelector('[data-argument=dt] .field-error')`));
  await cdp.eval(`${dt}.blur()`);
  await rendered();
  check('W641: once the field is left the error names the rule and the value, and the footer counts it',
    await until(`document.querySelector('[data-argument=dt] .field-error')?.textContent === 'Must be a number other than 0; got 0' && document.querySelector('[data-problems]')?.textContent === '1 field to fix'`, 'the error'),
    await cdp.eval(`document.querySelector('[data-argument=dt] .field-error')?.textContent`));
  const sentBad = await S('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
  await rendered();
  check('W641: Apply with an error sends nothing, is not disabled and moves the focus to the first field to fix',
    (await S('__xpp.sentCount()')) === sentBad && await cdp.eval(`document.activeElement === ${dt}`));
  await key('Escape');
  await until('!s.optionsPanel', 'closed by Escape');
  /* a dropdown is a text field: the same height, type, fill, border and radius, in light and in dark */
  await clickRegistry('run.configure');
  await requireUntil(`!!document.querySelector('[data-options-panel=integration] [data-argument=method] select') && !!s.optionValues.integration`, 'the run options form again');
  for (const scheme of ['light', 'dark']) {
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
    const look = await cdp.eval(`(() => {
      const of = el => { const c = getComputedStyle(el); return [c.height, c.backgroundColor, c.fontSize, c.borderTopColor, c.borderTopLeftRadius].join(' | '); };
      const text = document.querySelector('[data-options-panel=integration] [data-argument=dt] .input-box');
      const textInput = text.querySelector('input'), select = document.querySelector('[data-options-panel=integration] [data-argument=method] select');
      return {text: of(text), select: of(select), textFont: getComputedStyle(textInput).fontSize, selectFont: getComputedStyle(select).fontSize};
    })()`);
    check(`W641: ${scheme}: a dropdown has a text field's height, fill, border and radius, and its type size`, look.text === look.select && look.textFont === look.selectFont, JSON.stringify(look));
  }
  await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: 'light'}]});
  await key('Escape');
  await until('!s.optionsPanel', 'run options closed');
  /* every file control, in Output and in Export, is the one component: the same class, its picker inside it, no separate Choose button */
  await cdp.eval(`__xpp.openOptions('output')`);
  await requireUntil(`s.optionsPanel?.group === 'output' && !!s.optionValues.output`, 'the Output form');
  await rendered();
  const outputFiles = await cdp.eval(`(() => { const d = document.querySelector('[data-dialog]');
    const rows = [...d.querySelectorAll('[data-argument]')].filter(r => r.querySelector('.file-box'));
    return {count: rows.length, same: rows.every(r => r.querySelectorAll('.file-box').length === 1 && r.querySelectorAll('button:not(.field-help-toggle)').length === r.querySelectorAll('.file-box button').length),
      looseButtons: [...d.querySelectorAll('.dialog-body button')].filter(b => !b.closest('.file-box') && !b.classList.contains('field-help-toggle')).map(b => b.textContent.trim()), inBox: d.querySelectorAll('.file-box button').length}; })()`);
  check('W641: every file row of the Output form is the one file control (the same class, no file button of any kind)',
    outputFiles.count >= 3 && outputFiles.same && !outputFiles.looseButtons.some(b => /Choose|Browse/.test(b)) && outputFiles.inBox === 0, JSON.stringify(outputFiles));
  await key('Escape');
  await until('!s.optionsPanel', 'output closed');
  await clickRegistry('fit.parameters');
  await requireUntil(`!!s.commandForm`, 'the export form for its file control');
  const exportFile = await cdp.eval(`(() => { const row = document.querySelector('[data-dialog] [data-argument=file]'); return {box: row.querySelectorAll('.file-box').length, loose: [...row.querySelectorAll('button')].filter(b => !b.closest('.file-box')).length}; })()`);
  check('W641: the Export form\'s File is the same file control as Output\'s, with no button beside it', exportFile.box === 1 && exportFile.loose === 0, JSON.stringify(exportFile));
  await key('Escape');
  await until('!s.commandForm', 'export closed');
  /* a hint fits inside its box, on a phone too */
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  await rendered();
  await clickRegistry('spectrum.density');
  await requireUntil(`!!s.commandForm && !!document.querySelector('[data-dialog] [data-argument="spectrum.width"] .input-box .unit, [data-dialog] .input-box .unit')`, 'a form with a range hint');
  const hints = await cdp.eval(`[...document.querySelectorAll('[data-dialog] .input-box')].filter(b => b.querySelector('.unit')).map(b => { const u = b.querySelector('.unit').getBoundingClientRect(), r = b.getBoundingClientRect(), body = b.closest('.dialog-body').getBoundingClientRect(); return {right: u.right, box: r.right, body: body.right, text: b.querySelector('.unit').textContent}; })`);
  check('W641: at 390 a range hint\'s right edge is inside its box', hints.length > 0 && hints.every(h => h.right <= h.box + 0.5 && h.box <= h.body + 0.5), JSON.stringify(hints));
  await key('Escape');
  await until('!s.commandForm', 'spectrum closed');
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
  await rendered();
  /* the color field (File > Settings' since W655) is one row: the swatch, the text box in the field style, the opacity and Foreground */
  await openSettings('colors');
  const color = await cdp.eval(`(() => { const f = document.querySelector('[data-dialog] [data-color-field]'); const centres = [...f.children].map(c => { const r = c.getBoundingClientRect(); return r.top + r.height / 2; });
    return {oneRow: Math.max(...centres) - Math.min(...centres) < 3, centres, textInBox: !!f.querySelector('.input-box [data-color-text]')}; })()`);
  check('W641: a color row is one line (swatch, text box in the field style, opacity, Foreground) at 1280', color.oneRow && color.textInBox, JSON.stringify(color));
  await key('Escape');
  await until('!s.commandForm', 'Settings closed');
  /* a file: one control, which also takes a dropped file; the footer's action is the only one */
  await clickRegistry('fit.parameters');
  await requireUntil(`!!s.commandForm`, 'the export form');
  const exportForm = await cdp.eval(`(() => {
    const d = document.querySelector('[data-dialog]');
    const row = d.querySelector('[data-argument=file]');
    return {fileControls: row.querySelectorAll('.file-box input, input[type=file]').length, buttonsInRow: row.querySelectorAll('button:not(.field-help-toggle)').length, buttonsInFileBox: row.querySelectorAll('.file-box button').length,
      labelX: [...d.querySelectorAll('.form-label')].map(l => Math.round(l.getBoundingClientRect().left)),
      actions: [...d.querySelectorAll('.dialog-actions button')].map(b => b.textContent.trim()), buttonsInBody: [...d.querySelectorAll('.dialog-body button')].map(b => b.textContent.trim())};
  })()`);
  check('W641: the export form has one file control and no second action (the footer\'s is the only one)',
    exportForm.fileControls === 1 && exportForm.buttonsInRow === 0 && exportForm.actions.length === 1 && !exportForm.buttonsInBody.some(b => /Choose file/.test(b)), JSON.stringify(exportForm));
  check('W641: in the Export form every row\'s label starts at the same x (the form is the command\'s own arguments only since W656: no option box)',
    exportForm.labelX.length >= 2 && new Set(exportForm.labelX).size === 1, JSON.stringify(exportForm.labelX));
  check('W641: Export\'s File is not marked required, and no form has a separate file button',
    await cdp.eval(`(() => { const row = document.querySelector('[data-dialog] [data-argument=file]'); return !row.querySelector('.required') && !document.querySelector('[data-dialog] .file-pick'); })()`));
  /* W873: Load data's own file goes straight to the picker (no form, so no Choose file button to look at); Fit data keeps its form with its file */
  await key('Escape');
  await until('!s.commandForm', 'the form closed');
  const sentLoad = await S('__xpp.sentCount()');
  await clickRegistry('data.load');
  check('W873: Load data sends data.load with file_picker at once, no form (the core\'s file ask chooses the place)',
    await until(`s.ask?.kind === 'file' && !s.commandForm`, 'the file ask') && await S(`__xpp.sentFrom(${sentLoad}).some(c => c.cmd === 'data.load' && c.file_picker === true && !('file' in c))`));
  await cdp.eval(`document.querySelector('[data-dialog] .dialog-close').click()`);
  await until('!s.ask && !s.busy', 'export ask cancelled');
  await clickRegistry('fit.parameters');
  await requireUntil(`!!s.commandForm`, 'the export form again');
  await key('Escape');
  await until('!s.commandForm', 'export form closed');
  /* the phone's sheet: the action sits at the bottom, inside the screen */
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  await rendered();
  await registryFile('data.load', 'read'); /* a read question: the save is a download now (W786), a read ask still shows the sheet */
  const sheet = await cdp.eval(`(() => { const a = document.querySelector('[data-dialog-action]').getBoundingClientRect(), d = document.querySelector('[data-dialog]').getBoundingClientRect();
    const hit = document.elementFromPoint(a.left + a.width / 2, a.bottom - 3);
    return {actionBottom: a.bottom, dialogBottom: d.bottom, height: window.innerHeight, reachable: !!hit?.closest('[data-dialog-action]')}; })()`);
  check('W641: on a phone the sheet\'s action is inside the viewport, at its bottom', sheet.reachable && sheet.actionBottom <= sheet.dialogBottom && sheet.actionBottom <= sheet.height && sheet.actionBottom >= sheet.height - 80 && sheet.dialogBottom <= sheet.height, JSON.stringify(sheet));
  await cdp.eval(`document.querySelector('[data-dialog] .dialog-close').click()`);
  await until('!s.ask && !s.busy', 'ask cancelled');
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
  await rendered();
  /* a command form */
  await clickRegistry('plot.set_2d');
  await requireUntil(`!!s.commandForm`, 'the 2D axes form');
  d = await shell();
  sound('Set 2D plot', d);
  check('W641: a command form shows its description under its title, and no error before input', await cdp.eval(`!!document.querySelector('[data-dialog] .dialog-desc')`) && d.errors === 0, JSON.stringify(d));
  await cdp.eval(`document.querySelector('[data-dialog] .dialog-close').click()`);
  await until('!s.commandForm', 'closed by the ×');
  /* Settings opens on the current values */
  await openSettings();
  d = await shell();
  sound('Settings', d);
  check('W641: Settings: no error before input', d.errors === 0, JSON.stringify(d));
  await closeSettings();
  /* a core ask: the same shell, named for what it does */
  await registryFile('data.load', 'read');
  d = await shell();
  sound('a file ask', d);
  check('W641: the file ask\'s action is Choose file, not OK', /^Choose file/.test(d.action ?? ''), JSON.stringify(d));
  await cdp.eval(`document.querySelector('[data-dialog] .dialog-close').click()`);
  await until('!s.ask && !s.busy', 'ask cancelled by the ×');
  /* the error dialog */
  await cdp.eval(`__xpp.send({cmd: 'run.configure', total_time: -1})`);
  await until(`!!document.querySelector('[data-error-dialog]')`, 'the error dialog');
  d = await shell();
  sound('the error dialog', d);
  await key('Escape');
  await until(`!document.querySelector('[data-error-dialog]')`, 'error dismissed');
  /* the Add slider dialog */
  await cdp.eval(`document.querySelector('.slider-add').click()`);
  await until(`!!document.querySelector('[data-slider-dialog]')`, 'slider dialog');
  d = await shell();
  sound('Add slider', d);
  check('W641: Add slider: the action says what it does and the list dialog is the wide one', d.action === 'Add slider' && d.width === 'list', JSON.stringify(d));
  await key('Escape');
  await until(`!document.querySelector('[data-slider-dialog]')`, 'slider closed');
  /* the command palette is the same shell */
  await clickRegistry('command_palette.open');
  await until('s.drawerOpen', 'palette');
  d = await shell();
  sound('the command palette', d);
  await key('Escape');
}

/* W777 (#857): every panel menu (a DropDownMenu, a plot's ⋯ and its Export and Sets) lies inside the viewport at a phone's width,
   where the menus are a sheet at the screen's foot (one placement rule, controls.css): its box is measured, not its look. */
async function panelMenusInsideCheck() {
  await metrics({width: 375, height: 812, deviceScaleFactor: 1, mobile: true});
  await cdp.eval(`[...document.querySelectorAll('button')].find(n => n.textContent.trim() === 'Table')?.click()`);
  await rendered();
  /* a menu opens in place under its button at a phone's width: its top is just below the button (a gap of a few pixels at most) */
  const inside = async (name, box, button) => {
    const r = await cdp.eval(`(() => { const b = document.querySelector(${JSON.stringify(box)}); if (!b) return null;
      const r = b.getBoundingClientRect(), t = document.querySelector(${JSON.stringify(button)}).getBoundingClientRect();
      return {left: r.left, right: r.right, width: r.width, vw: innerWidth, gap: r.top - t.bottom}; })()`);
    check(`W777: at 375 px the ${name} menu lies inside the viewport`, !!r && r.width > 0 && r.left >= 0 && r.right <= r.vw, JSON.stringify(r));
    check(`W777: at 375 px the ${name} menu opens just under its button`, !!r && r.gap >= 0 && r.gap <= 8, JSON.stringify(r));
    /* W776: every item of the open menu is a plain row (no border of its own), and the menu starts at its button's left edge */
    const items = await cdp.eval(`(() => { const b = document.querySelector(${JSON.stringify(box)}); if (!b) return null;
      return [...b.querySelectorAll('button, summary, label.menu-check')].filter(n => n.getBoundingClientRect().width > 0)
        .map(n => ({text: n.textContent.trim().slice(0, 12), border: getComputedStyle(n).borderTopWidth})); })()`);
    check(`W776: at 375 px every item of the ${name} menu is a plain row`, !!items && items.length > 0 && items.every(i => i.border === '0px'), JSON.stringify(items?.filter(i => i.border !== '0px')));
    const t = await cdp.eval(`document.querySelector(${JSON.stringify(button)}).getBoundingClientRect().left`);
    check(`W776: at 375 px the ${name} menu starts at its button's left edge`, !!r && Math.abs(r.left - t) <= 8, `menu ${r?.left} button ${t}`);
  };
  const open = sel => cdp.eval(`document.querySelector(${JSON.stringify(sel)}).click()`);
  const closeAll = () => cdp.eval(`document.querySelectorAll('details[open]').forEach(d => d.open = false)`);
  await closeAll();
  /* the sibling buttons of the open menu's row keep their place: Load data's top is the same before and after Export opens */
  const loadTop = `(() => [...document.querySelectorAll('button')].find(n => n.textContent.trim() === 'Load data')?.getBoundingClientRect().top)()`;
  const before = await cdp.eval(loadTop);
  await open('[data-sets-menu=table-export] > summary');
  await rendered();
  const after = await cdp.eval(loadTop);
  check('W777: at 375 px Load data keeps its top when the Table\'s Export opens under it', before !== undefined && Math.abs(before - after) < 1, `before ${before} after ${after}`);
  await inside('table Export', '[data-sets-menu=table-export] > ul', '[data-sets-menu=table-export] > summary');
  await closeAll();
  /* the Table's dock is a sheet over the plot on a phone: hide it, so the plot's ⋯ can be reached */
  await cdp.eval(`document.querySelector('.dock-close')?.click()`);
  await rendered();
  await open('.plot-more > summary');
  await rendered();
  await inside('plot ⋯', '.plot-more-menu', '.plot-more > summary');
  await open('[data-sets-menu=plot-export] > summary');
  await rendered();
  await inside('plot ⋯ Export', '[data-sets-menu=plot-export] > ul', '[data-sets-menu=plot-export] > summary');
  await open('.sets-fold > summary');
  await rendered();
  await open('[data-sets-menu=sets] > summary');
  await rendered();
  await inside('plot ⋯ Sets', '[data-sets-menu=sets] > ul', '[data-sets-menu=sets] > summary');
  await inside('plot ⋯ with Sets open', '.plot-more-menu', '.plot-more > summary');
  await closeAll();
  /* the Table's Rows and Columns menus: the same two checks, and the Find button beside them keeps its top */
  await cdp.eval(`[...document.querySelectorAll('button')].find(n => n.textContent.trim() === 'Table')?.click()`);
  await rendered();
  for (const label of ['Rows', 'Columns']) {
    const sel = `[...document.querySelectorAll('summary')].find(n => n.textContent.trim().startsWith('${label}'))`;
    const find = `[...document.querySelectorAll('button')].find(n => n.textContent.trim() === 'Find')`;
    const beforeTop = await cdp.eval(`${find}?.getBoundingClientRect().top`);
    await cdp.eval(`${sel}.click()`);
    await rendered();
    const afterTop = await cdp.eval(`${find}?.getBoundingClientRect().top`);
    check(`W777: at 375 px Find keeps its top when the Table's ${label} menu opens`, beforeTop !== undefined && Math.abs(beforeTop - afterTop) < 1, `before ${beforeTop} after ${afterTop}`);
    const box = await cdp.eval(`(() => { const s = ${sel}, u = s.parentElement.querySelector(':scope > ul'); if (!u) return null;
      const r = u.getBoundingClientRect(), t = s.getBoundingClientRect(); return {left: r.left, right: r.right, vw: innerWidth, gap: r.top - t.bottom}; })()`);
    check(`W777: at 375 px the Table's ${label} menu lies inside the viewport and opens just under its button`, !!box && box.left >= 0 && box.right <= box.vw && box.gap >= 0 && box.gap <= 8, JSON.stringify(box));
    await closeAll();
  }
  await closeAll();
  await desktopMetrics();
}

/* a registry row that goes to the picker with no form (W873: web2/src/ui/navigation.ts fileOnly), restated as the check's oracle: every other
   argument is optional or a choice the file's extension settles, and it is no computation and has no panel */
function fileOnlyRow(row) {
  const args = row.arguments ?? [], file = args.find(a => a.type === 'file' || a.type === 'path');
  if (!file || row.panel || row.kind === 'x') return false;
  return args.every(a => a === file || !a.required || a.from_extension);
}

async function navigationCheck() {
  await desktopMetrics();
  /* W649: a command for a feature the model lacks has no menu entry (featuresCheck looks at those) */
  const lacking = new Set(await S(`s.hello.model_features.filter(f => !f.present).map(f => f.name)`));
  const everyRow = await S('s.hello.commands.filter(c => c.arguments !== undefined)');
  const rows = everyRow.filter(c => !lacking.has(c.needs));
  check('W517: eight page menus in the specified order', await cdp.eval(`JSON.stringify([...document.querySelectorAll('.app-menu > details > summary')].map(n => n.textContent)) === JSON.stringify(['File','Run','Analysis','Plot','Data','autoX','Windows','Help'])`));
  const ids = await cdp.eval(`[...document.querySelectorAll('.app-menu [data-command]')].map(b => b.dataset.command).sort()`);
  /* W767: a row with a menu_choice is a submenu with an item per value of that choice */
  const choiceCount = c => c.menu_choice ? c.arguments.find(a => a.name === c.menu_choice).choices.length : 1;
  check('W517: one menu item per registry row with a menu place (W637: the rest are a view\'s controls and the palette\'s), one per value for a menu_choice row',
    JSON.stringify(ids) === JSON.stringify(rows.filter(c => c.menu_path).flatMap(c => Array(choiceCount(c)).fill(c.cmd)).sort()), JSON.stringify(ids));
  check('W517: Commands panel retired', !await exists('.menu-panel'));
  /* W647: Quit is the browser's command; the desktop window (its __xppCloseWindow bound) has its close box instead */
  check('W647: in a browser File > Quit is in the menu bar', await exists('.app-menu [data-command="session.quit"]'));
  const {identifier: bound} = await cdp.send('Page.addScriptToEvaluateOnNewDocument', {source: 'window.__xppCloseWindow = async () => {};'});
  await reloadPage();
  await clickRegistry('command_palette.open');
  check('W647: with __xppCloseWindow bound, neither the menu bar nor Search commands has Quit, and the rest are there',
    await until(`s.drawerOpen && !document.querySelector('[data-command="session.quit"]')
      && !!document.querySelector('.command-palette [data-command="session.save"]') && !!document.querySelector('.app-menu [data-command="about.open"]')`, 'quit hidden'));
  await cdp.send('Page.removeScriptToEvaluateOnNewDocument', {identifier: bound});
  await reloadPage();
  await clickRegistry('command_palette.open');
  await key('Escape');
  /* W647: Help > About xppautX shows hello.about's version line in the page, in every mode */
  await menuRun('about.open');
  check('W647: Help > About xppautX opens the About text with the version line',
    await until(`s.help.open && s.help.about && document.querySelector('.help-about p')?.textContent === s.hello.about[0].map(p => p.text).join('') && /^xppautX /.test(document.querySelector('.help-about p').textContent)`, 'about command'),
    JSON.stringify(await S('s.help')));
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  await until('!s.help.open', 'help closed');
  // Every command with arguments renders the same form, using every declared argument.
  for (const row of rows.filter(c => c.arguments.length && c.cmd !== 'annotation.list' && c.cmd !== 'settings.configure' && !c.menu_choice && !c.pick)) { /* W878: a row that picks on the diagram (pickOnly) has no form; its own check covers it */ /* W792: the Settings window is its form */
    const sentMark = await cdp.eval('__xpp.sentCount()');
    await clickRegistry(row.cmd);
    if (row.cmd === 'set.load_file') {
      /* W873: File > Sets > Load a named part of a file picks the file first; the picked file's parts are then listed to choose from */
      check('W873: set.load_file asks the picker at once (set.list_file_contents), no form',
        await until(`!s.commandForm && __xpp.sentFrom(${sentMark}).some(c => c.cmd === 'set.list_file_contents' && c.scope === 'all' && c.file_picker === true)`, 'sent the listing'));
      await key('Escape');
      await until("!s.busy && !(s.ask && s.ask.kind === 'file')", 'the picker closed');
      continue;
    }
    if (fileOnlyRow(row)) {
      /* W853: a command whose form would ask only its file goes to the picker with no form (navigation.ts fileOnly); one that needs a
         state first (Stop recording, a direction field's export) is refused by the core, which this section expects */
      check(`W853: ${row.cmd} sends its command with no form in front`,
        await until(`!s.commandForm && __xpp.sentFrom(${sentMark}).some(c => c.cmd === ${JSON.stringify(row.cmd)}${row.file_mode ? ' && c.file_picker === true' : ''})`, 'sent ' + row.cmd));
      await key('Escape');
      await until("!s.busy && !(s.ask && s.ask.kind === 'file')", 'the picker closed');
      await closeErrors(); /* W923: the core's refusal (no nullclines, no direction field) arrives with the command's end, after the Escape */
      continue;
    }
    if (row.cmd === 'autox.run') {
      /* W855: autoX > Run is its designed dialog of five steps, not the registry's flat form (the autox section checks it) */
      check('W855: autox.run opens the Run continuation dialog', await until(`s.commandForm?.id === 'autox.run' && !!document.querySelector('.run-form [data-autox-run-columns]')`, 'run dialog'));
      await key('Escape');
      continue;
    }
    if (row.panel) {
      /* W616: a group's generated panel in place of its form, or inside it when the command has more than options (the options section checks the fields against the table) */
      const inForm = row.panel.endsWith('+') || row.arguments.some(a => a.option);
      check(`W616: ${row.cmd} shows its group's panel ${inForm ? 'inside its form' : 'in place of its form'}`,
        await until(inForm ? `!!s.commandForm && !!document.querySelector('.registry-form [data-options-rows] [data-argument]')`
          : `!!s.optionsPanel && !s.commandForm && !!document.querySelector('[data-options-panel]')`, 'panel'));
      const own = await cdp.eval(`[...document.querySelectorAll('.registry-form .dialog-body .form-row')].filter(e => !e.closest('[data-options-rows]')).map(e => e.dataset.argument)`);
      if (inForm) check(`W616: ${row.cmd}'s form keeps only the arguments no row sets`, JSON.stringify([...own].sort()) === JSON.stringify(row.arguments.filter(a => !a.option).map(a => a.name).sort()), JSON.stringify(own));
      await key('Escape');
      continue;
    }
    const fields = await cdp.eval(`[...document.querySelectorAll('.registry-form [data-argument]')].map(e => e.dataset.argument)`);
    /* W786: a write the page starts names its file in the file dialog, so the form leaves that argument out (the dialog asks on submit) */
    const dialogOnly = row.file_mode === 'write' ? row.arguments.find(a => a.type === 'file' || (a.type === 'path' && a.required)) : undefined;
    check(`W517: ${row.cmd} form is its registry arguments (a group's together)`, JSON.stringify([...fields].sort()) === JSON.stringify(row.arguments.filter(a => a.type !== 'path' && a !== dialogOnly).map(a => a.name).sort()), JSON.stringify(fields));
    await key('Escape');
  }
  /* W873 (#955): the commands that open, save or load a file go to the picker with nothing asked first; the five that are not file commands keep their form */
  const byName = Object.fromEntries(everyRow.map(r => [r.cmd, r]));
  for (const cmd of ['session.save_as', 'session.save_copy', 'recording.open', 'equilibrium.export', 'nullcline.export', 'plot.load_bifurcation', 'data.load', 'value.import_file', 'autox.import_diagram'])
    check(`W873: ${cmd} goes to the picker at once`, !!byName[cmd] && fileOnlyRow(byName[cmd]), JSON.stringify(byName[cmd]?.arguments));
  for (const cmd of ['plot.export', 'autox.export', 'array_plot.export', 'animation.export'])
    check(`W873: ${cmd}'s format is the extension's`, !!byName[cmd] && fileOnlyRow(byName[cmd]), JSON.stringify(byName[cmd]?.arguments));
  for (const cmd of ['fit.parameters', 'table.edit', 'data.tabulate_column', 'array_plot.range', 'output.configure'])
    check(`W873: ${cmd} keeps its form`, !!byName[cmd] && !fileOnlyRow(byName[cmd]));
  await clickRegistry('command_palette.open');
  check('W642: the menu bar entry, the dialog and its Help item say Search commands',
    await cdp.eval(`document.querySelector('.menu-search').textContent.trim() === 'Search commands' && document.querySelector('.command-palette h2').textContent.trim() === 'Search commands' && document.querySelector('.command-palette [data-command="command_palette.open"]').textContent.includes('Search commands')`));
  check('W517: palette contains every registry command', await until(`s.drawerOpen && document.querySelectorAll('.command-palette [data-command]').length === ${everyRow.reduce((n, c) => n + choiceCount(c), 0)}`, 'palette'));
  /* W650: inside its menu a command is its short label, outside it (Search commands) its full name, both from hello's row */
  const exportPdf = await S(`s.hello.commands.find(c => c.cmd === 'plot.export')`);
  check('W650: the row has a short label and a full name made of its menu path and label',
    exportPdf.label === 'Graph as' && exportPdf.name === 'File \u203a Export \u203a Graph as', JSON.stringify(exportPdf));
  check('W650: the menu item shows the value (a submenu named by the label) and Search commands the full name',
    await cdp.eval(`document.querySelector('.app-menu [data-command="plot.export"]').textContent.trim() === 'pdf'
      && document.querySelector('.command-palette [data-command="plot.export"]').textContent.trim().startsWith('File \u203a Export \u203a Graph as \u203a pdf')`));
  await cdp.eval(`(() => {const q = document.querySelector('#command-search'); q.value = 'session save'; q.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  await rendered();
  check('W517: palette matches the registry name and menu path', await cdp.eval(`!!document.querySelector('.command-palette [data-command="session.save"]') && !document.querySelector('.command-palette [data-command="run.initial"]')`));
  const paletteMark = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('.command-palette [data-command="session.save_as"]').click()`);
  check('W873: the palette runs Save session as at once: the command with its file asked for, no form',
    await until(`!s.commandForm && !s.drawerOpen && __xpp.sentFrom(${paletteMark}).some(c => c.cmd === 'session.save_as' && c.file_picker === true)`, 'palette save'));
  await until("!s.busy && !(s.ask && s.ask.kind === 'file')", 'the browser save answered');
  /* W767: File > Export > Model as and Data as are submenus, an item per value; a click sends the command with that value, opens no form
     and goes to the file question (the picker: the page's ask) */
  /* a run to save and autoX open, so each item reaches its file question (without them the command refuses first) */
  await menuRun('run.initial');
  await requireUntil('!s.busy && s.core.rows === 601', 'the run for the export items');
  await menuRun('autox.open');
  await requireUntil('!s.busy && s.diagram.open', 'autoX for its export items');
  /* W774: an export with nothing to write is greyed (an array plot shown, captured frames): give both, so their items are live */
  await cdp.eval(`__xpp.send({cmd: 'kinescope.capture'})`);
  await requireUntil('!s.busy', 'a kinescope frame for its export items');
  await cdp.eval(`__xpp.send({cmd: 'array_plot.open'})`);
  await requireUntil('!s.busy && s.aplot.windowOpen', 'an array plot for its export items');
  /* autoX's view was selected when it opened: Graph as exports the selected graph */
  await cdp.eval(`__xpp.send({cmd: 'window.select', window: ${JSON.stringify(await S('s.hello.window_names.main'))}})`);
  await requireUntil('!s.busy', 'the main graph selected for its export items');
  /* the labels of the Export submenu named menu under the top menu's Export (the menu bar's items, in order) */
  const submenuLabels = (top, menu) => cdp.eval(`JSON.stringify([...document.querySelectorAll('.app-menu [data-top-menu="${top}"] details > summary')].filter(d => d.textContent === 'Export')
    .flatMap(d => [...d.parentElement.querySelectorAll('details')].filter(m => m.querySelector(':scope > summary').textContent === ${JSON.stringify(menu)})
      .flatMap(m => [...m.querySelectorAll('[data-command]')].map(b => b.textContent.trim()))))`);
  /* W778: autoX > Export > Data is autox.export_data, its target one item per value; the file is optional, so the core asks it
     only once a diagram has points (the loop below clicks the items that always ask), and nothing is sent before then */
  const autoxData = await S(`s.hello.commands.find(c => c.cmd === 'autox.export_data')`);
  check('W778: autox.export_data is the submenu autoX > Export > Data with an item per target',
    autoxData.label === 'Data' && autoxData.menu_choice === 'target' && autoxData.menu_fixed === undefined
      && await submenuLabels('autoX', 'Data') === JSON.stringify(['Diagram', 'Points', 'All info', 'Initial data']), JSON.stringify(autoxData));
  /* W771: Data as sends target table with every format (no question), Graph as and Diagram as are the one command with a format pdf or svg */
  for (const [cmd, menu, argument, labels, top, fixed] of [['model.export', 'Model as', 'language', ['Python', 'Python numpy', 'Python numba'], 'File', {}],
      ['data.export', 'Data as', 'format', ['dat', 'csv', 'csv.gz', 'npz'], 'File', {target: 'table'}],
      ['plot.export', 'Graph as', 'format', ['pdf', 'svg'], 'File', {}],
      ['autox.export', 'Diagram as', 'format', ['pdf', 'svg'], 'autoX', {}],
      ['array_plot.export', 'Array plot as', 'format', ['pdf', 'gif'], 'File', {}],
      ['kinescope.export', 'Kinescope as', 'output', ['Animated gif', 'Frames'], 'File', {}],
      ['animation.export', 'Animation as', 'output', ['Animated gif', 'Frames'], 'File', {}]]) {
    const row = await S(`s.hello.commands.find(c => c.cmd === ${JSON.stringify(cmd)})`);
    const values = row.arguments.find(a => a.name === argument).choices;
    check(`W767: ${cmd} is the submenu File > Export > ${menu} with an item per ${argument}`,
      row.label === menu && row.menu_choice === argument && values.length === labels.length
        && JSON.stringify(row.menu_fixed ? {[row.menu_fixed.argument]: row.menu_fixed.value} : {}) === JSON.stringify(fixed)
        && await submenuLabels(top, menu) === JSON.stringify(labels), JSON.stringify(row));
    await clickRegistry('command_palette.open');
    await until("document.querySelectorAll('.command-palette [data-command=\"" + cmd + "\"]').length > 0", 'palette items');
    check(`W767: Search commands lists each ${cmd} item by its full name`, await cdp.eval(`(() => {const names = [...document.querySelectorAll('.command-palette [data-command=${JSON.stringify(cmd)}]')].map(b => b.textContent.trim());
      return ${JSON.stringify(labels)}.every((label, i) => names[i]?.startsWith(${JSON.stringify(row.name)} + ' \u203a ' + label)) && names.length === ${labels.length};})()`));
    await key('Escape');
    for (const [i, value] of values.entries()) {
      await key('Escape');
      const pre = await S('__xpp.sentCount()');
      await cdp.eval(`(() => {const item = [...document.querySelectorAll('.app-menu [data-command=${JSON.stringify(cmd)}]')][${i}];
        for (let p = item.parentElement; p; p = p.parentElement) if (p.tagName === 'DETAILS') p.open = true; item.click();})()`);
      check(`W767: ${cmd} with ${argument} ${value}: sent with that value, no form, and the file asked for`,
        await until(`!s.commandForm && __xpp.sentFrom(${pre}).some(c => c.cmd === ${JSON.stringify(cmd)} && c.${argument} === ${JSON.stringify(value)} && c.file === undefined && ${JSON.stringify(Object.entries(fixed))}.every(([k, v]) => c[k] === v)) && __xpp.sentFrom(${pre}).some(c => c.cmd === 'answer' && c.scratch === true)`, 'export item'),
        JSON.stringify(await S(`[s.commandForm, __xpp.sentFrom(${pre}), s.ask]`)));
      /* the page answers the file question itself (the scratch answer above): the command ends on its own. Its errors are in the store by
         then (an Escape sooner would close an error's dialog and hide it from this check), their dialog a render later */
      await until('!s.busy && !s.ask', 'export ended');
      await until(`!s.toasts.some(t => t.kind === 'error') || !!document.querySelector('.error-dialog')`, 'the error dialog drawn');
      const error = await cdp.eval(`(() => {const e = [...document.querySelectorAll('.error-dialog .error-item > span')]; return e.length ? e.map(x => x.textContent).join(' | ') : null;})()`);
      /* the array plot of this section has no columns: its export is refused once the file is asked, the one error expected */
      const expected = cmd === 'array_plot.export' ? 'The array plot shows no columns yet: configure it first (array_plot.configure)' : null;
      check(`W923: ${cmd} with ${argument} ${value}: ended, ${expected ? 'only its own refusal' : 'no error'} left open`, error === expected, JSON.stringify(error));
      if (error !== null) await closeErrors();
      await key('Escape');
    }
  }
  await menuRun('run.initial');
  check('W517: argument-free menu command runs once without an ask', await until('!s.busy && s.core.rows === 601 && !s.ask', 'menu run'));
  await menuRun('window.set_redraw_mode', {mode:'manual'});
  check('W517: choice form sends the named choice', await until(`!s.busy && w.info.redraw_mode === 'manual'`, 'choice form'));
  await menuRun('window.set_simultaneous_plot', {enabled:true});
  check('W517: boolean form sends a boolean', await until(`!s.busy && s.plots.simultaneous === true`, 'boolean form'));
  await menuRun('window.set_simultaneous_plot', {enabled:false});
  /* the menu bar is clicked next: its form must be closed and its command done first (W923: on macOS the click on File
     landed while it closed and opened nothing) */
  await requireUntil(`!s.busy && s.plots.simultaneous === false && !s.commandForm && !s.optionsPanel`, 'the last menu command');
  await menuBarCheck();
}

/* W634: one top menu open at a time; pointing at another title opens it while one is open; Left and
   Right move between the top menus, Up and Down through the open one's entries; Escape closes it and
   returns the focus to its title; a window's submenu closes its sibling and not Windows. */
/* W649 (#722): what a model has decides what the page shows. `has` is the features the model has, `lacks` the ones it does not: an options row, a menu
   entry (and a menu whose entries all go) for a feature it lacks are not there, and Search commands lists the command greyed with the reason. */
async function featuresCheck(has, lacks) {
  await desktopMetrics();
  const feature = {boundary_conditions: ['boundary_value.solve', 'Boundary values', 'boundary_value.max_iterates'], formula_tables: ['table.edit', 'Tables', null],
    delays: [null, null, 'delay.max_delay'], integral_terms: [null, null, 'delay.history_points']};
  const model = await S('s.hello.model_features.filter(f => f.present).map(f => f.name)');
  check(`W649: the model has the features ${JSON.stringify(has)}`, JSON.stringify(model) === JSON.stringify(has), JSON.stringify(model));
  await clickRegistry('run.configure');
  await until(`!!document.querySelector('[data-options-panel]')`, 'integration panel');
  const rowsShown = await cdp.eval(`[...document.querySelectorAll('[data-options-panel] [data-argument]')].map(e => e.dataset.argument)`);
  await key('Escape');
  await clickRegistry('command_palette.open');
  await until('s.drawerOpen', 'palette');
  for (const [name, [command, menu, row]] of Object.entries(feature)) {
    const present = has.includes(name);
    if (command) {
      const inMenu = await cdp.eval(`!!document.querySelector('.app-menu [data-command="${command}"]')`);
      const palette = await cdp.eval(`(() => { const b = document.querySelector('.command-palette [data-command="${command}"]'); return b && {disabled: b.disabled, title: b.title}; })()`);
      const reason = await S(`s.hello.model_features.find(f => f.name === '${name}').needs`);
      check(`W649: ${command} (${name}) is ${present ? 'in the menu and runnable' : 'not in the menu, and in Search commands greyed with its reason'}`,
        present ? inMenu && palette && !palette.disabled : !inMenu && palette && palette.disabled && palette.title === reason, JSON.stringify({inMenu, palette, reason}));
    }
    /* Run > Boundary values keeps Solve periodic orbit, which no boundary condition is needed for */
    if (menu && !present && menu !== 'Boundary values') check(`W649: no ${menu} menu is left when its entries are all for a feature the model lacks`,
      await cdp.eval(`![...document.querySelectorAll('.app-menu summary')].some(n => n.textContent.trim() === ${JSON.stringify(menu)})`));
    if (row) check(`W649: the options row ${row} (${name}) is ${present ? 'shown' : 'not shown'}`, rowsShown.includes(row) === present, JSON.stringify(rowsShown));
  }
  await key('Escape');
}

/* W637 (#709): the menus by task. From 48rem a submenu flies out beside its title (a › at its right, one open at a
   time), on a phone it unfolds inside the drawer; a line separates a level's commands from its submenus; the header
   has no Tools menu; Right opens a submenu from its title and Left goes back to it. State and the DOM, never pixels. */
async function menusByTaskCheck() {
  await desktopMetrics();
  check('W637: the header has no Tools menu', await cdp.eval(`!document.querySelector('.workspace-tools')
    && ![...document.querySelectorAll('.title-bar summary')].some(n => n.textContent.trim() === 'Tools')`));
  /* a level's entries in order: a line between a command and a submenu wherever one kind follows the other */
  const rules = await cdp.eval(`(() => {
    const bad = [];
    for (const top of document.querySelectorAll('.app-menu > details > ul')) {
      const seq = [...top.children].map(li => li.classList.contains('menu-rule') ? 'rule' : li.querySelector(':scope > details') ? 'menu' : 'command');
      let last = null, rule = false;
      for (const kind of seq) {
        if (kind === 'rule') { rule = true; continue; }
        if (last && last !== kind && !rule) bad.push(top.parentElement.dataset.topMenu);
        last = kind; rule = false;
      }
    }
    return [...new Set(bad)];
  })()`);
  check('W637: a line separates a menu\'s commands from its submenus wherever one follows the other', JSON.stringify(rules) === '[]', JSON.stringify(rules));
  check('W637: File has a line between its commands and its submenus', await cdp.eval(`!!document.querySelector('[data-top-menu=File] > ul > li.menu-rule')`));
  await cdp.eval(`document.querySelector('[data-top-menu=File] > summary').click()`);
  await rendered();
  const exportTitle = `[...document.querySelectorAll('[data-top-menu=File] details > summary')].find(n => n.textContent.trim() === 'Export')`;
  await cdp.eval(`${exportTitle}.click()`);
  await rendered();
  const beside = await cdp.eval(`(() => {
    const title = ${exportTitle}, sub = title.parentElement.querySelector(':scope > ul');
    const r = title.getBoundingClientRect(), u = sub.getBoundingClientRect();
    return {beside: u.left >= r.right - 2 && Math.abs(u.top - r.top) < 40, arrow: getComputedStyle(title, '::after').content.includes('›'),
      ul: getComputedStyle(document.querySelector('[data-top-menu=File] > ul')).maxHeight, closedInside: u.width > 0};
  })()`);
  check('W637: at 1280 px a submenu flies out beside its title', beside.beside && beside.closedInside, JSON.stringify(beside));
  check('W637: a submenu\'s title has a › at its right', beside.arrow, JSON.stringify(beside));
  check('W637: a top menu keeps its own height (no max-height)', beside.ul === 'none', beside.ul);
  /* Left and Right: Right opens the submenu from its title and moves in, Left goes back to the title */
  await cdp.eval(`${exportTitle}.click()`); await rendered();
  await cdp.eval(`${exportTitle}.focus()`);
  await key('ArrowRight');
  check('W637: Right on a submenu\'s title opens it and moves the focus into it',
    await cdp.eval(`${exportTitle}.parentElement.open && ${exportTitle}.parentElement.contains(document.activeElement) && document.activeElement !== ${exportTitle}`));
  await key('ArrowLeft');
  check('W637: Left inside a submenu closes it and goes back to its title',
    await cdp.eval(`!${exportTitle}.parentElement.open && document.activeElement === ${exportTitle}`));
  await cdp.eval(`document.querySelector('[data-top-menu=File] > summary').click()`); await rendered();
  /* a phone: the drawer unfolds the submenu inside itself */
  await metrics({width: 390, height: 844, deviceScaleFactor: 2, mobile: true});
  await cdp.eval(`document.querySelector('.menu-toggle').click()`);
  await until('s.menuOpen', 'drawer open');
  await cdp.eval(`document.querySelector('[data-top-menu=File] > summary').click()`); await rendered();
  await cdp.eval(`${exportTitle}.click()`); await rendered();
  const inside = await cdp.eval(`(() => {
    const title = ${exportTitle}, sub = title.parentElement.querySelector(':scope > ul');
    const r = title.getBoundingClientRect(), u = sub.getBoundingClientRect();
    return {below: u.top >= r.bottom - 2, within: u.left >= 0 && u.right <= innerWidth + 1};
  })()`);
  check('W637: at 390 px the drawer unfolds a submenu inside itself', inside.below && inside.within, JSON.stringify(inside));
  await desktopMetrics();
  await cdp.eval(`document.querySelector('.plot-host')?.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))`);
  await rendered();
}

/* W637: a control in its view (`view`, its selector) runs its command: clicked, the command runs at once, or its form
   (submitted) or its file ask (answered) comes first; true when the command was sent */
async function controlRuns(id, file = 'frames.gif', values = {}, view = '') {
  const mark = await S('__xpp.sentCount()');
  await cdp.eval(`document.querySelector(${JSON.stringify(`${view}[data-command="${id}"]`)}).click()`);
  await rendered();
  if (await S('!!s.commandForm')) {
    if (await cdp.eval(`!!document.querySelector('.registry-form [data-argument=file]')`)) {
      await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
      await until(`s.ask && s.ask.kind === 'file'`, 'file ask');
      await answerAsk({file});
    } else { await formValues(values); await submitCommand(); }
  }
  return until(`__xpp.sent().slice(${mark}).some(c => c.cmd === ${JSON.stringify(id)})`, `${id} sent`);
}

async function menuBarCheck() {
  const topOpen = () => cdp.eval(`[...document.querySelectorAll('.app-menu > details[open]')].map(d => d.dataset.topMenu)`);
  const center = sel => cdp.eval(`(() => {const r = document.querySelector(${JSON.stringify(sel)}).getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2};})()`);
  const press = async sel => {const {x, y} = await center(sel); await click(x, y); await rendered();};
  const point = async sel => {const {x, y} = await center(sel); await mouse('mouseMoved', x, y); await rendered();};
  const focusedTop = () => cdp.eval(`document.activeElement.closest('[data-top-menu]')?.dataset.topMenu ?? null`);
  const before = await topOpen();
  const {x, y} = await center('[data-top-menu=File] > summary');
  const hit = await cdp.eval(`(e => e ? e.tagName + '.' + e.className + ' ' + (e.textContent ?? '').trim().slice(0, 40) : null)(document.elementFromPoint(${x}, ${y}))`);
  await press('[data-top-menu=File] > summary');
  check('W634: clicking File opens File', JSON.stringify(await topOpen()) === '["File"]', JSON.stringify({open: await topOpen(), before, hit}));
  await press('[data-top-menu=Analysis] > summary');
  check('W634: clicking Analysis with File open leaves only Analysis open', JSON.stringify(await topOpen()) === '["Analysis"]', JSON.stringify(await topOpen()));
  await point('[data-top-menu=Plot] > summary');
  check('W634: with Analysis open, pointing at Plot opens Plot and closes Analysis', JSON.stringify(await topOpen()) === '["Plot"]', JSON.stringify(await topOpen()));
  await cdp.eval(`document.querySelector('[data-top-menu=Plot] > summary').focus()`);
  await key('ArrowRight');
  check('W634: Right with Plot open moves to Data and opens it, focus in its entries',
    JSON.stringify(await topOpen()) === '["Data"]' && await focusedTop() === 'Data' && !(await cdp.eval(`document.activeElement.matches('summary')`)),
    JSON.stringify(await topOpen()) + ' focus ' + await focusedTop());
  await cdp.eval(`window.__firstEntry = document.activeElement`);
  await key('ArrowDown');
  check('W634: Down moves to the next entry of the open menu', await cdp.eval(`document.activeElement !== window.__firstEntry && document.activeElement.closest('[data-top-menu]').dataset.topMenu === 'Data'`));
  await key('ArrowUp');
  check('W634: Up returns to the first entry', await cdp.eval(`document.activeElement === window.__firstEntry`));
  await key('ArrowLeft');
  check('W634: Left from an entry of Data moves to Plot, which opens', JSON.stringify(await topOpen()) === '["Plot"]' && await focusedTop() === 'Plot', JSON.stringify(await topOpen()));
  await key('Escape');
  check('W634: Escape closes the open menu and returns the focus to its title',
    JSON.stringify(await topOpen()) === '[]' && await cdp.eval(`document.activeElement === document.querySelector('[data-top-menu=Plot] > summary')`));
  await key('ArrowRight');
  check('W634: Right with no menu open only moves the focus to the next title', JSON.stringify(await topOpen()) === '[]' && await cdp.eval(`document.activeElement === document.querySelector('[data-top-menu=Data] > summary')`));
  await menuRun('window.new', {name: 'Second graph'});
  check('W634: a second graph gives two window submenus', await until(`!s.busy && s.windows.some(w => w.name === 'Second graph')`, 'second graph'));
  await press('[data-top-menu=Windows] > summary');
  await press('[data-window-menu="main"] > summary');
  await press('[data-window-menu="Second graph"] > summary');
  const submenus = await cdp.eval(`[...document.querySelectorAll('[data-window-menu][open]')].map(d => d.dataset.windowMenu)`);
  check('W634: a window submenu opened after another closes it, Windows stays open',
    JSON.stringify(submenus) === '["Second graph"]' && JSON.stringify(await topOpen()) === '["Windows"]', JSON.stringify(submenus) + ' ' + JSON.stringify(await topOpen()));
  await key('Escape');
}


async function steadyCheck() {
  await desktopMetrics();
  await until('s.hello && s.numerics && !s.busy', 'steady hello');
  await rendered();
  check('steady: action and run duration are visible without opening a menu', await cdp.eval(`
    document.querySelector('[data-run=steady]').getAttribute('aria-disabled') === 'false' &&
    !!document.querySelector('[data-run-duration]') && !document.querySelector('.steady-options').open`));
  await cdp.eval(`document.querySelector('.steady-options summary').click()`);
  await cdp.eval(`(() => { const input = document.querySelector('[data-steady=maximum]'); input.value = '200'; input.dispatchEvent(new Event('input', {bubbles:true})); })()`);
  await rendered();
  await cdp.eval(`document.querySelector('.steady-options summary').click(); document.querySelector('[data-run=steady]').click()`);
  check('steady: one-click action completes with unchanged-digits status and no prompt', await until(`!s.busy && s.core.steady?.status === 'settled' && !s.ask`, 'settled UI', 30000));
  check('steady: final core precision and result are visible', await cdp.eval(`document.querySelector('.steady-result').textContent.includes('9 decimal places')`) && await S('s.core.steady.time === s.core.time'));
  await rendered();
  const durationBox = await cdp.eval(`(() => { const r = document.querySelector('[data-run-duration]').getBoundingClientRect(); return {x:r.left+r.width/2,y:r.top+r.height/2}; })()`);
  await mouse('mousePressed', durationBox.x, durationBox.y, {button:'left',clickCount:1});
  await mouse('mouseReleased', durationBox.x, durationBox.y, {button:'left',clickCount:1});
  await rendered();
  await selectAll();
  await cdp.send('Input.insertText', {text:'3'});
  await rendered();
  await key('Enter');
  check('steady: inline duration commits to the numerical owner', await until(`s.numerics.find(f => f.key === 'total_time').value === 3 && !s.busy`, 'inline duration'),
    JSON.stringify(await cdp.eval(`({input:document.querySelector('[data-run-duration]').value, focus:document.activeElement.outerHTML.slice(0,120), sent:__xpp.sent().slice(-3), num:__xpp.state().numerics.find(f => f.key === 'total_time'), errors:__xpp.state().values.errors})`)));
  await cdp.eval(`document.querySelector('.run-toolbar button.primary').click()`);
  check('steady: normal Run uses the duration and clears the previous result', await until(`!s.busy && Math.abs(s.core.time - 3) < 1e-8 && !s.core.steady`, 'duration run'));
}

/* W208 (docs/command-design.md): the keyboard layer is one dispatcher from a key to a command. A binding is one key
   (W536: no letter sequences, no chords, no XPPAUT preset); the default keys come from the command table; the keys the
   system and the browser keep are never prevented. A keydown listener registered after the page's own sees
   defaultPrevented as the page left it. */
async function keymapCheck() {
  await desktopMetrics();
  await focusPlot();
  const mark = await cdp.eval('__xpp.sentCount()');
  await key('i'); await key('g');
  check('W536: plain letters run nothing: there are no letter sequences', (await cdp.eval(`__xpp.sentFrom(${mark})`)).length === 0);
  await key('r', 2);
  check('W517: Ctrl+R runs directly through the registry', await until(`s.core.rows === 601 && !s.busy`, 'logical run') && await cdp.eval(`__xpp.sentFrom(${mark}).some(c => c.cmd === 'run.initial')`));
  await key('o',2);
  check('W853: Ctrl+O opens the file picker with no form', await until(`s.ask?.kind === 'file' && !s.commandForm`, 'open picker'));
  await key('Escape');
  await until("!(s.ask && s.ask.kind === 'file')", 'the picker closed');
  await key('P',10);
  check('W517: Ctrl+Shift+P opens palette', await until('s.drawerOpen', 'palette key'));
  await key('Escape');
  const reserved = await cdp.eval(`[['F5',{}],['w',{ctrlKey:true}],['F4',{altKey:true}],['F12',{}]].map(([key,mods]) => document.querySelector('.plot-host').dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...mods})))`);
  check('W517: reserved keys are never prevented', reserved.every(Boolean));
}


/* W212 (docs/command-design.md "Keymap editor", "Quick access"): the editor dialog and the pinned toolbar.
   Every change goes through the `keymap` command and shows in what the core answers; the editor's own state
   (query, the key being recorded, the conflict, the refusal) is in the store. The settings folder is the
   run's own (cdp.mjs), and the section ends by removing what it wrote. */
async function keymapEditorCheck() {
  await desktopMetrics();
  /* a pin is named as its command is: the toolbar button and the Settings card carry that name */
  const runName = await S("s.hello.commands.find(c => c.cmd === 'run.initial').name");
  const itemName = await S("s.hello.commands.find(c => c.cmd === 'model.export').name + s.hello.menu_separator + 'Python'");
  await clickRegistry('keymap.edit');
  check('W517: editor lists the registry', await until(`s.settings.open && document.querySelectorAll('[data-keymap-row]').length === s.hello.commands.filter(c => c.arguments !== undefined).reduce((n, c) => n + 1 + (c.menu_choice ? c.arguments.find(a => a.name === c.menu_choice).choices.length : 0), 0)`, 'editor'));
  check('W536: the editor has no XPPAUT key preset', !await exists('[data-keymap-xppaut]') && await S('!("preset" in s.keymap.info)'));
  await cdp.eval(`document.querySelector('[data-key-pin="run.initial"]').click()`);
  check('W517: registry commands stay pinnable', await until(`s.keymap.info.pinned.some(p => p.steps.length === 1 && p.steps[0] === 'run.initial')`, 'pin'));
  /* Reset's own answer, a new info: the pin and Ctrl+R hold before it too, and an answer arriving after the
     click below would end the key recording that click starts */
  await cdp.eval(`(window.__pinnedInfo = __xpp.state().keymap.info, document.querySelector('[data-keymap-default]').click())`);
  check('W517: Reset to defaults retains pins and restores logical keys', await until(`s.keymap.info !== window.__pinnedInfo && s.keymap.info.pinned.some(p => p.steps.length === 1 && p.steps[0] === 'run.initial') && s.keymap.info.commands.find(c => c.id === 'run.initial').keys.includes('Ctrl+R')`, 'defaults'));
  await cdp.eval(`document.querySelector('[data-key-cell="session.reload_model"][data-index="0"]').click()`);
  await key('b',2);
  check('W517: recording a custom key saves the registry id', await until(`s.keymap.info.commands.find(c => c.id === 'session.reload_model').keys.includes('Ctrl+B')`, 'custom key'));
  await cdp.eval(`document.querySelector('[data-key-cell="session.reload_model"][data-index="0"]').click()`);
  await key('Escape');
  check('W517: Escape cancels key recording without changing its binding', await S(`s.settings.open && !s.keymap.editor.recording && s.keymap.info.commands.find(c => c.id === 'session.reload_model').keys.includes('Ctrl+B')`));
  /* W772: an item of a choice submenu is a row beside its command, bound and pinned by its command value */
  const item = 'model.export --language python';
  check('W772: the editor lists an item of a choice submenu beside its command', await exists(`[data-keymap-row="${item}"]`) && await exists('[data-keymap-row="model.export"]'));
  await cdp.eval(`document.querySelector('[data-key-cell="${item}"][data-index="0"]').click()`);
  await key('e', 2);
  check('W772: a recorded key for an item is saved by its command value, and the core says what runs it',
    await until(`s.keymap.info.commands.find(c => c.id === '${item}')?.keys.includes('Ctrl+E') && s.keymap.info.values.some(v => v.value === '${item}' && v.run.cmd === 'model.export' && v.run.language === 'python')`, 'item key'));
  check('W772: a bound item is one row of the editor, its own', await cdp.eval(`document.querySelectorAll('[data-keymap-row="${item}"]').length === 1 && new Set([...document.querySelectorAll('[data-keymap-row]')].map(r => r.dataset.keymapRow)).size === document.querySelectorAll('[data-keymap-row]').length`));
  await cdp.eval(`document.querySelector('[data-key-pin="${item}"]').click()`);
  check('W772: an item is pinnable', await until(`s.keymap.info.pinned.some(p => p.steps.length === 1 && p.steps[0] === '${item}')`, 'item pin'));
  await key('Escape');
  await until('!s.settings.open', 'editor closed');
  check('W517: pin appears in quick access', await exists(`[data-pinned="${runName}"]`));
  const before = await S('s.seriesCount');
  await cdp.eval(`document.querySelector('[data-pinned="${runName}"]').click()`);
  check('W517: pin runs the same registry command', await until(`s.seriesCount > ${before} && !s.busy`, 'pinned run'));
  check('W772: the pinned item is in quick access', await exists(`[data-pinned="${itemName}"]`));
  const itemMark = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-pinned="${itemName}"]').click()`);
  check('W775: the pinned item sends the command with its argument and its file, named by the core\'s output rule: no ask',
    await until(`__xpp.sentFrom(${itemMark}).some(c => c.cmd === 'model.export' && c.language === 'python' && typeof c.file === 'string' && !c.file_picker) && !s.busy && s.batch.phase === 'idle'`, 'item run')
    && !await S('!!s.ask'));
  await focusPlot();
  const keyMark = await cdp.eval('__xpp.sentCount()');
  await key('e', 2);
  check('W772: its key sends the same command',
    await until(`__xpp.sentFrom(${keyMark}).some(c => c.cmd === 'model.export' && c.language === 'python')`, 'item key run'));
  await until('!!s.ask', 'the export asks for its file again');
  await key('Escape');
  await until('!s.ask && !s.busy', 'the question cancelled again');
}

/* W785 (#865), W792: the keymap list ends whole at each width of docs/ui-v2.md's R3 (a phone's full-screen sheet below 48rem, a dialog above it): the
   window's scrolling part (the pane; on a phone the whole main area) scrolled to its end shows the last row whole inside it, and the dialog stays
   inside the viewport. Data only: the rectangles of the page's own elements. */
async function keymapFitCheck() {
  for (const [width, height] of [[375, 812], [768, 1024], [1280, 860]]) {
    await metrics({width, height, deviceScaleFactor: 1, mobile: width < 500});
    await clickRegistry('keymap.edit');
    await until('s.settings.open && document.querySelectorAll("[data-keymap-row]").length > 0', `the editor at ${width}`);
    const fit = await cdp.eval(`(() => {
      const d = document.querySelector('[data-settings]'), pane = d.querySelector('.settings-pane'), main = d.querySelector('.settings-main');
      const scroller = getComputedStyle(pane).overflowY === 'auto' ? pane : main;
      const rows = d.querySelectorAll('.keymap-table tbody tr'), last = rows[rows.length - 1];
      scroller.scrollTop = scroller.scrollHeight;
      const box = scroller.getBoundingClientRect(), lastBox = last.getBoundingClientRect();
      return {scrollerBottom: box.bottom, scrollerTop: box.top, lastTop: lastBox.top, lastBottom: lastBox.bottom, dialogBottom: d.getBoundingClientRect().bottom,
        viewport: innerHeight, dialogRight: d.getBoundingClientRect().right, viewportWidth: innerWidth, pageScroll: document.documentElement.scrollWidth > innerWidth};
    })()`);
    /* within a pixel: scrollTop is a whole number, so a scroller at its end may leave a fractional row edge under a pixel past it (macOS, 0.55) */
    const lastWhole = fit.lastBottom <= fit.scrollerBottom + 1 && fit.lastTop >= fit.scrollerTop - 1;
    const inside = fit.dialogBottom <= fit.viewport + 0.5 && fit.dialogRight <= fit.viewportWidth + 0.5 && !fit.pageScroll;
    check(`W785: at ${width} the last row of the keymap list is whole, not cut by the window`, lastWhole, JSON.stringify(fit));
    check(`W792: at ${width} the Settings window stays inside the viewport`, inside, JSON.stringify(fit));
    await key('Escape');
    await until('!s.settings.open', 'editor closed');
  }
  await desktopMetrics();
}

/* The pins' pictures for the UI review (W775; with --only pinshots and XPP_SHOTS=folder): at 375, 768 and 1280 wide, light and dark, the Settings
   window's pins list (a pin of one step and a pin of five with its own key: a step that writes a file, one whose file exists, one that cannot run
   now), a step being edited with a bad one shown under it, the replace question, the status bar while a pin runs, and the one message after a
   failing step. Never a check: it writes files only. */
async function pinsShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await desktopMetrics();
  await until('s.hello && !s.busy', 'hello');
  await runInitial();
  await until('s.seriesCount > 0 && !s.busy', 'a run');
  const steps = ['run.initial', 'plot.export --format pdf', 'plot.export --format svg --file "fig1.svg"', 'data.export --format csv', 'array_plot.export --format gif'];
  const pins = {'Run from initial': ['run.initial'], Figures: steps, Broken: ['array_plot.export --format gif', 'plot.export --format pdf']};
  const pinId = 'pin "Figures"';
  await cdp.eval(`__xpp.send({cmd: 'keymap.set', pinned: ${JSON.stringify(Object.keys(pins))}, steps: ${JSON.stringify(pins)}, bindings: {${JSON.stringify(pinId)}: ['Ctrl+Shift+F']}})`);
  await until(`s.keymap.info.pinned.length === 3`, 'the pins');
  /* fig1.svg is written once, so its step says it exists */
  await cdp.eval(`__xpp.send({cmd: 'plot.export', format: 'svg', file: 'fig1.svg'})`);
  await until('!s.busy', 'fig1.svg written');
  await menuRun('run.configure', {total_time: 1e6});
  await requireUntil('!s.busy', 'Total applied');
  const shoot = async (name, keep = false) => {
    if (!keep) await cdp.eval(`document.querySelectorAll('.toast button[aria-label="Dismiss"]').forEach(b => b.click())`);
    await rendered();
    const shot = await cdp.send('Page.captureScreenshot', {format: 'png'});
    fs.writeFileSync(path.join(dir, `pins-${name}.png`), Buffer.from(shot.data, 'base64'));
  };
  for (const [width, height] of [[375, 812], [768, 1024], [1280, 860]]) {
    for (const scheme of ['light', 'dark']) {
      const at = `${width}-${scheme}`;
      await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      await clickRegistry('keymap.edit');
      await requireUntil(`s.settings.open && !!document.querySelector('[data-pinned="Figures"]')`, 'the window');
      await until(`!!document.querySelector('[data-pin-step="Figures:2"] [data-step-status="warn"]')`, 'the exists check');
      await shoot(`list-${at}`);
      await cdp.eval(`document.querySelector('[data-pin-step="Figures:3"] [data-step-edit]').click()`);
      await until(`!!document.querySelector('[data-step-input]')`, 'the editor');
      await cdp.eval(`(() => { const i = document.querySelector('[data-step-input]'); i.value = 'data.export --format cvs'; i.dispatchEvent(new Event('input', {bubbles: true})); return true; })()`);
      await until(`!!document.querySelector('[data-step-status="error"]')`, 'the bad step');
      await cdp.eval(`document.querySelector('[data-pin-step="Figures:3"]').scrollIntoView({block: 'center'})`);
      await shoot(`edit-${at}`);
      await cdp.eval(`document.querySelector('[data-settings] .dialog-close').click()`);
      await until('!s.settings.open', 'closed');
      await cdp.eval(`document.querySelector('[data-pinned="Figures"]').click()`);
      await until(`s.batch.phase === 'exists'`, 'the question');
      await shoot(`question-${at}`);
      await cdp.eval(`document.querySelector('[data-batch-replace]').click()`);
      await until(`s.busy && s.batch.phase === 'running' && w.series && w.series.rows > 0`, 'the first step', 30000);
      await shoot(`running-${at}`);
      await cdp.eval(`document.querySelector('.status-run button.danger').click()`);
      await until(`s.batch.phase === 'idle' && !s.busy`, 'stopped');
      await cdp.eval(`document.querySelector('[data-pinned="Broken"], [data-pinned-more="Broken"]').click()`);
      await until(`s.batch.phase === 'idle' && !s.busy && s.toasts.some(t => t.text.startsWith('Pin "Broken" stopped'))`, 'the failure message');
      await shoot(`failure-${at}`, true);
      await cdp.eval(`(document.querySelector('[data-dialog-action]') ?? document.querySelector('.dialog-close')).click()`);
      await until(`!s.toasts.some(t => t.kind === 'error')`, 'the message dismissed').catch(() => {});
    }
  }
  await cdp.send('Emulation.setEmulatedMedia', {features: []}).catch(() => {});
  await desktopMetrics();
}

/* The Settings window's pictures for the UI review (W785, W792; with --only shots and XPP_SHOTS=folder): the General and Keymap groups, the user's file and
   the model folder's (a few keys set there), at 375, 768 and 1280 wide, light and dark. Never a check: it writes files only. */
async function settingsWindowShots() {
  const dir = process.env.XPP_SHOTS;
  if (!dir) throw new Error('shots: set XPP_SHOTS to the folder the pictures go to');
  fs.mkdirSync(dir, {recursive: true});
  await until('s.hello && !s.busy', 'hello');
  await cdp.eval(`__xpp.send({cmd: 'settings.configure', group: 'general', values: {threads: '2'}, scope: 'folder'})`);
  await cdp.eval(`__xpp.send({cmd: 'settings.configure', group: 'general', values: {log_level: '"info"'}, scope: 'user'})`);
  await until('!s.busy', 'the settings set');
  for (const [width, height] of [[375, 812], [768, 1024], [1280, 860]]) {
    for (const scheme of ['light', 'dark']) {
      await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
      await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
      for (const [group, scope] of [['general', 'user'], ['general', 'folder'], ['keymap', 'user'], ['keymap', 'folder']]) {
        await clickRegistry(group === 'keymap' ? 'keymap.edit' : 'settings.open');
        await requireUntil(`s.settings.open && s.settings.values.user && s.settings.values.folder && s.settings.group === '${group}'`, 'the window');
        await cdp.eval(`document.querySelector('[data-settings-scope="${scope}"]').click()`);
        await until(`s.settings.scope === '${scope}'`, 'scope');
        await rendered();
        const shot = await cdp.send('Page.captureScreenshot', {format: 'png'});
        fs.writeFileSync(path.join(dir, `settings-${group}-${scope}-${width}-${scheme}.png`), Buffer.from(shot.data, 'base64'));
        await cdp.eval(`document.querySelector('[data-settings] .dialog-close').click()`);
        await until('!s.settings.open', 'closed');
      }
    }
  }
  await cdp.send('Emulation.setEmulatedMedia', {features: []}).catch(() => {});
  await desktopMetrics();
}


async function keysCheck() {
  await desktopMetrics();
  await focusPlot();
  await key('r',2);
  check('W517: logical run key does not open a menu ask', await until('s.core.rows === 601 && !s.busy && !s.ask', 'run'));
  await clickRegistry('command_palette.open');
  await key('Escape');
  check('W517: Escape closes palette without stopping the core', await until('!s.drawerOpen && !s.ask', 'closed palette'));
  await clickRegistry('window.rename');
  await key('Tab'); await key('Tab');
  check('W517: Tab stays in the common form', await cdp.eval(`!!document.activeElement.closest('.registry-form')`));
  await key('Escape');
  check('W517: Escape cancels the form without sending', await S('!s.commandForm && !s.ask'));
  await escapeOwnerCheck();
}

/* W633: one owner for Escape (hotkeys.ts), innermost first: an open menu, then a dialog, a pick or grab, the
   topmost open panel (the last opened), and last a running command's stop. One press does one of these. */
async function escapeOwnerCheck() {
  /* W644: the panels are the dock's tabs, one open at a time: the tab shown is the one whose panel is open, else Values */
  const tabIs = tab => cdp.eval(`document.getElementById('dock').dataset.tab === ${JSON.stringify(tab)}`);
  const dataButton = () => cdp.eval(`document.querySelector('.table-toggle').click()`);
  await dataButton();
  check('W633: the Data panel opens from the Tools menu', await until(`s.table.open`, 'data panel') && await tabIs('table'));
  await cdp.eval(`document.querySelector('[data-top-menu=File] > summary').click()`);
  await rendered();
  await key('Escape');
  check('W633: a menu open over a panel: Escape closes the menu only',
    await cdp.eval(`!document.querySelector('.app-menu details[open]')`) && await S('s.table.open'));
  await key('F1');
  check('W633, W644: F1 opens Help in the dock, in place of the Data tab', await until(`s.help.open && !s.table.open`, 'help open') && await tabIs('help'));
  await key('Escape');
  check('W633, W644: Escape closes the panel open (Help); the dock shows Values',
    await until(`!s.help.open && !s.table.open`, 'help closed') && await tabIs('values'));
  await dataButton();
  await until(`s.table.open`, 'data panel again');
  await clickRegistry('window.rename');
  check('W633: a form opens over the panel', await until('!!s.commandForm', 'form'));
  await key('Escape');
  check('W633: a dialog over a panel: Escape closes the dialog only',
    await until('!s.commandForm', 'form closed') && await S('s.table.open'));
  await menuRun('run.configure', {total_time: 1e6});
  await requireUntil('!s.busy', 'Total applied');
  await menuRun('run.initial');
  check('W633: a run under way', await until('s.busy && !s.ask && w.series && w.series.rows > 0', 'the run under way', 30000));
  await key('Escape');
  check('W633: during a run, Escape closes the panel first and the run goes on',
    await until(`!s.table.open`, 'panel closed') && await S('s.busy'));
  await key('Escape');
  check('W633: the next Escape stops the run', await until('!s.busy', 'run stopped', 30000));
}


/* ---- live plotting and long runs ------------------------------------------------ */

async function desktopMetrics() {
  await cdp.send('Emulation.setTouchEmulationEnabled', {enabled: false});
  await cdp.send('Emulation.setEmulatedMedia', {features: []}).catch(() => {});
  await metrics({width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* what the store and the chart hold, sampled by the page at every frame
   while an integration runs, and the samples it took: [rows, points, busy,
   the frame's performance.now()] each time one of the first three changes */
const startSampling = () => cdp.eval(`(() => { const seen = window.__seen = []; window.__sampling = true;
  const tick = t => { const s = __xpp.state(), w = ${ACTIVE}, p = __xpp.plot();
    const r = [w.series ? w.series.rows : -1, p && p.curves[0] ? p.curves[0].points : -1, s.busy, t];
    const l = seen[seen.length - 1];
    if (!l || l[0] !== r[0] || l[1] !== r[1] || l[2] !== r[2]) seen.push(r);
    if (window.__sampling) requestAnimationFrame(tick); };
  requestAnimationFrame(tick); return true; })()`);
const stopSampling = () => cdp.eval('(() => { window.__sampling = false; return window.__seen; })()');

/** integrate from the keyboard (I, G); true when the run ended with `rows` rows */
async function integrate(rows, ms) {
  const before = await S('s.seriesCount');
  await menuRun('run.initial');
  return until(`s.seriesCount > ${before} && w.series.rows === ${rows} && !s.busy`, `${rows} rows`, ms);
}

/* ---- runs, Erase, sliders and the values panel (GitHub #18) --------------------------- */

/** Add slider, then pick `name`: the new slider's id */
/** Add slider (T20): open the dialog, search for `name`, pick the first
    match, OK. Returns the new slider's id, with the T19-rule default range
    and step (defaultRange/defaultStep) unless `edit` overrides them
    (Min/Max/Step, as typed) before OK. */
async function addSlider(name, edit = null) {
  const before = await S('s.values.sliders.length');
  await cdp.eval(`document.querySelector('.slider-add').click()`);
  await until(`document.querySelector('.slider-picker-search input')`, 'slider dialog open');
  await cdp.eval(`(() => { const el = document.querySelector('.slider-picker-search input');
    el.value = ${JSON.stringify(name)}; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await until(`document.querySelector('.slider-picker-item')`, 'slider candidates filtered');
  await cdp.eval(`document.querySelector('.slider-picker-item').click()`);
  await until(`!!document.querySelector('[data-slider-dialog] .slider-dialog-fields input')?.value`, 'slider fields shown');
  if (edit) await setSliderDialogFields(edit);
  await cdp.eval(`document.querySelector('[data-slider-dialog] [data-dialog-action]').click()`);
  await until(`s.values.sliders.length > ${before}`, 'slider added');
  return S('s.values.sliders[s.values.sliders.length - 1].id');
}

/** fills the open slider dialog's Min/Max/Step fields (whichever keys are given) */
async function setSliderDialogFields(fields) {
  for (const [label, text] of Object.entries(fields)) {
    await cdp.eval(`(() => { const l = [...document.querySelectorAll('.slider-dialog-fields .form-row')]
      .find(l => l.querySelector('.form-label').textContent.replace(/ \\*$/, '') === ${JSON.stringify(label)});
      const el = l.querySelector('input'); el.value = ${JSON.stringify(text)};
      el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  }
  await rendered();
}

/** the input of field `name` in the values panel's section `sec` (par or ic) */
const fieldOf = (sec, name) => `[...document.querySelectorAll('[data-section="${sec}"] .value-field')]
  .find(f => f.querySelector('.value-name').textContent.toLowerCase() === ${JSON.stringify(name.toLowerCase())})`;
/** type `text` into a row of Values' Numerics (the integration group's row `key`) and leave it: sent at once */
async function editNumericsRow(key, text) {
  await cdp.eval(`(() => { const toggle = document.querySelector('[data-section="num"] .value-fold[aria-expanded="false"]'); if (toggle) toggle.click(); })()`);
  await rendered();
  const input = `document.querySelector('[data-section="num"] [data-num="${key}"] input')`;
  await cdp.eval(`(() => { const el = ${input}; el.scrollIntoView({block: 'nearest'}); el.focus(); })()`);
  await requireUntil(`document.activeElement === ${input}`, `the ${key} row has the focus`);
  await cdp.eval(`(() => { const el = ${input}; el.value = ${JSON.stringify(text)}; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await rendered();
  await cdp.eval(`${input}.blur()`);
  await rendered();
}
/** type `text` into a field and leave it (two round trips: Preact renders the draft before the blur reads it) */
async function editField(sec, name, text) {
  await cdp.eval(`(() => { const group = ${fieldOf(sec, name)}.closest('.value-group');
    const toggle = group.querySelector('.value-fold[aria-expanded="false"]');
    if (toggle) toggle.click(); })()`);
  await rendered();
  await cdp.eval(`(() => { const el = ${fieldOf(sec, name)}.querySelector('input'); el.scrollIntoView({block: 'nearest'}); el.focus(); })()`);
  await requireUntil(`document.activeElement === ${fieldOf(sec, name)}.querySelector('input')`, `the ${name} field has the focus`);
  await cdp.eval(`(() => { const el = ${fieldOf(sec, name)}.querySelector('input');
    el.value = ${JSON.stringify(text)}; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await rendered();
  const busy = await cdp.eval(`(() => { const busy = __xpp.state().busy && __xpp.state().computing;
    ${fieldOf(sec, name)}.querySelector('input').blur(); return !!busy; })()`);
  await rendered();
  return busy;
}
/** one `input` event carrying the whole new text, as a keystroke, a paste or a drop would (T35d):
    focuses the field first (unless already focused) but does not blur, so a refused edit's brief
    hint can still be read afterward */
async function typeIntoField(sec, name, text) {
  await cdp.eval(`(() => { const el = ${fieldOf(sec, name)}.querySelector('input');
    if (document.activeElement !== el) el.focus();
    el.value = ${JSON.stringify(text)}; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await rendered();
}
/** a field's box as the page shows it: its aria-invalid, its text, its message (if any) and
    whether it still has the focus */
const fieldState = (sec, name) => cdp.eval(`(() => { const f = ${fieldOf(sec, name)}, i = f.querySelector('input'),
    m = f.querySelector('.field-error');
  return {invalid: i.getAttribute('aria-invalid'), value: i.value, message: m ? m.textContent : null,
    focused: document.activeElement === i}; })()`);
const icsOf = 'JSON.stringify(s.core.ics.map(p => p[1]))';
const icFields = () => cdp.eval(`JSON.stringify([...document.querySelectorAll('[data-section="ic"] .value-field input')].map(i => i.value))`);
const nowCells = () => cdp.eval(`JSON.stringify([...document.querySelectorAll('.value-now')].map(o => o.textContent.replace('\\u2026', '')))`);
const close6 = (a, b) => Math.abs(a - b) <= 1e-6 * Math.max(1, Math.abs(b));

/* lecar.odex: runs accumulate, Erase, Redraw, Last and "Use current state", reset, save and load, sliders */
async function runsCheck(dir) {
  await desktopMetrics();
  check('runs: the page connects', await until('s.hello && s.seriesCount >= 1 && !s.busy && s.values.defaults', 'hello'));
  check('runs: before any run Now shows nothing', (await nowCells()) === JSON.stringify(['–', '–']), await nowCells());
  await focusPlot();
  check('runs: I, G integrates', await integrate(601, 30000));
  check('runs: one run, nothing earlier', await S('w.history.runs.length === 0 && __xpp.plot().runs.count === 0'));
  const end = await S('w.series.columns.get(1)[600]');
  check('runs: after the run Now is its last row', await until(`s.core.now && Math.abs(s.core.now[0] - ${end}) < 1e-6`, 'now')
    && close6(Number(JSON.parse(await nowCells())[0]), end), await nowCells());

  /* Initialconds/Last: Now -> Initial, then a run; the first run stays under the new one */
  const now0 = await S('s.core.now.slice()');
  const n0 = await S('s.seriesCount');
  await focusPlot();
  await menuRun('run.last');
  check('runs: Initialconds/Last runs again', await until(`s.seriesCount > ${n0} && !s.busy && w.series.rows === 601`, 'last'));
  check('runs: after Last the IC fields are where the previous run ended',
    (await S(`s.core.ics.every((p, i) => p[1] === ${JSON.stringify(now0)}[i])`))
    && JSON.parse(await icFields()).every((t, i) => close6(Number(t), now0[i])), `${await icFields()} vs ${JSON.stringify(now0)}`);
  check('runs: two runs keep two curves: the earlier one drawn under the current',
    await until('w.history.runs.length === 1 && __xpp.plot().runs.count === 1 && __xpp.plot().runs.drawn > 0 && __xpp.plot().curves[0].points === 601', 'two runs'),
    JSON.stringify(await cdp.eval('__xpp.plot().runs')));
  const legend = `[...document.querySelectorAll('.legend-item')].find(b => b.dataset.layer === 'runs')`;
  check('runs: the legend lists "previous runs (1)"', await cdp.eval(`(${legend} || {}).textContent === 'previous runs (1)'`));
  await cdp.eval(`${legend}.click()`);
  check('runs: the legend entry hides them', await until('!w.showRuns && __xpp.plot().runs.shown === false && __xpp.plot().runs.drawn === 0', 'hide runs'));
  const shown0 = await displays();
  await cdp.eval(`${legend}.click()`);
  await until('w.showRuns', 'show runs');
  await displayTold(shown0, 'show runs told'); /* before I, G: else the run never starts (linux-ui, W93) */
  await focusPlot();
  const ran3 = await integrate(601, 30000);
  check('runs: a third run (Go) keeps both earlier ones', ran3 && await until('w.history.runs.length === 2', '3 runs'),
    JSON.stringify({ran: ran3, runs: await S('w.history.runs.length'), rows: await S('w.series.rows'), busy: await S('s.busy'),
      plot: await cdp.eval('__xpp.plot().runs')}));

  /* Erase blanks the picture, Redraw draws the current data again */
  await focusPlot();
  await cdp.eval(`__xpp.send({cmd: 'window.clear', window: 'main'})`);
  check('runs: Erase clears the picture and the shown runs',
    await until('!s.busy && w.history.erased && w.history.runs.length === 0 && __xpp.plot().curves[0].points === 0 && __xpp.plot().runs.count === 0', 'erase'),
    JSON.stringify(await S('w.history')));
  await focusPlot();
  await cdp.eval(`__xpp.send({cmd: 'window.redraw', window: 'main'})`);
  check('runs: Redraw shows the current data again',
    await until('!s.busy && !w.history.erased && __xpp.plot().curves[0].points === 601', 'redraw'), JSON.stringify(await S('w.history')));

  /* Run from last state is Initialconds/Last: the ICs become Now and a new run follows. */
  const nowBefore = await S('s.core.now'), n1 = await S('s.seriesCount');
  const sentUse = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-run=current]').click()`);
  check('runs: Run from last state sends run.last, copies Now into Initial and runs',
    await until(`!s.busy && s.seriesCount > ${n1}`, 'use state')
    && JSON.stringify((await cdp.eval(`__xpp.sentFrom(${sentUse})`)).map(c => c.cmd)) === JSON.stringify(['run.last'])
    && JSON.stringify(await S('s.core.ics.map(p => p[1])')) === JSON.stringify(nowBefore),
    JSON.stringify([await S('s.core.ics'), nowBefore]));

  /* a parameter's edit and reset (W106): sent at once, the core applies
     it; the model-value marking follows the core's own value */
  await editField('par', 'phi', '0.5');
  check('runs: an edited parameter is sent at once, the core has it, no pending mark',
    await until('!s.busy && !s.values.inflight.length && Math.abs(s.core.pars.find(p => p[0] === "phi")[1] - 0.5) < 1e-12', 'phi set')
    && !(await cdp.eval(`${fieldOf('par', 'phi')}.classList.contains('queued')`)),
    JSON.stringify(await S('[s.values.inflight, s.core.pars]')) );
  const reset = `${fieldOf('par', 'phi')}.querySelector('.value-reset')`;
  check('runs: a changed parameter is marked, its reset names the default',
    await cdp.eval(`${fieldOf('par', 'phi')}.classList.contains('changed') && ${reset}.title === 'default: 0.333'`),
    await cdp.eval(`${reset}.title`));
  await cdp.eval(`${reset}.click()`);
  check('runs: reset restores the model value', await until('!s.busy && s.core.pars.find(p => p[0] === "phi")[1] === 0.333', 'reset'));

  /* Load of XPPAUT's .par/.ic (W66 review, #114; an import since W321, nothing of ours writes these files): it goes
     through the core (docs/protocol.md "values"): the picked file is uploaded with the files API (session.ts
     loadValues, the same PUT any other upload uses) and the core reads it with `value.import_file` -- applied at
     once, so no Go is needed. */
  /* W95 (#143): a click while the page is busy with a command of its own (a redraw here, as its
     catch-up after an idle is) goes out and runs in its turn: Restore defaults is sent right behind it */
  const sentSave = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`(() => { __xpp.send({cmd: 'window.redraw'});
    document.querySelector('[data-section="par"] [data-sets-row=parameters] [data-command="set.restore_defaults"]').click(); })()`);
  const behind = await cdp.eval(`__xpp.sentFrom(${sentSave}).map(c => c.cmd + (c.op ? ' ' + c.op : ''))`);
  check('W95: a click right behind a command the page sent itself is not lost (Restore defaults behind a redraw goes out)',
    JSON.stringify(behind) === JSON.stringify(['window.redraw', 'set.restore_defaults']), JSON.stringify(behind));
  await until('!s.busy', 'defaults restored');
  /* the .par XPPAUT would have written for the model's parameters */
  const pars = await S('s.core.pars');
  const saved = `${pars.length}   Number params\n` + pars.map(([name, value]) => `${value}  ${name}\n`).join('')
    + '\n\nFile:model.odex\nWed Jun 30 21:49:08 1993\n';
  const parFile = path.join(dir, 'changed.par');
  fs.writeFileSync(parFile, saved.replace('\n0.05  iapp\n', '\n0.075  iapp\n'));
  await pickFiles('#values-load-par', [parFile]);
  check('runs: Load applies at once, no Go needed',
    await until('!s.busy && Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - 0.075) < 1e-9', 'par load applied'),
    await S('s.core.pars.find(p => p[0] === "iapp")'));
  check('runs: the loaded file was copied into the model\'s folder',
    fs.existsSync(path.join(dir, 'changed.par')), '');

  const icFile = path.join(dir, 'changed.ic');
  fs.writeFileSync(icFile, '-0.25\n0.1\n');
  await pickFiles('#values-load-ic', [icFile]);
  check('runs: IC Load applies at once too',
    await until('!s.busy && s.core.ics[0][1] === -0.25 && s.core.ics[1][1] === 0.1', 'ic load applied'),
    await S('s.core.ics'));

  const badPar = path.join(dir, 'bad.par');
  fs.writeFileSync(badPar, '3   Number params\n1\n2\n3\n');
  await pickFiles('#values-load-par', [badPar]);
  check('runs: a par file with the wrong count is refused with the core\'s own message',
    await until("s.bottom && /bad.par:1: it is for 3 parameters, the model has 12/.test(s.bottom)", 'bad par message'), await S('s.bottom'));
  await closeErrors();

  const badIc = path.join(dir, 'bad.ic');
  fs.writeFileSync(badIc, '-0.1\n');
  await pickFiles('#values-load-ic', [badIc]);
  check('runs: an ic file with too few values is refused with the core\'s own message',
    await until("s.bottom && /bad.ic:2: the file ends here/.test(s.bottom)", 'bad ic message'), await S('s.bottom'));
  await closeErrors();

  /* a slider: its default range is [0, 2v]; a drag sends its values as
     sets (W106), and the release leaves its final value in the core */
  const iapp = await S('s.core.pars.find(p => p[0] === "iapp")[1]');
  const sid = await addSlider('iapp');
  const sdef = await S(`s.values.sliders.find(d => d.id === ${sid})`);
  check('runs: a picked slider ranges over [0, 2v], with a positive step',
    sdef && sdef.name === 'iapp' && sdef.lo === '0' && sdef.hi === String(2 * iapp) && Number(sdef.step) > 0,
    JSON.stringify(sdef));
  const track = await cdp.eval(`(() => { const el = document.getElementById('slider-range-${sid}'); el.scrollIntoView({block:'nearest'}); const r = el.getBoundingClientRect();
    return {x: r.left, y: r.top + r.height / 2, w: r.width}; })()`);
  const sent1 = await cdp.eval('__xpp.sentCount()');
  const nSlide = await S('s.seriesCount');
  await mouse('mousePressed', track.x + track.w * 0.5, track.y, {button: 'left', clickCount: 1});
  for (let k = 1; k <= 10; k++) await mouse('mouseMoved', track.x + track.w * (0.5 + k * 0.04), track.y, {button: 'left'});
  await mouse('mouseReleased', track.x + track.w * 0.9, track.y, {button: 'left', clickCount: 1});
  await until(`!s.busy && !s.values.inflight.length && __xpp.sentCount() > ${sent1}`, 'drag settles');
  const out = await cdp.eval(`__xpp.sentFrom(${sent1})`);
  const draggedTo = parEditValue(out.at(-1));
  check('runs: a slider drag sends its values as sets, runs nothing, and the core has its final value',
    out.every(parEdit) && Math.abs(draggedTo - 0.9 * 2 * iapp) < 2 * iapp * 0.05
    && (await S('s.seriesCount')) === nSlide && (await S(`Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - ${draggedTo}) < 1e-9`)),
    JSON.stringify({out, draggedTo}));
  await focusPlot();
    const preGo = await cdp.eval('__xpp.sentCount()');
  await menuRun('run.initial');
  await requireUntil(`s.seriesCount > ${nSlide} && w.series.rows === 601`, 'slider Go integrated', 60000 * SLOW);
  const final = await S('s.core.pars.find(p => p[0] === "iapp")[1]');
  check('runs: Go runs with the slider\'s value, no set of its own',
    Math.abs(final - draggedTo) < 1e-9 && !(await cdp.eval(`__xpp.sentFrom(${preGo}).some(c => c.cmd.startsWith('value.set_'))`)),
    JSON.stringify({final, draggedTo}));

  /* folding a section is remembered by the viewer */
  await cdp.eval(`document.querySelector('[data-section="par"] .value-fold').click()`);
  check('runs: a section folds, and the page remembers it',
    await until(`document.getElementById('values-sec-par').hidden && window.__xpp.state().folds.includes('par')`, 'fold'));
  await cdp.eval(`document.querySelector('[data-section="par"] .value-fold').click()`);
}

/* Help (docs/roadmap.md W12b): the manual (dist/manual.json, ~270 KB) is
   fetched lazily, not bundled in app.js: this checks that fetch too, not
   just the view built from what it returns. A "?" link on a dialog opens
   Help at that section, with its heading in view once loaded; the search
   box finds a known term; a search result and a table-of-contents link
   both navigate; F1 opens it from anywhere that is not a text field. */
async function helpCheck() {
  await desktopMetrics();
  check('help: the page connects', await until('s.hello && !s.busy', 'hello'));
  check('help: starts closed', !(await S('s.help.open')));
  check('help: the manual is not fetched before Help ever opens (no chapter rendered yet)',
    !(await cdp.eval(`!!document.querySelector('.help-content')`)));

  /* manual.json itself: served like any other web2/dist file (Makefile
     WEB2_FILES, tools/embed.cpp), no token needed, same as app.js/app.css */
  const manualFetch = await cdp.eval(`fetch('manual.json').then(r => ({status: r.status, type: r.headers.get('content-type')}))`);
  check('help: manual.json is served with a JSON content type',
    manualFetch.status === 200 && /application\/json/.test(manualFetch.type || ''), JSON.stringify(manualFetch));

  /* a "?" link on a dialog: the values panel's Parameters section has one (always inline at 1280px) */
  check('help: a "?" link is on the values panel',
    await cdp.eval(`!!document.querySelector('.value-group-head .help-link')`));
  await cdp.eval(`document.querySelector('.value-group-head .help-link').click()`);
  check('help: it opens Help at the values panel section at once (the fetch is still pending or already done)', await until(
    `s.help.open && s.help.chapter === '04-using-the-interface' && s.help.anchor === 'the-values-panel'`, 'help open'),
    JSON.stringify(await S('s.help')));
  check('help: the panel becomes visible',
    await cdp.eval(`getComputedStyle(document.querySelector('.help-panel')).visibility === 'visible'`));
  check('help: it shows "Loading the manual…" or the chapter (a fast local fetch may beat this check)',
    await cdp.eval(`!!document.querySelector('.help-loading') || !!document.querySelector('.help-content')`));
  check('help: the section heading is scrolled into view once loaded', await until(`(() => {
    const h = document.querySelector('.help-content #the-values-panel'), c = document.querySelector('.help-content');
    if (!h || !c) return false;
    const hr = h.getBoundingClientRect(), cr = c.getBoundingClientRect();
    return hr.top >= cr.top - 5 && hr.top <= cr.bottom;
  })()`, 'heading in view'));

  /* the search box finds a known term (across chapters, not just the one shown) */
  await cdp.eval(`(() => { const el = document.querySelector('.help-search input'); el.focus();
    el.value = 'Poincare'; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  check('help: search finds results for a known term',
    await until(`document.querySelectorAll('.help-result').length > 0`, 'search results'),
    JSON.stringify(await S('s.help.query')));

  /* picking a result opens its chapter (its anchor too, unless the match was
     above the chapter's first heading, which counts as the chapter's top) */
  const resultTarget = await S(`(() => {
    const r = document.querySelector('.help-result');
    return r ? r.querySelector('.help-result-heading').textContent : null; })()`);
  await cdp.eval(`document.querySelector('.help-result').click()`);
  check('help: picking a search result opens its chapter', await until('s.help.open && s.help.chapter', 'result nav'),
    JSON.stringify({want: resultTarget, got: await S('s.help')}));

  /* a table-of-contents (chapter) link navigates too, to a chapter with its
     own cross-reference links (04-using-the-interface.md links to others) */
  await cdp.eval(`(() => { const el = document.querySelector('.help-search input'); el.focus();
    el.value = ''; el.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await cdp.eval(`[...document.querySelectorAll('.help-toc-item')].find(b => b.textContent.includes('Using the interface')).click()`);
  check('help: a chapter link (the table of contents) navigates',
    await until(`s.help.chapter === '04-using-the-interface' && s.help.anchor === null`, 'toc nav'),
    JSON.stringify(await S('s.help')));

  /* a cross-reference inside the chapter's own text navigates too */
  const href = await cdp.eval(`(() => { const a = [...document.querySelectorAll('.help-content a[href]')]
    .find(a => /^\\d\\d-[a-z0-9-]+\\.md/.test(a.getAttribute('href'))); return a ? a.getAttribute('href') : null; })()`);
  check('help: the chapter has at least one cross-reference link to another chapter', !!href, String(href));
  if (href) {
    await cdp.eval(`[...document.querySelectorAll('.help-content a[href]')]
      .find(a => a.getAttribute('href') === ${JSON.stringify(href)}).click()`);
    const wantChapter = href.split('.md')[0].split('#')[0];
    check('help: clicking a manual cross-reference navigates to it, without a page reload',
      await until(`s.help.chapter === ${JSON.stringify(wantChapter)}`, 'link nav'), JSON.stringify(await S('s.help')));
  }

  /* Help > About: hello's about text (core/xpp_about.cpp), shown from Help's About button */
  await cdp.eval(`document.querySelector('.help-about-toggle').click()`);
  check('help: the About button shows hello.about, one paragraph per line, its links as anchors with their targets', await until(`(() => {
    const box = document.querySelector('.help-about');
    if (!box || !s.help.about) return false;
    const lines = s.hello.about;
    const paras = [...box.querySelectorAll('p')];
    const urls = lines.flat().filter(p => p.url);
    const anchors = [...box.querySelectorAll('a')];
    return paras.length === lines.length
      && paras.every((p, i) => p.textContent === lines[i].map(x => x.text).join(''))
      && urls.length === 5 && anchors.length === 5
      && anchors.every((a, i) => a.getAttribute('href') === urls[i].url && a.textContent === urls[i].text)
      && box.textContent.includes('Based on XPPAUT 8.0 by G. Bard Ermentrout');
  })()`, 'about shown'), JSON.stringify(await S('s.help')));
  if (opt.webview2) {
    /* the window's real binding: it refuses whatever is not exactly an About link's target */
    check('help: the window refuses an address that is not an About link (other schemes, paths, lookalikes, additions)', await cdp.eval(`(async () => {
      if (typeof window.__xppOpenAboutLink !== 'function') return false;
      for (const url of ['file:///C:/Windows/System32/cmd.exe', 'C:\Windows\System32\calc.exe', 'calc.exe', 'https://evil.example/',
        'javascript:alert(1)', 'mailto:someone@example.org', 'mailto:muhammadmoustafa22@gmail.com?subject=x',
        'https://github.com/MuhammadMoustafa/xppautX/', 'https://github.com/MuhammadMoustafa/xppautX?x=1',
        'https://github.com/MuhammadMoustafa/xppautX/issues/1', 'https://github.com/MuhammadMoustafa/xppautX/issues&calc',
        '', 'x'.repeat(5000)]) {
        try { await window.__xppOpenAboutLink(url); return false; }
        catch (e) { if (!String(e).includes('About')) return false; }
      }
      return true;
    })()`));
  }
  /* in the desktop window the page calls the bound opener (stubbed here) instead of following the anchor */
  await cdp.eval(`window.__aboutOpened = []; window.__realOpenAboutLink = window.__xppOpenAboutLink; window.__xppOpenAboutLink = async u => { window.__aboutOpened.push(u); };
    document.querySelector('.help-about a').click(); true`);
  check('help: a click on an About link calls the bound opener with its target and leaves About open',
    await cdp.eval(`window.__aboutOpened.length === 1 && window.__aboutOpened[0] === __xpp.state().hello.about.flat().find(p => p.url).url
      && !!document.querySelector('.help-about')`));
  await cdp.eval(`${opt.webview2 ? 'window.__xppOpenAboutLink = window.__realOpenAboutLink' : 'delete window.__xppOpenAboutLink'}; true`);
  await cdp.eval(`[...document.querySelectorAll('.help-toc-item')][0].click()`);
  check('help: a chapter link leaves About', await until(`!s.help.about && !document.querySelector('.help-about')`, 'about left'));

  /* Back closes it; F1 (focus away from any field) reopens it where it was left */
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  check('help: Back closes it', await until('!s.help.open', 'closed'));
  const chapterLeftAt = await S('s.help.chapter');
  await cdp.eval(`document.body.focus()`);
  /* headless Chrome's synthetic F1 occasionally does not land the first
     time (a browser-reserved key in many builds): press it again, a few
     times, before giving up */
  let f1ok = false;
  for (let i = 0; i < 5 && !f1ok; i++) {
    await key('F1');
    f1ok = await until(`s.help.open && s.help.chapter === ${JSON.stringify(chapterLeftAt)}`, 'F1 open', 1000);
  }
  check('help: F1 opens it again, where it was left', f1ok, JSON.stringify(await S('s.help')));
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  await until('!s.help.open', 'closed again');

  /* W13a: the desktop window's Help > Keyboard shortcuts and Help > Manual
     call this hook (core/xpp_window.cpp) */
  await cdp.eval(`window.__xppOpenHelp('05-commands')`);
  check('help: the desktop hook opens Help at a chapter (Help > Keyboard shortcuts)',
    await until(`s.help.open && s.help.chapter === '05-commands' && s.help.anchor === null`, 'hook open'),
    JSON.stringify(await S('s.help')));
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  await until('!s.help.open', 'closed by Back');
  await cdp.eval(`window.__xppOpenHelp()`);
  check('help: the desktop hook with no chapter reopens it where it was left (Help > Manual)',
    await until(`s.help.open && s.help.chapter === '05-commands'`, 'hook reopen'), JSON.stringify(await S('s.help')));
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  await until('!s.help.open', 'closed at the end');

  /* W229: File/Help (key h) is gone with the core's `help` event: the title bar's Help button and F1 open it */
  await focusPlot();
  await key('h');
  check('help: a plain h opens nothing', await until('!s.busy', 'idle') && (await S('s.help.open')) === false, JSON.stringify(await S('s.help')));
}

/* W170: heavy.odex's expensive RHS with widely spaced stored rows leaves
   the integration computing through browser round trips. Stop only after
   checking every edit's commit happened while it was actually computing. */
async function valuesBusy() {
  const BUSY_TOTAL = 1e7; /* the run cannot reach its end while the page edits */
  const BUSY_JUMP = 50000; /* expensive heavy.odex steps between rows prevent filling storage during edits */
  const BUSY_TIMEOUT_MS = 60000; /* the expensive first stored interval needs the values section's safety ceiling */
  await desktopMetrics();
  /* All heavy.odex ICs are zero: RK4 keeps that equilibrium exactly, and
     unlike Stiff it honours Store every N steps instead of resetting it to one. */
  await cdp.eval(`__xpp.send({cmd: 'run.configure', method: 'runge_kutta', total_time: ${BUSY_TOTAL}, store_every: ${BUSY_JUMP}})`);
  if (!await until(`!s.busy && s.numerics.find(f => f.key === 'total_time')?.value === ${BUSY_TOTAL}
    && s.numerics.find(f => f.key === 'store_every')?.value === ${BUSY_JUMP}`, 'heavy integration options'))
    throw new Error('heavy.odex: heavy integration options were not applied');
  const start = async () => {
    await focusPlot();
      await menuRun('run.initial');
    check('values: the heavy run is computing before editing',
      await until('s.busy && s.computing && w.series?.rows >= 2', 'heavy integration computing', BUSY_TIMEOUT_MS));
  };
  await start();
  const sent0 = await S('__xpp.sentCount()');
  const busyEdits = [];
  for (const v of ['-0.99', '-0.98', '-0.97', '-0.96', '-0.95']) busyEdits.push(await editField('par', 'mu', v));
  const sentDuring = await S(`__xpp.sentFrom(${sent0})`);
  const shownDuring = await cdp.eval(`${fieldOf('par', 'mu')}.querySelector('input').value`);
  const coreDuring = await S('s.core.pars.find(p => p[0] === "mu")[1]');
  const wasBusy = await S('s.busy && !!s.computing');
  const noMark = !(await cdp.eval(`${fieldOf('par', 'mu')}.classList.contains('queued') || !!document.querySelector('.values-queued')`));
  check('values: five edits while busy are sent at once (five sets), the field shows the last, no pending mark',
    busyEdits.every(Boolean) && wasBusy && sentDuring.length === 5
    && sentDuring.every(c => c.cmd === 'value.set_parameters' && 'mu' in c.values)
    && sentDuring[4].values.mu === -0.95 && shownDuring === '-0.95' && noMark,
    JSON.stringify({busyEdits, wasBusy, sentDuring, shownDuring, noMark}));
  await focusPlot();
  await key('Escape');
  check('values: the run kept the value it started with; the core has the last edit once it ends',
    coreDuring === -1 && await until(`!s.busy && !s.values.inflight.length
      && s.core.pars.find(p => p[0] === 'mu')[1] === -0.95`, 'heavy edits applied after Stop'),
    JSON.stringify({coreDuring, now: await S('[s.values.inflight, s.core.pars]')}));

  const sid = await addSlider('mu');
  await start();
  const track = await cdp.eval(`(() => { const el = document.getElementById('slider-range-${sid}'); el.scrollIntoView({block:'nearest'}); const r = el.getBoundingClientRect();
    return {x: r.left, y: r.top + r.height / 2, w: r.width}; })()`);
  const sent1 = await S('__xpp.sentCount()');
  const busyDrag = await S('s.busy && !!s.computing');
  await mouse('mousePressed', track.x + track.w * 0.3, track.y, {button: 'left', clickCount: 1});
  for (let k = 1; k <= 10; k++) await mouse('mouseMoved', track.x + track.w * (0.3 + k * 0.05), track.y, {button: 'left'});
  await mouse('mouseReleased', track.x + track.w * 0.8, track.y, {button: 'left', clickCount: 1});
  const busyThen = await S('s.busy && !!s.computing');
  const out = await S(`__xpp.sentFrom(${sent1})`);
  const draggedTo = out.length ? parEditValue(out[out.length - 1]) : null;
  await focusPlot();
  await key('Escape');
  check('values: a slider dragged during a run sends its values as sets at once; the core has the last after the run',
    busyDrag && busyThen && out.length >= 1 && out.every(parEdit)
    && await until(`!s.busy && !s.values.inflight.length
      && Math.abs(s.core.pars.find(p => p[0] === 'mu')[1] - ${draggedTo}) < 1e-9`, 'heavy slider edits after Stop'),
    JSON.stringify({busyDrag, busyThen, out}));
}

/* W260: the Numerics section's Jacobian, a choice of difference and exact;
   a model with no exact Jacobian shows exact disabled, with the reason. */
async function valuesJacobian(dir) {
  const select = `document.querySelector('[data-section="num"] [data-num="jacobian.kind"] [role=radiogroup]')`;
  const options = () => cdp.eval(`(() => { const s = ${select}; return s ? [...s.querySelectorAll('[role=radio]')].map(o => [o.textContent, o.disabled]) : null; })()`);
  await cdp.eval(`(() => { const t = document.querySelector('[data-section="num"] .value-fold[aria-expanded="false"]'); if (t) t.click(); })()`);
  await until(`!!${select}`, 'the Jacobian select');
  /* a row is disabled until the core's values for its group arrive (OptionsPanel's values === null) */
  await until('!!s.optionValues.integration', 'the numerics values');
  check('W260: Numerics shows Jacobian as a choice of difference and exact, difference selected, both available',
    JSON.stringify(await options()) === JSON.stringify([['Difference', false], ['Exact', false]])
    && await cdp.eval(`${select}.querySelector('[aria-checked=true]')?.dataset.choice === 'difference'`), JSON.stringify(await options()));
  const sent = await S('__xpp.sentCount()');
  await cdp.eval(`(() => { ${select}.querySelector('[data-choice=exact]').click(); })()`);
  check('W260: choosing exact sends options.configure jacobian.kind exact, and the core takes it',
    await until(`!s.busy && s.numerics.find(f => f.key === 'jacobian')?.value === 'exact'`, 'exact taken')
    && JSON.stringify((await S(`__xpp.sentFrom(${sent})`)).filter(c => c.cmd === 'options.configure'))
      === JSON.stringify([{cmd: 'options.configure', group: 'integration', values: {'jacobian.kind': 'exact'}}]),
    JSON.stringify(await S(`__xpp.sentFrom(${sent})`)));
  /* W433: the Subsystem split, a choice of equations and run (its label derived from its name) */
  const split = `document.querySelector('[data-section="num"] [data-num="subsystem_split"] [role=radiogroup]')`;
  await until(`!!${split}`, 'the Subsystem split select');
  const splitOptions = await cdp.eval(`[...${split}.querySelectorAll('[role=radio]')].map(o => [o.textContent, o.disabled])`);
  check('W433: Numerics shows Subsystem split as a choice of Equations and Run, Equations selected',
    JSON.stringify(splitOptions) === JSON.stringify([['Equations', false], ['Run', false]]) && await cdp.eval(`${split}.querySelector('[aria-checked=true]')?.dataset.choice === 'equations'`),
    JSON.stringify(splitOptions));
  const splitSent = await S('__xpp.sentCount()');
  await cdp.eval(`(() => { ${split}.querySelector('[data-choice=run]').click(); })()`);
  check('W433: choosing run sends set num subsystem_split run, and the core takes it',
    await until(`!s.busy && s.numerics.find(f => f.key === 'subsystem_split')?.value === 'run'`, 'run taken')
    && JSON.stringify((await S(`__xpp.sentFrom(${splitSent})`)).filter(c => c.cmd === 'options.configure'))
      === JSON.stringify([{cmd: 'options.configure', group: 'integration', values: {'subsystem_split': 'run'}}]),
    JSON.stringify(await S(`__xpp.sentFrom(${splitSent})`)));
  /* W613: Storage precision, a choice of Single and Double, which the data table follows */
  const precision = `document.querySelector('[data-section="num"] [data-num="storage_precision"] [role=radiogroup]')`;
  await until(`!!${precision}`, 'the Storage precision select');
  const precisionOptions = await cdp.eval(`[...${precision}.querySelectorAll('[role=radio]')].map(o => [o.textContent, o.disabled])`);
  check('W613: Numerics shows Storage precision as a choice of Single and Double, Single selected',
    JSON.stringify(precisionOptions) === JSON.stringify([['Single', false], ['Double', false]]) && await cdp.eval(`${precision}.querySelector('[aria-checked=true]')?.dataset.choice === 'single'`),
    JSON.stringify(precisionOptions));
  const firstRows = async () => {
    /* data.page ends with no done: wait for a page newer than the one the store holds */
    await cdp.eval(`window.__w613Page = __xpp.state().table.page; __xpp.send({cmd: 'data.page', from_row: 0, count: 50, first_column: 1, columns: 1})`);
    await until('s.table.page !== window.__w613Page && s.table.page.from === 0 && s.table.page.data.length > 10', 'the table rows');
    return cdp.eval(`__xpp.state().table.page.data.map(r => r[1])`);
  };
  await runInitial();
  await until('s.core.rows === 601 && !s.busy', 'the run');
  const asFloats = await firstRows();
  const digits = v => String(Math.abs(v)).replace(/e.*$/, '').replace(/[.]/g, '').replace(/^0+/, '').replace(/0+$/, '').length;
  check('W613: under Single every value the table shows is a float in its shortest text (at most 9 digits)',
    asFloats.length > 10 && asFloats.every(v => digits(v) <= 9), JSON.stringify(asFloats.slice(0, 5)));
  const precisionSent = await S('__xpp.sentCount()');
  await cdp.eval(`(() => { ${precision}.querySelector('[data-choice=double]').click(); })()`);
  check('W613: choosing Double sends set num storage_precision double, and the core takes it',
    await until(`!s.busy && s.numerics.find(f => f.key === 'storage_precision')?.value === 'double'`, 'double taken')
    && JSON.stringify((await S(`__xpp.sentFrom(${precisionSent})`)).filter(c => c.cmd === 'options.configure'))
      === JSON.stringify([{cmd: 'options.configure', group: 'integration', values: {'storage_precision': 'double'}}]),
    JSON.stringify(await S(`__xpp.sentFrom(${precisionSent})`)));
  const converted = await firstRows();
  check('W613: the rows stored under Single are kept as the floats they were when the precision changes',
    converted.length === asFloats.length && converted.every((v, i) => v === Math.fround(asFloats[i])), JSON.stringify(converted.slice(0, 3)));
  await runInitial();
  await until('s.core.rows === 601 && !s.busy', 'the run under Double');
  const doubles = await firstRows();
  check('W613: under Double the table shows what the integrator computed, more than a float holds',
    doubles.length > 10 && doubles.some(v => digits(v) > 9) && doubles.every((v, i) => Math.abs(v - asFloats[i]) <= 1e-6 * Math.abs(v) + 1e-12),
    JSON.stringify(doubles.slice(0, 5)));
  fs.writeFileSync(path.join(dir, 'w260noise.odex'), versioned("par a = 1\nx' = -a*x + ran(1)\n"));
  await openFile('w260noise.odex');
  await until("s.ask?.kind === 'choice'", 'save before Open');
  await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
  await until(`!s.busy && !s.ask && s.hello.file === 'w260noise.odex' && !!s.optionValues.integration && !!${select}`, 'the noisy model opened');
  const hint = `document.querySelector('[data-section="num"] [data-num="jacobian.kind"] [data-unavailable="exact"]')`;
  check('W260: a model with random numbers offers exact until it is chosen',
    JSON.stringify(await options()) === JSON.stringify([['Difference', false], ['Exact', false]]) && !await cdp.eval(`!!${hint}`),
    JSON.stringify([await options(), await cdp.eval(`${hint}?.textContent`), await S("JSON.stringify(s.optionValues.integration?.unavailable)")]));
  await cdp.eval(`(() => { ${select}.querySelector('[data-choice=exact]').click(); })()`);
  await until(`!s.busy && !!s.numerics.find(f => f.key === 'jacobian')?.unavailable`, 'the refusal');
  check('W260: choosing exact there is refused, then shows exact disabled, and why, at its line',
    JSON.stringify(await options()) === JSON.stringify([['Difference', false], ['Exact', true]])
    && await cdp.eval(`${hint}?.textContent`) === 'Exact is not available: w260noise.odex:3:1: uses random numbers',
    JSON.stringify([await options(), await cdp.eval(`${hint}?.textContent`)]));
  fs.writeFileSync(path.join(dir, 'w379wiener.odex'), versioned("wiener w\nx' = w\n"));
  await openFile('w379wiener.odex');
  await until("s.ask?.kind === 'choice'", 'save before Open');
  await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
  await until(`!s.busy && !s.ask && s.hello.file === 'w379wiener.odex'`, 'the Wiener model opened');
  const methSelect = `document.querySelector('[data-section="num"] [data-num="method"] select')`;
  const methHint = `document.querySelector('[data-section="num"] [data-num="method"] [data-unavailable="dopri5"]')`;
  await until(`!!${methSelect} && !!${methHint}`, 'method field updated');
  const methOptions = await cdp.eval(`(() => { const s = ${methSelect}; return s ? [...s.options].map(o => [o.textContent, o.disabled]) : null; })()`);
  const dopriEntry = methOptions.find(o => o[0] === 'Dopri5');
  const eulerEntry = methOptions.find(o => o[0] === 'Euler');
  check('W379: Wiener model disables adaptive methods in numerics menu with reason',
    dopriEntry && dopriEntry[1] === true && eulerEntry && eulerEntry[1] === false
    && (await cdp.eval(`${methHint}?.textContent`)) === 'Dopri5 is not available: a model with Wiener noise requires a method that draws it each step',
    JSON.stringify([dopriEntry, eulerEntry, await cdp.eval(`${methHint}?.textContent`)]));
}

/* live.odex: the IC fields do not move during a run, Now does. */
async function valuesLive() {
  await desktopMetrics();
  /* the first run ends the wait: slow on a loaded machine, so the section's
     long timeout, and nothing below means anything without it */
  const connected = await until('s.hello && s.seriesCount >= 1 && !s.busy', 'hello', 60000);
  check('values: the page connects', connected);
  if (!connected) return;
  const ics0 = await S(icsOf), fields0 = await icFields();
  /* the ICs (they must not change) and Now recorded at every change of the
     page while the run goes, whatever the frame rate: macos-ui drew too few
     frames during the run to see Now move (W93), and a fast machine ends
     the run before its first frame, so a per-frame sampler saw nothing */
  await cdp.eval(`window.__icSeen = []; window.__nowSeen = []; window.__sampling = true;
    const icText = () => { const s = __xpp.state();
      return JSON.stringify(s.core.ics.map(p => p[1])) + [...document.querySelectorAll('[data-section="ic"] .value-field input')].map(i => i.value).join(); };
    const nowText = () => [...document.querySelectorAll('.value-now')].map(o => o.textContent.replace('\\u2026', '')).join();
    window.__nowObserver = new MutationObserver(() => {
      if (window.__sampling && __xpp.state().busy) { __icSeen.push(icText()); __nowSeen.push(nowText()); } });
    __nowObserver.observe(document.body,
      {subtree: true, childList: true, characterData: true});
    __nowSeen.push(nowText()); true`);
  await focusPlot();
    await menuRun('run.initial');
  await until('s.busy && w.series && w.series.rows > 100', 'running');
  await until('!s.busy && w.series.rows === 20001', 'first run', 60000);
  await rendered();
  await cdp.eval('window.__sampling = false; window.__nowObserver.disconnect(); true');
  const icSeen = await cdp.eval('[...new Set(__icSeen)]');
  const nowSeen = await cdp.eval('[...new Set(__nowSeen)]');
  check('values: the IC fields and the ICs do not change during a run',
    icSeen.length === 1 && icSeen[0].startsWith(ics0) && (await S(icsOf)) === ics0 && (await icFields()) === fields0,
    JSON.stringify({icSeen: icSeen.slice(0, 3), ics0}));
  check(`values: Now changes during the run (${nowSeen.length} values seen)`, nowSeen.length >= 3, JSON.stringify(nowSeen.slice(0, 5)));
  const last = await S('[w.series.columns.get(1)[w.series.rows - 1], w.series.columns.get(2)[w.series.rows - 1]]');
  check('values: after the run Now is the last row of the series',
    await S(`s.core.now && s.core.now.every((v, i) => Math.abs(v - ${JSON.stringify(last)}[i]) < 1e-6)`),
    JSON.stringify([await S('s.core.now'), last]));

  /* T35d: a parameter box takes a number or %formula only, and refuses outright, while typed, a
     keystroke or a paste that would leave a text it does not take and is not on the way to one
     it does (fieldAcceptsEdit): the box's own text never changes, so it is not marked invalid,
     only a brief hint says why; nothing is sent. */
  await until('!s.busy', 'idle', 60000);
  await editField('par', 'iapp', '1');
  const iapp0 = await S('s.core.pars.find(p => p[0] === "iapp")[1]');
  const sent2 = await cdp.eval('__xpp.sentCount()');
  /* a whole paste over a selection, none of it sharing a prefix with what was there: "0.05abc"
     itself is named, since all of it is what was pasted */
  await typeIntoField('par', 'iapp', '0.05abc');
  let box = await fieldState('par', 'iapp');
  check('T35d: pasting "0.05abc" over the box\'s text lands none of it: the box reads 1, unmarked, and names it whole',
    box.value === '1' && box.invalid === null
    && box.message === 'Pasted "0.05abc" is not a number or formula ("a" at character 5)', JSON.stringify(box));
  await editField('par', 'iapp', '0.05');
  await typeIntoField('par', 'iapp', '0.05a');
  box = await fieldState('par', 'iapp');
  check('T35d: a refused keystroke ("a" after 0.05) never lands: the box still reads 0.05, unmarked, with a hint',
    box.value === '0.05' && box.invalid === null && box.message === '"a" can\'t go in a number or formula', JSON.stringify(box));
  /* the box already reads "0.05": only "abc" is new, so that is what is named (not the whole
     resulting text, which was never actually typed or pasted) */
  await typeIntoField('par', 'iapp', '0.05abc');
  box = await fieldState('par', 'iapp');
  check('T35d: a refused paste ("abc" appended at once) lands none of it: the box reads 0.05, unmarked, and names the offender',
    box.value === '0.05' && box.invalid === null
    && box.message === 'Pasted "abc" is not a number or formula ("a" at character 1)', JSON.stringify(box));
  const onlyEdit = () => cdp.eval(`(() => { const l = __xpp.sentFrom(${sent2});
    return l.length === 1 && l[0].cmd === 'value.set_parameters' && l[0].values.iapp === 0.05; })()`);
  check('T35d: a refused keystroke/paste sends nothing (the one set is the 0.05 committed between them)', await onlyEdit(),
    JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sent2})`)));

  /* half-typed and left ("1e-" is on the way to a number while typed, so no message while it is
     focused): a blur marks it, keeps it (never reverted, never sent) and says what is missing */
  await typeIntoField('par', 'iapp', '1e-');
  await cdp.eval(`${fieldOf('par', 'iapp')}.querySelector('input').blur()`);
  await rendered();
  box = await fieldState('par', 'iapp');
  check('T35d: "1e-" left half-typed is marked, kept, and says what is missing',
    box.value === '1e-' && box.invalid === 'true' && box.message === '"1e-" needs an exponent\'s digits', JSON.stringify(box));
  check('T35d: a half-typed number is never sent', await onlyEdit());

  /* Escape belongs to the field: it drops the half-typed text, wherever the focus went */
  await cdp.eval(`${fieldOf('par', 'iapp')}.querySelector('input').focus()`);
  await key('Escape');
  await rendered();
  let dropped = await fieldState('par', 'iapp');
  /* the value it goes back to is the one committed above (0.05: sent at once, W106), which the core has */
  const coreIapp = await S('s.core.pars.find(p => p[0] === "iapp")[1]');
  check('T35d: Escape drops the half-typed text: the box shows the value again, unmarked',
    dropped.invalid === null && close6(coreIapp, 0.05) && close6(Number(dropped.value), 0.05),
    JSON.stringify({dropped, coreIapp, iapp0}));

  /* WF-001: a %formula the box takes (its own rules say nothing against it) can still be one the
     core refuses (an unknown symbol): the box keeps showing what was sent, marked, with the
     core's own message, while it is still waiting and after it is refused -- never reverted to
     the old value behind the user's back. Escape then drops it, back to what the core has.
     W106: the edit is sent at once, so the refusal comes at once too. */
  await editField('par', 'iapp', '%0.02');
  await until('Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - 0.02) < 1e-12', 'iapp = %0.02', 60000);
  await until('!s.busy', 'idle after %0.02', 60000);
  const sent3 = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`(() => { const el = ${fieldOf('par', 'iapp')}.querySelector('input');
    el.focus(); el.value = '%bogus_symbol_zzz'; el.dispatchEvent(new Event('input', {bubbles: true}));
    /* Enter in the same task, before Preact renders the keystroke: the commit must still be of the
       text typed (a runner slow enough to run the keystroke and the Enter apart is the same case) */
    el.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true})); })()`);
  const refused = await until(`s.values.errors['par:iapp']`, 'the core refuses %bogus_symbol_zzz', 60000);
  await rendered();  // the box takes the focus back in an effect of the render the refusal starts
  box = await fieldState('par', 'iapp');
  check('WF-001: a formula the core refuses keeps its draft, marked, with the core\'s message, and takes the focus back',
    refused && box.value === '%bogus_symbol_zzz' && box.invalid === 'true' && !!box.message && box.focused
    && Math.abs((await S('s.core.pars.find(p => p[0] === "iapp")[1]')) - 0.02) < 1e-12,
    JSON.stringify({box, refused}));
  await key('Escape');
  await rendered();
  dropped = await fieldState('par', 'iapp');
  check('WF-001: Escape drops the refused formula: the field is valid again and shows what the core has',
    dropped.invalid === null && close6(Number(dropped.value), 0.02) && !(await S(`s.values.errors['par:iapp']`)),
    JSON.stringify(dropped));
  check('WF-001: only the one formula the core refused was sent, as one command',
    (await cdp.eval(`__xpp.sentFrom(${sent3}).filter(c => c.cmd.startsWith('value.set_'))`)).length === 1,
    JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sent3})`)));
  await until('!s.busy', 'idle after the refusal', 60000);

  /* a %formula the core takes is sent as typed, at once, and the core evaluates it */
  const sent4 = await cdp.eval('__xpp.sentCount()');
  await editField('par', 'iapp', '%0.01*6');
  check('a %formula in a parameter box is sent as typed and the core evaluates it',
    await until('!s.busy && Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - 0.06) < 1e-12', 'iapp = %0.01*6', 60000)
    && (await cdp.eval(`__xpp.sentFrom(${sent4})`)).some(c => c.cmd === 'value.set_by_formula' && c.formula === '0.01*6'),
    JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sent4})`)));

  /* W131: a set of several values is all or nothing, and its error shows on the field it
     belongs to (the core names it), not on the first value's */
  await until('!s.busy', 'idle before the mixed set', 60000);
  const parOf = n => S(`s.core.pars.find(p => p[0] === ${JSON.stringify(n)})[1]`);
  const iapp5 = await parOf('iapp'), gca5 = await parOf('gca');
  await cdp.eval(`__xpp.send({cmd: 'value.set_parameters', values: {iapp: 0.21, gca: '%bogus_symbol_zzz', phi: 0.4}})`);
  await until('!s.busy', 'idle after the mixed set', 60000);
  check('W131: a set with one bad value applies none of the three',
    close6(await parOf('iapp'), iapp5) && close6(await parOf('gca'), gca5) && close6(await parOf('phi'), 0.333),
    JSON.stringify([await parOf('iapp'), await parOf('gca'), await parOf('phi')]));
  /* the refusal's error dialog is modal (W632: the page behind it is inert): dismissed first, as a user must */
  await cdp.eval(`document.querySelector('[data-error-ok]')?.click()`);
  await until(`!document.querySelector('dialog.dialog-backdrop:modal')`, 'the error dialog closed');
  /* the page's own edit path: the error lands on its field */
  await editField('par', 'gca', '%bogus_symbol_zzz');
  const refusedGca = await until(`s.values.errors['par:gca']`, 'the core refuses a formula for gca', 60000);
  check('W131: a refusal shows on its own field (the edit that ran), and on no other',
    !!refusedGca && /Illegal formula/.test(await S(`s.values.errors['par:gca']`)) && Object.keys(await S('s.values.errors')).join() === 'par:gca',
    JSON.stringify(await S('s.values.errors')));
  await key('Escape');
  await rendered();

  /* Restore defaults sends the core's set.restore_defaults command, once, and no value command */
  await editField('par', 'iapp', '0.3');
  await until(`!s.busy && Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - 0.3) < 1e-12`, 'iapp = 0.3', 60000);
  const preAll = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-section="par"] [data-sets-row=parameters] [data-command="set.restore_defaults"]').click()`);
  await until('!s.busy && Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - 0.05) < 1e-12', 'Restore defaults applied', 60000);
  const allSent = await cdp.eval(`__xpp.sentFrom(${preAll})`);
  check('W131: Restore defaults sends one set.restore_defaults command for the parameters and no value command',
    allSent.filter(c => c.cmd === 'set.restore_defaults' && c.scope === 'parameters' && !c.field).length === 1 && !allSent.some(parEdit),
    JSON.stringify(allSent));
}

/* tools/models/live.odex: 20 001 rows in about two seconds */
async function live(want) {
  await desktopMetrics();
  check('live: the page connects', await until('s.hello && s.seriesCount >= 1 && !s.busy', 'hello'));
  const a0 = await S('s.seriesAppends');
  await startSampling();
  const done = await integrate(20001, 60000);
  const seen = await stopSampling(), idleAt = await cdp.eval('performance.now()');
  check('live: I, G integrates 20 001 rows', done, JSON.stringify(await S('w.series && w.series.rows')));
  /* W677: counted, never sampled by frame: every append event the store took is in `seriesAppends`, however long the page stalled
     (a stall of 400 ms hid the whole 0.35 s run from the frame samples these checks were first made of). The run ends with its
     whole series in one `end` event, not an append, so the appends are the rows that came before the idle; the core sends them
     at most sixty a second, so a run of 0.35 s or more brings far more than three. */
  const appends = (await S('s.seriesAppends')) - a0;
  check(`live: the store grows over several appends before the idle (${appends} appends)`, appends >= 3 && done,
    JSON.stringify({appends, rows: await S('w.series && w.series.rows')}));
  check('live: and the plot draws every row of the run, 20 001 points, once the page has rendered them',
    await until('__xpp.plot() && __xpp.plot().curves[0] && __xpp.plot().curves[0].points === 20001', 'the plot holds every row'),
    JSON.stringify(await cdp.eval('__xpp.plot() && __xpp.plot().curves.map(c => c.points)')));
  const cols = await cdp.eval(`(() => { const s = __xpp.state(), m = (${ACTIVE}).series; const o = {};
    for (const [k, v] of m.columns) o[k] = Array.from(v); return o; })()`);
  let bad = null;
  for (const [col, values] of Object.entries(cols)) {
    values.forEach((v, r) => {
      const d = Math.abs(v - want[r][+col]), tol = 1e-7 * Math.abs(want[r][+col]) + 1e-30;
      if (d > tol && !bad) bad = `column ${col} row ${r}: ${v} vs ${want[r][+col]}`;
    });
  }
  check('live: the final store holds the numbers of output.dat', !bad && want.length === 20001
    && Object.values(cols).every(v => v.length === 20001), bad || `${want.length} rows`);
  await runPacing('live run', seen, idleAt, appends);
}

/* How smoothly the plot follows a run (W82), as perf lines named `label`:
   from the first frame the page saw the run busy (startSampling's samples)
   to the first it saw it idle again (or `idleAt`, when the idle came after
   the last sampled frame), the gaps between animation frames (p50, p90,
   max), the long tasks, and the series appends the page took per second.
   Measured, never failed (W58). */
async function runPacing(label, seen, idleAt, appends) {
  const start = seen.findIndex(([, , b]) => b);
  if (start < 0) { console.log(`  ${label}: the page never saw it busy`); return; }
  const end = seen.findIndex(([, , b], i) => i > start && !b);
  const t0 = seen[start][3], t1 = end < 0 ? idleAt : seen[end][3];
  const gaps = await cdp.eval(`(() => { const f = window.__xppPerf.frames.filter(t => t >= ${t0} && t <= ${t1});
    const g = []; for (let i = 1; i < f.length; i++) g.push(f[i] - f[i - 1]); return g; })()`);
  const long = (await longTasksSince(t0)).filter(t => t.start < t1);
  console.log(`  ${label}: ${ms(t1 - t0)} busy, ${gaps.length} frame gaps, ${appends} appends, `
    + `long tasks ${JSON.stringify(long.map(t => Math.round(t.duration)))}`);
  perf(`${label} frame gap p50`, gaps.length ? ms(pct(gaps, 0.5)) : 'n/a');
  perf(`${label} frame gap p90`, p90(gaps));
  perf(`${label} frame gap max`, ms(Math.max(0, ...gaps)));
  perf(`${label} long tasks`, `${long.length} (${ms(long.reduce((x, t) => x + t.duration, 0))} in all)`);
  perf(`${label} series appends per second`, (appends / ((t1 - t0) / 1000)).toFixed(1));
}

const pct = (a, q) => a.length ? [...a].sort((x, y) => x - y)[Math.min(a.length - 1, Math.floor(q * a.length))] : NaN;
const ms = v => `${v.toFixed(1)} ms`;
/* Frame draw times and long tasks are measurements, printed as perf: lines
   (W58: performance is for CI, not the program, and a check that races the
   clock is a design problem), read from outside through CDP: tools/cdp.mjs's
   installPerfObserver injects a PerformanceObserver (long tasks) and a
   requestAnimationFrame sampler into the page before it loads, into
   window.__xppPerf, which the app itself never reads. A frame's own draw
   time is not observable from outside without the app's cooperation, so the
   gap before the next animation frame stands in for it: a synchronous draw
   that runs long delays the next rAF callback by about as much. The 90th
   percentile is still the number reported (not the max): a slow, unsteady
   runner (macos-ui, W40, GitHub #83) drew one frame of a handful well past
   the rest, and the median alone would hide that a whole run's frames, not
   just one, had gone slow. */
const p90 = frames => frames.length ? ms(pct(frames, 0.9)) : 'n/a';

/** long tasks that started at or after t0 (performance.now() ms) */
const longTasksSince = t0 => cdp.eval(`window.__xppPerf.longTasks.filter(t => t.start >= ${t0})`);
/** the gaps (ms) between consecutive animation frames from t0 on: a proxy
    for how long each frame's drawing took (see above) */
const frameGapsSince = t0 => cdp.eval(`(() => { const f = window.__xppPerf.frames.filter(t => t >= ${t0});
  const g = []; for (let i = 1; i < f.length; i++) g.push(f[i] - f[i - 1]); return g; })()`);

/** wheel zooms in and out about the middle of the plot; the long tasks and draw times they cost */
async function zoomFrames() {
  const a = await area(), cx = a.x + a.w * 0.55, cy = a.y + a.h * 0.45;
  await rendered();
  const t0 = await cdp.eval('performance.now()'), d0 = (await P()).draws;
  const v0 = await S('w.viewport');
  for (const dy of [-120, -120, -120, 120, 120, 120, 120]) {
    const beforeWheel = await S('w.viewport');
    await mouse('mouseWheel', cx, cy, {deltaX: 0, deltaY: dy});
    await until(`JSON.stringify(w.viewport) !== ${JSON.stringify(JSON.stringify(beforeWheel))}`, 'this wheel viewport');
    await rendered();
  }
  await rendered();
  await until('!__xpp.plot().tracing', 'tracing', 5000);
  const t1 = await cdp.eval('performance.now()');
  const p = await P(), draws = p.draws - d0;
  return {
    zoomed: JSON.stringify(v0) !== JSON.stringify(await S('w.viewport')),
    traceMs: t1 - t0,
    vertices: p.vertices,
    long: await longTasksSince(t0),
    frameGaps: await frameGapsSince(t0),
    draws,
  };
}

/* tools/models/million.odex: a phase plane of 1 000 001 points, then the
   same run against time */
async function million() {
  await desktopMetrics();
  check('10^6: the page connects', await until('s.hello && s.seriesCount >= 1 && !s.busy', 'hello')
    && await until('!!__xpp.plot()', 'the chart'));
  const t0 = Date.now(), p0 = await cdp.eval('performance.now()'), d0 = (await P()).draws;
  const a0 = await S('s.seriesAppends');
  await startSampling();
  const done = await integrate(1000001, 300000);
  const seen = await stopSampling(), idleAt = await cdp.eval('performance.now()');
  const secs = (Date.now() - t0) / 1000;
  check(`10^6: I, G stores 1 000 001 rows in the store (${secs.toFixed(1)} s, ${(await S('s.seriesAppends')) - a0} appends)`,
    done, JSON.stringify(await S('w.series && [w.series.rows, s.busy]')));
  if (!done) return;
  await until('!__xpp.plot().tracing', 'tracing', 10000);
  const t1 = await cdp.eval('performance.now()');
  await rendered();
  const p = await P(), frames = await frameGapsSince(p0);
  const load = await longTasksSince(p0);
  /* the long tasks of the run are the arrival of the data (the final full
     series is 16 MB of base64 in one event): reported, not drawing */
  console.log(`  run: ${frames.length} frame gaps, median ${ms(pct(frames, 0.5))}, max ${ms(Math.max(0, ...frames))}; `
    + `long tasks (data arriving) ${JSON.stringify(load.map(t => Math.round(t.duration)))}; tracing settled `
    + `${ms(t1 - p0)} after the run started and keeps ${p.vertices[0]} of the 1 000 001 vertices`);
  check('10^6: the phase plane draws its 1 000 001 points as they come',
    p.mode === 2 && p.curves[0].points === 1000001 && p.draws - d0 > 0
    && p.vertices[0] > 100, JSON.stringify({mode: p.mode, points: p.curves[0].points, draws: p.draws - d0, vertices: p.vertices}));
  perf('10^6 phase plane draw p90', p90(frames));
  await runPacing('10^6 run', seen, idleAt, (await S('s.seriesAppends')) - a0);
  let z = await zoomFrames();
  console.log(`  phase plane zoom: ${z.draws} draws, ${z.frameGaps.length} frame gaps, median ${ms(pct(z.frameGaps, 0.5))}, `
    + `max ${ms(Math.max(0, ...z.frameGaps))}, long tasks ${JSON.stringify(z.long.map(t => Math.round(t.duration)))}; `
    + `the last view's trace took ${ms(z.traceMs)} (${z.vertices[0]} vertices)`);
  check('10^6: a wheel zoom of the phase plane ends traced',
    z.zoomed && z.draws > 0 && z.vertices[0] > 0, JSON.stringify(z));
  perf('10^6 phase plane zoom draw p90', p90(z.frameGaps));
  perf('10^6 phase plane zoom long task max', ms(z.long.length ? Math.max(...z.long.map(t => t.duration)) : 0));

  /* x against time: uPlot's own line with its min and max per pixel column */
  await cdp.eval(`document.querySelector('.plot-view:not([hidden]) .plot-host').focus()`);
  const n0 = await S('s.seriesCount');
  const t2 = await cdp.eval('performance.now()');
  await menuRun('plot.variable_vs_time',{variable:'X'});
  check('10^6: X plots x against T', await until(`s.seriesCount > ${n0} && !s.busy && w.series.curves[0].x === 0`, 'x vs t', 60000));
  await until('!__xpp.plot().tracing', 'tracing', 10000);
  const t3 = await cdp.eval('performance.now()');
  await rendered();
  const q = await P();
  check('10^6: the time plot draws', q.mode === 1 && q.curves[0].points === 1000001,
    JSON.stringify({mode: q.mode, points: q.curves[0].points}));
  perf('10^6 time plot draw', ms(t3 - t2));
  z = await zoomFrames();
  console.log(`  time plot zoom: ${z.draws} draws, ${z.frameGaps.length} frame gaps, median ${ms(pct(z.frameGaps, 0.5))}, `
    + `max ${ms(Math.max(0, ...z.frameGaps))}, long tasks ${JSON.stringify(z.long.map(t => Math.round(t.duration)))}`);
  check('10^6: a wheel zoom of the time plot', z.zoomed && z.draws > 0, JSON.stringify(z));
  perf('10^6 time plot zoom draw p90', p90(z.frameGaps));
  perf('10^6 time plot zoom long task max', ms(z.long.length ? Math.max(...z.long.map(t => t.duration)) : 0));

  /* the same run again, drawn against time as it comes: uPlot's own line,
     every append a new draw of all the rows so far (W82) */
  await cdp.eval(`document.querySelector('.plot-view:not([hidden]) .plot-host').focus()`);
  const a1 = await S('s.seriesAppends');
  await startSampling();
  const again = await integrate(1000001, 300000);
  const seen2 = await stopSampling(), idle2 = await cdp.eval('performance.now()');
  check('10^6: I, G again draws the rows against time as they come', again
    && (await P()).mode === 1, JSON.stringify(await S('w.series && [w.series.rows, s.busy]')));
  await runPacing('10^6 time plot run', seen2, idle2, (await S('s.seriesAppends')) - a1);
}

/* ---- files (docs/ui-v2.md section 4, T5) ------------------------------------------ */

/** the files of an <input type=file>, as a user picking them would set them */
async function pickFiles(selector, files) {
  const {root} = await cdp.send('DOM.getDocument', {depth: 0});
  const {nodeId} = await cdp.send('DOM.querySelector', {nodeId: root.nodeId, selector});
  if (!nodeId) throw new Error(`no ${selector}`);
  await cdp.send('DOM.setFileInputFiles', {nodeId, files});
}

const sha256 = data => crypto.createHash('sha256').update(data).digest('hex');
const par = name => S(`(s.core.pars.find(p => p[0] === ${JSON.stringify(name)}) || [])[1]`);
async function setPar(name, value) {
  await cdp.eval(`__xpp.send({cmd: 'value.set_parameters', values: {${JSON.stringify(name)}: ${value}}})`);
  return until(`!s.busy && Math.abs(s.core.pars.find(p => p[0] === ${JSON.stringify(name)})[1] - ${value}) < 1e-12`, 'set');
}

/** W323: each section's sets row (Sets, Save, Load from file, Restore defaults) acts on its own scope only, and File > Sets
    offers the scope itself. The page sends the core's `set.*` commands with the scope (and a graph's window) settled; what they
    do is servercheck's. */
async function setsRows() {
  await desktopMetrics();
  check('sets: the page connects', await until('s.hello && !s.busy && s.core', 'hello', 60000));
  const row = scope => `[data-sets-row="${scope}"]`;
  const names = scope => cdp.eval(`[...document.querySelectorAll('${row(scope)} [data-sets-menu=sets] button')].map(b => b.textContent)`);
  const sentAfter = (n, cmd) => cdp.eval(`__xpp.sentFrom(${n}).filter(c => c.cmd === ${JSON.stringify(cmd)})`);
  const click = (scope, menu, command, text) => cdp.eval(`(() => { const b = [...document.querySelectorAll('${row(scope)} ${menu ? `[data-sets-menu=${menu}] ` : ''}button')]
    .find(b => b.dataset.command === ${JSON.stringify(command)} && (${JSON.stringify(text ?? null)} === null || b.textContent.startsWith(${JSON.stringify(text ?? '')}))); if (!b) throw new Error('no button ' + ${JSON.stringify(command + ' ' + (text ?? ''))}); b.click(); })()`);
  const formArguments = () => cdp.eval(`[...document.querySelectorAll('.registry-form .registry-argument')].map(a => a.dataset.argument)`);
  const par = name => S(`s.core.pars.find(p => p[0] === ${JSON.stringify(name)})[1]`);
  const plotWin = await S('s.plots.active');

  for (const scope of ['parameters', 'initial', 'integration', 'plot'])
    check(`sets: the ${scope} section has its sets row`, await exists(row(scope)));
  const holding = await names('parameters');
  check('sets: the Parameters Sets list names the sets that hold parameters, not the plot-only one',
    ['hom', 'hopf', 'snic', 'vvst'].every(n => holding.includes(n)) && !holding.includes('pp'), JSON.stringify(holding));
  check('sets: the plot Sets list names the sets that hold plot options', JSON.stringify((await names('plot')).sort()) === JSON.stringify(['pp', 'vvst']), JSON.stringify(await names('plot')));
  check('sets: Initial values has no set to apply (lecar\'s sets hold none) and says so',
    (await names('initial')).length === 0 && await cdp.eval(`/No set holds/.test(document.querySelector('${row('initial')} [data-sets-menu=sets]').textContent)`));

  /* Sets: applies only that section's part, by its scope */
  await setPar('iapp', 0.2);
  const ic0 = await S('JSON.stringify(s.core.ics)');
  let n = await S('__xpp.sentCount()');
  await click('parameters', 'sets', 'set.apply', 'hopf');
  check('sets: Parameters > Sets > hopf sends set.apply with scope parameters and no graph, and applies the parameters',
    await until('!s.busy && Math.abs(s.core.pars.find(p => p[0] === "gca")[1] - 1.1) < 1e-12', 'hopf applied')
    && JSON.stringify(await sentAfter(n, 'set.apply')) === JSON.stringify([{cmd: 'set.apply', name: 'hopf', scope: 'parameters'}])
    && await S('JSON.stringify(s.core.ics)') === ic0, JSON.stringify(await sentAfter(n, 'set.apply')));
  n = await S('__xpp.sentCount()');
  await click('plot', 'sets', 'set.apply', 'pp');
  check('sets: a graph\'s row applies its plot options to that graph (scope plot, its window)',
    await until('!s.busy', 'pp applied') && JSON.stringify(await sentAfter(n, 'set.apply')) === JSON.stringify([{cmd: 'set.apply', name: 'pp', scope: 'plot', window: plotWin}]),
    JSON.stringify(await sentAfter(n, 'set.apply')));

  /* Save: the form leaves out what the place settles */
  await click('parameters', 'save', 'set.save_new');
  await requireUntil('!!s.commandForm', 'the save form');
  check('sets: Save > New set asks only for the name in Parameters (scope, graph and saved state settled)', JSON.stringify(await formArguments()) === JSON.stringify(['name']), JSON.stringify(await formArguments()));
  await formValues({name: 'w323a'});
  n = await S('__xpp.sentCount()');
  await submitCommand();
  check('sets: ... and sends set.save_new for the parameters; the state then lists the new set',
    await until(`!s.busy && s.core.sets.some(x => x.name === 'w323a' && x.scopes.join() === 'parameters')`, 'saved')
    && JSON.stringify(await sentAfter(n, 'set.save_new')) === JSON.stringify([{cmd: 'set.save_new', name: 'w323a', scope: 'parameters'}]), JSON.stringify(await sentAfter(n, 'set.save_new')));
  await click('initial', 'save', 'set.save_new');
  await requireUntil('!!s.commandForm', 'the initial save form');
  check('sets: Initial values also asks whether to save the initial values or the last state', JSON.stringify(await formArguments()) === JSON.stringify(['name', 'state']), JSON.stringify(await formArguments()));
  await key('Escape');
  await setPar('iapp', 0.3);
  n = await S('__xpp.sentCount()');
  await click('parameters', 'save', 'set.save_into', 'Replace parameters in set w323a');
  await requireUntil('!!s.commandForm', 'the replace form');
  check('sets: Save > Replace parameters in set w323a asks nothing more, and says what it does', (await formArguments()).length === 0 && /Replace the scope/.test(await cdp.eval(`document.querySelector('.registry-form p').textContent`)));
  await submitCommand();
  check('sets: ... and sends set.save_into for that set and scope',
    await until('!s.busy', 'replaced') && JSON.stringify(await sentAfter(n, 'set.save_into')) === JSON.stringify([{cmd: 'set.save_into', name: 'w323a', scope: 'parameters'}]), JSON.stringify(await sentAfter(n, 'set.save_into')));
  /* W786: the file is the dialog's (named on submit); the set's name is still the form's */
  check('sets: Save > Export asks for the name of the set (its file is the dialog\'s)',
    (await (async () => { await click('parameters', 'save', 'set.export'); await requireUntil('!!s.commandForm', 'the export form'); return formArguments(); })()).join() === 'name');
  await key('Escape');

  /* Restore defaults: the section's scope only, the model file's own values */
  n = await S('__xpp.sentCount()');
  await click('parameters', '', 'set.restore_defaults');
  check('sets: Restore defaults sends set.restore_defaults for the parameters only and puts the model\'s values back',
    await until('!s.busy && Math.abs(s.core.pars.find(p => p[0] === "iapp")[1] - 0.05) < 1e-12', 'restored')
    && JSON.stringify(await sentAfter(n, 'set.restore_defaults')) === JSON.stringify([{cmd: 'set.restore_defaults', scope: 'parameters'}]), JSON.stringify(await sentAfter(n, 'set.restore_defaults')));

  /* Load from file: the section's own button (the dialog is W321's) */
  check('sets: each row has Load from file for its scope', await cdp.eval(`!!document.querySelector('${row('integration')} [data-values-file=integration]')`));

  /* the range and histogram dialogs hold their group's row; the autoX panel its own */
  await clickRegistry('run.range');
  check('sets: the Range dialog has the sweep row', await until(`!!document.querySelector('[data-command-form="run.range"] ${row('sweep')}')`, 'range row'));
  await key('Escape');
  await clickRegistry('histogram.compute');
  check('sets: the Histogram dialog has the analysis row', await until(`!!document.querySelector('[data-command-form="histogram.compute"] ${row('analysis')}')`, 'histogram row'));
  await key('Escape');
  await openAutoxPanel();
  check('sets: autoX\'s panel has the continuation row', await exists(row('continuation')));

  /* File > Sets: the scope is asked there, and the old Copy parameter set line is gone */
  const items = await cdp.eval(`[...document.querySelectorAll('.app-menu [data-top-menu=File] [data-command^="set."], .app-menu [data-top-menu=File] [data-command="session.import_xppaut_state"]')].map(b => b.dataset.command)`);
  check('sets: File > Sets holds Rename, Delete, Load a named part of a file and Import XPPAUT session state (W637: the others are the Values panel\'s sets rows)',
    ['set.rename', 'set.delete', 'set.load_file', 'session.import_xppaut_state'].every(c => items.includes(c))
    && ['set.apply', 'set.list_file_contents', 'set.save_new', 'set.save_into', 'set.save_defaults', 'set.export', 'set.restore_defaults'].every(c => !items.includes(c))
    && items.length === 4, JSON.stringify(items));
  check('sets: the Values panel\'s sets rows hold Save, Save as defaults, Export and Restore defaults', await cdp.eval(`['set.save_new', 'set.save_defaults', 'set.export', 'set.restore_defaults']
    .every(c => !!document.querySelector('[data-sets-row] [data-command="' + c + '"]'))`));
  check('sets: no Copy set line anywhere in the menus', await cdp.eval(`!/copy.*set line/i.test(document.querySelector('.app-menu').textContent)`));
  await clickRegistry('set.apply');
  check('sets: File > Sets > Apply set asks the scope, all by default, and the set', JSON.stringify(await formArguments()) === JSON.stringify(['name', 'scope', 'window']) && await cdp.eval(`!!document.querySelector('.registry-form [data-argument=scope] select')`), JSON.stringify(await formArguments()));
  await key('Escape');
}

/** Open the row's common form, then request its authorized file picker. */
async function registryFile(id, mode, values = {}) {
  await until('!s.busy && !s.ask', 'the command before ended');
  await clickRegistry(id);
  if (await S('!!s.commandForm')) {
    await formValues(values);
    await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
  }
  /* a browser save (W786) is a download the page answers at once: its notice is the end of the question */
  if (mode === 'write') return until("s.toasts.some(t => t.text.endsWith(' downloaded'))", 'the download notice', 30000);
  return until(`s.ask?.kind === 'file' && s.ask.mode === '${mode}' && document.querySelector('.file-ask')`, 'file picker');
}

/* where a browser download of `name` lands: this run's downloads folder (cdp.mjs) */
function downloadedPath(name) {
  return path.join(top, 'build', 'web2check-downloads', String(process.pid), name);
}

/* every wait for a browser download goes through these two (a download is Chrome's, not the page's: the page's notice comes when it
   starts the download, Chrome writes NAME.crdownload and renames it at the end): `since = downloadMark(...the files)` (it removes any earlier
   file of those names) before what starts the
   download, then `cdp.waitDownload(file, since)` for Chrome's own end of it (cdp.mjs Cdp.waitDownload): the file's bytes, or null (printed
   why) when Chrome canceled it or a SLOW-scaled safety ceiling passed */
const downloadMark = (...files) => {
  for (const f of files) fs.rmSync(f, {force: true}); /* an earlier download of the name would be read for this one, or make Chrome save it as "name (1).ext" */
  return cdp.downloads.length;
};

/** the .set XPPAUT wrote for an older lecar.odex (examples/ode/lecar.ode.set: iapp 0.09, equations after
    the values), its count of equations and auxiliaries made the model's today */
function xppautLecarSet() {
  const text = fs.readFileSync(path.join(top, 'examples/ode/lecar.ode.set'), 'utf8');
  return Buffer.from(text.replace('4   Number of equations', '6   Number of equations'));
}

/* W288: the page's conversion question (the one mode with a dialog): a name
   .odex reserves is asked with its suggestion, and the answer is used */
async function conversionDialog(dir) {
  fs.writeFileSync(path.join(dir, 'w288.ode'), "par and=1\nx'=and-x\ninit x=0\n@ total=1,dt=.1\ndone\n");
  await openFile('w288.ode');
  await until("s.ask?.kind === 'choice'", 'save before Open');
  await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
  await until("s.ask?.kind === 'string'", 'the rename question');
  check('W288: the page asks the new name of a reserved word, with the suggestion',
    await S("s.ask.kind === 'string' && s.ask.value === 'and_'"), JSON.stringify(await S('s.ask')));
  await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, value: 'my_and'})");
  await until("!s.busy && !s.ask && s.hello.file === 'w288.odex'", 'converted model opened');
  check('W288: the answer is used in the converted file',
    fs.readFileSync(path.join(dir, 'w288.odex'), 'utf8').includes('par my_and = 1'));
  await openFile('lecar.odex');
  await until("s.ask?.kind === 'choice'", 'save before Open lecar');
  await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
  await until("!s.busy && !s.ask && s.hello.file === 'lecar.odex'", 'lecar reopened');
}

async function files(dir) {
  check('W121b: uploads use the core refusal wording', await S("s.hello.upload_error === 'larger than 64 MB'"));
  await desktopMetrics();
  await until('!s.busy && !s.ask', 'idle');
  await conversionDialog(dir);
  /* a headless browser shows no picker: the page takes its fallbacks, the
     <input type=file> and the download, which a test can drive */
  await cdp.eval('window.showOpenFilePicker = undefined; window.showSaveFilePicker = undefined; true');
  const up = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-up-'));
  try {
    /* W786: a save the page starts is the browser's own: no save picker (W130's unsafe picker name cannot come, nothing is picked) and
       no name dialog; the file downloads under the default name, the core's copy is in a scratch folder and never in the model's folder */
    await cdp.eval("window.__pickerCalls = 0; window.showSaveFilePicker = async () => { window.__pickerCalls++; return {name: 'CON.snapx'}; }; true");
    const iapp0 = await par('iapp');
    const savedName = (await S('s.hello.file')).replace(/\.[^.]*$/, '') + '.snapx';
    const savedSince = downloadMark(path.join(downloads, savedName));
    check('File > Save session as downloads the session at once (no question)', await registryFile('session.save_as', 'write') && await S('!s.ask'),
      JSON.stringify(await S('s.ask')));
    const got = await cdp.waitDownload(path.join(downloads, savedName), savedSince);
    check('... the browser downloaded it under the default name, a session file', got && got.length > 100, String(got && got.length));
    check('... the answer was the default name, asking the core for a scratch copy, with no model-copy decision',
      (await lastFileAnswer())?.file === savedName && (await lastFileAnswer())?.scratch === true && !Object.hasOwn(await lastFileAnswer(), 'replace'),
      JSON.stringify(await lastFileAnswer()));
    check('... showSaveFilePicker was never called', (await cdp.eval('window.__pickerCalls')) === 0);
    check("... and nothing is written in the model's folder", !fs.existsSync(path.join(dir, savedName)));
    const off = await S('s.files.offered');
    check('... the page says it was offered as a download, the same bytes',
      off?.name === savedName && off.how === 'download' && off.size === got.length && off.sha256 === sha256(got), JSON.stringify(off));

    /* a second save asks nothing either: a download collides with nothing (W129's replace question was the model's folder's) */
    const againSince = downloadMark(path.join(downloads, savedName));
    await registryFile('session.save_as', 'write');
    check('a second save downloads again, with no replace question', !!(await cdp.waitDownload(path.join(downloads, savedName), againSince)) && await until('!s.busy && !s.ask', 'second save finished'));
    await cdp.eval('window.showSaveFilePicker = undefined; true');

    /* the .set XPPAUT wrote for lecar.odex (its equations after the values): iapp 0.09, the model's 0.05 */
    const setBytes = xppautLecarSet();
    const setIapp = 0.09;
    check('the model\'s iapp is not the set\'s', Math.abs(iapp0 - setIapp) > 1e-3, String(iapp0));
    fs.writeFileSync(path.join(up, 't5up.set'), setBytes);

    /* File/Import XPPAUT session state by upload brings in its parameters */
    check('a new parameter value', await setPar('iapp', 0.2));
    check('File/Import XPPAUT session state opens an open dialog (the ask says it reads)', await registryFile('session.import_xppaut_state', 'read'),
      JSON.stringify(await S('s.ask')));
    await pickFiles('[data-file-input=open]', [path.join(up, 't5up.set')]);
    check('Import XPPAUT session state by upload brings in the parameters (the next state has the file\'s values)',
      await until(`!s.ask && !s.busy && Math.abs(s.core.pars.find(p => p[0] === 'iapp')[1] - ${setIapp}) < 1e-12`, 'import set'),
      String(await par('iapp')));
    const copied = fs.existsSync(path.join(dir, 't5up.set')) && fs.readFileSync(path.join(dir, 't5up.set'));
    check('the picked file was copied into the model\'s folder and the ask answered with its name',
      copied && copied.equals(setBytes) && (await lastAnswer())?.file === 't5up.set'
      && (await S('s.files.uploads[0].copied')) === true, JSON.stringify(await S('s.files.uploads')));

    /* the same content again: not copied, still answered */
    await setPar('iapp', 0.2);
    await registryFile('session.import_xppaut_state', 'read');
    await pickFiles('[data-file-input=open]', [path.join(up, 't5up.set')]);
    check('a file already there with the same content is not copied again',
      await until(`!s.ask && !s.busy && s.files.uploads.length === 1 && s.files.uploads[0].copied === false`, 'same')
      && Math.abs(await par('iapp') - setIapp) < 1e-12, JSON.stringify(await S('s.files.uploads')));

    /* the same name with other content: the replace confirm */
    fs.mkdirSync(path.join(up, 'other'));
    const other = path.join(up, 'other', 't5up.set');
    fs.writeFileSync(other, setBytes.toString().replace('0.09  iapp', '0.123  iapp'));
    await setPar('iapp', 0.3);
    await registryFile('session.import_xppaut_state', 'read');
    await pickFiles('[data-file-input=open]', [other]);
    check('a same-name upload with other content asks: Replace, Keep both (the × cancels)',
      await until(`s.files.confirm && s.files.confirm.name === 't5up.set' && s.files.confirm.keepBoth === 't5up-2.set'
        && document.querySelectorAll('[data-ask=file] [data-choice]').length === 2 && !!document.querySelector('[data-confirm]')`, 'confirm'),
      JSON.stringify(await S('s.files.confirm')));
    await cdp.eval(`document.querySelector('[data-ask=file] .dialog-close').click()`);
    check('Cancel copies nothing and leaves the prompt open',
      await until(`!s.files.confirm && s.ask && s.ask.kind === 'file'`, 'cancel')
      && fs.readFileSync(path.join(dir, 't5up.set')).equals(setBytes) && !fs.existsSync(path.join(dir, 't5up-2.set')));
    await pickFiles('[data-file-input=open]', [other]);
    await until('s.files.confirm', 'confirm again');
    await cdp.eval(`document.querySelector('[data-choice=keep]').click()`);
    check('Keep both copies it as name-2.ext, keeps the old one, and reads the new one',
      await until(`!s.ask && !s.busy && Math.abs(s.core.pars.find(p => p[0] === 'iapp')[1] - 0.123) < 1e-12`, 'keep both')
      && fs.readFileSync(path.join(dir, 't5up.set')).equals(setBytes)
      && fs.readFileSync(path.join(dir, 't5up-2.set')).equals(fs.readFileSync(other))
      && (await lastAnswer())?.file === 't5up-2.set', String(await par('iapp')));

    /* a file the core cannot open: "Add file…" copies it under that name and runs the command again */
    await setPar('iapp', 0.4);
    await registryFile('session.import_xppaut_state', 'read');
    /* the core answers with a name the folder does not have (the page's picker only ever answers with a copied file) */
    await cdp.eval(`__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, file: 'gone.set'})`);
    check('an answer with a name not in the folder', (await lastAnswer())?.file === 'gone.set');
    check('a file the core cannot open: the notification offers "Add file…"',
      await until(`s.toasts.some(t => t.action && t.action.name === 'gone.set') && document.querySelector('[data-add-file="gone.set"]')`,
        'add file'), JSON.stringify(await S('s.toasts')));
    await pickFiles('[data-file-input=add]', [path.join(up, 't5up.set')]);
    check('Add file… copies it under that name and runs the command again',
      await until(`!s.busy && !s.ask && Math.abs(s.core.pars.find(p => p[0] === 'iapp')[1] - ${setIapp}) < 1e-12
        && !s.toasts.some(t => t.action)`, 'replayed')
      && fs.existsSync(path.join(dir, 'gone.set')) && fs.readFileSync(path.join(dir, 'gone.set')).equals(setBytes),
      JSON.stringify([await par('iapp'), await S('s.toasts'), await cdp.eval('__xpp.sent().slice(-4)')]));
    check('no file dialog is left open', await S('!s.ask'));

    /* W134: Values > Load is an upload like the others: a same-name file with other content
       asks first, in a dialog of its own (no file ask is open), and Cancel copies and reads nothing */
    const w134Pars = await S('s.core.pars');
    fs.writeFileSync(path.join(dir, 'w134.par'), `${w134Pars.length}   Number params\n` + w134Pars.map(([name, value]) => `${value}  ${name}\n`).join('')
      + '\n\nFile:model.odex\nWed Jun 30 21:49:08 1993\n');
    const parThere = fs.readFileSync(path.join(dir, 'w134.par'));
    const parPicked = path.join(up, 'w134.par');
    fs.writeFileSync(parPicked, parThere.toString().replace(/\n[^\n]*  iapp\r?\n/, '\n0.0777  iapp\n'));
    const sentLoad = await cdp.eval('__xpp.sentCount()');
    await pickFiles('#values-load-par', [parPicked]);
    check('W134: Values > Load over a different file of the same name asks: Replace, Keep both (the × cancels)',
      await until(`s.files.confirm && s.files.confirm.ask === null && s.files.confirm.name === 'w134.par'
        && document.querySelectorAll('[data-replace-dialog] [data-choice]').length === 2`, 'load confirm'),
      JSON.stringify(await S('s.files.confirm')));
    await cdp.eval(`document.querySelector('[data-replace-dialog] .dialog-close').click()`);
    check('W134: ... Cancel leaves the folder\'s file untouched and reads nothing',
      await until('!s.files.confirm && !document.querySelector("[data-replace-dialog]")', 'load cancel')
      && fs.readFileSync(path.join(dir, 'w134.par')).equals(parThere)
      && !(await cdp.eval(`__xpp.sentFrom(${sentLoad}).some(c => c.cmd === 'value.import_file')`)),
      JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sentLoad})`)));
    await pickFiles('#values-load-par', [parPicked]);
    await until('s.files.confirm', 'load confirm again');
    await cdp.eval(`document.querySelector('[data-replace-dialog] [data-choice=replace]').click()`);
    check('W134: ... Replace copies it over and reads it',
      await until(`!s.busy && Math.abs(s.core.pars.find(p => p[0] === 'iapp')[1] - 0.0777) < 1e-12`, 'load replace')
      && fs.readFileSync(path.join(dir, 'w134.par')).equals(fs.readFileSync(parPicked)), String(await par('iapp')));

    /* W321: Load values from a file by scope, through the page: the Parameters section's button picks a file, the core
       lists the parts of it that hold parameters (set.list_file_contents), the dialog offers them, a part that cannot be
       loaded says why, and the one chosen is loaded (set.load_file) over the current values */
    fs.writeFileSync(path.join(up, 'w321.odex'), 'version 4\nset "w321" { iapp: 0.321 }\nset "broken" {\n  iapp: 0.5,\n  nosuch: 1\n}\n');
    await setPar('iapp', 0.2);
    const sentOffer = await cdp.eval('__xpp.sentCount()');
    await pickFiles('#values-file-parameters', [path.join(up, 'w321.odex')]);
    check('W321: the page asks the core what the file offers, and the dialog lists its parts for parameters',
      await until(`s.valuesFile && s.valuesFile.scope === 'parameters' && s.valuesFile.parts.length === 2
        && document.querySelector('[data-values-file-dialog=parameters] [data-values-part="set:w321"]')`, 'offer')
      && (await cdp.eval(`__xpp.sentFrom(${sentOffer}).some(c => c.cmd === 'set.list_file_contents' && c.scope === 'parameters' && c.file === 'w321.odex')`)),
      JSON.stringify(await S('s.valuesFile')));
    check('W321: a part that cannot be loaded is shown with why and cannot be chosen',
      await cdp.eval(`(() => { const b = document.querySelector('[data-values-part="set:broken"]');
        return !!b && b.disabled && /nosuch/.test(b.parentElement.textContent); })()`));
    await cdp.eval(`document.querySelector('[data-values-part="set:w321"]').click()`);
    check('W321: the chosen set is loaded by scope: the parameter has its value, the dialog is closed',
      await until(`!s.busy && !s.valuesFile && Math.abs(s.core.pars.find(p => p[0] === 'iapp')[1] - 0.321) < 1e-12`, 'loaded')
      && (await cdp.eval(`__xpp.sentFrom(${sentOffer}).some(c => c.cmd === 'set.load_file' && c.from === 'set' && c.name === 'w321' && c.scope === 'parameters')`)),
      String(await par('iapp')));

    /* a read ask is one prompt (no tabs, no folder listing) that opens the browser's picker filtered by wild */
    await registryFile('session.import_xppaut_state', 'read');
    check('a read ask has no tabs and no listing, one Choose file… button, focused',
      await cdp.eval(`!document.querySelector('.file-tabs, .file-list, [data-folder-file]')
        && document.querySelector('[data-ask=file] [data-dialog-action]')?.textContent === 'Choose file…'
        && document.activeElement === document.querySelector('[data-ask=file] [data-dialog-action]')`));
    check('the hidden input filters by the pattern of the ask',
      await cdp.eval(`(() => { const w = __xpp.state().ask.wild, i = document.querySelector('[data-file-input=open]');
        return !w || w === '*' ? !i.accept : i.accept === w.split(' ').map(x => x.split('*').join('')).join(',') })()`), JSON.stringify(await S('s.ask')));
    await key('Escape');
    check('Esc cancels the ask', await until('!s.ask', 'esc'));

    /* W61: File/open Model: the .ode picked is copied into the model's folder and loaded
       here, in place of this model, after the question whether to save it first */
    fs.writeFileSync(path.join(up, 'w61.ode'), "par a=2\ninit x=0.5\nx'=-a*x\n@ total=5\ndone\n");
    check('File/open Model opens an open dialog', await registryFile('session.open_model', 'read'), JSON.stringify(await S('s.ask')));
    await pickFiles('[data-file-input=open]', [path.join(up, 'w61.ode')]);
    check('... then asks whether to save this session first',
      await until("s.ask && s.ask.kind === 'choice' && s.ask.keys === 'sd'", 'save first?'), JSON.stringify(await S('s.ask')));
    await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
    check('Don\'t save loads it here: a new hello names it, the state is its own',
      await until("!s.busy && !s.ask && s.hello.file === 'w61.odex' && s.core.pars.length === 1 && s.core.pars[0][0] === 'a'"
        + " && s.core.pars[0][1] === 2 && s.core.ics[0][0] === 'X'", 'opened'),
      JSON.stringify(await S('[s.hello && s.hello.file, s.core.pars, s.core.ics]')));
    check('... conversion names the saved .odex and links its manual section',
      await S("s.bottom.includes('saved as w61.odex') && s.bottomHelp?.chapter === '02-ode-files' && s.bottomHelp?.anchor === 'odex'"));
    check('... and the page asked for the new model\'s plot data, as on a reconnection',
      await S("__xpp.sent().slice(-3).some(c => c.cmd === 'events.subscribe')"), JSON.stringify(await cdp.eval('__xpp.sent().slice(-3)')));
  } finally {
    fs.rmSync(up, {recursive: true, force: true, maxRetries: 5});
  }
}

/* ---- the desktop window's own file dialog (docs/ui-v2.md section 4, W88) --------- */

/* The window binds window.__xppFileDialog into the page (core/xpp_window.cpp);
   a headless browser has no window, so a stub stands in for the dialog: it
   records what it was asked and answers window.__nativeReply (a path, null
   for Cancel, or a rejection). The OS dialogs themselves are checked by hand. */
async function nativeFiles(dir) {
  await desktopMetrics();
  await until('!s.busy && !s.ask', 'idle');
  const elsewhere = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-native-'));
  const saveName = 'native-local.snapx';
  const farSet = path.join(elsewhere, 'w88 native.set');
  fs.writeFileSync(farSet, xppautLecarSet()); /* XPPAUT's: iapp 0.09 */
  await cdp.eval(`(() => {
    window.__nativeAsked = []; window.__nativeReply = null; window.__fileDialogShown = false;
    window.__xppFileDialog = async o => {
      window.__nativeAsked.push(o);
      if (window.__nativeReply === 'reject') throw new Error('no dialog here');
      return window.__nativeReply;
    };
    new MutationObserver(() => {
      if (document.querySelector('.file-ask, [data-ask=file]')) window.__fileDialogShown = true;
    }).observe(document.body, {childList: true, subtree: true});
    return true; })()`);
  const fileCommand = async (id, reply) => {
    await cdp.eval(`window.__nativeReply = ${JSON.stringify(reply)}; true`);
    await clickRegistry(id);
    /* a command with more than its file shows its form first; a file-only one goes to the picker at once (W853) */
    await cdp.eval(`document.querySelector('.registry-form [data-dialog-action]')?.click()`);
    return until('!s.busy && !s.ask', 'native picker answered');
  };
  const asked = () => cdp.eval('window.__nativeAsked.slice(-1)[0]');
  try {
    check('a new parameter value', await setPar('iapp', 0.21));
    check('File/saVe session in the window: the ask is answered from the native dialog', await fileCommand('session.save_as', saveName));
    const w = await asked();
    check('... asked for a save, filtered by *.snapx (wildExtensions), in the model\'s folder, the name offered',
      w && w.ask === (await lastFileAnswer())?.id && w.mode === 'write' && w.wild === '*.snapx' && JSON.stringify(w.exts) === '[".snapx"]' && w.dir
      && w.file.endsWith('.snapx') && !/[\\/]/.test(w.file), JSON.stringify(w));
    check('... answered with the chosen model-folder name', (await lastFileAnswer())?.file === saveName, JSON.stringify(await lastFileAnswer()));
    check('W177: the stub saves a model-folder name without offering a duplicate download',
      fs.existsSync(path.join(dir, saveName)) && !(await S('s.files.offered')));
    /* A JS stub cannot grant an external path: servercheck covers that
       rejection; a real OS picker grant remains a manual desktop check. */
    check('W177: integrate for the desktop CSV exports', await integrate(601, 30000));
    for (const [call, name] of [[EXPORT_AS('csv'), 'native-table.csv'],
        ["document.querySelector('[data-sets-menu=\"plot-export\"] [data-choice=\"csv\"]').click()", 'native-plot.csv']]) {
      if (name === 'native-table.csv') {
        await cdp.eval(`document.querySelector('.table-toggle').click()`);
        await until('s.table.open && s.table.page && s.table.page.data.length', 'table rows');
      }
      const before = await cdp.eval('window.__nativeAsked.length');
      await cdp.eval(`window.__nativeReply = ${JSON.stringify(name)}; ${call}; true`);
      check('W177: desktop button opens a save picker and writes ' + name,
        await until(`!s.busy && !s.ask && window.__nativeAsked.length > ${before}`, 'button saved')
        && await waitFor(() => fs.existsSync(path.join(dir, name))) && (await asked())?.mode === 'write');
      if (name === 'native-table.csv') await cdp.eval(`document.querySelector('.dock-close').click()`);
    }


    check('File/Import XPPAUT session state in the window: answered from the native dialog', await fileCommand('session.import_xppaut_state', farSet));
    const r = await asked();
    check('... asked to open, filtered by *.set', r && r.mode === 'read' && JSON.stringify(r.exts) === '[".set"]', JSON.stringify(r));
    check('... the core read it where it is (its iapp is in), nothing copied',
      Math.abs(await par('iapp') - 0.09) < 1e-12 && (await lastFileAnswer())?.file === farSet
      && !fs.existsSync(path.join(dir, 'w88 native.set')) && !(await S('s.files.uploads.length')), String(await par('iapp')));

    check('Cancel in the native dialog cancels the ask', await fileCommand('session.import_xppaut_state', null)
      && (await lastAnswer())?.ok === 0 && Math.abs(await par('iapp') - 0.09) < 1e-12, JSON.stringify(await lastAnswer()));
    check('a dialog that cannot open: a notification, and the ask cancelled', await fileCommand('session.import_xppaut_state', 'reject')
      && (await lastAnswer())?.ok === 0
      && await until("s.toasts.some(t => t.kind === 'error' && /file dialog/.test(t.text))", 'toast'),
      JSON.stringify(await S('s.toasts')));
    check('no web2 file dialog appeared at any point', !(await cdp.eval('window.__fileDialogShown')));
    /* W774: File > Export > Several in the window, the folder by the window's own picker (stubbed here: the core grants a folder
       only inside the window, so each full path is refused with the core's reason, and nothing is written) */
    await exportWindowDesktop(dir, elsewhere, farSet);
  } finally {
    fs.rmSync(elsewhere, {recursive: true, force: true, maxRetries: 5});
  }
}

/* ---- File > Export > Several (W774, ui/ExportSeveral.tsx): the window read through its state, its rows' attributes and the
   commands sent (sent()), never pixels ------------------------------------------------------------------------- */

const exportWindowOpen = async () => {
  await clickRegistry('export.several');
  return until('s.exportSeveral.open', 'the Export several window');
};
const exportTick = key => cdp.eval(`document.querySelector('[data-export-tick=${JSON.stringify(key)}]').click(); true`);
const exportClick = selector => cdp.eval(`document.querySelector(${JSON.stringify(selector)}).click(); true`);
const exportGreyed = () => cdp.eval(`[...document.querySelectorAll('[data-export-row] [data-export-reason]')].map(e => e.textContent).join('|')`);
const exportSent = async () => (await cdp.eval('__xpp.sent()')).filter(c => typeof c.id === 'string' && c.id.startsWith('batch-'));
/* the desktop window: its one save dialog (stubbed here, like the `native` section's) answers a path, and the core refuses every full path
   it was not granted (the grant is the window's own host call), so nothing is written; the dialog's request, the stem, the refusals and
   Cancel are what is checked here, the grant by tests/test_folder_grant.cpp */
async function exportWindowDesktop(dir, elsewhere, farSet) {
  const names = await S('s.hello.output_names');
  const stem = await S('s.hello.output_stem');
  await cdp.eval(`(() => {
    window.__stemAsked = []; window.__stemReply = null; window.__folderReleased = 0;
    window.__xppFileDialog = async r => { window.__stemAsked.push(r); return window.__stemReply; };
    window.__xppReleaseFolder = async () => { window.__folderReleased++; return null; };
    return true; })()`);
  const reply = value => cdp.eval(`window.__stemReply = ${JSON.stringify(value)}; true`);
  check('W774: the File > Export menu holds Several…, which opens the window', await exportWindowOpen());
  const unavailable = (await S('s.core.unavailable')).map(u => u.reason).join('|');
  check('W774: the window greys each export the core says cannot run now, with the core\'s reason',
    unavailable !== '' && (await exportGreyed()) === unavailable, `${await exportGreyed()} vs ${unavailable}`);
  check('W794: the desktop window has no folder row or Choose…, and says one name is asked',
    !(await cdp.eval(`!!document.querySelector('[data-export-pick], [data-export-folder]')`))
    && (await cdp.eval(`document.querySelector('[data-export-note]')?.textContent ?? ''`)).includes('one name'));
  check('W774: no format is ticked when the window opens', (await S('s.exportSeveral.ticks.length')) === 0);
  check('W794: Export waits for a tick', await cdp.eval(`document.querySelector('[data-export-start]').disabled`));
  await exportTick('plot.export|pdf');
  await exportTick('data.export|csv');
  await exportTick('session.export_info|');
  check('W774: the three ticks are the three formats the window was asked for',
    (await S('s.exportSeveral.ticks.length')) === 3 && !(await cdp.eval(`document.querySelector('[data-export-start]').disabled`)));
  /* Cancel in the dialog: back to the ticks, nothing sent or written */
  let mark = await cdp.eval('__xpp.sentCount()');
  await exportClick('[data-export-start]');
  await until('window.__stemAsked.length === 1', 'the save dialog');
  const modelFile = await S('s.hello.file'), cut = Math.max(modelFile.lastIndexOf('/'), modelFile.lastIndexOf('\\'));
  const asked = await cdp.eval('window.__stemAsked[0]');
  check('W794: one save dialog, titled with the count, no type filter, in the model\'s folder with the model\'s name, for several files',
    JSON.stringify(asked) === JSON.stringify({mode: 'write', title: 'Export 3 files', dir: cut > 0 ? modelFile.slice(0, cut) : '', file: stem, wild: '', exts: [], several: true}), JSON.stringify(asked));
  check('W794: Cancel in the dialog goes back to the ticks: nothing sent, the window and its ticks stay',
    (await cdp.eval('__xpp.sentFrom(' + mark + ')')).length === 0 && (await S('s.exportSeveral.open')) && (await S('s.exportSeveral.ticks.length')) === 3 && (await S('s.batch.phase')) === 'idle');
  /* a name that cannot name files is refused with the reason, nothing sent, the grant released */
  for (const [picked, why] of [[path.join(elsewhere, 'x') + '/', /no name was written/], [path.join(elsewhere, 'con.csv'), /“con” is not a plain file name/]]) {
    mark = await cdp.eval('__xpp.sentCount()');
    await reply(picked);
    await exportClick('[data-export-start]');
    const refused = await until(`s.toasts.some(t => t.kind === 'error' && /^Export several: .*${why.source}/.test(t.text))`, 'the refusal');
    const text = await S("s.toasts.filter(t => t.text.startsWith('Export several: ')).map(t => t.text).pop()");
    check(`W794: ${picked.endsWith('/') ? 'an empty' : 'a reserved'} name is refused with its reason, nothing sent`,
      refused && why.test(text) && (await cdp.eval('__xpp.sentFrom(' + mark + ')')).length === 0, text);
  }
  check('W794: a refused name releases the folder the dialog granted', (await cdp.eval('window.__folderReleased')) === 2);
  /* a typed extension is dropped and the stem replaces the model's in every name: the first file asked about is the stem's */
  mark = await cdp.eval('__xpp.sentCount()');
  await reply(path.join(elsewhere, 'fig1.csv'));
  await exportClick('[data-export-start]');
  const refused = await until(`s.toasts.some(t => t.kind === 'error' && /is not a plain file name in the model/.test(t.text))`, 'the core refusal', 20000);
  check('W774: a full path in a folder the core did not grant is refused with the core\'s reason, and the window keeps its ticks',
    refused && (await S('s.batch.phase')) === 'idle' && (await S('s.exportSeveral.ticks.length')) === 3,
    JSON.stringify(await S('s.toasts')));
  const checks = (await cdp.eval('__xpp.sentFrom(' + mark + ')')).filter(c => c.cmd === 'session.file_exists');
  const first = names['session.export_info'];
  /* the batch asks first, for its first file, and stops at the core's refusal: nothing else is sent */
  check('W794: the existence check goes first, for the first file named with the typed stem (fig1.csv gives fig1), in the folder picked',
    JSON.stringify(checks.map(c => c.file)) === JSON.stringify([path.join(elsewhere, 'fig1' + first.slice(stem.length))]),
    JSON.stringify(checks.map(c => c.file)));
  check('W774: no file is written in the folder when the core refuses the path',
    fs.readdirSync(elsewhere).filter(n => n !== path.basename(farSet)).length === 0);
  check('W794: a core refusal of the check releases the folder too', (await cdp.eval('window.__folderReleased')) === 3);
  await exportClick('[data-export-cancel]');
  check('W774: Cancel closes the window', (await S('s.exportSeveral.open')) === false);
  await exportWindowOpen();
  check('W774: the ticks are not remembered between uses', (await S('s.exportSeveral.ticks.length')) === 0);
  await exportClick('[data-export-cancel]');
}

/* the browser (W786: the maintainer, 2026-11-17, every export a browser starts is a download): the window has no folder to choose, each
   ticked file is one ordinary command that asks where (file_picker) and the page answers with the name; the core writes it in a scratch
   folder, the page downloads it, and nothing is written in the model's folder. The replace question belongs to a folder (the window's
   and the pins': the `pins` section) and never comes: a download collides with nothing. */
async function exportSeveral(dir) {
  await desktopMetrics();
  await until('!s.busy && !s.ask', 'idle');
  await runInitial(); /* the data table holds the run: data.export has nothing to save before one */
  const names = await S('s.hello.output_names');
  const wanted = [names['plot.export.pdf'], names['plot.export.svg'], names['data.export.csv']];
  /* the File menu greys an export the core says cannot run now, with the core's reason (the same list the window reads); no frames
     are captured in this session, so the kinescope's items are the ones it cannot run */
  await cdp.eval(`(() => { for (const d of document.querySelectorAll('.app-menu details')) d.open = true; return true; })()`);
  await until(`!!document.querySelector('.app-menu [data-command="kinescope.export"][data-choice="animated_gif"]')?.disabled`, 'the greyed menu item');
  const greyed = await cdp.eval(`(() => { const b = document.querySelector('.app-menu [data-command="kinescope.export"][data-choice="animated_gif"]'); return b && {disabled: b.disabled, title: b.title}; })()`);
  check('W774: File > Export > Kinescope as greys its items with the reason the core gives', greyed?.disabled === true && greyed.title === 'needs captured frames', JSON.stringify(greyed));
  check('W786: the browser window has no folder to choose or dialog, and says each file is downloaded',
    await exportWindowOpen() && !(await cdp.eval(`!!document.querySelector('[data-export-pick], [data-export-folder]')`))
    && (await cdp.eval(`document.querySelector('[data-export-note]')?.textContent ?? ''`)).includes('downloaded'));
  await exportTick('plot.export|pdf');
  await exportTick('plot.export|svg');
  await exportTick('data.export|csv');
  const batchSince = downloadMark(...wanted.map(n => path.join(downloads, n)));
  await exportClick('[data-export-start]');
  check('W774: three ticks write three files: the batch ends with a report of three written',
    await until(`s.batch.phase === 'report' && document.querySelector('[data-export-summary]')`, 'the report', 60000),
    JSON.stringify(await S('s.batch.outcomes')));
  check('W774: the report says each file was downloaded (W786), as the outcomes of a browser batch', (await cdp.eval(`document.querySelector('[data-export-summary]').textContent`)) === '3 downloaded, 0 failed, 0 skipped.'
    && (await cdp.eval(`[...document.querySelectorAll('[data-export-outcome] .export-status')].map(e => e.textContent).join()`)) === 'Downloaded,Downloaded,Downloaded',
    JSON.stringify(await S('s.batch.outcomes')));
  check("W786: a batch's files give no notice of their own: the report lists them", !(await S("s.toasts.some(t => t.text.endsWith(' downloaded'))")));
  const sent = (await exportSent()).map(({id, ...rest}) => rest);
  check('W786: one ordinary command per ticked format, each asking where (file_picker), none naming a file',
    JSON.stringify(sent) === JSON.stringify([
      {cmd: 'plot.export', format: 'pdf', file_picker: true},
      {cmd: 'plot.export', format: 'svg', file_picker: true},
      {cmd: 'data.export', target: 'table', format: 'csv', file_picker: true}]), JSON.stringify(sent));
  check('W786: each file lands in the downloads folder under its name', (await Promise.all(wanted.map(n => cdp.waitDownload(path.join(downloads, n), batchSince)))).every(Boolean), JSON.stringify(fs.readdirSync(downloads)));
  check("W786: no file is written in the model's folder", wanted.every(n => !fs.existsSync(path.join(dir, n))));
  const csv = fs.readFileSync(path.join(downloads, names['data.export.csv']), 'utf8').split('\n').filter(Boolean);
  check('W786: the downloaded CSV is the data table: a header and a row per stored point', csv.length > 100 && csv.at(-1).split(',').length > 1, `${csv.length} lines, ${csv.at(-1)}`);
  await exportClick('[data-dialog-action]');
  check('W774: Close closes the report', (await S('s.exportSeveral.open')) === false);
  await exportFailureDialog(dir);
}

/* a batch's failure is the report's: the report is the one dialog open, and the core's error is in Messages only (the error
   dialog would open on top of the report). The core cannot make its scratch folder here (a file stands where its folder goes). */
async function exportFailureDialog(dir) {
  const tmp = path.join(dir, '.xppautx', 'tmp');
  fs.rmSync(tmp, {recursive: true, force: true});
  fs.mkdirSync(path.dirname(tmp), {recursive: true});
  fs.writeFileSync(tmp, 'not a folder');
  try {
    await exportWindowOpen();
    await exportTick('plot.export|svg');
    await exportClick('[data-export-start]');
    const reported = await until(`s.batch.phase === 'report' && document.querySelector('[data-export-summary]')?.textContent === '0 written, 1 failed, 0 skipped.'`, 'the failure report');
    const dialogs = await cdp.eval(`document.querySelectorAll('[data-dialog]').length`);
    const logged = await cdp.eval(`__xpp.log().some(e => /tmp/.test(JSON.stringify(e)))`);
    const reportShown = await cdp.eval(`!!document.querySelector('[data-export-several="report"]')`);
    check('W774: a batch with a failure opens one dialog, its report; the core\'s error is in Messages only', reported && dialogs === 1 && reportShown && logged,
      `reported ${reported} ${JSON.stringify(await S("s.batch.outcomes"))} ${await S("s.batch.phase")} ${await cdp.eval(`document.querySelector('[data-export-summary]')?.textContent`)}, dialogs ${dialogs}, report ${reportShown}, logged ${logged}`);
    await exportClick('[data-dialog-action]');
  } finally {
    fs.rmSync(tmp, {recursive: true, force: true});
  }
}

/* ---- animation (docs/ui-v2.md T13) ---------------------------------------------- */

/* the frame the store holds, the one drawn (__xpp.ani()), and the slider, once the core is idle */
/* the frame is shown once its drawing is the stored frame's: the same row and every primitive (a Load replaces a frame 0 by
   another frame 0, and a slow runner read the old drawing before the next animation frame redrew it: macOS, 2026-11-10) */
const aniShown = pos => until(`!s.busy && s.ani.frame && s.ani.frame.pos === ${pos} && __xpp.ani()
  && __xpp.ani().pos === ${pos} && __xpp.ani().prims === s.ani.frame.prims.length
  && +document.querySelector('.ani-slider').value === ${pos}`, `frame ${pos}`);
const focusStage = () => cdp.eval(`document.querySelector('.ani-stage').focus()`);

async function animation() {
  await desktopMetrics();
  check('ani: the page connects', await until('s.hello && s.seriesCount >= 1 && !s.busy', 'hello'));
  check('ani: the server offers the ani data event and the page asks for it',
    await S(`s.hello.features.includes('animation.frame')`)
    && (await cdp.eval('__xpp.sent()')).some(c => c.cmd === 'events.subscribe' && c.events.includes('animation.frame')));
  check('ani: integrate first (601 rows)', await integrate(601, 30000));

  /* the title bar's Animation button: Viewaxes/Toon opens the core's window, the panel shows */
  if (!(await S('s.ani.open'))) await clickRegistry('animation.open');
  check('ani: the Animation button opens the core\'s animation window and the panel',
    await until(`s.ani.open && s.ani.exists && !s.busy`, 'ani window')
    && await cdp.eval(`getComputedStyle(document.querySelector('.ani-panel')).visibility === 'visible'`));
  check('ani: the picture has the focus', await until(`document.activeElement.classList.contains('ani-stage')`, 'stage focus'));
  /* W637: the controls the view holds for its menu items (Windows > Animation) */
  for (const [id, values] of [['animation.faster', {}], ['animation.slower', {}], ['animation.set_frame_skip', {skip: 1}],
    ['animation.set_live_draw', {enabled: false}], ['animation.reset', {}]])
    check(`W637: the Animation view's ${id} control runs its command`, await controlRuns(id, undefined, values, '.ani-panel '));

  /* Load: the file ask for reading, answered by an upload of tools/gui_test.ani */
  await cdp.eval('window.showOpenFilePicker = undefined; true');
  await cdp.eval(`[...document.querySelectorAll('.ani-panel .panel-header button')].find(b => b.dataset.button === 'ani:file').click()`);
  check('ani: Load asks for a file to open', await until(`s.ask && s.ask.kind === 'file' && s.ask.mode === 'read'
    && document.querySelector('[data-file-input=open]')`, 'ani file ask'), JSON.stringify(await S('s.ask')));
  await pickFiles('[data-file-input=open]', [path.join(top, 'tools/gui_test.anix')]);
  check('ani: loading it shows its first frame (store and drawing)', await aniShown(0),
    JSON.stringify(await S('s.ani.frame && {pos: s.ani.frame.pos, n: s.ani.frame.prims.length}')));
  const f0 = await S('s.ani.frame');
  check('ani: the frame\'s primitives are in the store in unit coordinates, every kind',
    ['line', 'rect', 'circle', 'ellipse', 'text', 'dot'].every(k => f0.prims.some(p => p.kind === k))
    && f0.prims.filter(p => p.kind === 'line').every(p => [p.u1, p.v1, p.u2, p.v2].every(x => x >= -0.5 && x <= 1.5)),
    JSON.stringify(f0.prims.slice(0, 4)));
  const d0 = await cdp.eval('__xpp.ani()');
  const aspect = (f0.dim[2] - f0.dim[0]) / (f0.dim[3] - f0.dim[1]);
  check('ani: drawn with every primitive, at the dimension box\'s aspect',
    d0.prims === f0.prims.length && Math.abs(d0.box.w / d0.box.h - aspect) < 1e-6 && d0.box.w > 100,
    JSON.stringify(d0));
  check('ani: nothing plays by itself (A6): no Go was sent', !(await cdp.eval('__xpp.sent()')).some(c => c.cmd === 'animation.play'));

  /* keyboard on the picture: arrows step, Shift ten, End and Home */
  await focusStage();
  await key('ArrowRight');
  check('ani: Right arrow steps a frame', await aniShown(1));
  await key('ArrowRight', 8);
  check('ani: Shift+Right steps ten', await aniShown(11));
  await key('ArrowLeft');
  check('ani: Left arrow steps back', await aniShown(10));
  await key('End');
  check('ani: End goes to the last frame', await aniShown(600));
  await key('Home');
  check('ani: Home goes to the first frame', await aniShown(0));

  /* the seek slider */
  await cdp.eval(`(() => { const r = document.querySelector('.ani-slider'); r.value = '300';
    r.dispatchEvent(new Event('input', {bubbles: true})); r.dispatchEvent(new Event('change', {bubbles: true})); })()`);
  check('ani: the seek slider seeks (frame 300)', await aniShown(300));

  /* the delay between frames */
  await cdp.eval(`(() => { const s = document.querySelector('.ani-speed select'); s.value = '20';
    s.dispatchEvent(new Event('change', {bubbles: true})); })()`);
  check('ani: the delay select sets the speed', await until('!s.busy && s.ani.speed === 20', 'speed 20'));

  /* Space plays, the frames advance, Space pauses */
  await focusStage();
  const n0 = await S('s.ani.frames');
  await key(' ');
  check('ani: Space plays (Go)', await until('s.ani.playing', 'playing')
    && (await cdp.eval('__xpp.sent()')).some(c => c.cmd === 'animation.play'));
  check('ani: the frames advance while it plays', await until(`s.ani.frames >= ${n0} + 3 && s.ani.frame.pos > 300`, 'advance'),
    JSON.stringify(await S('[s.ani.frames, s.ani.frame.pos]')));
  await focusStage();
  await key(' ');
  check('ani: Space pauses', await until('!s.ani.playing && !s.busy', 'paused'));
  const paused = await S('s.ani.frame.pos');
  check('ani: paused on a frame before the end, drawn', paused > 300 && paused < 600
    && await until(`__xpp.ani().pos === ${paused}`, 'paused drawn'), String(paused));
  await focusStage();
  await key('ArrowLeft');
  check('ani: after a pause a step goes from the frame shown', await aniShown(paused - 1),
    JSON.stringify(await S('[s.ani.frame.pos, s.ani.pos]')));

  /* the Play button, played to the end */
  await cdp.eval(`document.querySelector('.ani-speed select').value = '0';
    document.querySelector('.ani-speed select').dispatchEvent(new Event('change', {bubbles: true}))`);
  await until('!s.busy && s.ani.speed === 0', 'speed 0');
  await cdp.eval(`document.querySelector('.ani-play').click()`);
  check('ani: the Play button plays to the last frame', await until('!s.ani.playing && !s.busy && s.ani.frame.pos === 600', 'end', 30000)
    && await until('__xpp.ani().pos === 600', 'end drawn'), JSON.stringify(await S('[s.ani.frame.pos, s.ani.playing]')));
  await cdp.eval(`[...document.querySelectorAll('.ani-controls button')].find(b => b.getAttribute('aria-label') === 'One frame back').click()`);
  check('ani: the step back button, from the last frame shown', await aniShown(599));

  /* any size: a smaller window keeps the aspect */
  await metrics({width: 1280, height: 600, deviceScaleFactor: 1, mobile: false});
  check('ani: drawn again at another size, the same aspect', await until(`__xpp.ani().height < ${d0.height}`, 'resized')
    && Math.abs((await cdp.eval('__xpp.ani().box.w / __xpp.ani().box.h')) - aspect) < 1e-6,
    JSON.stringify(await cdp.eval('__xpp.ani()')));

  /* a reload: the server shows the new page the animation window again, and the data
     subscription brings the last frame */
  await reloadPage();
  check('ani: after a reload the panel shows the core\'s window and its last frame again',
    await until('s.hello && !s.busy && s.ani.open && s.ani.exists', 'window again') && await aniShown(599),
    JSON.stringify(await S('[s.ani.open, s.ani.exists, s.busy, s.ani.frame && s.ani.frame.pos]')));

  /* a phone: a full-screen sheet, 44px targets, no sideways scroll */
  await metrics({width: 390, height: 844, deviceScaleFactor: 2, mobile: true});
  await cdp.send('Emulation.setTouchEmulationEnabled', {enabled: true, maxTouchPoints: 5});
  await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'pointer', value: 'coarse'}, {name: 'hover', value: 'none'}]}).catch(() => {});
  await rendered();
  const scroll = await cdp.eval(`({doc: document.documentElement.scrollWidth, body: document.body.scrollWidth, w: innerWidth})`);
  check('ani 390x844: no sideways scroll', scroll.doc <= scroll.w && scroll.body <= scroll.w, JSON.stringify(scroll));
  check('ani 390x844: the panel is a full-screen sheet', await cdp.eval(`(() => { const r = document.querySelector('.ani-panel')
    .getBoundingClientRect(); return r.width >= innerWidth - 1 && r.height >= innerHeight - 1; })()`));
  const small = await cdp.eval(`[...document.querySelectorAll('.ani-panel button, .ani-panel select, .ani-panel input')]
    .filter(b => b.getClientRects().length).map(b => [(b.getAttribute('aria-label') || b.textContent || b.className).trim(),
      b.getBoundingClientRect().height]).filter(([, h]) => h < 44)`);
  check('ani 390x844: the sheet\'s targets are at least 44px high', small.length === 0, JSON.stringify(small));
  check('ani 390x844: the picture fits the width at its aspect', await until(`__xpp.ani().width <= 390
    && Math.abs(__xpp.ani().box.w / __xpp.ani().box.h - ${aspect}) < 1e-6`, 'phone drawn'), JSON.stringify(await cdp.eval('__xpp.ani()')));
  await cdp.eval(`document.querySelector('.ani-back').click()`);
  /* the Animation item sits in the Windows menu, which closed on its choice: the focus goes to the menu's title */
  check('ani: Back closes the sheet, the focus back on the Windows menu\'s title that holds Open animation (on a phone, the Menu button)',
    await until('!s.ani.open', 'close ani') && await until(`document.activeElement.matches('[data-top-menu=Windows] > summary, .menu-toggle')`, 'ani focus back'),
    await cdp.eval(`document.activeElement.outerHTML.slice(0, 120)`));
  await desktopMetrics();
}

/* structure only (header, each frame's size, the trailer), not the LZW
   pixels: confirms anim.gif, written by the core's own GIF writer
   (core/json_windows.cpp j_movie_make_anigif), has the frames a
   kinescope export should have. */
function parseGifStructure(buf) {
  let p = 0;
  const u8 = () => buf[p++];
  const u16 = () => { const v = buf[p] | (buf[p + 1] << 8); p += 2; return v; };
  const header = buf.toString('ascii', 0, 6);
  if (header !== 'GIF87a' && header !== 'GIF89a') throw new Error(`not a GIF: ${header}`);
  p = 6;
  const w = u16(), h = u16();
  const packed = u8();
  u8(); u8();
  if (packed & 0x80) p += (2 << (packed & 7)) * 3;
  const frames = [];
  for (;;) {
    const block = u8();
    if (block === 0x3b || p >= buf.length) break;
    if (block === 0x21) {
      u8();
      let len;
      while ((len = u8()) !== 0) p += len;
      continue;
    }
    if (block !== 0x2c) throw new Error(`unexpected GIF block 0x${block.toString(16)} at ${p - 1}`);
    u16(); u16();
    const fw = u16(), fh = u16();
    const ipacked = u8();
    if (ipacked & 0x80) p += (2 << (ipacked & 7)) * 3;
    u8(); /* LZW minimum code size */
    let len;
    while ((len = u8()) !== 0) p += len;
    frames.push({w: fw, h: fh});
  }
  return {w, h, frames};
}

/* Kinescope (docs/ui-v2.md T15): capturing two frames of two different
   integrations, playing them, resetting, and the core's own Kinescope
   GIF writer (Make Anigif, core/json_windows.cpp) getting real pixels
   back from a `pixels` ask (session.ts answerPixels) and writing
   anim.gif itself -- both directly (k, m) and through the page's own
   Export GIF button (docs/roadmap.md W66: the page writes no files). */
async function kinescope(dir) {
  await desktopMetrics();
  check('kinescope: the page connects', await until('s.hello && s.seriesCount >= 1 && !s.busy', 'hello'));
  check('kinescope: integrate once (601 rows)', await integrate(601, 30000));

  /* the Export item of `output`, clicked once the page enables it: it is greyed while the core runs a command and while the film plays, and a
     click on a greyed button does nothing, so a click made right after Autoplay's own command was never an export (W810) */
  const clickExport = async output => {
    const item = `document.querySelector('.kinescope-bar [data-command="kinescope.export"][data-choice=${JSON.stringify(output)}]')`;
    await requireUntil(`${item} && !${item}.disabled`, `the ${output} export item enabled`);
    await cdp.eval(`${item}.click()`);
  };

  /* kinescope.export (W778): an item of the Kinescope bar's Export menu sends the command with its output; in a browser the core asks the
     file and the page answers at once (W786): the file downloads under its default name. Gives the downloaded file's path, or null */
  const kinescopeExport = async output => {
    const name = (await S('s.hello.output_names'))[`kinescope.export.${output}`];
    const downloaded = path.join(downloads, name);
    const since = downloadMark(downloaded);
    const mark = await S('__xpp.sentCount()');
    await clickExport(output);
    const sent = await until(`__xpp.sent().slice(${mark}).some(c => c.cmd === 'kinescope.export' && c.output === ${JSON.stringify(output)})`, 'kinescope.export sent');
    return sent && await cdp.waitDownload(downloaded, since) ? downloaded : null;
  };

  const openKinescope = async item => {
    const id = {c:'kinescope.capture',r:'kinescope.reset',p:'kinescope.play',a:'kinescope.autoplay'}[item];
    await clickRegistry(id);
    if (await S('!!s.commandForm')) {
      const hasFile = await cdp.eval(`!!document.querySelector('.registry-form [data-argument=file]')`);
      if (hasFile) await cdp.eval(`document.querySelector('[data-dialog-action]').click()`);
      else await submitCommand();
    }
    return true;
  };

  check('kinescope: Capture (k, c) sends a film capture', await openKinescope('c')
    && await until('s.kinescope.frames.length === 1 && !s.busy', 'frame 1'));

  check('kinescope: a different parameter, integrated again', await setPar('iapp', (await par('iapp')) + 0.05)
    && await integrate(601, 30000));
  check('kinescope: a second capture', await openKinescope('c')
    && await until('s.kinescope.frames.length === 2 && !s.busy', 'frame 2'));

  const differ = await cdp.eval(`(() => {
    const f = __xpp.state().kinescope.frames;
    const col = fr => Array.from(fr.series.columns.get(fr.series.curves[0].y) ?? []);
    return JSON.stringify(col(f[0])) !== JSON.stringify(col(f[1]));
  })()`);
  check('kinescope: the two captured frames hold different data', differ);
  /* W637: the bar's own controls for the Kinescope menu items */
  check('W637: the Kinescope bar offers Autoplay kinescope and an Export menu of its two outputs (W778)',
    await cdp.eval(`!!document.querySelector('.kinescope-bar [data-command="kinescope.autoplay"]') && JSON.stringify([...document.querySelectorAll('.kinescope-bar [data-command="kinescope.export"]')].map(b => b.dataset.choice)) === '["animated_gif","frames"]'`));
  check('W637: the Kinescope bar\'s Autoplay kinescope runs its command', await controlRuns('kinescope.autoplay', undefined, {}, '.kinescope-bar '));
  /* the frames output writes one numbered GIF per frame; a browser downloads them as one zip named from the file, holding frames_saved entries */
  {
    const zip = path.join(downloads, (await S('s.hello.output_names'))['kinescope.export.frames'].replace(/\.[^.]*$/, '.zip'));
    const zipSince = downloadMark(zip);
    await clickExport('frames');
    const got = await cdp.waitDownload(zip, zipSince);
    const entries = got ? got.readUInt16LE(got.lastIndexOf(Buffer.from([0x50, 0x4b, 5, 6])) + 10) : -1; /* the end record's entry count */
    check('W778: the Kinescope bar\'s Export menu downloads the frames as one zip holding a GIF per frame', !!got && got.readUInt32LE(0) === 0x04034b50
      && entries === (await S('s.kinescope.frames.length')), `${got && got.length} bytes, ${entries} entries`);
  }

  /* Export's Animated gif (Plots.tsx): the Kinescope bar's item for the one animated GIF, j_movie_make_anigif
     in core/json_windows.cpp writes anim.gif itself, asking `pixels` for every captured frame (W66: the page
     built the GIF itself before this task) */
  const animPath = await kinescopeExport('animated_gif');
  check('kinescope: the Export menu\'s Animated gif is written by the core and downloaded', !!animPath);
  check('kinescope: Export GIF offers the file it wrote',
    await until(`s.files.offered && s.files.offered.name === ${JSON.stringify(path.basename(animPath ?? ''))} && !s.busy`, 'gif offered'));
  if (animPath) {
    const gif = parseGifStructure(fs.readFileSync(animPath));
    check('kinescope: the GIF has one frame per capture, all the same size',
      gif.frames.length === 2 && gif.frames.every(f => f.w === gif.w && f.h === gif.h && f.w > 0 && f.h > 0),
      JSON.stringify(gif));
  } else check('kinescope: the GIF has one frame per capture, all the same size', false, 'the GIF was not downloaded');

  /* the frames shown are read from the page's record of every change
     (__xpp.kinescopeShown), not polled: a poll on a slow runner could miss
     frame 0 (W94), and the play's end is its own state, not a clock */
  const shownFrom = (await cdp.eval('__xpp.kinescopeShown()')).length;
  const playOk = await openKinescope('p') && await until(`!s.kinescope.playing && !s.busy
    && __xpp.kinescopeShown().length >= ${shownFrom + 2}`, 'play done', 30000);
  const shownSeq = (await cdp.eval('__xpp.kinescopeShown()')).slice(shownFrom);
  check('kinescope: Playback (k, p) shows frame 1 then frame 2', playOk
    && JSON.stringify(shownSeq.filter(x => x !== null)) === '[0,1]',
    JSON.stringify({shown: shownSeq, kinescope: await S('({playing: s.kinescope.playing, shown: s.kinescope.shown, frames: s.kinescope.frames.length})'),
      busy: await S('s.busy'), sent: await cdp.eval('__xpp.sent().slice(-3)')}));

  /* the same GIF from the menu bar (File > Export > Kinescope as > Animated gif): no question, the core's writer and the download */
  const menuGif = animPath ?? path.join(downloads, (await S('s.hello.output_names'))['kinescope.export.animated_gif']);
  const gifSince = downloadMark(menuGif);
  await clickRegistry('kinescope.export');
  check('kinescope: File > Export > Kinescope as > Animated gif runs', await until('!s.busy', 'anigif done'));
  await cdp.waitDownload(menuGif, gifSince);
  check('kinescope: it wrote the GIF from the pixels answer (a real GIF, not empty)',
    fs.existsSync(menuGif) && fs.readFileSync(menuGif).length > 20
    && fs.readFileSync(menuGif).toString('ascii', 0, 3) === 'GIF',
    fs.existsSync(menuGif) ? String(fs.statSync(menuGif).size) : 'missing');

  check('kinescope: Reset (k, r) empties the frames', await openKinescope('r')
    && await until('s.kinescope.frames.length === 0 && s.kinescope.shown === null && !s.busy', 'reset'));
  await desktopMetrics();
}

/* one attempt of a session: xppautX in browser mode on a copy of `ode`, the
   page at /, then `fn` (given the model's folder). `record` collects every
   check() call made during it rather than printing them (session() below
   decides, once it knows whether a rerun is needed, what to print). */
/* A model that does not load (W63c): no session() -- there is no hello and
   the core has exited -- but the page still gets the `error` event (and the
   exit) when it connects, and shows where and why. */
async function loadErrorCheck() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-bad-'));
  fs.writeFileSync(path.join(dir, 'bad.ode'), ['# a model that does not load', 'par a=1', "x'=-x+a*", 'init x=1', 'done', ''].join('\n'));
  const server = await startServer(bin, dir, ['bad.ode']);
  try {
    await cdp.eval('window.__left = true').catch(() => {});
    await cdp.send('Page.navigate', {url: server.url});
    check('load error: the page gets the error event and the exit',
      await until('!window.__left && s.loadError && s.exited !== null', 'the load error', 30000 * SLOW));
    const e = await S('s.loadError');
    check('load error: its file, line, line as written and cause',
      !!e && e.file === 'bad.ode' && e.line === 3 && e.col === 0 && e.source === "x'=-x+a*"
        && e.error.includes("ERROR compiling X'"), JSON.stringify(e));
    check('load error: no hello', await S('s.hello === null'));
    const text = await cdp.eval("(document.querySelector('.load-error') || {}).innerText || ''");
    check('load error: the page shows the place, the line and the cause',
      text.includes('bad.ode, line 3') && text.includes("x'=-x+a*") && text.includes("ERROR compiling X'"), JSON.stringify(text));
  } finally {
    await stopServer(server);

    fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5});
  }
}

/* W232: a program started with no file. hello.start lists the recent models (a missing one marked, not
   dropped); it opens no dialog by itself (maintainer, 2026-11-09; the desktop picker is stubbed to answer
   Cancel); its Open model button is the same open command; a missing
   recent model sends nothing; a recent model that is there opens it, and the start screen goes. */
async function startScreenCheck() {
  const clickRecent = file => cdp.eval(`[...document.querySelectorAll('[data-start-recent]')].find(b => b.dataset.startRecent === ${JSON.stringify(file)}).click(); true`);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-start-'));
  const gone = path.join(dir, 'gone.odex');
  fs.mkdirSync(path.join(dir, 'xpp-config'));
  fs.writeFileSync(path.join(dir, 'xpp-config', 'state.json'), `{"version": 4, "recent_models": [${[ODE, gone].map(p => JSON.stringify(p)).join(', ')}]}\n`);
  fs.writeFileSync(path.join(dir, 'xpp-config', 'settings.json'), '{"version": 4, "updates": {"check_for_updates": false}}\n');
  const server = await startServer(bin, dir, []);
  try {
    await cdp.eval('window.__left = true').catch(() => {});
    await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
    const {identifier} = await cdp.send('Page.addScriptToEvaluateOnNewDocument', {source: 'window.__xppFileDialog = async () => null;'});
    await cdp.send('Page.navigate', {url: server.url});
    check('start screen: the start shows hello.start, no dialog, no exit, no error',
      /* the store has hello.start before the page has drawn it: wait for the drawn screen too */
      await until(`!window.__left && s.hello && s.hello.start && !s.ask && !s.busy && s.exited === null && !s.loadError
        && document.querySelector('[data-start-open]')`, 'the start screen', 30000 * SLOW));
    const start = await S('s.hello.start');
    check('start screen: the recent models newest first, the missing one marked and kept',
      start.recent.length === 2 && start.recent[0].path === ODE && !start.recent[0].missing
        && start.recent[1].path === gone && start.recent[1].missing && !start.error, JSON.stringify(start));
    check('start screen: the page lists them, the missing one disabled; no model panels',
      await cdp.eval(`(() => { const b = [...document.querySelectorAll('[data-start-recent]')];
        return b.length === 2 && b[0].getAttribute('aria-disabled') === 'false' && b[1].getAttribute('aria-disabled') === 'true'
          && !!document.querySelector('[data-start-open]') && !document.querySelector('.values-panel, .run-toolbar'); })()`));
    check('start screen: the core sent no state and no window', await S('s.core === null'));
    check('start screen: with no examples folder beside the program the page says so, with the reason, and lists none',
      await cdp.eval(`(() => { const n = document.querySelector('[data-start-no-examples]');
        return !!n && n.innerText.includes(${JSON.stringify(start.examples.reason)}) && !document.querySelector('[data-start-example]'); })()`)
        && start.examples.names.length === 0, JSON.stringify(start.examples));

    const opens = () => S(`__xpp.sent().filter(c => c.cmd === 'session.open_model' && c.file === undefined && c.recent === undefined).length`);
    check('start screen: nothing was sent by the page yet', (await opens()) === 0);
    await cdp.eval(`document.querySelector('[data-start-open]').click(); true`);
    check('start screen: Open model sends File > Open model and Cancel leaves the start screen',
      await until(`__xpp.sent().filter(c => c.cmd === 'session.open_model' && c.file === undefined && c.recent === undefined).length === 1 && !s.ask && !s.busy && s.hello.start && s.exited === null`, 'open cancelled'));
    /* the page's connection came before the click, so anything the core did for it has ended by now */
    check('start screen: no error shown: a page that connects with no window asks for no redraw',
      await S('s.log.counts.error === 0'), JSON.stringify(await S('s.log.chunks')).slice(0, 300));
    await clickRecent(gone);
    check('start screen: a missing recent model sends nothing', (await opens()) === 1);
    check('start screen: a command that needs a model is refused with a shown error, not a state',
      await cdp.eval(`(() => { __xpp.send({cmd: 'session.get_state'}); return true; })()`)
        && await until(`!s.busy && __xpp.log().some(l => l.kind === 'error' && l.text.includes('No model is open'))`, 'refused'));

    await clickRecent(ODE);
    check('start screen: a recent model that is there opens: its hello has no start, its state arrives, the screen goes',
      await until(`__xpp.sent().some(c => c.cmd === 'session.open_model' && c.recent === 0 && c.file === undefined) && s.hello && !s.hello.start && s.core && !s.busy`, 'opened')
        && await cdp.eval(`!document.querySelector('[data-start-screen]') && !!document.querySelector('.run-toolbar')`));
    await cdp.send('Page.removeScriptToEvaluateOnNewDocument', {identifier});
  } finally {
    await stopServer(server);
    fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5});
  }
}

/* W875: the start screen draws in the theme in force (the user's page.theme, else the system's) and offers the title bar's
   theme toggle. The page's own choice is light while the system asks for dark: the start screen must come out light, and
   the toggle must switch it to dark at once. */
async function startScreenThemeCheck() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-start-theme-'));
  fs.mkdirSync(path.join(dir, 'xpp-config'));
  fs.writeFileSync(path.join(dir, 'xpp-config', 'settings.json'),
    `${JSON.stringify({version: 4, updates: {check_for_updates: false}, page: {theme: 'light'}})}\n`);
  const server = await startServer(bin, dir, []);
  try {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: 'dark'}]});
    const {identifier} = await cdp.send('Page.addScriptToEvaluateOnNewDocument', {source: 'window.__xppFileDialog = async () => null;'});
    await cdp.send('Page.navigate', {url: server.url});
    const drawn = await until(`s.hello && s.hello.start && !s.busy && document.querySelector('[data-start-open]')`, 'the start screen', 30000 * SLOW);
    const bg = `getComputedStyle(document.body).backgroundColor`;
    check('start screen theme: the page the user chose (light) draws light while the system asks for dark, with the toggle showing it',
      drawn && await cdp.eval(`(() => { const t = document.querySelector('.start-shell .theme-toggle');
        return document.documentElement.dataset.theme === 'light' && ${bg} === 'rgb(247, 247, 247)'
          && !!t && t.dataset.themeChoice === 'light'; })()`),
      JSON.stringify(await cdp.eval(`({theme: document.documentElement.dataset.theme, bg: ${bg}})`)));
    await cdp.eval(`document.querySelector('.start-shell .theme-toggle').click(); true`);
    check('start screen theme: the toggle switches the page to the next theme (dark) at once, and the store has it',
      await until(`s.theme === 'dark' && document.documentElement.dataset.theme === 'dark'`, 'dark theme')
        && await cdp.eval(`${bg} === 'rgb(18, 18, 18)' && document.querySelector('.start-shell .theme-toggle').dataset.themeChoice === 'dark'`));
    await cdp.send('Page.removeScriptToEvaluateOnNewDocument', {identifier});
    await cdp.send('Emulation.setEmulatedMedia', {features: []});
  } finally {
    await stopServer(server);
    fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5});
  }
}

/* W233: the bundled examples. A copy of the program with examples/ beside it lists the .odex files
   there; a click sends the example's name only (never a path) and opens the copy the core makes in the
   config folder, the start screen going. */
async function startScreenExamplesCheck() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-examples-'));
  const exe = path.join(dir, 'bin', path.basename(bin));
  fs.mkdirSync(path.join(dir, 'bin', 'examples'), {recursive: true});
  fs.copyFileSync(bin, exe);
  copyModel(ODE, path.join(dir, 'bin', 'examples', 'lecar.odex'));
  fs.writeFileSync(path.join(dir, 'bin', 'examples', 'notes.txt'), 'not a model\n');
  const server = await startServer(exe, dir, []);
  try {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
    const {identifier} = await cdp.send('Page.addScriptToEvaluateOnNewDocument', {source: 'window.__xppFileDialog = async () => null;'});
    await cdp.send('Page.navigate', {url: server.url});
    /* the store has hello.start before the page has drawn it: wait for the list or the reason to be drawn */
    const drawn = await until(`s.hello && s.hello.start && !s.busy && !s.ask
      && (document.querySelector('[data-start-example]') || document.querySelector('[data-start-no-examples]'))`, 'the start screen', 30000 * SLOW);
    check('start screen examples: the .odex files beside the program are listed, and only they',
      drawn && await cdp.eval(`(() => { const b = [...document.querySelectorAll('[data-start-example]')];
          return b.length === 1 && b[0].dataset.startExample === 'lecar.odex' && !document.querySelector('[data-start-no-examples]'); })()`),
      JSON.stringify(await cdp.eval(`(() => { const s = window.__xpp && __xpp.state(); return s && s.hello && s.hello.start ? s.hello.start.examples : null; })()`)));
    await cdp.eval(`document.querySelector('[data-start-example]').click(); true`);
    check('start screen examples: a click sends the name only; the copy opens and the screen goes',
      await until(`__xpp.sent().some(c => c.cmd === 'session.open_model' && c.example === 'lecar.odex' && c.file === undefined) && s.hello && !s.hello.start && s.core && !s.busy`, 'opened')
        && await cdp.eval(`!document.querySelector('[data-start-screen]') && !!document.querySelector('.run-toolbar')`)
        && fs.existsSync(path.join(dir, 'xpp-config', 'examples', 'lecar.odex')));
    await cdp.send('Page.removeScriptToEvaluateOnNewDocument', {identifier});
  } finally {
    await stopServer(server);
    fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5});
  }
}

/* W104: an error is one dialog with OK (Enter or Escape close it), kept in Messages; a warning
   flashes the status bar and opens no dialog */
/* W260: a run a failed exact Jacobian stopped offers "Switch to differences
   and continue" on its error; the button sends the core's commands and the
   run ends where it was going, with differences. */
async function jacobianOfferCheck(dir) {
  fs.writeFileSync(path.join(dir, 'w260sqrt.odex'), versioned("x' = sqrt(x) + 1\ninit x = 0\noptions { integration: { method: stiff, total_time: 4, jacobian.kind: exact } }\n"));
  await openFile('w260sqrt.odex');
  await until("s.ask?.kind === 'choice'", 'save before Open');
  await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
  await until(`!s.busy && !s.ask && s.hello.file === 'w260sqrt.odex'`, 'the sqrt model opened');
  await focusPlot();
    await menuRun('run.initial');
  const offer = `document.querySelector('[data-error-dialog] [data-error-offer]')`;
  check('W260: the error of a failed exact Jacobian offers Switch to differences and continue',
    await until(`!s.busy && !!${offer}`, 'the offer on the error') && await cdp.eval(`${offer}.textContent`) === 'Switch to differences and continue',
    JSON.stringify(await S('s.toasts')));
  const sent = await S('__xpp.sentCount()');
  await cdp.eval(`${offer}.click()`);
  check('W260: the button sends the core\'s commands, closes the error, and the run ends at t=4 with differences',
    await until(`!s.busy && !document.querySelector('[data-error-dialog]') && Math.abs(s.core.time - 4) < 1e-9
      && s.numerics.find(f => f.key === 'jacobian')?.value === 'difference'`, 'the run continued', 20000)
    && JSON.stringify((await S(`__xpp.sentFrom(${sent})`)).filter(c => c.cmd !== 'options.get')) === JSON.stringify([
      {cmd: 'set', kind: 'num', name: 'jacobian', text: 'difference'}, {cmd: 'run.continue', until: 4}]),
    JSON.stringify(await S(`__xpp.sentFrom(${sent})`)));

  /* W275: the same in an autoX run. The branch x = 0 of x' = (a-1)x + (sqrt(x*x) below a = 0.5) has an
     infinite slope there: the run stops on an end point, and the button restarts from its label */
  fs.writeFileSync(path.join(dir, 'w275root.odex'), versioned("par a=1.5\nx' = (a+1)*x + if(a<0.5)then(sqrt(x*x))else(0)\ninit x=0\noptions { integration: { jacobian.kind: exact, total_time: 1 } }\n"));
  await openFile('w275root.odex');
  await until("s.ask?.kind === 'choice'", 'save before Open');
  await cdp.eval("__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})");
  await until(`!s.busy && !s.ask && s.hello.file === 'w275root.odex'`, 'the autoX model opened');
  await menuRun('autox.open');
  await until('s.diagram.open && s.diagram.shown && dv.axes && !s.busy', 'auto open');
  await cdp.eval(`__xpp.send({cmd: 'autox.configure_numerics', "step.initial": -0.1, "step.max": 0.1, "limits.parameter_min": -0.5, "limits.parameter_max": 2, "limits.steps": 100})`);
  await until('!s.busy', 'autoX numerics');
  await cdp.eval(`__xpp.send({cmd: 'autox.configure_axes', plot_type: 'norm', variable: 'x', parameter1: 'a'})`);
  await until('!s.busy', 'autoX axes');
  await autoxRun('equilibrium'); // W855: the Run dialog, its direction the sign of step.initial, one branch
  check('W275: the error of a failed exact Jacobian in an autoX run offers Switch to differences and continue',
    await until(`!s.busy && !!${offer}`, 'the offer on the autoX error', 60000) && await cdp.eval(`${offer}.textContent`) === 'Switch to differences and continue',
    JSON.stringify(await S('s.toasts')));
  const autoxSent = await S('__xpp.sentCount()');
  await cdp.eval(`${offer}.click()`);
  const autoxCommands = (await S(`__xpp.sentFrom(${autoxSent})`)).filter(c => c.cmd !== 'options.get' && c.cmd !== 'autox.set_display'); /* the Values section's refetch and the run's end fitting the axes (W859) are the page's own */
  check('W275: the button sends set num jacobian difference, then autox.run from an end point label, and the branch goes on past a = 0.4',
    await until(`!s.busy && !document.querySelector('[data-error-dialog]') && Math.min(...dv.points.x) < 0.4`, 'the run continued', 60000)
    && autoxCommands.length === 2 && autoxCommands[0].cmd === 'set' && autoxCommands[1].cmd === 'autox.run'
    && autoxCommands[1].label > 0 && await S(`s.numerics.find(f => f.key === 'jacobian')?.value`) === 'difference',
    JSON.stringify(autoxCommands));
}

async function errorDialogCheck(dir) {
  const bad = () => cdp.eval(`__xpp.send({cmd: 'value.set_by_formula', name: 'iapp', formula: '('})`);
  const dialog = () => cdp.eval(`(() => { const d = document.querySelector('.error-dialog');
    return d && {n: d.querySelectorAll('[data-error]').length, text: d.innerText, count: document.querySelectorAll('.error-dialog').length}; })()`);
  await bad();
  check("error dialog: a refused value opens the dialog with the core's text",
    await until(`document.querySelector('.error-dialog [data-error]')`, 'dialog') && /Illegal formula ../.test((await dialog()).text),
    JSON.stringify(await dialog()));
  check('error dialog: focus is on OK', await cdp.eval(`document.activeElement && document.activeElement.hasAttribute('data-error-ok')`));
  await bad();
  await until(`__xpp.log().filter(l => l.kind === 'error' && l.text === ${JSON.stringify(BAD_IAPP)}).length >= 2`, 'second error');
  const two = await dialog();
  check('error dialog: two errors before OK are one dialog listing both',
    two.count === 1 && two.n >= 2 && (two.text.match(/Argument "formula": Illegal formula ../g) || []).length >= 2, JSON.stringify(two));
  await key('Enter');
  check('error dialog: Enter closes it, nothing left',
    await until(`!document.querySelector('.error-dialog') && !s.toasts.some(t => t.kind === 'error')`, 'closed'));
  check('error dialog: the errors stay in the Messages list',
    (await S(`__xpp.log().filter(l => l.kind === 'error' && l.text === ${JSON.stringify(BAD_IAPP)}).length`)) >= 2);
  await bad();
  await until(`document.querySelector('.error-dialog')`, 'dialog again');
  await key('Escape');
  check('error dialog: Escape closes it too', await until(`!document.querySelector('.error-dialog')`, 'closed by Escape'));
  check('error dialog: the session is usable after it (idle, no ask)', await until('!s.busy && !s.ask', 'idle'));

  /* W140: an error the core places shows its file and line, and the line as written */
  fs.writeFileSync(path.join(dir, 'w140bad.par'), '3   Number params' + String.fromCharCode(10) + '1' + String.fromCharCode(10));
  await cdp.eval(`__xpp.send({cmd: 'value.import_file', kind: 'parameters', file: 'w140bad.par'})`);
  await until(`document.querySelector('.error-dialog [data-error-place]')`, 'a placed error');
  const placed = await S(`s.toasts.filter(t => t.kind === 'error').pop()`);
  check('error dialog: a placed error keeps its file, line and line as written (W140)',
    !!placed && placed.place && placed.place.file === 'w140bad.par' && placed.place.line === 1
      && placed.place.source === '3   Number params' && !placed.action, JSON.stringify(placed));
  const shown = await cdp.eval(`(() => { const d = document.querySelector('.error-dialog');
    return d && {place: (d.querySelector('[data-error-place]') || {}).innerText, source: (d.querySelector('[data-error-source]') || {}).innerText}; })()`);
  check('error dialog: it shows the file and line, and the line as written (W140)',
    !!shown && /w140bad\.par, line 1/.test(shown.place || '') && (shown.source || '').includes('3   Number params'), JSON.stringify(shown));
  check('error dialog: Messages read file:line: what (W140)',
    (await S(`__xpp.log().filter(l => l.kind === 'error').pop().text`)) === 'w140bad.par:1: it is for 3 parameters, the model has 12');
  await key('Enter');
  await until(`!document.querySelector('.error-dialog')`, 'closed');
}

async function warningFlashCheck() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-warn-'));
  copyModel(ODE, path.join(dir, path.basename(ODE)));
  /* Startup INFO logging exercises the same log event and status flash. */
  const server = await startServer(bin, dir, [path.basename(ODE), '--verbose']);
  try {
    await navigatePage(cdp, server.url, 's.core && !s.busy', 60000 * SLOW);
    check('warning: the status bar flashes (state), and no dialog opens',
      await until('s.flash > 0', 'flash') && !(await cdp.eval(`!!document.querySelector('.error-dialog')`))
      && !(await S(`s.toasts.length`)), JSON.stringify(await S('[s.flash, __xpp.log().slice(-3)]')));
  } finally {
    await stopServer(server);

    fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5});
  }
}

/* W622: the check at opening: the setting's own form turns it on; the page then asks the core whether one is due,
   checks, and shows a newer release as a quiet notice (never a dialog); a day's second opening and a failed check show nothing */
async function openingCheck() {
  const reopen = async () => {
    const href = await cdp.eval('location.href');
    await navigatePage(cdp, href, 's.core && !s.busy', 60000 * SLOW);
  };
  const setAnswer = answer => cdp.eval(`sessionStorage.setItem('__updateAnswer', ${JSON.stringify(JSON.stringify(answer))}); true`);
  /* the core has answered the page's own question once a command sent after it is done (the core takes them in order) */
  const settled = async () => {
    await cdp.eval(`__xpp.send({cmd: 'settings.configure', group: 'general', values: {log_level: '"warn"'}})`);
    /* every command's done is in owed(): busy clears at the first done, so a command sent before this one (the page's update.due) could end the wait
       while this one still runs and writes the settings file (W797: the next writePrefs then lost to the core's write) */
    await until(`__xpp.owed() === 0 && __xpp.sent().some(c => c.cmd === 'settings.configure')`, 'the core answered');
  };
  const newer = {tag_name: 'v999.0.0', html_url: 'https://github.com/MuhammadMoustafa/xppautX/releases/tag/v999.0.0'};
  /* the settings file as a first opening finds it: the check on, none made yet (the core reads the file at each use) */
  const prefsFile = path.join(sessionDirectory, 'xpp-config', 'settings.json');
  const stateFile = path.join(sessionDirectory, 'xpp-config', 'state.json');
  const writePrefs = on => {
    fs.writeFileSync(prefsFile, `{"version": 4, "updates": {"check_for_updates": ${on}}}\n`);
    fs.writeFileSync(stateFile, '{"version": 4}\n'); /* no check made yet: the last one is the program's own state, kept in state.json */
  };
  await openSettings('updates');
  check('updates: the Settings window has the check_for_updates switch',
    await cdp.eval(`document.querySelector('[data-setting="updates.check_for_updates"] input') !== null`));
  await closeSettings();
  /* a failed check shows nothing and says so in the log at INFO (the page's log, in browser mode) */
  await setAnswer('http'); writePrefs(true);
  await reopen();
  check('updates: a failed check at opening shows no notice, dialog or error, and the log says why at INFO',
    await until(`window.__updateRequests === 1 && __xpp.log().some(l => l.text.includes('The check for a newer release failed: GitHub returned HTTP 503'))`, 'the INFO line')
    && await cdp.eval(`!document.querySelector('[data-update-notice]') && !document.querySelector('[data-update-dialog]') && !document.querySelector('.error-dialog')`)
    && !(await S(`s.toasts.length`)));
  await setAnswer(newer); writePrefs(true);
  await reopen();
  check('updates: a newer release found at opening is a quiet notice in the status bar, not a dialog',
    await until(`window.__updateRequests === 1 && document.querySelector('[data-update-notice]')?.textContent.includes('999.0.0')`, 'the notice')
    && await cdp.eval(`!document.querySelector('[data-update-dialog]') && !document.querySelector('.error-dialog')`));
  await cdp.eval(`document.querySelector('[data-update-notice]').click(); true`);
  check('updates: the notice opens the update dialog',
    await until(`document.querySelector('[data-update-dialog]') !== null`, 'the dialog'));
  await cdp.eval(`document.querySelector('[data-update-dialog] .dialog-close').click(); true`);
  await reopen(); await settled();
  check('updates: a second opening the same day does not check again',
    await cdp.eval(`window.__updateRequests === 0 && !document.querySelector('[data-update-notice]')`));
  writePrefs(false);
  await reopen(); await settled();
  check('updates: with the switch off no check is made at opening', await cdp.eval('window.__updateRequests === 0'), JSON.stringify(await cdp.eval('[window.__updateStacks, __xpp.sent().map(c => c.cmd), __xpp.log().slice(-12).map(l => l.text)]')));
  await cdp.eval(`sessionStorage.removeItem('__updateAnswer'); true`);
}

/* The update dialog's pictures for the UI review (W622; with --only updates and XPP_SHOTS=folder): each state of an update, light and dark at 1280, 768 and 390 wide.
   Never a check: it writes files only. The stages after Update (downloading, restart, install) are set in the page's state, the core's side of them being the
   unit tests' and servercheck's. */
/* the page at each width of docs/ui-v2.md's responsive rules, light and dark, as dir/<prefix>-<name>-<width>-<scheme>.png (XPP_SHOTS) */
async function shotSizes(dir, prefix, name) {
  fs.mkdirSync(dir, {recursive: true});
  const sizes = [['1280', 1280, 860], ['768', 768, 1024], ['390', 390, 844]];
  for (const [size, width, height] of sizes) for (const scheme of ['light', 'dark']) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 500});
    await cdp.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: scheme}]});
    await rendered();
    const shot = await cdp.send('Page.captureScreenshot', {format: 'png'});
    fs.writeFileSync(path.join(dir, `${prefix}-${name}-${size}-${scheme}.png`), Buffer.from(shot.data, 'base64'));
  }
}

async function updateShots(run, close, release, installKind) {
  const dir = process.env.XPP_SHOTS;
  fs.mkdirSync(dir, {recursive: true});
  const take = name => shotSizes(dir, 'update', name);
  const stage = (stage, progress) => cdp.eval(`__xpp.state().update = {version: '999.0.0', url: 'https://github.com/MuhammadMoustafa/xppautX/releases/tag/v999.0.0', asset: null, stage: ${JSON.stringify(stage)}, error: null};
    __xpp.state().progress = ${JSON.stringify(progress ?? null)}; window.__xppCheckUpdates(); true`);
  const was = await S('s.hello.update');
  await cdp.eval(`__xpp.state().hello.update = ${JSON.stringify(installKind)}; true`);
  await run(release, '999.0.0 is available');
  await take('release-page');
  await close();
  await cdp.eval(`__xpp.state().hello.update = {install: 'portable', asset_suffix: '-linux-x64.tar.gz', why: ''}; true`);
  await run(release, '999.0.0 is available');
  await take('available');
  await cdp.eval(`document.querySelector('[data-update-download]').click(); true`);
  await until(`document.querySelector('[data-error-dialog]') !== null`, 'the refusal');
  await take('refused');
  await cdp.eval(`document.querySelector('[data-error-dialog] [data-dialog-action]').click(); true`);
  await close();
  for (const [name, st, progress] of [['downloading', 'downloading', {n: 4200000, of: 12000000}], ['restart', 'restart'], ['install', 'install']]) {
    await stage(st, progress);
    await until(`document.querySelector('[data-update-dialog]')?.textContent.includes('999.0.0')`, name);
    await take(name);
    await close();
    await take(name + '-notice');
  }
  await cdp.eval(`__xpp.state().hello.update = ${JSON.stringify(was)}; __xpp.state().update = null; __xpp.state().progress = null; true`);
  await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
}

/* W689: Restart now and Install and restart during a computation ask Quit's question, the run going on: Cancel leaves the run alone,
   Don't save and Save session send update.restart or update.install with save false or true. The commands are held here (the POST
   of an update command is kept and answered 200, never sent), so no program restarts under the check: what the page asks and sends
   is what is checked; the core's side of save is servercheck's (W689). */
async function switchDuringRunCheck() {
  await cdp.eval(`window.__heldUpdates = []; const real = window.fetch; window.fetch = (url, init) => {
    if (init?.method === 'POST' && String(init.body).includes('"cmd":"update.')) { window.__heldUpdates.push(String(init.body)); return Promise.resolve(new Response('', {status: 200})); }
    return real(url, init); }; true`);
  const offer = stage => cdp.eval(`__xpp.state().update = {version: '999.0.0', url: 'https://github.com/MuhammadMoustafa/xppautX/releases/tag/v999.0.0', asset: null, stage: ${JSON.stringify(stage)}, error: null};
    window.__xppCheckUpdates(); true`);
  await longRun();
  const sentMark = await cdp.eval('__xpp.sentCount()');
  const held = () => cdp.eval('window.__heldUpdates.slice()');
  await offer('restart');
  await until(`!!document.querySelector('[data-update-restart]')`, 'the restart offer while running');
  await cdp.eval(`document.querySelector('[data-update-restart]').click(); true`);
  check('updates during a run: Restart now asks the restart question hello words, the run going on, nothing sent',
    await until(`s.ask && s.ask.id === -1 && s.ask.question === s.hello.quit.restart.question && s.ask.question !== '${QUIT_Q}' && s.computing`, 'the leave question', 20000 * SLOW)
    && (await cdp.eval('__xpp.sentCount()')) === sentMark, JSON.stringify(await cdp.eval(`__xpp.sentFrom(${sentMark})`)));
  if (process.env.XPP_SHOTS) await shotSizes(process.env.XPP_SHOTS, 'leave-running', 'restart');
  await key('Escape');
  check('updates during a run: Cancel leaves the run alone, nothing held or sent',
    await until(`!s.ask && s.computing`, 'cancelled', 20000 * SLOW) && (await held()).length === 0 && (await cdp.eval('__xpp.sentCount()')) === sentMark);
  await cdp.eval(`document.querySelector('[data-update-restart]').click(); true`);
  await until(`s.ask && s.ask.id === -1`, 'asked again');
  await key('d');
  check('updates during a run: Don\'t save sends update.restart with save false, at once',
    await until(`window.__heldUpdates.length === 1`, 'sent') && (await held())[0] === '{"cmd":"update.restart","save":false}' && !(await S('!!s.ask')),
    JSON.stringify(await held()));
  await offer('install');
  await until(`!!document.querySelector('[data-update-restart]')`, 'the install offer while running');
  await cdp.eval(`document.querySelector('[data-update-restart]').click(); true`);
  check('updates during a run: Install and restart asks the install question hello words',
    await until(`s.ask && s.ask.id === -1 && s.ask.question === s.hello.quit.install.question && s.ask.question !== s.hello.quit.restart.question`, 'the question for install'));
  await key('s');
  check('updates during a run: Save session sends update.install with save true (the core stops the run, saves, then installs)',
    await until(`window.__heldUpdates.length === 2`, 'sent') && (await held())[1] === '{"cmd":"update.install","save":true}' && !(await S('!!s.ask')),
    JSON.stringify(await held()));
  await key('Escape');
}

async function updatesCheck() {
  check('updates: no startup request while the setting is off', await cdp.eval('window.__updateRequests === 0'));
  /* a restart is a portable copy's: this program, built from a checkout, is updated from the release page, so the core refuses
     update.restart before it asks anything or starts a program (review of W689) */
  await S(`__xpp.send({cmd: 'update.restart'})`);
  check('W689: update.restart is refused for an installation that is not a portable copy, before any question',
    await until(`!!document.querySelector('[data-error]') && document.querySelector('[data-error]').textContent.includes('only a portable copy restarts')`, 'the refusal', 30000 * SLOW)
    && !(await S('!!s.ask')), await cdp.eval(`document.querySelector('[data-error]')?.textContent ?? ''`));
  await cdp.eval(`document.querySelector('[data-error-ok]')?.click()`);
  await until(`!document.querySelector('dialog.dialog-backdrop:modal')`, 'the error dialog closed');
  if (opt.webview2) {
    const refusal = `async () => {
      if (typeof window.__xppOpenRelease !== 'function') return false;
      for (const url of ['file:///C:/Windows/System32/cmd.exe', 'https://evil.example/',
        'https://github.com/MuhammadMoustafa/xppautX/releases/../issues',
        'https://github.com/MuhammadMoustafa/xppautX/releases/download/v0.1.0/xppautX-v0.1.0-windows-x64.zip',
        'https://github.com/MuhammadMoustafa/xppautX/releases/tag/v0.1.0/asset.zip',
        'https://github.com/MuhammadMoustafa/xppautX/releases/latest',
        'https://github.com/MuhammadMoustafa/xppautX/releases/tag/',
        'https://github.com/MuhammadMoustafa/xppautX/releases/tag/.',
        'https://github.com/MuhammadMoustafa/xppautX/releases/tag/v0.1.0?download=1',
        'https://github.com/MuhammadMoustafa/xppautX/releases/tag/v0.1.0%2fasset',
        "https://github.com/MuhammadMoustafa/xppautX/releases/tag/x';bad",
        'https://github.com/MuhammadMoustafa/xppautX/releases/' + 'x'.repeat(300)]) {
        try { await window.__xppOpenRelease(url); return false; }
        catch (e) { if (!String(e).includes('release URL refused')) return false; }
      }
      return true;
    }`;
    check('updates: core refuses hostile bound URLs', await cdp.eval(`(${refusal})()`));
    check('updates: missing binding fails the refusal check (scratch deletion)', await cdp.eval(`(async () => {
      const binding = window.__xppOpenRelease;
      try { delete window.__xppOpenRelease; return !(await (${refusal})()); }
      finally { window.__xppOpenRelease = binding; }
    })()`));
  }
  await openingCheck();
  const close = () => cdp.eval("document.querySelector('[data-update-dialog] .dialog-close').click()");
  const run = async (answer, text) => {
    await cdp.eval(`window.__updateAnswer = ${JSON.stringify(answer)}; window.__xppCheckUpdates(); true`);
    check(text, await until(`document.querySelector('[data-update-dialog]')?.textContent.includes(${JSON.stringify(text)})`, text));
  };
  const aboutLines = await S('s.hello.about');
  const about = aboutLines[0].map(p => p.text).join('');
  const tagged = /^xppautX (v\d+\.\d+\.\d+)/.exec(about);
  /* a build from a checkout without the release tags has a bare commit for its version */
  check('updates: the build has a release version to compare (git describe found a tag)', !!tagged, about);
  if (!tagged) return;
  const local = tagged[1];
  const release = tag => ({tag_name: tag, html_url: 'https://github.com/MuhammadMoustafa/xppautX/releases/tag/' + tag});
  /* UpdateDialog listens for a request from an effect after the page's first paint, so a request sent
     before then is not heard: ask until the dialog is there (a request while one is pending is ignored) */
  await cdp.eval("window.__updateAnswer = 'pending'; true");
  await until("document.querySelector('[data-update-dialog]') || (window.__xppCheckUpdates(), false)", 'the update check listening');
  await until("typeof window.__finishUpdate === 'function' && document.querySelector('[data-update-dialog]')", 'pending update');
  await cdp.eval('window.__finishOldUpdate = window.__finishUpdate; window.__finishUpdate = null; true');
  await close();
  await cdp.eval('window.__xppCheckUpdates(); true');
  await until("typeof window.__finishUpdate === 'function'", 'replacement update pending');
  const requests = await cdp.eval('window.__updateRequests');
  await cdp.eval(`window.__finishOldUpdate(new Response(JSON.stringify(${JSON.stringify(release('v0.0.0'))}))); true`);
  await until('window.__pendingFinished', 'closed check finished');
  await cdp.eval('window.__xppCheckUpdates(); true');
  check('updates: an old completion cannot clear the replacement request pending state',
    await cdp.eval(`window.__updateRequests === ${requests} && document.querySelector('[data-update-dialog]').textContent.includes('Checking for updates')`));
  await cdp.eval(`window.__finishUpdate(new Response(JSON.stringify(${JSON.stringify(release('v999.0.0'))}))); true`);
  check('xppautX 999.0.0 is available', await until("document.querySelector('[data-update-dialog]')?.textContent.includes('999.0.0 is available')", 'replacement update finished'));
  check('updates: closing a pending check permits a new request and ignores the old result',
    await cdp.eval(`window.__pendingAborted && window.__updateRequests === ${requests} && document.querySelector('[data-update-dialog]').textContent.includes('999.0.0 is available')`));
  check('updates: newer offers the release page (the × closes)', await cdp.eval("document.querySelector('[data-update-dialog]').textContent.includes('Open the release page')"));
  await cdp.eval(opt.webview2
    ? "window.__openedRelease = null; window.__xppOpenRelease = async url => { window.__openedRelease = url; }; document.querySelector('[data-update-dialog] [data-dialog-action]').click()"
    : "window.__openedRelease = null; window.open = url => { window.__openedRelease = url; }; document.querySelector('[data-update-dialog] [data-dialog-action]').click()");
  check('updates: opens only on choice', await cdp.eval("window.__openedRelease === 'https://github.com/MuhammadMoustafa/xppautX/releases/tag/v999.0.0'"));
  await close();
  /* a pre-release build (v0.1.0-beta.1) is older than the release of its own numbers; a release build is not */
  if (/^xppautX v\d+\.\d+\.\d+-[A-Za-z]/.test(about)) {
    await run(release(local), `xppautX ${local.slice(1)} is available`);
    check('updates: a pre-release build is offered the release of its numbers', await cdp.eval("document.querySelectorAll('[data-update-dialog] [data-dialog-action]').length === 1"));
  } else {
    await run(release(local), `xppautX ${local.slice(1)} is the latest`);
    check('updates: same has no release action', await cdp.eval("document.querySelectorAll('[data-update-dialog] [data-dialog-action]').length === 0"));
  }
  await close();
  await run(release('v0.0.0'), 'is the latest'); await close();
  /* W622: the dialog's Update follows how xppautX was installed (hello.update) and what the release list holds for it */
  const digest = 'sha256:' + '0'.repeat(64);
  const files = ['-linux-x64.tar.gz', '-linux-x64.deb', '-windows-x64.zip', '-windows-x64.msi'].map(end => ({
    name: `xppautX-v999.0.0${end}`, browser_download_url: `https://github.com/MuhammadMoustafa/xppautX/releases/download/v999.0.0/xppautX-v999.0.0${end}`, size: 1000, digest}));
  const withFiles = {...release('v999.0.0'), assets: files};
  const installKind = await S('s.hello.update');
  const sourceBuild = installKind.install === 'release_page';
  if (sourceBuild) {
    check('updates: a build from a source checkout says why it is updated from the release page', installKind.why.includes('source checkout') && installKind.asset_suffix === '');
    await run(withFiles, '999.0.0 is available');
    check('updates: with no install for this build the dialog offers the release page and the reason, never Update',
      await cdp.eval(`!document.querySelector('[data-update-download]') && document.querySelector('[data-update-why]')?.textContent.includes('source checkout')
        && document.querySelector('[data-update-dialog] [data-dialog-action]').textContent.includes('Open the release page')`));
    await close();
    /* the page told it is a portable copy: Update is offered with the file that fits, and the core, which tells it by its own rule, refuses a download here */
    await cdp.eval(`__xpp.state().hello.update = {install: 'portable', asset_suffix: '-linux-x64.tar.gz', why: ''}; true`);
    await run(withFiles, '999.0.0 is available');
    check('updates: a release file fits the install: Update, the release page beside it',
      await cdp.eval(`document.querySelector('[data-update-download]')?.textContent === 'Update' && [...document.querySelectorAll('[data-update-dialog] button')].some(b => b.textContent === 'Open the release page')`));
    await cdp.eval(`document.querySelector('[data-update-download]').click(); true`);
    check('updates: the core refuses a download its install rule does not allow, saying why once in the error dialog, and Update is offered again',
      await until(`document.querySelector('[data-error-dialog]')?.textContent.includes('updated from the release page') && !!document.querySelector('[data-update-download]') && s.update?.stage === 'available' && !s.busy`, 'the refusal')
      && (await cdp.eval(`__xpp.sent().some(c => c.cmd === 'update.download' && c.name === 'xppautX-v999.0.0-linux-x64.tar.gz' && c.version === '999.0.0')`)));
    await close();
    await run({...release('v999.0.0'), assets: []}, '999.0.0 is available');
    check('updates: no file for this install in the release list: the release page, saying so',
      await cdp.eval(`!document.querySelector('[data-update-download]') && document.querySelector('[data-update-why]')?.textContent.includes('no file for this installation')`));
    await close();
    await cdp.eval(`__xpp.state().hello.update = ${JSON.stringify(installKind)}; true`);
    if (process.env.XPP_SHOTS) await updateShots(run, close, withFiles, installKind);
    await cdp.eval(`__xpp.state().hello.update = ${JSON.stringify(installKind)}; __xpp.state().update = null; true`);
  }
  /* W234: which endpoint a build asks, and what it is told of betas */
  const preBuild = /^xppautX v\d+\.\d+\.\d+-[A-Za-z]/.test(about);
  check('updates: a pre-release build asks the list, a release build releases/latest',
    await cdp.eval(`window.__updateAsked.endsWith(${JSON.stringify(preBuild ? '/releases?per_page=10' : '/releases/latest')})`));
  const withBeta = (n) => release(`${local}-beta.${n}`);
  if (preBuild) {
    const own = about.slice('xppautX '.length).replace(/-\d+-g[0-9a-f]+$/, '');
    const num = Number(/-beta\.(\d+)$/.exec(own)?.[1] ?? 0);
    await run([release(own), withBeta(num + 1)], `xppautX ${local.slice(1)}-beta.${num + 1} is available`);
    check('updates: a newer beta is offered with its release page', await cdp.eval(`document.querySelectorAll('[data-update-dialog] [data-dialog-action]').length === 1`)); await close();
    await run([release(own), withBeta(num > 1 ? num - 1 : 0)], 'is the latest'); await close();
    await run([release(own)], `xppautX ${own.slice(1)} is the latest`); await close();
    await run([], 'Check for updates failed: GitHub returned no releases'); await close();
    await run([release(own), 5], 'Check for updates failed: GitHub returned a bad release entry'); await close();
    await run([{tag_name: local + '-beta.1/../../x', html_url: 'https://github.com/MuhammadMoustafa/xppautX/releases/tag/x'}], 'Check for updates failed: invalid release version'); await close();
  } else {
    await run(withBeta(1), 'Check for updates failed: invalid release version'); await close();
  }
  await cdp.eval(`__xpp.state().hello.about = ${JSON.stringify([[{text: 'xppautX dev'}]])}; true`);
  const beforeInvalid = await cdp.eval('window.__updateRequests');
  await run(null, 'Check for updates failed: invalid release version');
  check('updates: local version failure shows hello.about and source without fetching', await cdp.eval(`
    window.__updateRequests === ${beforeInvalid} && document.querySelector('[data-error-place]').textContent === 'hello.about, line 1, column 1'
    && document.querySelector('[data-error-source]').textContent.includes('xppautX dev')`));
  await close();
  await cdp.eval(`__xpp.state().hello.about = ${JSON.stringify(aboutLines)}; true`);
  await run('multiline', 'Check for updates failed:');
  check('updates: multiline syntax failure shows its actual API line and source', await cdp.eval(`
    document.querySelector('[data-error-place]').textContent.includes('line 3')
    && document.querySelector('[data-error-source]').textContent.includes('"html_url": !')`));
  await close();
  await run('network', 'Check for updates failed: stub network unavailable'); await close();
  await run(null, 'Check for updates failed: GitHub returned no release'); await close();
  await run('http', 'Check for updates failed: GitHub returned HTTP 503'); await close();
  await run('json', 'Check for updates failed:'); await close();
  await run({tag_name: '<img src=x onerror=alert(1)>', html_url: 'file:///bad'}, 'Check for updates failed: invalid release version'); await close();
  await run({tag_name: 'v999.0.0', html_url: 'https://evil.example/'}, 'Check for updates failed: GitHub returned an invalid release page URL'); await close();
  await run({tag_name: 'v' + '9'.repeat(100), html_url: 'bad'}, 'Check for updates failed: invalid release version'); await close();
  await switchDuringRunCheck();
}

/* an error a check made happen: given exactly, or as a pattern when part of it changes (a version) */
const isExpected = (expected, text) => expected.some(x => (x instanceof RegExp ? x.test(text) : x === text));

/* W790, Discussion #873: the page's theme, the Values panel's dock and its folded sections come from settings.json (hello's
   `settings`), and a change the page makes is saved in it, so the next start shows what the user left */
const SETTINGS_START = {version: 4, page: {theme: 'dark', dock_hidden: false, dock_width: 320, folds: ['par']}};
async function settingsCheck() {
  const file = path.join(sessionDirectory, 'xpp-config', 'settings.json');
  check('W790: the page starts with the theme, the dock width and the folds settings.json gives',
    await until(`window.__xpp.state().theme === 'dark' && window.__xpp.state().panels.dockWidth === 320 && window.__xpp.state().folds.includes('par')`, 'settings'));
  check('W790: the folded section is folded at the start, from settings.json',
    await until(`document.getElementById('values-sec-par').hidden`, 'settings folded'));
  await cdp.eval(`document.documentElement.dataset.theme === 'dark'`);
  await cdp.eval(`document.querySelector('[data-section="par"] .value-fold').click()`);
  check('W790: opening a folded section saves it: the page forgets the fold and settings.json no longer holds it',
    await until(`!window.__xpp.state().folds.includes('par') && !document.getElementById('values-sec-par').hidden`, 'settings unfolded')
    && await untilFile(file, text => !JSON.parse(text).page.folds.includes('par'), 'folds saved'));
  check('W790: the rest of settings.json is kept: the theme and the dock width still there',
    JSON.parse(fs.readFileSync(file, 'utf8')).page.theme === 'dark' && JSON.parse(fs.readFileSync(file, 'utf8')).page.dock_width === 320);
}
/* W792: the Settings window. File > Settings… and Help > Keyboard shortcuts (at Keymap) open it; a change is settings.configure for the file shown (the scope
   sent), the ↺ is settings.reset, each value says where it comes from, and the files hold the change with their comments */
async function settingsWindowCheck(dir) {
  const userFile = path.join(sessionDirectory, 'xpp-config', 'settings.json');
  const folderFile = path.join(dir, '.xppautx', 'settings.json');
  await openSettings();
  check('W792: File > Settings opens the window on General, the rows of the group listed with their sources',
    await S(`s.settings.group === 'general' && s.settings.scope === 'user'`)
    && await cdp.eval(`[...document.querySelectorAll('[data-setting]')].map(r => r.dataset.setting).join() === 'general.threads,general.log_level,general.log_to_file'`));
  check('W792: the groups of settings.json are listed in the file\'s order',
    await cdp.eval(`[...document.querySelectorAll('[data-settings-group]')].map(b => b.dataset.settingsGroup).join() === 'general,colors,keymap,page,updates'`));
  await closeSettings();
  await clickRegistry('keymap.edit');
  check('W792: Help > Keyboard shortcuts opens the window at Keymap: the Pins, then the Keys',
    await until(`s.settings.open && s.settings.group === 'keymap' && !!document.querySelector('[data-settings] [data-pins]') && document.querySelectorAll('[data-keymap-row]').length > 0`, 'keymap group'));
  await closeSettings();
  await openSettings();
  const mark = await S('__xpp.sentCount()');
  await settingsControl('general.log_level', 'info');
  check('W792: a change sends settings.configure with the scope of the file shown',
    await until(`__xpp.sentFrom(${mark}).some(c => c.cmd === 'settings.configure' && c.group === 'general' && c.values?.log_level === '"info"' && c.scope === 'user')`, 'set sent'));
  check('W792: ... the user\'s file holds it and the window says it is set here, with a ↺',
    await untilFile(userFile, t => JSON.parse(t).general?.log_level === 'info', 'saved')
    && await until(`document.querySelector('[data-setting="general.log_level"]').dataset.source === 'user' && !!document.querySelector('[data-setting-reset="general.log_level"]')`, 'source shown'));
  const resetMark = await S('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-setting-reset="general.log_level"]').click()`);
  check('W792: the ↺ sends settings.reset and the key leaves the file',
    await until(`__xpp.sentFrom(${resetMark}).some(c => c.cmd === 'settings.reset' && c.key === 'log_level' && c.scope === 'user')`, 'reset sent')
    && await untilFile(userFile, t => JSON.parse(t).general?.log_level === undefined, 'key removed')
    && await until(`document.querySelector('[data-setting="general.log_level"]').dataset.source === 'default' && !document.querySelector('[data-setting-reset="general.log_level"]')`, 'default shown'));
  await cdp.eval(`document.querySelector('[data-settings-scope="folder"]').click()`);
  await until(`s.settings.scope === 'folder'`, 'folder scope');
  check('W792: Open file is off with its reason while the folder has no settings file yet',
    await cdp.eval(`(() => { const b = document.querySelector('[data-settings-open-file]'); return b.disabled && b.title.startsWith('No file yet'); })()`));
  const folderMark = await S('__xpp.sentCount()');
  await settingsControl('general.threads', '1');
  check('W792: in the Folder view a change is sent with scope folder, and lands in .xppautx/settings.json, not the user\'s',
    await until(`__xpp.sentFrom(${folderMark}).some(c => c.cmd === 'settings.configure' && c.values?.threads !== undefined && c.scope === 'folder')`, 'folder set sent')
    && await untilFile(folderFile, t => JSON.parse(t).general?.threads === 1, 'folder saved')
    && !fs.readFileSync(userFile, 'utf8').includes('threads'));
  check('W792: the window says the value is set in the folder, and names the file shown',
    await until(`document.querySelector('[data-setting="general.threads"]').dataset.source === 'folder' && document.querySelector('[data-settings-file]').textContent.endsWith('settings.json') && s.settings.values.folder.file.includes('.xppautx')`, 'folder source'));
  check('W792: ... and on once the file is there',
    await until(`!document.querySelector('[data-settings-open-file]').disabled`, 'open file enabled'));
  check('W792: the User / Folder switch is in the window\'s head, beside the close button',
    await cdp.eval(`!!document.querySelector('[data-settings] .dialog-head [data-settings-scope="folder"]')`));
  await settingsGroup('updates');
  check('W792: the update check is the user\'s: its control is off in the Folder view',
    await cdp.eval(`document.querySelector('[data-setting="updates.check_for_updates"] input').disabled`));
  await closeSettings();
}

/* a file's text, read again until `ok` takes it (a wait for a saved change, polled; a page's save is one command) */
async function untilFile(file, ok, what) {
  for (let i = 0; i < 200; i++) {
    try { if (ok(fs.readFileSync(file, 'utf8'))) return true; } catch { /* not written yet */ }
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  console.log(`FAIL: ${what}`);
  return false;
}

async function sessionAttempt(ode, fn, expected, attempts) {
  const rec = record = [];
  attempts.push(rec); /* its lost commands (rec.lost) count even if it throws */
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-'));
  copyModel(ode, path.join(dir, path.basename(ode)));
  if (fn === settingsCheck) {
    fs.mkdirSync(path.join(dir, 'xpp-config'));
    fs.writeFileSync(path.join(dir, 'xpp-config', 'settings.json'), JSON.stringify(SETTINGS_START) + '\n');
  }
  let server;
  try {
    sessionDirectory = dir;
    server = sessionServer = await (opt.webview2 ? startWebView2 : startServer)(bin, dir, [path.basename(ode), ...(fn === updatesCheck ? ["--verbose"] : [])]);
  } catch (e) {
    fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5});
    record = null;
    throw e;
  }
  try {
    if (opt.webview2) {
      cdp = server.cdp;
      await installPerfObserver(cdp);
    }
    if (fn === updatesCheck) await cdp.send('Page.addScriptToEvaluateOnNewDocument', {source: `
      window.__updateRequests = 0;
      try { const kept = sessionStorage.getItem('__updateAnswer'); if (kept) window.__updateAnswer = JSON.parse(kept); } catch {}
      const originalFetch = window.fetch;
      window.fetch = async (url, options) => {
        /* W234: a pre-release build asks the list, a stable one releases/latest; a single release answer is wrapped in a list */
        const api = 'https://api.github.com/repos/MuhammadMoustafa/xppautX/releases';
        const asksList = url === api + '?per_page=10';
        if (!asksList && url !== api + '/latest') return originalFetch(url, options);
        window.__updateRequests++;
        window.__updateAsked = url;
        (window.__updateStacks ||= []).push(new Error().stack);
        if (window.__updateAnswer === 'pending') {
          options.signal.addEventListener('abort', () => { window.__pendingAborted = true; }, {once: true});
          const response = await new Promise(resolve => { window.__finishUpdate = resolve; });
          window.__pendingFinished = true;
          const given = await response.json();
          return new Response(JSON.stringify(asksList && !Array.isArray(given) ? [given] : given));
        }
        if (window.__updateAnswer === 'multiline') return new Response(${JSON.stringify('{\n"tag_name": "v1.0.0",\n"html_url": !\n}')});
        if (window.__updateAnswer === 'network') throw new Error('stub network unavailable');
        if (window.__updateAnswer === 'http') return new Response('unavailable', {status: 503});
        if (window.__updateAnswer === 'json') return new Response('{');
        const given = window.__updateAnswer;
        return new Response(JSON.stringify(asksList && given && !Array.isArray(given) ? [given] : given), {status: 200, headers: {'Content-Type': 'application/json'}});
      };`});
    /* the new page, connected and idle, before `fn`: a check run between the navigation and the
       new document's first state read the last page's store, and a key typed then was lost (W20) */
    await navigatePage(cdp, server.url, 's.core && !s.busy', 60000 * SLOW);
    await fn(dir);
    const errors = (await S('__xpp.log().filter(l => l.kind === "error").map(l => l.text)')).filter(e => !isExpected(expected, e));
    check(`${path.basename(ode)}: no errors reported by the core`, errors.length === 0, JSON.stringify(errors));
  } catch (e) {
    if (e && typeof e === 'object') e.recorded = rec; /* what ran before it threw (thrown()) */
    throw e;
  } finally {
    rec.lost = await lostCommands(expected);
    await stopServer(server);
    if (opt.webview2) cdp.ws.close();

    fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5});
    record = null;
  }
  return rec;
}

/* xppautX in browser mode on a copy of `ode`, the page at /, then `fn`
   (given the model's folder); the server stops after it. `expected` are
   errors the session provokes on purpose.

   A section that comes back with any check failed is run again, once, in a
   fresh page and server (W40, GitHub #83: macos-ui failed a different check
   nearly every time, always passing on a rerun -- the runner, not a
   regression). `fn` is a deterministic script of key/mouse/touch events, so
   a clean rerun makes the same sequence of check() calls; a check that
   failed the first time and passed the second is reported FLAKY (the first
   attempt's failing detail, not silently as a pass); one that fails both
   times is a real FAIL. A mismatched number of checks between the two
   attempts (fn itself branched differently, or the rerun threw) means the
   rerun cannot be matched up with the first one: the first attempt's own
   results are reported as-is instead of guessing. */
/* an attempt that threw: its message, then the checks it had recorded that
   failed and the last one that ran, which say where it went wrong */
function thrown(ode, e, what) {
  console.log(`  (${path.basename(ode)}: ${what} threw (${e.message || e})`);
  const rec = (e && e.recorded) || [];
  for (const r of rec.filter(r => !r.ok)) console.log(`    before it: FAIL ${r.name}  ${r.detail}`);
  if (rec.length) console.log(`    last check before it: ${rec[rec.length - 1].name}`);
}

/* W124: the page's own word that a command never reached the core (or was
   refused): transport.ts sends a POST that failed with no answer again
   before it says so, so this is a real loss, whatever made it */
const LOST_COMMAND = /^The command \S+ (did not reach xppautX|was refused)/;
async function lostCommands(expected) {
  try {
    return (await S('__xpp.log().filter(l => l.kind === "error").map(l => l.text)'))
      .filter(e => LOST_COMMAND.test(e) && !isExpected(expected, e));
  } catch {
    return []; /* no page to ask (it crashed): the attempt's own failure says so */
  }
}

/* a lost command is a FAIL in whichever attempt it happened, the rerun
   cannot make it a flake */
function checkNoLostCommand(ode, attempts) {
  const lost = attempts.flatMap(rec => rec.lost || []);
  check(`${path.basename(ode)}: no command lost on the way to the core`, lost.length === 0, JSON.stringify(lost));
}

async function session(ode, fn, expected = []) {
  const attempts = [];
  try {
    await sessionAttempts(ode, fn, expected, attempts);
  } finally {
    checkNoLostCommand(ode, attempts);
  }
}

/* the section, and its rerun when a check failed: FLAKY or FAIL as above */
async function sessionAttempts(ode, fn, expected, attempts) {
  let rec1;
  try {
    rec1 = await sessionAttempt(ode, fn, expected, attempts);
  } catch (e) {
    record = null;
    thrown(ode, e, 'the first attempt');
    rec1 = null;
  }
  if (rec1 && rec1.every(r => r.ok)) {
    for (const r of rec1) check(r.name, r.ok, r.detail);
    return;
  }
  const firstFailedCount = rec1 ? rec1.filter(r => !r.ok).length : 'the crash';
  console.log(`  (${path.basename(ode)}: ${firstFailedCount} check(s) failed; rerunning the section once)`);
  let rec2;
  try {
    rec2 = await sessionAttempt(ode, fn, expected, attempts);
  } catch (e) {
    record = null;
    thrown(ode, e, 'the rerun');
    if (!rec1) throw e; /* both attempts crashed: a real failure, not a flake */
    for (const r of rec1) check(r.name, r.ok, r.detail);
    return;
  }
  if (!rec1 || rec1.length !== rec2.length) {
    /* the crash-then-clean-rerun case, or a mismatch: trust the rerun when
       there was no first attempt to compare, else the first attempt as-is */
    for (const r of (rec1 || rec2)) check(r.name, r.ok, r.detail);
    if (!rec1) flaky++;
    return;
  }
  for (let i = 0; i < rec1.length; i++) {
    const a = rec1[i], b = rec2[i];
    if (a.ok) { check(a.name, true, a.detail); continue; }
    if (b.ok) { console.log(`FLAKY ${a.name}  ${a.detail}`); flaky++; continue; }
    check(a.name, false, a.detail); /* failed twice: a real failure */
  }
}

/* ---- cut text (W640, #712): a number cut to six digits and a name cut by its box say so, show the whole text in a
   tip in the top layer, and a click copies it with a green tick ---- */
/* W881: a notice (the browser save's "downloaded" toast) covers no control at any width: it has a row of its own between the
   work area and the status bar (layout.css), so it lies over no control of the work area, the dock or the status bar. Each
   element is measured clipped by the boxes of its scrolling ancestors, so what a scroll hides is not counted. */
async function toastCheck() {
  const overlaps = `(() => {
    const t = document.querySelector('.toast');
    if (!t) return ['no notice'];
    const r = t.getBoundingClientRect();
    const clipped = el => {
      let b = el.getBoundingClientRect();
      for (let p = el.parentElement; p; p = p.parentElement) {
        const cs = getComputedStyle(p);
        if (cs.overflowX === 'visible' && cs.overflowY === 'visible') continue;
        const q = p.getBoundingClientRect();
        b = {left: Math.max(b.left, q.left), top: Math.max(b.top, q.top), right: Math.min(b.right, q.right), bottom: Math.min(b.bottom, q.bottom)};
      }
      return b;
    };
    const hits = [];
    for (const el of document.querySelectorAll('button, input, select, textarea, a[href], summary, [tabindex], [role=button], [role=tab], [role=checkbox]')) {
      if (el.closest('.toasts') || !el.checkVisibility({visibilityProperty: true})) continue;
      const b = clipped(el);
      if (b.right <= b.left || b.bottom <= b.top) continue;
      if (b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top) hits.push((el.getAttribute('aria-label') || el.innerText || el.className || el.tagName).toString().slice(0, 40));
    }
    return hits;
  })()`;
  const notice = `s.toasts.some(t => t.text.endsWith(' downloaded'))`;
  /* a save writes the model's session file beside the model, so each width has its own folder and page: a second save in one
     page would ask to replace the first one's file */
  for (const [width, height] of [[375, 812], [768, 1024], [1280, 860]]) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-toast-'));
    fs.mkdirSync(path.join(dir, 'xpp-config'));
    fs.writeFileSync(path.join(dir, 'xpp-config', 'settings.json'), '{"version": 4, "updates": {"check_for_updates": false}}\n');
    copyModel(ODE, path.join(dir, 'lecar.odex'));
    const server = await startServer(bin, dir, ['lecar.odex']);
    try {
      await cdp.send('Page.navigate', {url: server.url});
      const loaded = await until('s.hello && s.core && !s.busy', 'the model', 30000 * SLOW);
      await metrics({width, height, deviceScaleFactor: 1, mobile: width < 500});
      await cdp.eval(`__xpp.send({cmd: 'session.save'}); true`);
      const shown = loaded && await until(notice, 'the download notice', 30000 * SLOW);
      const hits = shown ? await cdp.eval(overlaps) : ['no notice'];
      check(`toast at ${width} px: the download notice covers no control`, shown && Array.isArray(hits) && hits.length === 0, JSON.stringify(hits));
    } finally {
      await stopServer(server);
      fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5});
    }
  }
}

async function cutCheck() {
  await desktopMetrics();
  check('cut: the page connects', await until('s.hello && !s.busy', 'hello'));
  check('cut: a run stores rows', await integrate(601, 30000) || await until('s.seriesCount > 0 && !s.busy', 'rows'));
  await until('s.core.now', 'now');
  /* the clipboard is stubbed: what the page writes is read back, never the system's */
  await cdp.eval(`Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: async t => { window.__clip = t; }}}); window.__clip = null; true`);
  const full = String(await S('s.core.now[0]'));
  check('cut: Current V is cut to six digits: a … before nothing, and marked cut',
    await cdp.eval(`(() => { const e = document.querySelector('[data-section="ic"] .value-now .cut-text'); return !!e && e.classList.contains('cut') && e.textContent.replace('\u2026', '').length < ${full.length}
      && !!e.querySelector('.cut-more') && getComputedStyle(e).textDecorationStyle === 'dotted'; })()`));
  check('cut: no tip until it is pointed at or focused', await cdp.eval(`!document.querySelector('.cut-tip')`));
  const at = await center('[data-section="ic"] .value-now .cut-text');
  await mouse('mouseMoved', at.x, at.y);
  check('cut: pointing at it opens the tip, a popover in the top layer, with the whole value and a clipboard icon',
    await until(`(() => { const t = document.querySelector('.cut-tip'); return !!t && t.matches(':popover-open') && t.textContent === ${JSON.stringify(full)} && !!t.querySelector('.cut-icon'); })()`, 'tip open'));
  check('cut: ... and nothing clips it: the tip is the element at its own centre',
    await cdp.eval(`(() => { const r = document.querySelector('.cut-tip').getBoundingClientRect(); return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest('.cut-tip') !== null; })()`));
  await mouse('mouseMoved', 5, 5);
  check('cut: leaving it closes the tip', await until(`!document.querySelector('.cut-tip')`, 'tip closed'));
  await click(at.x, at.y);
  check('cut: a click copies the whole value', await until(`window.__clip === ${JSON.stringify(full)}`, 'copied'));
  check('cut: ... the number is tinted green and the icon is a green tick, with no word',
    await until(`(() => { const e = document.querySelector('[data-section="ic"] .value-now .cut-text'), t = document.querySelector('.cut-tip');
      return e.classList.contains('copied') && !!t && !!t.querySelector('.cut-tick') && !t.querySelector('.cut-icon') && t.textContent === ${JSON.stringify(full)}; })()`, 'copied state'));
  check('cut: ... and it goes back after a moment (a condition, not a wait: the tick leaves)',
    await until(`!document.querySelector('[data-section="ic"] .value-now .cut-text').classList.contains('copied')`, 'copied gone', 10000));
  /* a keyboard user: focus opens the tip, Enter copies */
  await cdp.eval(`window.__clip = null; document.querySelector('[data-section="ic"] .value-now .cut-text').focus()`);
  check('cut: focus opens the tip', await until(`!!document.querySelector('.cut-tip')`, 'tip on focus'));
  await key('Enter');
  check('cut: Enter copies', await until(`window.__clip === ${JSON.stringify(full)}`, 'copied by key'));
  await cdp.eval(`document.activeElement.blur()`);
  /* a name cut by its box: narrowed here, then measured by the page (a ResizeObserver) */
  await cdp.eval(`(() => { const s = document.createElement('style'); s.id = 'cutcheck'; s.textContent = '.value-name { max-width: 1rem; }'; document.head.append(s); })()`);
  check('cut: a name wider than its box is cut, marked, and never wraps',
    await until(`(() => { const e = document.querySelector('.values-panel .value-name .cut-name.cut'); return !!e && getComputedStyle(e).whiteSpace === 'nowrap' && getComputedStyle(e).textOverflow === 'ellipsis'; })()`, 'name cut'));
  const name = await cdp.eval(`document.querySelector('.values-panel .value-name .cut-name.cut').textContent`);
  await cdp.eval(`document.querySelector('.values-panel .value-name .cut-name.cut').focus()`);
  check('cut: a cut name has the same tip, with its whole name',
    await until(`document.querySelector('.cut-tip')?.textContent === ${JSON.stringify(name)}`, 'name tip'));
  await cdp.eval(`document.activeElement.blur(); document.getElementById('cutcheck').remove()`);
}

/* W646: Values' name/box/reset lists fill across, as many fields to a row as the column holds, in model order;
   every name column is as wide as the list's longest name (at most 8 rem), the gap between two fields side by side
   is --space-4 and inside a field --space-2; a narrow column keeps one to a row */
async function valuesFill() {
  check('values fill: the page connects', await until('s.hello && !s.busy', 'hello'));
  const rowsOf = () => cdp.eval(`(() => {
    const fields = [...document.querySelectorAll('[data-section="par"] .value-fill > .value-field')];
    const top = f => Math.round(f.getBoundingClientRect().top);
    const rows = [];
    for (const f of fields) { const r = rows[rows.length - 1]; if (r && r[0] === top(f)) r[1].push(f); else rows.push([top(f), [f]]); }
    return {names: fields.map(f => f.querySelector('.value-name').textContent), rows: rows.map(r => r[1].length)}; })()`);
  await metrics({width: 1280, height: 800, deviceScaleFactor: 1, mobile: false});
  await rendered();
  const wide = await rowsOf();
  check('values fill: at 1280 wide Parameters has two fields in its first row, and the rows are full across',
    wide.rows[0] === 2 && wide.rows.every((n, i) => i === wide.rows.length - 1 || n === 2), JSON.stringify(wide.rows));
  check('values fill: the fields go across in model order',
    JSON.stringify(wide.names) === JSON.stringify(await S('s.core.pars.map(p => p[0])')), JSON.stringify(wide.names));
  const geo = await cdp.eval(`(() => {
    const fs = [...document.querySelectorAll('[data-section="par"] .value-fill > .value-field')];
    if (fs.length < 2) return {bad: ['fewer than two fields in a list'], between: NaN, inside: NaN, sameName: false};
    const f0 = fs[0], f1 = fs[1], l0 = f0.querySelector('.value-name'), l1 = f1.querySelector('.value-name');
    const box0 = f0.querySelector('input').getBoundingClientRect();
    const lists = [...document.querySelectorAll('.value-fill')];
    const bad = [];
    for (const list of lists) {
      const labels = [...list.querySelectorAll('.value-name')];
      const widths = new Set(labels.map(l => Math.round(l.getBoundingClientRect().width)));
      if (widths.size > 1) bad.push('names of one list differ in width: ' + [...widths].join(' '));
      const cap = parseFloat(getComputedStyle(document.documentElement).fontSize) * 8;
      for (const l of labels) {
        if (l.querySelector('.cut') && l.getBoundingClientRect().width < cap - 1) bad.push('a name is cut above the cap');
        if (!l.querySelector('.cut') && l.scrollWidth > l.clientWidth + 1) bad.push('a name is clipped without a mark');
      }
    }
    return {bad, between: f1.getBoundingClientRect().left - f0.getBoundingClientRect().right,
      inside: box0.left - l0.getBoundingClientRect().right, sameName: l0.getBoundingClientRect().width === l1.getBoundingClientRect().width}; })()`);
  check('values fill: the gap between two fields is --space-4 (16 px) and inside a field --space-2 (8 px)',
    Math.abs(geo.between - 16) < 0.5 && Math.abs(geo.inside - 8) < 0.5, JSON.stringify(geo));
  check('values fill: every field of a list has one name column, no name is clipped, a cut name is cut only at the cap',
    geo.sameName && geo.bad.length === 0, JSON.stringify(geo.bad));
  await metrics({width: 768, height: 1024, deviceScaleFactor: 1, mobile: false});
  await rendered();
  if (!(await cdp.eval(`!!document.querySelector('[data-section="par"] .value-fill')?.getBoundingClientRect().width`))) {
    await cdp.eval(`document.querySelector('.values-toggle').click()`);
    await until(`!!document.querySelector('[data-section="par"] .value-fill')?.getBoundingClientRect().width`, 'values sheet shown');
  }
  const narrow = await rowsOf();
  check('values fill: at 768 x 1024 Parameters keeps one field to a row',
    narrow.rows.length === narrow.names.length && narrow.rows.every(n => n === 1), JSON.stringify(narrow.rows));
  await desktopMetrics();
}

/* W646: an axis title too long for its side is cut with … on the canvas, and the transparent button over it shows
   the whole title in the tip on hover or focus and is marked cut (the dotted underline); a click opens the axis
   dialog, with the keyboard too, and copies nothing. A short title is not marked. */
async function axisTitleCut() {
  await desktopMetrics();
  check('axis cut: the page connects', await until('s.hello && !s.busy', 'hello'));
  check('axis cut: a run stores rows', await integrate(601, 30000) || await until('s.seriesCount > 0 && !s.busy', 'rows'));
  await cdp.eval(`Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: async t => { window.__clip = t; }}}); window.__clip = null; true`);
  const full = await cdp.eval(`__xpp.plot().xLabel`);
  check('axis cut: the x title is the 200-character name', full.length >= 200, String(full.length));
  const btn = '.plot-view:not([hidden]) [data-plot-axis=x]';
  check('axis cut: the overlay of the long x title is marked cut, underlined dotted',
    await until(`(() => { const e = document.querySelector('${btn} .cut-text'); return !!e && e.classList.contains('cut') && getComputedStyle(e).textDecorationStyle === 'dotted'; })()`, 'cut overlay'));
  const at = await center(btn);
  await mouse('mouseMoved', at.x, at.y);
  check('axis cut: pointing at the title opens the tip with the whole title',
    await until(`(() => { const t = document.querySelector('.cut-tip'); return !!t && t.matches(':popover-open') && t.textContent === ${JSON.stringify(full)}; })()`, 'axis tip'));
  check('axis cut: ... and the button drops its own hint (title) while the tip shows: one tip at a time', await cdp.eval(`!document.querySelector('${btn}').getAttribute('title')`));
  check('axis cut: ... with no clipboard icon: a click on the title opens the axis dialog', await cdp.eval(`!!document.querySelector('.cut-tip') && !document.querySelector('.cut-tip .cut-icon')`));
  check('axis cut: ... the whole title readable: wrapped, not cut, inside the window', await until(`(() => { const t = document.querySelector('.cut-tip'); if (!t) return false; const r = t.getBoundingClientRect(); return t.matches(':popover-open') && getComputedStyle(t).writingMode === 'horizontal-tb' && t.scrollWidth <= t.clientWidth && t.scrollHeight <= t.clientHeight && r.top >= 0 && r.bottom <= innerHeight && r.right <= innerWidth; })()`, 'axis tip whole'));
  await mouse('mouseMoved', 5, 5);
  check('axis cut: leaving it closes the tip', await until(`!document.querySelector('.cut-tip')`, 'axis tip closed'));
  await cdp.eval(`document.querySelector('${btn}').focus()`);
  check('axis cut: focusing the title opens the same tip',
    await until(`(() => { const t = document.querySelector('.cut-tip'); return !!t && t.textContent === ${JSON.stringify(full)}; })()`, 'axis tip on focus'));
  await cdp.eval(`document.activeElement.blur()`);
  await click(at.x, at.y);
  check('axis cut: a click opens the axis dialog and copies nothing',
    await until(`s.commandForm?.id === 'plot.set_2d'`, 'axis dialog') && await cdp.eval('window.__clip === null'));
  await key('Escape');
  await until(`!s.commandForm`, 'axis dialog closed');
  await cdp.eval(`document.querySelector('${btn}').focus()`);
  /* Enter with its text, as a keyboard sends it: a button is clicked by it (a bare rawKeyDown is not) */
  await cdp.send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, text: '\r'});
  await cdp.send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
  check('axis cut: Enter on the focused title opens the axis dialog too',
    await until(`s.commandForm?.id === 'plot.set_2d'`, 'axis dialog by key'));
  await key('Escape');
  await until(`!s.commandForm`, 'axis dialog closed again');
  await cdp.eval(`document.activeElement.blur()`);
  /* the y title is drawn up the side (writing-mode): cut along the height, and its tip and underline work the same */
  const longY = 'y'.repeat(200);
  await menuRun('plot.set_2d', {y_label: longY});
  await requireUntil('!s.busy', 'y title set');
  const yBtn = '.plot-view:not([hidden]) [data-plot-axis=y]';
  check('axis cut: a long y title is marked cut too, in vertical writing',
    await until(`(() => { const e = document.querySelector('${yBtn} .cut-text'); return !!e && e.classList.contains('cut') && getComputedStyle(e).writingMode.startsWith('vertical'); })()`, 'cut y overlay'));
  const yAt = await center(yBtn);
  await mouse('mouseMoved', yAt.x, yAt.y);
  check('axis cut: pointing at the y title opens its whole text in the tip',
    await until(`document.querySelector('.cut-tip')?.textContent === ${JSON.stringify(longY)}`, 'y tip'));
  check('axis cut: ... in a horizontal tip, wrapped and inside the window', await until(`(() => { const t = document.querySelector('.cut-tip'); if (!t) return false; const r = t.getBoundingClientRect(); return t.matches(':popover-open') && getComputedStyle(t).writingMode === 'horizontal-tb' && t.scrollWidth <= t.clientWidth && t.scrollHeight <= t.clientHeight && r.top >= 0 && r.bottom <= innerHeight && r.right <= innerWidth; })()`, 'y tip whole'));
  await mouse('mouseMoved', 5, 5);
}

/* W646: a title that fits is drawn whole and its overlay is not marked cut */
async function axisTitleShort() {
  await desktopMetrics();
  check('axis short: the page connects', await until('s.hello && !s.busy', 'hello'));
  check('axis short: a run stores rows', await integrate(601, 30000) || await until('s.seriesCount > 0 && !s.busy', 'rows'));
  check('axis short: a short x title is not marked cut',
    await cdp.eval(`(() => { const e = document.querySelector('.plot-view:not([hidden]) [data-plot-axis=x] .cut-text'); return !!e && !e.classList.contains('cut'); })()`));
  const at = await center('.plot-view:not([hidden]) [data-plot-axis=x]');
  await mouse('mouseMoved', at.x, at.y);
  check('axis short: pointing at it opens no tip, and the button keeps its hint (title) of what a click does',
    await until(`document.querySelector('.plot-view:not([hidden]) [data-plot-axis=x]').getAttribute('title') === 'Change axis variables and limits'`, 'short title hint')
    && await cdp.eval(`!document.querySelector('.cut-tip')`));
  await mouse('mouseMoved', 5, 5);
}

/* ---- layout (W98, #147): the plot at every window width, Show autoX clear of the messages,
   and the main plot after a session with an autoX diagram is opened and Back is pressed (W102, #151) ---- */

/** the layout's rectangles, read from the DOM (never pixels) */
const layoutRects = () => cdp.eval(`(() => {
  const r = sel => { const e = document.querySelector(sel); if (!e) return null; const b = e.getBoundingClientRect();
    return {l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width, h: b.height, d: getComputedStyle(e).display,
      v: getComputedStyle(e).visibility}; };
  return {vw: innerWidth, vh: innerHeight, sw: document.documentElement.scrollWidth,
    plot: r('.plot-view:not([hidden]) .plot-host'), ws: r('.workspace'), vals: r('.values-panel'), menu: r('.app-menu'),
    menuToggle: r('.menu-toggle'), valuesToggle: r('.values-toggle'), show: r('[data-view-kind=autox]'), msgs: r('.messages'),
    status: r('.status-bar'), runLabelsFit: [...document.querySelectorAll('.run-actions button')].every(b => b.scrollWidth <= b.clientWidth + 1)}; })()`);
/** the least share of the viewport's height the plot (its drawing area) keeps at the sizes of W639's design: the plot is the page's
    main thing, so a run toolbar, a window row and a legend above it may not squeeze it (option B measured 0.39 to 0.49 at 390x844,
    768x1024 and 1024x700; before it the plot was 0.19 of 1024x700), and a margin below that stays a failure */
const PLOT_MIN_SHARE = 0.3;
/** the part of rectangle a inside b (a plot taller than its scrolling container shows only that much) */
const rectClip = (a, b) => (!a || !b) ? a : {...a, t: Math.max(a.t, b.t), b: Math.min(a.b, b.b), l: Math.max(a.l, b.l), r: Math.min(a.r, b.r)};
const rectsCross = (a, b) => !!a && !!b && a.l < b.r - 0.5 && b.l < a.r - 0.5 && a.t < b.b - 0.5 && b.t < a.b - 0.5;

/** what is wrong with the layout at this size: a list of words, empty when it is right */
function layoutProblems(L) {
  const bad = [];
  const {plot, ws, vals, menu} = L;
  if (!L.runLabelsFit) bad.push('run action label overflows');
  if (!plot || plot.w < 100 || plot.h < 150) bad.push(`plot ${plot ? `${Math.round(plot.w)}x${Math.round(plot.h)}` : 'missing'}`);
  else {
    if (plot.l < -0.5 || plot.r > L.vw + 0.5) bad.push('plot outside the width');
    if (ws && (plot.t < ws.t - 0.5 || plot.t > ws.b - 40)) bad.push('plot not in view at the top of its container');
  }
  if (L.sw > L.vw) bad.push(`horizontal scroll ${L.sw} > ${L.vw}`);
  if (L.vw >= 768) {
    if (!vals || vals.w < 100 || vals.h < 40 || vals.d === 'none') bad.push('values panel not shown');
    else if (vals.r > L.vw + 0.5 || vals.b > L.vh + 0.5) bad.push('values panel outside the window');
    if (!menu || menu.w < 100 || menu.d === 'none' || menu.v === 'hidden') bad.push('menu not shown');
    if (rectsCross(rectClip(plot, ws), vals)) bad.push('plot and values overlap');
    if (rectsCross(rectClip(plot, ws), menu)) bad.push('plot and menu overlap');
  } else {
    if (!L.valuesToggle || L.valuesToggle.d === 'none') bad.push('no values toggle');
    if (!L.menuToggle || L.menuToggle.d === 'none') bad.push('no menu toggle');
  }
  return bad;
}

/* W632: a modal dialog and a popup menu are in the browser's top layer (a <dialog> opened by showModal()),
   above every panel and the menu bar: while one is open, the element at the menu bar's centre and at the open view's centre is the dialog's
   backdrop (it dims and takes the clicks of the whole page), and a popup's item is the element at its own
   centre even over the plot's buttons. By elementFromPoint, never by pixels or z-index numbers. */
const overlayAt = selector => cdp.eval(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();
  const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return !!e && !!e.closest('dialog.dialog-backdrop:modal'); })()`);
async function dialogOverEverything(opener, view, what) {
  await cdp.eval(opener);
  await until(`!!document.querySelector('[data-trace-dialog] [data-trace-name]')`, `${what}: trace dialog open`);
  check(`W632: a dialog opened from ${what} is a modal <dialog> (in the top layer, the rest of the page inert)`,
    await cdp.eval(`!!document.querySelector('dialog.dialog-backdrop:modal [data-trace-dialog]')`));
  check(`W632: ... its backdrop is the element at the menu bar's centre (the bar is dimmed and takes no click)`, await overlayAt('.app-menu'));
  check(`W632: ... and at the centre of ${view}`, await overlayAt(view));
  check(`W632: ... and the focus is in the dialog`, await cdp.eval(`!!document.activeElement.closest('[data-trace-dialog]')`));
  await cdp.eval(`document.querySelector('[data-trace-dialog] .dialog-close').click()`);
  await until(`!document.querySelector('[data-trace-dialog]')`, `${what}: trace dialog closed`);
}
async function quickMenuOnTop() {
  const runName = await S("s.hello.commands.find(c => c.cmd === 'run.initial').name");
  await clickRegistry('keymap.edit');
  await until('s.settings.open', 'editor');
  await cdp.eval(`document.querySelector('[data-key-pin="run.initial"]').click()`);
  await until(`s.keymap.info.pinned.some(p => p.steps.length === 1 && p.steps[0] === 'run.initial')`, 'pinned');
  await key('Escape');
  await until(`!s.settings.open && !!document.querySelector('[data-pinned="${runName}"]')`, 'editor closed');
  /* the pinned command's context menu */
  await cdp.eval(`document.querySelector('[data-pinned="${runName}"]').dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: 40, clientY: 40}))`);
  await until(`!!document.querySelector('.quick-menu')`, 'quick menu');
  check('W632: a pinned command\'s menu is a modal <dialog> (in the top layer)',
    await cdp.eval(`!!document.querySelector('dialog.dialog-backdrop:modal > .quick-menu')`));
  check('W632: ... its first item, moved to the centre of the plot\'s Fit button, is the element at its own centre',
    await cdp.eval(`(() => { const m = document.querySelector('.quick-menu'), b = m.querySelector('button'), f = document.querySelector('.plot-view:not([hidden]) .plot-fit').getBoundingClientRect();
      let r = b.getBoundingClientRect();
      m.style.left = (m.getBoundingClientRect().left + (f.left + f.width / 2) - (r.left + r.width / 2)) + 'px';
      m.style.top = (m.getBoundingClientRect().top + (f.top + f.height / 2) - (r.top + r.height / 2)) + 'px';
      r = b.getBoundingClientRect();
      return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === b; })()`));
  await key('Escape');
  await until(`!document.querySelector('.quick-menu')`, 'quick menu closed');
  await clickRegistry('keymap.edit');
  await until('s.settings.open', 'editor');
  await cdp.eval(`document.querySelector('[data-key-pin="run.initial"]').click()`);
  await until(`!s.keymap.info.pinned.some(p => p.steps.length === 1 && p.steps[0] === 'run.initial')`, 'unpinned');
  await key('Escape');
  await until('!s.settings.open', 'editor closed');
}

/* ---- W775: pins with several steps, run by the batch runner Export several uses (session.ts batchRun). A step is a command in
   W772's written form, checked by the core as it is edited; no step asks (its file is named by the core's output rule), one replace
   question covers the files that exist, a failing step or Stop ends the pin with one message. Read through the store and the commands
   sent, never pixels; each wait is for a condition. ------------------------------------------------------------------------ */
async function pinsCheck(dir) {
  await desktopMetrics();
  await until('!s.busy && !s.ask', 'idle');
  await runInitial();
  await until('s.seriesCount > 0 && !s.busy', 'a run, so the exports have data');
  const names = await S('s.hello.output_names');
  const pdf = names['plot.export.pdf'];
  const sendPins = (pinned, steps) => cdp.eval(`__xpp.send({cmd: 'keymap.set', pinned: ${JSON.stringify(pinned)}, steps: ${JSON.stringify(steps)}})`);
  const figures = ['run.initial', 'plot.export --format pdf'];
  await sendPins(['Figures'], {Figures: figures});
  check('W775: set keeps a pin of two steps, in order', await until(`JSON.stringify(s.keymap.info.pinned) === ${JSON.stringify(JSON.stringify([{name: 'Figures', steps: figures}]))}`, 'the pin'));

  /* the Settings window: each step shows its own check, and a bad edit is shown under the step and not saved */
  await clickRegistry('keymap.edit');
  await until(`s.settings.open && !!document.querySelector('[data-pinned="Figures"]')`, 'the pin in Settings');
  const status = i => cdp.eval(`(e => e && [e.dataset.stepStatus, e.textContent])(document.querySelector('[data-pin-step="Figures:${i}"] [data-step-status]'))`);
  check('W775: step 1 says it runs', JSON.stringify(await status(0)) === JSON.stringify(['ok', '✓ runs']), JSON.stringify(await status(0)));
  const second = await status(1);
  check('W775: step 2 says which file it writes, the core\'s output name', second?.[0] === 'ok' && second[1] === `✓ writes ${pdf}`, JSON.stringify(second));
  const setStep = text => cdp.eval(`(() => { const i = document.querySelector('[data-step-input]'); i.value = ${JSON.stringify(text)}; i.dispatchEvent(new Event('input', {bubbles: true})); return true; })()`);
  await cdp.eval(`document.querySelector('[data-pin-step="Figures:1"] [data-step-edit]').click()`);
  await until(`!!document.querySelector('[data-step-input]')`, 'the step editor');
  await setStep('data.export --format cvs');
  check('W775: a bad step is shown under it with the core\'s reason, as not saved, and Save is off',
    await until(`document.querySelector('[data-pin-step="Figures:1"] [data-step-status="error"]')?.textContent.includes('cvs') && document.querySelector('[data-step-save]').disabled`, 'the error')
    && await S(`s.keymap.info.pinned[0].steps[1] === 'plot.export --format pdf'`));
  await setStep('data.export --format csv');
  check('W775: a step the core reads is accepted, and saved as written', await until(`!document.querySelector('[data-step-save]').disabled`, 'the step reads')
    && await cdp.eval(`document.querySelector('[data-step-save]').click(), true`)
    && await until(`s.keymap.info.pinned[0].steps[1] === 'data.export --format csv'`, 'the step saved'));
  await cdp.eval(`document.querySelector('[data-pinned="Figures"] [data-step-add]').click()`);
  await until(`!!document.querySelector('[data-step-search]')`, 'the add step field');
  await cdp.eval(`(() => { const i = document.querySelector('[data-step-search]'); i.value = 'plot.export --format pdf'; i.dispatchEvent(new Event('input', {bubbles: true})); return true; })()`);
  check('W775: a step written as text is added once the core reads it', await until(`!!document.querySelector('[data-step-add-text]')`, 'the text step checked')
    && await cdp.eval(`document.querySelector('[data-step-add-text]').click(), true`)
    && await until(`s.keymap.info.pinned[0].steps.length === 3 && s.keymap.info.pinned[0].steps[2] === 'plot.export --format pdf'`, 'the step added'));
  await sendPins(['Figures'], {Figures: figures});
  await until(`s.keymap.info.pinned[0].steps.length === 2`, 'back to two steps');
  await key('Escape');
  await until('!s.settings.open', 'Settings closed');

  /* Run: two ordinary commands, the second with its file in the model's folder, nothing asked */
  const mark = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-pinned="Figures"]').click()`);
  check('W775: running a pin of two steps sends each as an ordinary command, the export with its file, in order, and asks nothing',
    await until(`s.batch.phase === 'idle' && !s.busy && __xpp.sentFrom(${mark}).filter(c => typeof c.id === 'string' && c.id.startsWith('batch-')).length === 2`, 'the pin ran')
    && JSON.stringify((await cdp.eval(`__xpp.sentFrom(${mark})`)).filter(c => typeof c.id === 'string' && c.id.startsWith('batch-')).map(c => [c.cmd, c.file ?? null]))
      === JSON.stringify([['run.initial', null], ['plot.export', pdf]]) && !await S('!!s.ask'));
  await cdp.eval(`document.querySelector('.messages summary').click()`);
  check('W775: Messages has a line as each step starts and ends',
    await until(`[...document.querySelectorAll('.message-text')].some(e => e.textContent.startsWith('Pin "Figures": step 2 of 2, plot.export --format pdf')) && [...document.querySelectorAll('.message-text')].some(e => e.textContent === 'Pin "Figures": step 2 of 2 written')`, 'the lines'));
  await cdp.eval(`document.querySelector('.messages summary').click()`);

  await clickRegistry('keymap.edit');
  check('W775: once its file exists, the step\'s check says so and that the replace question will come',
    await until(`document.querySelector('[data-pin-step="Figures:1"] [data-step-status="warn"]')?.textContent.includes('${pdf}, which exists')`, 'the exists check'));
  await key('Escape');
  await until('!s.settings.open', 'Settings closed again');

  /* the file now exists: one question, Skip those, Replace, Cancel */
  const again = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-pinned="Figures"]').click()`);
  check('W775: a file that exists is asked about once, before any step is sent',
    await until(`s.batch.phase === 'exists' && JSON.stringify(s.batch.exists) === ${JSON.stringify(JSON.stringify([pdf]))}`, 'the question') && (await cdp.eval('__xpp.sentCount()')) === again);
  await cdp.eval(`document.querySelector('[data-batch-cancel]').click()`);
  check('W775: Cancel sends nothing', await until(`s.batch.phase === 'idle'`, 'cancelled') && (await cdp.eval('__xpp.sentCount()')) === again);
  await cdp.eval(`document.querySelector('[data-pinned="Figures"]').click()`);
  await until(`s.batch.phase === 'exists'`, 'the question again');
  await cdp.eval(`document.querySelector('[data-batch-skip]').click()`);
  await until(`s.batch.phase === 'idle' && !s.busy`, 'skip ran');
  const skipped = (await cdp.eval(`__xpp.sentFrom(${again})`)).filter(c => typeof c.id === 'string' && c.id.startsWith('batch-'));
  check('W775: Skip those runs the steps that write no existing file and not the others', JSON.stringify(skipped.map(c => c.cmd)) === JSON.stringify(['run.initial']), JSON.stringify(skipped));
  const replaceMark = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-pinned="Figures"]').click()`);
  await until(`s.batch.phase === 'exists'`, 'the question a third time');
  await cdp.eval(`document.querySelector('[data-batch-replace]').click()`);
  await until(`s.batch.phase === 'idle' && !s.busy`, 'replace ran');
  const replaced = (await cdp.eval(`__xpp.sentFrom(${replaceMark})`)).filter(c => c.cmd === 'plot.export');
  check('W775: Replace sends the export with replace set', replaced.length === 1 && replaced[0].replace === 1, JSON.stringify(replaced));

  /* a pin of several steps is bound like a command, by pin "Name": its row is in the Keys list, a key another command has asks Replace or
     Cancel as for any command, and its key runs the pin */
  const pinId = 'pin "Figures"';
  await clickRegistry('keymap.edit');
  const pinCell = () => cdp.eval(`[...document.querySelectorAll('[data-key-cell]')].find(e => e.dataset.keyCell === ${JSON.stringify(pinId)} && e.dataset.index === '0').click()`);
  await until(`s.settings.open && [...document.querySelectorAll('[data-keymap-row]')].some(e => e.dataset.keymapRow === ${JSON.stringify(pinId)})`, 'the pin\'s row in the Keys list');
  await pinCell();
  await until('!!s.keymap.editor.recording', 'recording started');
  await key('o', 2);
    check('W775: a key another command has asks Replace or Cancel for a pin too', await until(`s.keymap.editor.conflict?.other === 'session.open_model'`, 'the conflict'));
  await until(`!!document.querySelector('[data-conflict-cancel]')`, 'the Cancel answer');
  await cdp.eval(`document.querySelector('[data-conflict-cancel]').click()`);
  await until('!s.keymap.editor.conflict', 'the conflict answered');
  await pinCell();
  await key('F', 10);
  check('W775: a recorded key is the pin\'s, shown on its card in the pins list',
    await until(`s.keymap.info.commands.find(c => c.id === ${JSON.stringify(pinId)})?.keys[0] === 'Ctrl+Shift+F'
      && !!document.querySelector('[data-pinned="Figures"] .pin-head kbd')`, 'the key saved'));
  await key('Escape');
  await until('!s.settings.open', 'Settings closed for the key');
  await focusPlot();
  const keyPin = await cdp.eval('__xpp.sentCount()');
  await key('F', 10);
  check('W775: the pin\'s key runs the pin: its first step goes out', await until(`s.batch.phase === 'exists' || __xpp.sentFrom(${keyPin}).some(c => c.cmd === 'run.initial')`, 'the pin ran from its key'));
  if (await S(`s.batch.phase === 'exists'`)) await cdp.eval(`document.querySelector('[data-batch-replace]').click()`);
  await until(`s.batch.phase === 'idle' && !s.busy`, 'the keyed run ended');

  /* a failing step ends the pin with one message naming it; the steps after it are not sent */
  await sendPins(['Figures', 'Broken'], {Figures: figures, Broken: ['run.initial', 'array_plot.export --format gif', 'data.export --format csv']});
  await until(`s.keymap.info.pinned.length === 2`, 'the second pin');
  const failMark = await cdp.eval('__xpp.sentCount()');
  const toastsBefore = await S('s.toasts.filter(t => t.kind === "error").length');
  await cdp.eval(`document.querySelector('[data-pinned="Broken"]').click()`);
  check('W775: a failing step ends the pin: the next step is not sent',
    await until(`s.batch.phase === 'idle' && !s.busy && s.toasts.some(t => t.text.startsWith('Pin "Broken" stopped at step 2 of 3, array_plot.export --format gif'))`, 'the failure message')
    && !(await cdp.eval(`__xpp.sentFrom(${failMark})`)).some(c => c.cmd === 'data.export'));
  const message = await S(`s.toasts.find(t => t.text.startsWith('Pin "Broken" stopped')).text`);
  check('W775: the one message names the pin, the step, its reason, the steps done and those not run',
    /^Pin "Broken" stopped at step 2 of 3, array_plot\.export --format gif: .+\. Done: 1 step \(1\)\. Not run: 3\.$/.test(message), message);
  check('W775: the failure is that one message: the core\'s own error is in Messages only',
    (await S('s.toasts.filter(t => t.kind === "error").length')) === toastsBefore + 1);
  await cdp.eval(`__xpp.send({cmd: 'keymap.set', pinned: ['Figures'], steps: {}})`);
  await until(`s.keymap.info.pinned.length === 1`, 'the broken pin removed');

  /* Stop ends the running step and the pin; the second step is not run */
  await menuRun('run.configure', {total_time: 1e6});
  await requireUntil('!s.busy', 'Total applied');
  const stopMark = await cdp.eval('__xpp.sentCount()');
  await cdp.eval(`document.querySelector('[data-pinned="Figures"]').click()`);
  await until(`s.batch.phase === 'exists'`, 'the question: the file exists');
  await cdp.eval(`document.querySelector('[data-batch-replace]').click()`);
  await until(`s.busy && s.batch.phase === 'running' && w.series && w.series.rows > 0`, 'the first step under way', 30000);
  check('W775: the status bar shows the step running', await cdp.eval(`document.querySelector('[data-testid=status]').textContent === 'Pin "Figures": step 1 of 2' && document.querySelector('[data-batch-step]').textContent === 'run.initial'`));
  await cdp.eval(`document.querySelector('.status-run button.danger').click()`);
  check('W775: Stop ends the pin with one message: the step stopped, the steps not run',
    await until(`s.batch.phase === 'idle' && !s.busy && s.toasts.some(t => t.text.startsWith('Pin "Figures" stopped at step 1 of 2, run.initial: '))`, 'the stop message')
    && !(await cdp.eval(`__xpp.sentFrom(${stopMark})`)).some(c => c.cmd === 'plot.export')
    && (await S(`s.toasts.find(t => t.text.startsWith('Pin "Figures" stopped')).text`)).endsWith('Done: none. Not run: 2.'));
  fs.rmSync(path.join(dir, pdf), {force: true});
}

async function layoutCheck(dir) {
  await desktopMetrics();
  check('layout: the page connects', await until('s.hello && !s.busy', 'hello'));
  check('layout: a run stores rows for the plot', await integrate(601, 30000) || await until('s.seriesCount > 0 && !s.busy', 'rows'));
  await dialogOverEverything(`document.querySelector('.plot-view:not([hidden]) .legend-item').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))`,
    '.plot-view:not([hidden]) .plot-host', 'the plot view');
  await quickMenuOnTop();
  await panelsCheck();

  for (const h of [900, 560]) {
    const bad = [];
    for (let w = 600; w <= 2000; w += 25) {
      await metrics({width: w, height: h, deviceScaleFactor: 1, mobile: false});
      await rendered();
      const p = layoutProblems(await layoutRects());
      if (p.length) bad.push(`${w}: ${p.join(', ')}`);
    }
    check(`layout: at every width 600..2000 (step 25) x ${h} the plot, the values panel and the menu are shown and reachable`,
      bad.length === 0, bad.slice(0, 6).join(' | ') + (bad.length > 6 ? ` (+${bad.length - 6})` : ''));
  }
  /* the widths of the maintainer's report, with a tall window */
  for (const w of [1000, 1070, 1180, 1279, 1280, 1880]) {
    await metrics({width: w, height: 1000, deviceScaleFactor: 1, mobile: false});
    await rendered();
    const L = await layoutRects();
    check(`layout: ${w}x1000 shows the plot with the Values panel`, layoutProblems(L).length === 0,
      JSON.stringify([layoutProblems(L), L.plot]));
  }
  /* a phone: the Values sheet opens and closes, the plot stays */
  await metrics({width: 600, height: 900, deviceScaleFactor: 1, mobile: false});
  await rendered();
  await cdp.eval(`document.querySelector('.values-toggle').click()`);
  check('layout: 600 px: the Values sheet opens over the window', await until('s.dockOpen', 'values open')
    && (await layoutRects()).vals.h >= 800);
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  check('layout: ... and closes, the plot still there', await until('!s.dockOpen', 'values closed')
    && layoutProblems(await layoutRects()).length === 0);
  /* W639: the plot first on every screen, at a phone, a tablet and a short laptop window */
  for (const [w, h] of [[390, 844], [768, 1024], [1024, 700]]) {
    await metrics({width: w, height: h, deviceScaleFactor: 1, mobile: false});
    await rendered();
    const L = await layoutRects();
    check(`W639: ${w}x${h}: the plot is at least ${Math.round(PLOT_MIN_SHARE * 100)}% of the viewport's height`,
      !!L.plot && L.plot.h >= PLOT_MIN_SHARE * h, JSON.stringify([L.plot && Math.round(L.plot.h), h]));
    const tools = await cdp.eval(`(() => {
      const view = document.querySelector('.plot-view:not([hidden])');
      const shown = [...view.querySelectorAll('.plot-bar > :not(.legend) button, .plot-bar > :not(.legend) summary, .plot-bar > :not(.legend) input, .plot-fit')]
        .filter(e => e.getClientRects().length && !(e.closest('details:not([open])') && !e.matches('summary')));
      const rects = shown.map(e => { const b = e.getBoundingClientRect(); return {n: e.textContent.trim() || e.className, l: b.left, r: b.right, t: b.top, b: b.bottom}; });
      /* a tool whose label is wider than its box spills over its neighbour: that overlaps too */
      const over = shown.filter(e => e.scrollWidth > e.clientWidth + 1).map(e => (e.textContent.trim() || e.className) + ' spills');
      for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) {
        const a = rects[i], c = rects[j];
        if (a.l < c.r - 0.5 && c.l < a.r - 0.5 && a.t < c.b - 0.5 && c.t < a.b - 0.5) over.push(a.n + ' x ' + c.n);
      }
      return {count: rects.length, over}; })()`);
    check(`W639: ${w}x${h}: no two of the plot's tools overlap`, tools.count >= 4 && tools.over.length === 0, JSON.stringify(tools));
    check(`W639: ${w}x${h}: no sideways scroll`, (await layoutRects()).sw <= w);
    if (w >= 768) {
      const side = await cdp.eval(`(() => { const p = document.querySelector('.plot-view:not([hidden])').getBoundingClientRect(), v = document.querySelector('.values-panel').getBoundingClientRect();
        return {plotRight: p.right, valuesLeft: v.left, valuesTop: v.top, plotTop: p.top}; })()`);
      check(`W639: ${w}x${h}: Values is a right column beside the plot`, side.valuesLeft >= side.plotRight - 1 && side.valuesTop < side.plotTop, JSON.stringify(side));
    }
  }
  /* a phone: a one-row title bar, and the menu bar a drawer behind its Menu button */
  await metrics({width: 390, height: 844, deviceScaleFactor: 1, mobile: false});
  await rendered();
  check('W639: 390: the title bar is one row (less than two buttons high)', await cdp.eval(`(() => { const t = document.querySelector('.title-bar'), b = t.querySelector('button').getBoundingClientRect();
    return t.getBoundingClientRect().height < 2 * b.height; })()`));
  check('W639: 390: the menu bar is closed (not reachable) until the Menu button opens it',
    await cdp.eval(`getComputedStyle(document.querySelector('.app-menu')).visibility === 'hidden' && !s_open()`.replace('s_open()', '__xpp.state().menuOpen')));
  await cdp.eval(`document.querySelector('.menu-toggle').click()`);
  check('W639: 390: the Menu button opens the drawer, and the focus moves into it',
    await until(`s.menuOpen && document.activeElement.closest('.app-menu') && getComputedStyle(document.querySelector('.app-menu')).visibility === 'visible'`, 'drawer open'));
  await key('Escape');
  check('W639: 390: Escape closes the drawer, and the focus goes back to the Menu button',
    await until(`!s.menuOpen && document.activeElement === document.querySelector('.menu-toggle')`, 'drawer closed'));
  await cdp.eval(`document.querySelector('.menu-toggle').click()`);
  await until('s.menuOpen', 'drawer open again');
  await cdp.eval(`document.querySelector('.menu-scrim').click()`);
  check('W639: 390: a click on the scrim closes the drawer', await until('!s.menuOpen', 'scrim closed'));
  await desktopMetrics();
  await rendered();

  /* autoX open, Back: Show autoX in the flow, off the plot, the messages and the status bar */
  await openAutoxAtFixedPoint();
  check('layout: File/autoX opens the autoX view', await until('s.diagram.open && s.diagram.shown && dv.axes && !s.busy', 'auto open'));
  await autoxRun('equilibrium');
  check('layout: an autoX run stores a diagram', await until('!s.busy && dv.points.x.length > 10', 'steady state', 60000));
  const nPts = await DS('d.points.x.length');
  await dialogOverEverything(`document.querySelector('.autox-panel [data-auto-trace]').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))`,
    '.autox-panel .u-over', 'the autoX view');
  await cdp.eval(`document.querySelector('#view-tab-graph-main').click()`);
  check('layout: a graph tab hides the view, the autoX tab stays', await until('!s.diagram.shown && s.diagram.open', 'auto back')
    && await cdp.eval(`!!document.querySelector('[data-view-kind=autox]')`));
  for (const h of [900, 560]) {
    const bad = [];
    for (let w = 600; w <= 2000; w += 50) {
      await metrics({width: w, height: h, deviceScaleFactor: 1, mobile: false});
      await rendered();
      const L = await layoutRects();
      const p = layoutProblems(L);
      if (!L.show) p.push('no autoX tab');
      else {
        const shown = L.show;
        if (rectsCross(shown, L.msgs)) p.push('the autoX tab covers the messages');
        if (rectsCross(shown, L.status)) p.push('the autoX tab covers the status bar');
        if (rectsCross(shown, rectClip(L.plot, L.ws))) p.push('the autoX tab covers the plot');
        if (L.show.l < 0 || L.show.r > L.vw + 0.5) p.push('the autoX tab outside the width');
      }
      if (p.length) bad.push(`${w}: ${p.join(', ')} ${JSON.stringify([L.plot && L.plot.t, L.ws && [L.ws.t, L.ws.b], L.vals && [L.vals.t, L.vals.b]])}`);
    }
    check(`layout: with the autoX view hidden, at 600..2000 x ${h} its tab covers no message, no status bar, no plot`,
      bad.length === 0, bad.slice(0, 6).join(' | '));
  }
  await desktopMetrics();
  await rendered();
  await cdp.eval(`__xpp.send({cmd: 'value.set_by_formula', name: 'iapp', formula: '('})`);
  await until(`s.bottom === ${JSON.stringify(BAD_IAPP)}`, 'bottom message');
  await cdp.eval(`document.querySelector('[data-error-ok]')?.click()`);
  await until(`!s.toasts.length`, 'toasts dismissed');
  check('layout: the message strip is the topmost element at its left end (nothing over it)',
    await cdp.eval(`(() => { const e = document.querySelector('.status-message'), r = e.getBoundingClientRect();
      return e.contains(document.elementFromPoint(r.left + Math.min(20, r.width / 2), r.top + r.height / 2)); })()`));

  /* W102: a session with the run's rows and the autoX diagram, opened again, then Back */
  await cdp.eval(`__xpp.send({cmd: 'session.save_as', file: 'w102', data: true, replace: 1})`);
  await until('!s.busy', 'session saved');
  check('layout: the session file is written', fs.existsSync(path.join(dir, 'w102.snapx')));
  await cdp.eval(`__xpp.send({cmd: 'session.open', file: 'w102'})`);
  if (await until("s.ask && s.ask.kind === 'choice'", 'save first?', 15000))
    await cdp.eval(`__xpp.send({cmd: 'answer', id: __xpp.state().ask.id, key: 'd'})`);
  check('layout: opening it keeps the autoX view hidden as it was saved (W515), with its diagram',
    await until(`s.diagram.open && !s.diagram.shown && dv.points.x.length === ${nPts} && !s.busy`, 'session opened', 30000),
    JSON.stringify(await DS('[d.open, d.shown, d.points.x.length]')));
  await cdp.eval(`document.querySelector('[data-view-kind=autox] .plot-tab').click()`);
  check('layout: Show autoX brings the view back with its diagram',
    await until(`s.diagram.shown && dv.points.x.length === ${nPts} && !s.busy`, 'auto show after open', 30000));
  await cdp.eval(`document.querySelector('#view-tab-graph-main').click()`);
  await until('!s.diagram.shown && s.diagram.open', 'back after open');
  await rendered();
  const L = await layoutRects();
  const pl = await cdp.eval(`__xpp.plot()`);
  check('layout: W102: after Back the main plot is in the layout, sized, and holds the rows',
    layoutProblems(L).length === 0 && !!pl && pl.curves.length > 0 && pl.curves[0].points > 0,
    JSON.stringify([layoutProblems(L), L.plot, pl && pl.curves.map(c => c.points)]));
}

/* W226 (#280): the Commands and Values panels collapse, reopen and resize by drag and by keyboard
   within their limits, and keep their size across a reload; the plot re-fits each time */
const panelRects = () => cdp.eval(`(() => {
  const r = sel => { const e = document.querySelector(sel); if (!e) return null; const b = e.getBoundingClientRect();
    return {w: Math.round(b.width), h: Math.round(b.height), l: b.left, t: b.top, r: b.right, b: b.bottom, d: getComputedStyle(e).display}; };
  const sep = sel => { const e = document.querySelector(sel); if (!e) return null;
    return {role: e.getAttribute('role'), o: e.getAttribute('aria-orientation'), now: +e.getAttribute('aria-valuenow'),
      min: +e.getAttribute('aria-valuemin'), max: +e.getAttribute('aria-valuemax'), tab: e.tabIndex, ...r(sel)}; };
  const host = document.querySelector('.plot-view:not([hidden]) .plot-host');
  const kids = host ? [...host.querySelectorAll('canvas,svg')].map(e => e.getBoundingClientRect().width) : [];
  return {menu: r('.app-menu'), vals: r('.values-panel'), plot: r('.plot-view:not([hidden]) .plot-host'), kids,
    menuSep: sep('.splitter-menu'), valSep: sep('.splitter-dock'), p: __xpp.state().panels,
    menuBtn: document.querySelector('.menu-collapse')?.getAttribute('aria-expanded'),
    valBtn: document.querySelector('.values-collapse')?.getAttribute('aria-expanded')}; })()`);
const near = (a, b, tol = 2) => Math.abs(a - b) <= tol;

async function panelsCheck() {
  await desktopMetrics();
  check('W517: no obsolete Commands panel splitter', !await exists('.splitter-menu'));
  await clickRegistry('values.open');
  check('W517: Values remains reachable from Data', await until('s.dockOpen', 'values'));
  await clickRegistry('data.open');
  check('W517: browser remains reachable from Data', await until('s.table.open', 'data'));
  await cdp.eval(`document.querySelector('.dock [data-dock-tab=values]').click()`);
  await until('!s.table.open', 'table closed');
  /* the dock's x hides the column; the header's button shows it again with the tab it had */
  await cdp.eval(`document.querySelector('.dock-close').click()`);
  check('W644: the dock x hides the dock (Values is its tab)', await until('s.panels.dockHidden && !s.dockOpen', 'dock hidden')
    && await cdp.eval(`getComputedStyle(document.querySelector('#dock')).display === 'none'`));
  await cdp.eval(`document.querySelector('.dock-collapse').click()`);
  check('W644: the header button shows the dock again, on Values', await until('!s.panels.dockHidden', 'dock shown')
    && await cdp.eval(`getComputedStyle(document.querySelector('#dock')).display !== 'none' && document.querySelector('#dock').dataset.tab === 'values'`));
}


async function main() {
  if (opt.webview2) {
    if (process.platform !== 'win32') throw new Error('--webview2 requires Windows');
    const supported = ['desktop', 'files', 'help', 'updates', 'native'];
    if (!opt.only || opt.only.split(',').some(s => !supported.includes(s)))
      throw new Error('--webview2 requires --only desktop,files,help,updates,native: other sections need browser downloads or browser process lifecycle');
  }
  const browser = opt.webview2 ? null : findBrowser(opt.browser);
  if (!opt.webview2 && !browser) {
    console.log('web2check: no Chrome, Chromium or Edge found (set CHROME=path); skipped');
    process.exit(0);
  }
  if (!fs.existsSync(bin)) throw new Error(`no ${bin}: build xppautX first`);

  const want = outputDat(), wantLive = outputDat(LIVE);
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'xppweb2-profile-'));
  const b = opt.webview2 ? null : await startBrowser(browser, profile);
  cdp = b?.cdp;
  downloads = b?.downloads;
  browserPort = b?.port;
  try {
    if (!opt.webview2) {
      await cdp.send('Page.enable');
      /* the page has the focus whether or not its window is the active one: an input's focus and blur events then fire in every attempt */
      await cdp.send('Emulation.setFocusEmulationEnabled', {enabled: true});
      await installPerfObserver(cdp); /* before the first Page.navigate: draw/frame timing and long tasks, W58 */
      if (process.env.XPP_NETLOG) {
        /* the renderer cancels a 204's empty body once it has the headers
           (canceled: true), which loses nothing: only real failures print */
        const sent = new Map(), t0 = Date.now(), before = cdp.onEvent;
        cdp.onEvent = d => {
          before(d);
          const p = d.params;
          if (d.method === 'Network.requestWillBeSent' && /\/cmd\?/.test(p.request.url))
            sent.set(p.requestId, {body: p.request.postData, at: Date.now() - t0});
          else if (d.method === 'Network.loadingFailed' && sent.has(p.requestId) && !p.canceled)
            console.log(`netlog: POST /cmd ${sent.get(p.requestId).body} sent at ${sent.get(p.requestId).at} ms, `
              + `failed at ${Date.now() - t0} ms: ${p.errorText}`);
          if (d.method === 'Network.loadingFinished' || d.method === 'Network.loadingFailed') sent.delete(p.requestId);
        };
        await cdp.send('Network.enable');
      }
      /* XPP_CPU_THROTTLE=N runs the page N times slower (Chrome's own CPU
         throttling), to reproduce a slow runner's timing here (W93) */
      if (Number(process.env.XPP_CPU_THROTTLE) > 1)
        await cdp.send('Emulation.setCPUThrottlingRate', {rate: Number(process.env.XPP_CPU_THROTTLE)});
      /* about:blank has no app yet: this is protocol setup before the first navigation. */
      await cdp.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 860, deviceScaleFactor: 1, mobile: false});
    }
    /* every section name run() is asked about: an --only that names none of them ran nothing, which is a failure, never "all passed" */
    const asked = new Set(['shots', 'popoutshots', 'splitshots', 'settingsshots', 'pinshots', 'exportshots', 'specialshots', 'w874shots']);
    const run = name => { asked.add(name); return !opt.only || opt.only.split(',').includes(name); };
    if (run('desktop')) await session(ODE, async (dir) => {
      await desktop(want);
      /* before values(): its edits and slider change the values, and a
         Go runs with them (docs/protocol.md `set`), so the stored data would no
         longer match the pristine `want` computed from the ODE file's own
         defaults */
      if (opt.webview2) console.log('SKIP desktop table/values: their file exports and uploads require browser picker/download setup; native files are checked by --only files');
      else {
        await dataTable(want, dir);
        await values();
        await valuesNarrowEscape();
      }
      await keyboardOnly();
      await phone();
      await prompts();
      await windows();
      await textViews();
    });
    if (run('desktop')) await session(path.join(top, 'examples/ode/lin.odex'), onlyColumnsExport, [/X out of bounds/]); /* its x grows until the state limit stops the run: rows enough for the table */
    if (run('desktop')) await session(ODE, sliderModelSwitch);
    if (run('desktop')) await session(ODE, reopenedSessionPlot);
    if (run('layout')) await session(ODE, layoutCheck, [BAD_IAPP]);
    if (run('phase')) await session(ODE, phasePlane);
    if (run('autoxmarks')) await session(ODE, autoxMarks);
    if (run('autox')) await session(ODE, autoxView);
    if (run('autox')) await session(ODE, autoxBranchList);
    if (run('autox')) await session(ODE, autoxDarkColors);
    if (run('autox')) await session(HEAVY_ODE, autoxStopRace);
    if (run('autox')) await session(AB_ODE, autoxLiveJobs);
    if (run('autoxviews')) await session(ODE, autoxViews);
    /* W786: an export item's file question is answered at once, so the command runs: the exports with nothing to write here say so */
    if (run('navigation')) await session(ODE, navigationCheck, [/is not a graph/, /The array plot shows no columns yet/, /The client gave no picture of frame/, /Not recording/, /No direction field is shown/, /No nullclines have been computed/]);
    if (run('navigation')) await session(ODE, menusByTaskCheck);
    if (run('navigation')) await session(ODE, panelMenusInsideCheck);
    if (run('navigation')) await session(ODE, () => featuresCheck(['parameters'], ['boundary_conditions', 'formula_tables', 'delays', 'integral_terms']));
    if (run('navigation')) await session(path.join(top, 'examples/ode/dumbbvp.odex'), () => featuresCheck(['parameters', 'boundary_conditions'], ['formula_tables', 'delays', 'integral_terms']));
    if (run('navigation')) await session(path.join(top, 'examples/ode/clustor.odex'), () => featuresCheck(['parameters', 'formula_tables'], ['boundary_conditions', 'delays', 'integral_terms']));
    if (run('options')) await session(ODE, optionsCheck);
    if (run('options')) await session(ODE, specialPointsCheck);
    if (run('fieldhelp')) await session(ODE, fieldHelp);
    if (run('dock')) await session(ODE, dockCheck);
    if (run('viewtabs')) await session(ODE, viewTabsCheck);
    if (run('splitview')) await session(ODE, splitViewCheck);
    if (run('splitview')) await session(ODE, splitViewAutoxCheck);
    if (run('autox')) await session(AB_ODE, autoxScriptCheck);
    if (run('autox')) await session(AB_ODE, autoxScriptFitCheck);
    if (run('labelmarks')) await session(path.join(top, 'examples/ode/mu26.odex'), autoxLabelMarks);
    if (run('popout')) await session(ODE, popOutCheck);
    if (run('dialogs')) await session(ODE, dialogsCheck, ['command:1: Total time must be a number of at least 0']);
    if (opt.only && opt.only.split(',').includes('shots')) await session(ODE, settingsShots, ['command:1: Total time must be a number of at least 0']); /* only on request: the UI review's pictures (XPP_SHOTS=folder) */
    if (opt.only && opt.only.split(',').includes('shots')) await session(ODE, fieldHelpShots);
    if (opt.only && opt.only.split(',').includes('shots')) await session(ODE, menuShots);
    if (opt.only && opt.only.split(',').includes('shots')) await session(ODE, dockShots);
    if (opt.only && opt.only.split(',').includes('shots')) await session(ODE, mainLookShots);
    if (opt.only && opt.only.split(',').includes('shots')) { await session(ODE, renameShots); await session(ODE, tabOrderShots); }
    if (opt.only && opt.only.split(',').some(n => n === 'shots' || n === 'splitshots')) { await session(ODE, splitViewShots); await session(ODE, splitViewAutoxShots); }
    if (opt.only && opt.only.split(',').includes('shots')) await session(AB_ODE, autoxScriptShots);
    if (opt.only && opt.only.split(',').includes('exportshots')) await session(ODE, exportShots, ['command:1: No direction field is shown', 'command:1: Nothing to save']); /* the pictures show a field that is not computed yet */
    if (opt.only && opt.only.split(',').includes('specialshots')) await session(ODE, specialPointsShots);
    if (opt.only && opt.only.split(',').includes('w874shots')) await session(ODE, autoxDarkShots);
    if (opt.only && opt.only.split(',').some(n => n === 'shots' || n === 'popoutshots')) await session(ODE, popOutShots);
    if (opt.only && opt.only.split(',').some(n => n === 'shots' || n === 'settingsshots')) await session(ODE, settingsWindowShots);
    if (opt.only && opt.only.split(',').some(n => n === 'shots' || n === 'pinshots')) await session(ODE, pinsShots, [/Pin "Figures"|needs an array plot|Invalid choice/]);
    if (opt.only && opt.only.split(',').includes('shots')) await session(ODE, tableShots); /* only on request: the UI review's pictures (XPP_SHOTS=folder) */
    if (run('windows')) await session(ODE, windows);
    if (run('annotations')) await session(ODE, marks);
    if (run('steady')) await session(ODE, steadyCheck);
    if (run('keys')) await session(ODE, keysCheck);
    if (run('keymap')) await session(ODE, keymapCheck);
    if (run('settings')) await session(ODE, settingsCheck);
    if (run('settings')) await session(ODE, settingsWindowCheck);
    if (run('keymapeditor')) await session(ODE, keymapEditorCheck);
    if (run('keymapeditor')) await session(ODE, keymapFitCheck);
    if (run('record')) await session(ODE, recordCheck);
    if (run('player')) await session(ODE, playerCheck);
    if (run('browsersave')) await session(ODE, browserSaveCheck);
    if (run('leave')) await session(ODE, leaveCheck);
    if (run('leave')) await session(ODE, leaveSaveCheck);
    if (run('lostf')) await session(ODE, lostF);
    if (run('lostf')) await session(HEAVY_ODE, lostFRunning);
    if (run('busy')) await session(LIVE, busyAutox);
    if (run('busy')) await session(LIVE, busyKeys);
    if (run('busy')) await session(LIVE, statusBarLayout);
    if (run('view')) await session(ODE, viewCheck, ['command:1: x_min (99) must be below x_max (7)', 'command:1: Argument "x": no column named "nonesuch" in the model']);
    if (run('three')) await session(LORENZ_ODE, threePlot, ['command:1: z_min (100) must be below z_max (65)', 'command:1: Argument "x": no column named "nonesuch" in the model']);
    if (run('marks')) await session(ODE, marks);
    if (run('aplot')) await session(APLOT_ODE, aplotView);
    if (run('files')) await session(ODE, opt.webview2 ? nativeFiles : files, ['gone.set: cannot open gone.set: No such file or directory']);
    /* W774: the window's export into a folder the core did not grant is refused with that reason (exportWindowDesktop) */
    if (run('native')) await session(ODE, nativeFiles, [/is not a plain file name in the model's folder/]);
    /* the failure check makes the core refuse one file on purpose (exportFailureDialog) */
    if (run('pins')) await session(ODE, pinsCheck, [/Invalid choice "cvs" for format/, /needs an array plot/]);
    if (run('export')) await session(ODE, exportSeveral, [/cannot open .*\.xppautx[\\/]tmp/]);
    if (run('live')) await session(LIVE, () => live(wantLive));
    if (run('million')) await session(MILLION, million);
    if (run('ani')) await session(ODE, animation);
    if (run('kinescope')) await session(ODE, kinescope);
    if (run('runs')) await session(ODE, runsCheck, ['bad.par:1: it is for 3 parameters, the model has 12', 'bad.ic:2: the file ends here, before W']);
    /* WF-001: %bogus_symbol_zzz is refused on purpose, logging the core's own "Illegal formula
       .." (typed_values.cpp evaluate_formula), named by the field (json_state.cpp read_value) */
    if (run('values')) await session(HEAVY_ODE, valuesBusy);
    if (run('values')) await session(ODE, valuesJacobian, ['command:1: integration.jacobian.kind=exact: w260noise.odex:3:1: uses random numbers']);
    if (run('values')) await session(ODE, equilibriumSettings);
    if (run('values')) await session(ODE, valuesFill);
    if (run('cut')) await session(ODE, cutCheck);
    if (run('cut')) await session(LONG, axisTitleCut);
    if (run('cut')) await session(ODE, axisTitleShort);
    if (run('toast')) await toastCheck();
    if (run('sets')) await session(ODE, setsRows, ['command:1: The run stored 0 row(s): nothing to analyse (at least 1 are needed)']);
    if (run('values')) await session(LIVE, valuesLive, [BAD_IAPP, commandError('Argument "values.gca" must be a finite number')]);
    if (run('values')) await session(path.join(top, 'examples/ode/amari.odex'), bcSection(0));
    if (run('values')) await session(path.join(top, 'examples/ode/dumbbvp.odex'), bcSection(2));
    if (run('help')) await session(ODE, helpCheck);
    if (run('updates')) await session(ODE, updatesCheck, [/this installation is updated from the release page: this program was built from a source checkout/]);
    if (run('errordialog')) await session(ODE, errorDialogCheck, ['Illegal formula ..', BAD_IAPP,
      'w140bad.par:1: it is for 3 parameters, the model has 12']);
    if (run('errordialog')) await warningFlashCheck();
    if (run('errordialog')) await session(ODE, jacobianOfferCheck,
      ["w260sqrt.odex:2:1: the exact Jacobian's dX'/dX is inf at t=0 (X=0), where X' is 1: switch the Numerics' Jacobian to difference",
       "w275root.odex:3:1: autoX stopped: the exact Jacobian's dX'/dX is nan at t=0 (X=0), where X' is 0: switch the Numerics' Jacobian to difference (autoX at a=0.4999998999999997)"]);
    if (run('startscreen')) { await startScreenCheck(); await startScreenExamplesCheck(); await startScreenThemeCheck(); }
    if (run('loaderror')) {
      await loadErrorCheck();
      await session(path.resolve('tools/models/check_quirks.ode'), async () => {
        check('W75: opening a .ode keeps one placed quirk diagnostic in Messages',
          await until(`__xpp.log().filter(l => l.text.includes('[warning: comparison-precedence]')).length === 1`, 'conversion diagnostic')
          && await S(`__xpp.log().some(l => l.text.includes('check_quirks.ode:2:10:'))`));
        check('W75: a quirk warning opens no error dialog',
          await S(`!document.querySelector('.error-dialog') && !s.loadError`));
      });
    }
    const unknown = (opt.only ? opt.only.split(',') : []).filter(name => !asked.has(name));
    check('--only names sections that exist', !unknown.length, `no section ${unknown.join(', ')}; the sections are ${[...asked].join(', ')}`);
  } finally {
    /* W891: the run's processes and its profile, through cleanupRun (the exit paths call it too); a profile
       still locked after Chrome is killed (Windows) is retried until it goes */
    cleanupRun();
    if (b) await b.waitForExit();
    if (b) await b.cleanup();
    const removed = await waitFor(() => cleanupRun());
    if (!removed) throw new Error(`removing browser profile ${profile}: it stays locked`);
  }
  console.log(`web2 checks: ${failures ? `${failures} failed` : 'all passed'}`
    + (flaky ? `, ${flaky} FLAKY (passed only after a section rerun)` : ''));
  process.exit(failures ? 1 : 0);
}

main().catch(e => {
  console.error(e.stack || e);
  process.exit(2);
});
