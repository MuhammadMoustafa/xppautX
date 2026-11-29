import {splitDrawn} from './store/splitView';
import {toolbarCommand} from './ui/navigation';
import type {BatchStep} from './batch';
import type {Viewport} from './store/plots';
import type {Command, XppEvent} from './protocol/types';
import {activeView, autoxWindow} from './store/diagram';
import {autoxSettingsCommands, type AutoxSettingsPatch} from './store/autoxOptions';
import {rangesOf} from './sessionPlot';
import type {Session, AutoxOp} from './session';

export /** how long the diagram's live points wait for more to arrive before one draw shows them all: five draws a second keep a live diagram moving */
const DIAGRAM_HOLD_MS = 200;
export /** a diagram `add` of the join of a run's branch jobs: its runs carry `job`, never `live` (docs/protocol.md "Branch jobs' points live") */
function isJoinAdd(ev: XppEvent): boolean {
  return ev.ev === 'autox.diagram' && ev.op === 'add' && Array.isArray(ev.runs) && (ev.runs as {job?: number}[]).some(r => r.job !== undefined);
}

export function holdDiagram(s: Session, ev: XppEvent): void {
  s.diagramHeld.push(ev);
  if (isJoinAdd(ev)) {
    s.joining = true;
    if (s.diagramTimer !== null) clearTimeout(s.diagramTimer);
    s.diagramTimer = null;
  } else if (!s.joining) s.diagramTimer ??= setTimeout(() => s.flushDiagram(), DIAGRAM_HOLD_MS);
}

export function flushDiagram(s: Session): void {
  if (s.diagramTimer !== null) clearTimeout(s.diagramTimer);
  s.diagramTimer = null;
  s.joining = false;
  const held = s.diagramHeld.splice(0);
  if (held.length) s.store.batch(() => held.forEach(ev => s.store.dispatch({type: 'event', ev: s.unguarded(ev)})));
}

export function checkDiagram(s: Session, ev: XppEvent): void {
  const {diagram: d, busy} = s.store.getState();
  if (!d.open || (d.views.every(v => v.axes) && !d.outOfStep)) {
    s.diagramAsked = false;
    return;
  }
  if (s.diagramAsked || busy || (ev.ev !== 'session.state' && ev.ev !== 'done')) return;
  s.diagramAsked = true;
  s.send({cmd: 'window.redraw', window: autoxWindow(s.store.getState())});
}

export function setDiagramViewport(s: Session, view: number, viewport: Viewport): void {
  s.store.dispatch({type: 'diagram', action: {type: 'viewport', view, viewport}});
  s.display(s.store.getState().diagram.views[view].name, rangesOf(viewport));
}

export function activateView(s: Session, view: number): void {
  const state = s.store.getState(), d = state.diagram;
  if (view >= d.views.length) return;
  /* a graph may be the selected one beside it in a split view: then it is selected too */
  if (view === d.active && !(splitDrawn(state) && state.split.selected !== d.views[view].name)) return;
  s.store.dispatch({type: 'diagram', action: {type: 'activate', view}});
  s.send({cmd:'window.select',window:d.views[view].name});
}

export function closeView(s: Session, view: number): void {
  const name = s.store.getState().diagram.views[view].name;
  s.displayHeld.delete(name); /* a change held for the view goes with it (W886) */
  s.send({cmd:'window.close',window:name});
}

export function autoxOp(s: Session, op: AutoxOp): void {
  s.registryAction(toolbarCommand('autox', op));
}

export function autoxRun(s: Session, args: {kind: string; label?: number; switch?: boolean; replace_diagram?: boolean}): void {
  const cmd: Command = {cmd: 'autox.run', ...args};
  if (!s.may(cmd)) return;
  s.send(cmd);
}

export function autoxRunSteps(s: Session, steps: {label: string; args: Record<string, unknown>}[]): void {
  const commands = steps.map(step => ({cmd: 'autox.run', ...step.args}) as Command);
  if (commands.length === 1) {
    s.send(commands[0]);
    return;
  }
  if (s.store.getState().batch.phase !== 'idle' || !commands.every(cmd => s.may(cmd))) return;
  s.store.dispatch({type: 'diagram', action: {type: 'run', op: 'start', at: Date.now()}});
  const plan = steps.map((step, i) => ({step: {label: step.label, command: commands[i] as BatchStep['command'], file: null}, name: ''}));
  void s.batchStart('autoX run', plan, async () => plan.map(() => false), {report: false, stopOnFailure: true});
}

export function afterAutox(s: Session): void {
  if (s.store.getState().diagram.run?.active)
    s.store.dispatch({type: 'diagram', action: {type: 'run', op: 'end', at: Date.now()}});
  const g = s.grabbed;
  s.grabbed = null;
  if (g !== null) s.importOrbit(g);
}

export function importOrbit(s: Session, point: number): void {
  const {points, labels} = activeView(s.store.getState().diagram);
  const ty = points.ty[point];
  if ((ty !== 3 && ty !== 4) || points.f2[point]) return;
  if (!labels.some(l => l.point === point)) {
    s.store.dispatch({type: 'toast', kind: 'info', text: 'autoX keeps the orbits of labelled points only: grab a '
      + 'labelled point of the periodic branch (Tab steps through them) to plot its limit cycle.'});
    return;
  }
  s.send({cmd: 'autox.show_orbit'});
}

export function autoxSettings(s: Session, patch: AutoxSettingsPatch): void {
  for (const {command} of autoxSettingsCommands(patch)) s.send(command);
}

export function closeAutox(s: Session, view: number | null = null): void {
  const {busy, stopping, diagram} = s.store.getState();
  const closing = view === null || diagram.views.length === 1 ? diagram.views : [diagram.views[view]];
  const commands = closing.map(v => ({cmd: 'window.close', window: v.name}));
  for (const v of closing) s.displayHeld.delete(v.name); /* what the page holds for the views goes with them (W886) */
  if (!busy) {
    for (const command of commands) s.send(command);
    return;
  }
  s.afterDone = commands;
  if (!stopping) s.abort();
}

export function selectAutoxView(s: Session, view: number): void {
  const {diagram} = s.store.getState();
  if (view >= diagram.views.length) return;
  if (!diagram.shown) s.showAutox(true);
  s.activateView(view);
}

export function grabPoint(s: Session, point: number, take = false): void {
  const ask = s.store.getState().ask;
  if (ask?.kind !== 'grab') return;
  if (take) s.grabbed = point;
  s.answer(ask, take ? {point, key: 'Return'} : {point});
}

export function grabTake(s: Session): void {
  const {ask, diagram} = s.store.getState();
  if (ask?.kind !== 'grab') return;
  s.grabbed = diagram.info?.point ?? null;
  s.answer(ask, {key: 'Return'});
}

export function autoxPoint(s: Session, x: number, y: number): void {
  s.store.dispatch({type: 'diagram', action: {type: 'stored', at: {x, y}}});
  s.send({cmd: 'autox.pick', x, y});
}

export function showAutox(s: Session, shown: boolean): void {
  /* a grab or plot mode waiting on the diagram is cancelled with it: the ask would stay open behind
     the main window and swallow every key typed there (W100) */
  const {ask, pick, diagram} = s.store.getState();
  if (!shown && diagram.shown && ask && (diagram.grabbing || (pick && pick.win === autoxWindow(s.store.getState())))) s.cancelPick();
  for (const view of diagram.views) s.send({cmd: shown ? 'window.show' : 'window.hide', window: view.name});
  if (shown && diagram.open) s.send({cmd:'window.select', window:autoxWindow(s.store.getState())});
}
