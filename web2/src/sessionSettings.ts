import type {SettingsValues} from './store/settings';
import type {PageSettings, SettingsInfo, UserKeymap, XppEvent} from './protocol/types';
import {checkUpdates, newerThanRunning, RELEASE_PREFIX, type UpdateResult} from './help/updates';
import type {Session} from './session';

export /* the page's settings keys (settings.json's page group) and the wait after a dock drag before its width is saved: a pause of the
   user's hand, not a check's wait */
const PAGE_KEYS = ['theme', 'dock_hidden', 'dock_width', 'folds'] as const;
export const PAGE_SETTLE_MS = 300;

export async function automaticUpdateCheck(s: Session): Promise<void> {
  try { s.offerUpdate(await s.checkForUpdate()); }
  catch (e) {
    s.send({cmd: 'update.report_failure', reason: e instanceof Error ? e.message : String(e)});
  }
}

export function checkForUpdate(s: Session, signal?: AbortSignal): Promise<UpdateResult> {
  const {hello} = s.store.getState();
  return checkUpdates(hello?.about ?? [], hello?.update.asset_suffix ?? '', signal);
}

export function offerUpdate(s: Session, found: UpdateResult): void {
  const now = s.store.getState().update;
  if (!found.version || !found.url || (now && now.stage !== 'available')) return;
  s.store.dispatch({type: 'update', offer: {version: found.version, url: found.url, asset: found.asset ?? null, stage: 'available'}});
}

export function downloadUpdate(s: Session): void {
  const offer = s.store.getState().update;
  if (!offer?.asset || offer.stage !== 'available') return;
  s.store.dispatch({type: 'updateStage', stage: 'downloading'});
  s.send({cmd: 'update.download', ...offer.asset, version: offer.version});
}

export function switchUpdate(s: Session): void {
  const offer = s.store.getState().update;
  const command = offer?.stage === 'restart' ? 'update.restart' : offer?.stage === 'install' ? 'update.install' : null;
  if (!command) return;
  if (s.runningNow()) s.leaveQuestion(command);
  else s.send({cmd: command});
}

export function updateAnswered(s: Session, ev: Extract<XppEvent, {ev: 'done'}>): void {
  const offer = s.store.getState().update;
  if (offer?.stage === 'downloading') {
    if (ev.status === 'ok' && (ev.result?.ready === 'restart' || ev.result?.ready === 'install'))
      s.store.dispatch({type: 'updateStage', stage: ev.result.ready});
    else s.store.dispatch({type: 'updateStage', stage: 'available'});
  } else if (ev.status === 'ok' && ev.result?.pending === true && typeof ev.result.version === 'string') {
    const version = ev.result.version;
    let newer = false;
    try { newer = newerThanRunning(s.store.getState().hello?.about ?? [], version); }
    catch (e) { s.store.dispatch({type: 'note', text: `The downloaded update is dropped: ${e instanceof Error ? e.message : String(e)}`}); }
    if (newer)
      s.store.dispatch({type: 'update', offer: {version, url: `${RELEASE_PREFIX}tag/v${version}`, asset: null, stage: 'install'}});
    else s.send({cmd: 'update.discard'});
  }
}

export function openOptions(s: Session, group: string): void {
  /* the values shown are the core's current ones: those of an earlier look are dropped, the fields wait for the answer */
  s.store.dispatch({type: 'optionValues', group, values: null});
  s.store.dispatch({type: 'optionsPanel', panel: {group}});
  s.fetchOptions(group);
}

export function fetchOptions(s: Session, group: string): void {
  s.send({cmd: 'options.get', group});
}

export function adoptPage(s: Session, info: SettingsInfo): void {
  s.showPage(info.page);
  s.store.dispatch({type: 'folds', folds: info.page.folds});
}

export function showPage(s: Session, page: PageSettings): void {
  s.page = {...page};
  s.pageSent = {...page};
  s.store.dispatch({type: 'theme', theme: page.theme});
  s.store.dispatch({type: 'panels', panels: {dockHidden: page.dock_hidden, dockWidth: page.dock_width}});
}

export function openSettings(s: Session, group: string): void {
  s.store.dispatch({type: 'keymapUi', action: {type: 'open'}});
  s.store.dispatch({type: 'settingsUi', action: {type: 'open', group}});
  s.fetchSettings();
}

export function closeSettings(s: Session): void {
  s.store.dispatch({type: 'keymapUi', action: {type: 'close'}});
  s.store.dispatch({type: 'settingsUi', action: {type: 'close'}});
}

export function fetchSettings(s: Session): void {
  for (const scope of ['user', 'folder'] as const) {
    void s.callDone({cmd: 'settings.get', scope, id: `settings-${s.callSerial++}`}).then(ev => {
      if (ev?.status !== 'ok' || !ev.result) return;
      s.store.dispatch({type: 'settingsUi', action: {type: 'values', values: ev.result as unknown as SettingsValues}});
      const r = ev.result;
      if (scope === 'folder' && s.page)
        s.showPage({...s.page, theme: r.theme as PageSettings['theme'], dock_hidden: r.dock_hidden as boolean, dock_width: r.dock_width as number | null});
    });
  }
}

export function openSettingsFile(s: Session): void {
  void s.callDone({cmd: 'settings.open_file', scope: s.store.getState().settings.scope, id: `settings-${s.callSerial++}`}).then(ev => {
    if (ev?.status === 'error') s.store.dispatch({type: 'settingsUi', action: {type: 'error', text: ev.error ?? 'the file could not be opened'}});
  });
}

export async function changeSetting(s: Session, group: string, key: string, json: string | null): Promise<void> {
  const scope = s.store.getState().settings.scope;
  const id = `settings-${s.callSerial++}`;
  const ev = await s.callDone(json === null ? {cmd: 'settings.reset', group, key, scope, id} : {cmd: 'settings.configure', group, values: {[key]: json}, scope, id});
  s.store.dispatch({type: 'settingsUi', action: {type: 'error', text: ev?.status === 'error' ? ev.error ?? 'the change was refused' : ''}});
  s.fetchSettings();
}

export function setPage(s: Session, change: Partial<PageSettings>): void {
  if (!s.page) return;
  s.page = {...s.page, ...change};
  if (s.pageTimer !== null) clearTimeout(s.pageTimer);
  s.pageTimer = null;
  if ('dock_width' in change) s.pageTimer = setTimeout(() => s.sendPage(), PAGE_SETTLE_MS);
  else s.sendPage();
}

export function sendPage(s: Session): void {
  s.pageTimer = null;
  if (!s.page || !s.pageSent) return;
  const page = s.page, sent = s.pageSent;
  const values: Record<string, string> = {};
  for (const key of PAGE_KEYS) {
    if (JSON.stringify(page[key]) === JSON.stringify(sent[key])) continue;
    values[key] = JSON.stringify(page[key]);
  }
  if (Object.keys(values).length) s.send({cmd: 'settings.configure', group: 'page', values});
  s.pageSent = {...page};
}

export function setKeymap(s: Session, map: UserKeymap): void {
  s.send({cmd: 'keymap.set', bindings: map.bindings, pinned: map.pinned.map(p => p.name), steps: Object.fromEntries(map.pinned.map(p => [p.name, p.steps]))});
}

export function resetKeymap(s: Session): void {
  s.send({cmd: 'keymap.reset'});
}
