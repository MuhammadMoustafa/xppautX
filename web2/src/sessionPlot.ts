import {splitDrawn} from './store/splitView';
import {toolbarCommand} from './ui/navigation';
import {accumulateScroll, keyScroll} from './plot/aplotScroll';
import {darkTheme, cssVar} from './plot/css';
import {bytesToBase64} from './plot/gif';
import {renderFrame} from './plot/kinescopeRender';
import {renderAniPicture} from './ani/render';
import {pickAnswer, type PickState} from './plot/pick';
import {chartOf} from './plot/registry';
import type {Ranges} from './plot/viewmath';
import {HOME, windowOf, type Viewport} from './store/plots';
import type {AskEvent, Command, FilmEvent} from './protocol/types';
import type {AplotHover} from './store/aplot';
import {activeView} from './store/diagram';
import {snapshotWindow} from './store/kinescope';
import type {Session, AplotOp} from './session';

export /** a change of what a window displays, as the `display` command carries it: the zoom of each axis
    ([low, high] or null), the earlier runs' toggle (`runs`), autoX's earlier branches' toggle (`show`) */
interface DisplayPatch {
  x?: [number, number] | null;
  y?: [number, number] | null;
  runs?: boolean;
  show?: boolean;
}
export const rangesOf = (v: Viewport): DisplayPatch => ({
  x: v.x ? [v.x.min, v.x.max] : null,
  y: v.y ? [v.y.min, v.y.max] : null,
});
export /** a view's display change as autox.set_display: [] clears an axis' zoom, show_earlier is the earlier branches' toggle */
const autoxDisplayCommand = (view: string, p: DisplayPatch): Command => ({
  cmd: 'autox.set_display', view,
  ...(p.x !== undefined ? {x_range: p.x ?? []} : {}),
  ...(p.y !== undefined ? {y_range: p.y ?? []} : {}),
  ...(p.show !== undefined ? {show_earlier: p.show} : {}),
});

export function movePick(s: Session, pick: PickState): void {
  s.store.dispatch({type: 'pick', pick});
}

export function confirmPick(s: Session, pick: PickState, ranges: Ranges): void {
  const ask = s.store.getState().ask;
  if (ask && ask.id === pick.ask) s.answer(ask, pickAnswer(pick, ranges));
}

export function dragEvent(s: Session, what: 'down' | 'move' | 'up', xd: number, yd: number): void {
  const ask = s.store.getState().ask, ev = {what, xd, yd};
  if (ask?.kind === 'drag' && !s.dragQueue.length) {
    s.answer(ask, ev);
    return;
  }
  const last = s.dragQueue[s.dragQueue.length - 1];
  if (what === 'move' && last?.what === 'move') s.dragQueue.pop(); /* only the latest position matters */
  s.dragQueue.push(ev);
}

export function cancelPick(s: Session): void {
  const {ask, pick} = s.store.getState();
  if (ask && (ask.kind === 'mouse' || ask.kind === 'rubber' || ask.kind === 'drag' || ask.kind === 'grab')
    && !s.dragQueue.length) {
    s.cancel(ask);
  } else if (pick) {
    s.dragEnded = true;
    s.store.dispatch({type: 'pick', pick: null});
    if (ask?.kind === 'drag') s.answer(ask, s.dragQueue.shift()!);
  }
}

export function selectWindow(s: Session, win: string): void {
  const state = s.store.getState();
  const {plots, ask, busy, diagram} = state;
  /* in a split view on screen an autoX view stays where it is in its group (W720), so the graph's pick does not hide it */
  const drawn = splitDrawn(state);
  const fromAutox = diagram.shown && !drawn;
  if (fromAutox) s.showAutox(false);
  /* a prompt is the shown window's until answered */
  if (ask) return;
  /* a run draws into the core's active one (W68), and the command before
     (the last tab's own click, say) may not have ended yet: the tab
     picked last is held for the done, never dropped */
  if (busy) {
    s.windowHeld = win;
    return;
  }
  s.windowHeld = null;
  if (plots.active === win && !fromAutox && (!drawn || state.split.selected === win)) return;
  s.store.dispatch({type: 'selectWindow', win});
  s.send({cmd: 'window.select', window:win});
}

export function flushWindow(s: Session): void {
  if (s.windowHeld === null || s.store.getState().busy) return;
  s.selectWindow(s.windowHeld);
}

export function renameWindow(s: Session, window: string, name: string): void {
  s.send({cmd:'window.rename',window,name});
}

export function moveWindow(s: Session, window: string, position: number): void {
  s.send({cmd:'window.move',window,position});
}

export function moveWindowBeside(s: Session, window: string, step: -1 | 1): void {
  s.send({cmd: 'window.select', window}); s.send({cmd: step < 0 ? 'window.move_earlier' : 'window.move_later'});
}

export function splitWindow(s: Session, window: string, direction: 'right' | 'down'): void {
  s.send({cmd:'window.split',window,direction});
}

export function joinWindow(s: Session, window: string): void {
  s.send({cmd:'window.join',window});
}

export function setSplitShare(s: Session, share: number): void {
  s.send({cmd:'window.set_split_share',share});
}

export function newWindow(s: Session): void {
  s.send({cmd:'window.new'});
}

export function closeWindow(s: Session, win: string = s.store.getState().plots.active): void {
  s.send({cmd:'window.close',window:win});
}

export function closedView(s: Session, win: string): boolean {
  const d = s.store.getState().diagram;
  return !d.open && d.views.some(v => v.name === win);
}

export function display(s: Session, win: string, patch: DisplayPatch): void {
  if (s.closedView(win)) return;
  s.displayGuard.add(win);
  s.displayHeld.set(win, {...s.displayHeld.get(win), ...patch});
  s.flushDisplay();
}

export function flushDisplay(s: Session): void {
  if (s.store.getState().busy) return;
  for (const win of s.displayHeld.keys()) if (s.closedView(win)) s.displayHeld.delete(win);
  const first = s.displayHeld.entries().next();
  if (first.done) return;
  const [win, patch] = first.value;
  s.displayHeld.delete(win);
  const {x, y, runs} = patch;
  s.send(s.store.getState().diagram.views.some(v=>v.name===win) ? autoxDisplayCommand(win, patch)
    : {cmd: 'window.set_display', window: win, ...(x === undefined ? {} : {x_range: x ?? []}), ...(y === undefined ? {} : {y_range: y ?? []}),
       ...(runs === undefined ? {} : {show_earlier_runs: runs})});
  s.displayGuard.add(win);
  s.displayDones = s.donesOwed;
}

export function showViewport(s: Session, win: string, viewport: Viewport): void {
  s.store.dispatch({type: 'viewport', viewport, win});
  s.display(win, rangesOf(viewport));
}

export function setShowRuns(s: Session, win: string, show: boolean): void {
  s.store.dispatch({type: 'showRuns', win, show});
  s.display(win, {runs: show});
}

export function setShowEarlier(s: Session, show: boolean): void {
  s.store.dispatch({type: 'diagram', action: {type: 'showEarlier', show}});
  s.display(activeView(s.store.getState().diagram).name, {show});
}

export function useThisView(s: Session, win: string, ranges: Ranges): void {
  if (!s.mayMain('window.set_bounds')) return; /* W68 */
  const {x, y} = ranges;
  s.send({cmd:'window.set_bounds', window:win, x_min:x.min, x_max:x.max, y_min:y.min, y_max:y.max});
}

export function editPlotAxes(s: Session, win: string, three: boolean): void {
  if (!s.mayMain('plot.set_2d')) return;
  s.selectWindow(win);
  s.registryAction(three ? 'plot.set_3d' : 'plot.set_2d', {window:win});
}

export function fitView(s: Session): void {
  const p = s.store.getState().plots, w = windowOf(p, p.active);
  if (w && (w.viewport.x !== null || w.viewport.y !== null)) s.setViewport(w.win, HOME);
  s.send({cmd: 'window.fit', window: p.active});
}

export function onFilm(s: Session, ev: FilmEvent): void {
  if (ev.op !== 'play' && ev.op !== 'autoplay') return; /* capture/reset: store/state.ts already updated the frames */
  s.stopFilmTimer();
  const total = Math.min(ev.count, s.store.getState().kinescope.frames.length);
  if (total <= 0) return;
  const cycles = ev.op === 'autoplay' ? Math.max(1, ev.cycles) : 1;
  const delay = Math.max(0, ev.delay);
  let shown = 0, cycle = 0;
  const step = () => {
    s.store.dispatch({type: 'kinescope', action: {type: 'show', index: shown}});
    shown++;
    if (shown >= total) {
      shown = 0;
      cycle++;
      if (cycle >= cycles) {
        s.filmTimer = null;
        s.store.dispatch({type: 'kinescope', action: {type: 'playing', playing: false}});
        return;
      }
    }
    s.filmTimer = setTimeout(step, delay);
  };
  step();
}

export function stopFilmTimer(s: Session): void {
  if (s.filmTimer !== null) {
    clearTimeout(s.filmTimer);
    s.filmTimer = null;
  }
}

export function kinescopeCapture(s: Session): void {
  s.send({cmd: 'kinescope.capture'});
}

export function kinescopeReset(s: Session): void {
  s.send({cmd: 'kinescope.reset'});
}

export function kinescopePlay(s: Session): void {
  s.send({cmd: 'kinescope.play'});
}

export function kinescopeStop(s: Session): void {
  s.stopFilmTimer();
  if (s.store.getState().kinescope.playing) s.store.dispatch({type: 'kinescope', action: {type: 'playing', playing: false}});
}

export function answerPixels(s: Session, ask: AskEvent): void {
  const dark = darkTheme();
  let pixels: {w: number; h: number; rgb: Uint8ClampedArray} | null = null;
  if (typeof ask.film === 'number') {
    const frame = s.store.getState().kinescope.frames[ask.film];
    if (frame) pixels = renderFrame(frame, dark);
  } else if (typeof ask.win === 'string' && ask.win === s.store.getState().hello?.window_names.ani) {
    const frame = s.store.getState().ani.frame;
    if (frame) pixels = renderAniPicture(frame, cssVar('--surface'));
  } else if (typeof ask.win === 'string') {
    pixels = chartOf(ask.win)?.pixels() ?? null;
    if (!pixels) {
      const w = windowOf(s.store.getState().plots, ask.win);
      if (w) pixels = renderFrame(snapshotWindow(w), dark);
    }
  }
  if (pixels) s.answer(ask, {w: pixels.w, h: pixels.h, rgb: bytesToBase64(pixels.rgb)});
  else s.cancel(ask);
}

export function openAplot(s: Session): void {
  const {windowOpen} = s.store.getState().aplot;
  if (windowOpen) {
    s.send({cmd: 'window.show', window: s.store.getState().hello?.window_names.aplot});
    s.aplotOp('redraw');
    return;
  }
  s.store.dispatch({type: 'aplot', action: {type: 'panel', open: true}});
  s.send({cmd: 'array_plot.open'});
  s.aplotOp('edit'); /* the first time, the Edit form too */
}

export function closeAplot(s: Session): void {
  if (s.store.getState().aplot.windowOpen) s.send({cmd: 'window.hide', window: s.store.getState().hello?.window_names.aplot});
  else s.store.dispatch({type: 'aplot', action: {type: 'panel', open: false}});
}

export function aplotOp(s: Session, op: AplotOp): void {
  s.registryAction(toolbarCommand('aplot', op));
}

export function aplotScroll(s: Session, dy: number): void {
  const {send, pending} = accumulateScroll(s.pendingAplotDy, dy, s.store.getState().busy);
  s.pendingAplotDy = pending;
  const first = s.store.getState().aplot.event?.first_row;
  if (send && first !== undefined) s.send({cmd: 'array_plot.scroll', first_row: Math.max(0, first - send)});
}

export function aplotKeyScroll(s: Session, key: string): boolean {
  const dy = keyScroll(key, s.store.getState().aplot.event?.ny ?? 1);
  if (dy === null) return false;
  s.aplotScroll(dy);
  return true;
}

export function setColormap(s: Session, name: string): void {
  s.send({cmd: 'plot.set_colormap', colormap: name});
}

export function aplotHover(s: Session, hover: AplotHover | null): void {
  s.store.dispatch({type: 'aplot', action: {type: 'hover', hover}});
}
