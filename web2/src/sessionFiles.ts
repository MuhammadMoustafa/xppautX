import {registryRows} from './ui/navigation';
import {nativeFileDialog, nativeFileRequest, offerDownload, pickStem, releaseFolder} from './pickers';
import {EXPORT_TITLE, defaultFileName, exportDialogTitle, exportRows, folderOf, joinFolder, restem, typedStem, type ExportRow} from './exportSeveral';
import {sha256Hex} from './protocol/files';
import type {AskEvent} from './protocol/types';
import {answerName, baseName, keepBothName, safeName, uploadPlan, type ReplaceChoice, type Upload} from './store/files';
import type {ValuesFileOffer, ValuesPart} from './store/state';
import type {Session} from './session';

export /** the kind of file the core's `value.import_file` takes for a values section */
const VALUE_FILE = {par: 'parameters', ic: 'initial_conditions'} as const;

export async function offerValuesFile(s: Session, scope: string, file: File): Promise<void> {
  const uploads = await s.upload([{file, name: file.name}], null, true);
  if (!uploads) return;
  s.send({cmd: 'set.list_file_contents', file: uploads[0].name, scope});
}

export function loadValuesPart(s: Session, offer: ValuesFileOffer, part: ValuesPart): void {
  s.store.dispatch({type: 'valuesFile', offer: null});
  s.send({cmd: 'set.load_file', file: offer.file, scope: offer.scope, from: part.from, ...(part.from === 'set' ? {name: part.name} : {})});
}

export async function loadValues(s: Session, kind: 'par' | 'ic', file: File): Promise<void> {
  const uploads = await s.upload([{file, name: file.name}], null, true);
  if (uploads) s.send({cmd: 'value.import_file', kind: VALUE_FILE[kind], file: uploads[0].name});
}

export function chooseFile(s: Session, id: string, values: Record<string, unknown> = {}): void {
  const row = registryRows(s.store.getState().hello).find(row => row.id === id);
  s.send(row?.file_mode ? {cmd: id, ...values, file_picker: true} : {cmd: id, ...values});
}

export function exportRowsNow(s: Session): ExportRow[] {
  const {hello, core} = s.store.getState();
  return exportRows(registryRows(hello), hello?.menu_separator ?? '', hello?.output_names ?? {}, core?.unavailable ?? []);
}

export function exportSeveralTick(s: Session, key: string, on: boolean): void {
  s.store.dispatch({type: 'exportSeveral', action: {type: 'tick', key, on}});
}

export async function exportSeveralStart(s: Session): Promise<void> {
  const st = s.store.getState().exportSeveral;
  const items = s.exportRowsNow().filter(row => !row.reason).flatMap(row => row.items).filter(item => st.ticks.includes(item.key));
  if (!items.length) return;
  const hello = s.store.getState().hello;
  const asking = pickStem(exportDialogTitle(items.length), folderOf(hello?.file ?? ''), hello?.output_stem ?? '');
  let folder = '';
  let names = items.map(item => item.file);
  if (asking) {
    let picked: string | null;
    try {
      picked = await asking;
    } catch (e) {
      s.failed(`The file dialog could not open: ${e instanceof Error ? e.message : String(e)}`);
      return;
    }
    if (picked === null) return; /* Cancel: back to the ticks, nothing written */
    s.exportDesktop = true; /* the window granted the folder: released with the batch (exportSeveralClose, after) */
    const typed = typedStem(picked);
    const stemmed = 'stem' in typed ? items.map(item => restem(item.file, hello?.output_stem ?? '', typed.stem)) : [];
    if ('error' in typed || stemmed.includes(null)) {
      s.failed(`Export several: ${'error' in typed ? typed.error : 'the name gives a file name the core does not accept'}`);
      s.releaseExportFolder();
      return;
    }
    folder = folderOf(picked);
    names = stemmed as string[];
  }
  const download = !asking;
  const plan = items.map((item, i) => ({
    step: {label: names[i], command: {cmd: item.cmd, ...item.args, ...(download && {file_picker: true})}, file: download ? null : joinFolder(folder, names[i])},
    name: names[i], download}));
  const exists = async (): Promise<boolean[]> => {
    if (download) return plan.map(() => false); /* a download never collides with what is there */
    const found: boolean[] = [];
    for (const {step} of plan) {
      const ev = await s.callDone({cmd: 'session.file_exists', file: step.file!, id: `exists-${s.callSerial++}`});
      if (ev?.status !== 'ok') throw new Error(ev?.error ?? 'the check stopped');
      found.push(ev.result?.exists === true);
    }
    return found;
  };
  await s.batchStart(EXPORT_TITLE, plan, exists, {report: true, stopOnFailure: false, after: () => s.releaseExportFolder()});
}

export function releaseExportFolder(s: Session): void {
  if (!s.exportDesktop) return;
  void releaseFolder();
  s.exportDesktop = false;
}

export async function refreshListing(s: Session): Promise<void> {
  const listing = await s.files?.list().catch(() => null);
  if (listing) s.store.dispatch({type: 'files', action: {type: 'listing', files: listing}});
}

export function exportSeveralClose(s: Session): void {
  s.releaseExportFolder();
  s.batchPending = null;
  s.store.dispatch({type: 'batch', action: {type: 'clear'}});
  s.store.dispatch({type: 'exportSeveral', action: {type: 'open', open: false}});
}

export async function uploadArgument(s: Session, file: File): Promise<string | null> {
  const uploaded = await s.upload([{file, name: file.name}], null, true);
  return uploaded?.[0]?.name ?? null;
}

export async function upload(s: Session, files: {file: File; name: string}[], ask: number | null, keepBoth: boolean): Promise<Upload[] | null> {
  if (!s.files || !files.length) return null;
  try {
    const listing = await s.files.list();
    s.store.dispatch({type: 'files', action: {type: 'listing', files: listing}});
    const taken = new Set(listing.map(f => f.name)), uploads: Upload[] = [];
    for (const {file, name: wanted} of files) {
      if (!safeName(wanted)) {
        s.failed(`xppautX cannot use a file named “${wanted}” in the model's folder.`
          + (wanted === file.name ? ' Rename it and pick it again.' : ''));
        return null;
      }
      const big = s.tooBig(file);
      if (big) {
        s.failed(big);
        return null;
      }
      const sha256 = await sha256Hex(file);
      const plan = uploadPlan(wanted, sha256, listing);
      let name = wanted;
      if (plan === 'confirm') {
        const other = keepBoth ? keepBothName(wanted, taken) : null;
        const choice = await s.confirmReplace(ask, wanted, other);
        if (choice === 'cancel') return null;
        if (choice === 'keep' && other) name = other;
      }
      if (plan !== 'same') await s.files.put(name, file);
      taken.add(name);
      uploads.push({picked: file.name, name, sha256, copied: plan !== 'same'});
    }
    s.store.dispatch({type: 'files', action: {type: 'uploaded', uploads}});
    return uploads;
  } catch (e) {
    s.failed(e instanceof Error ? e.message : String(e));
    return null;
  }
}

export async function openFiles(s: Session, ask: AskEvent, picked: File[]): Promise<boolean> {
  const uploads = await s.upload(picked.map(file => ({file, name: file.name})), ask.id, true);
  if (!uploads) return false;
  if (s.store.getState().ask?.id !== ask.id) return false; /* the prompt went meanwhile */
  const chosen = answerName(uploads.map(u => u.picked), ask.wild);
  s.answer(ask, {file: uploads.find(u => u.picked === chosen)!.name});
  return true;
}

export function confirmReplace(s: Session, ask: number | null, name: string, keepBoth: string | null): Promise<ReplaceChoice> {
  s.replaceChoice?.('cancel');
  s.store.dispatch({type: 'files', action: {type: 'confirm', confirm: {ask, name, keepBoth}}});
  return new Promise(resolve => {
    s.replaceChoice = resolve;
  });
}

export async function nativeFile(s: Session, ask: AskEvent): Promise<void> {
  let path: unknown = null;
  try {
    const request = nativeFileRequest({...ask, file: s.askedName(ask)});
    if (ask.mode === 'write' && s.retrySaveDir !== null) {
      request.dir = s.retrySaveDir;
      s.retrySaveDir = null;
    }
    path = await nativeFileDialog()!({...request, ask: ask.id});
  } catch (e) {
    s.failed(`The file dialog could not open: ${e instanceof Error ? e.message : String(e)}`);
  }
  if (s.store.getState().ask?.id !== ask.id) return; /* the prompt went meanwhile */
  if (typeof path === 'string' && path) {
    if (ask.mode === 'write') {
      s.nativeSave = path;
      const run = s.store.getState().files.run;
      s.nativeRun = run ? {...run, answers: run.answers.slice()} : null;
      s.nativeSaveDir = ask.save_dir ?? '';
    }
    s.answer(ask, ask.mode === 'write' ? {file: path, replace: 1} : {file: path});
  } else s.cancel(ask);
}

export function resolveReplace(s: Session, choice: ReplaceChoice): void {
  const done = s.replaceChoice;
  s.replaceChoice = null;
  s.store.dispatch({type: 'files', action: {type: 'confirm', confirm: null}});
  done?.(choice);
}

export function saveFile(s: Session, ask: AskEvent, name: string): void {
  s.pendingSave = {name, ahead: 0, scratch: true};
  s.answer(ask, {file: name, scratch: true});
}

export function browserSave(s: Session, ask: AskEvent): void {
  s.saveFile(ask, baseName(s.downloadNames.shift() ?? s.askedName(ask)));
}

export function askedName(s: Session, ask: AskEvent): string {
  const {hello} = s.store.getState();
  return ask.file || (s.lastCommand && hello ? defaultFileName(registryRows(hello), hello.output_names ?? {}, s.lastCommand) : '');
}

export function keepDownload(s: Session, file: string): Promise<Blob | null> {
  const name = baseName(file);
  const data = (s.files ? s.files.download(name) : Promise.resolve(null)).catch(e => {
    s.failed(`${name} could not be downloaded: ${e instanceof Error ? e.message : String(e)}`);
    return null;
  });
  s.savingReads.add(data);
  void data.then(() => s.savingReads.delete(data));
  s.savedOutputs.push({name, data, announce: s.store.getState().batch.phase !== 'running'}); /* a batch's report lists its files */
  return data;
}

export function quitAfterDownload(s: Session, file: string): void {
  void s.keepDownload(file).then(data => {
    if (!data) return;
    /* a recording in progress goes with it: Stop's download, then the end */
    if (s.store.getState().core?.recording && s.send({cmd: 'recording.stop'})) s.quitAfterRecording = true;
    else s.send({cmd: 'session.quit', save: false});
  });
}

export async function deliver(s: Session, name: string, snapshot: Promise<Blob | null>, announce = false): Promise<void> {
  try {
    const data = await snapshot;
    if (!data) return; /* not written: the command stopped before it */
    offerDownload(name, data);
    if (announce) s.store.dispatch({type: 'toast', kind: 'info', text: `${name} downloaded`});
    s.store.dispatch({type: 'files', action: {type: 'offered', offered: {name, size: data.size, sha256: await sha256Hex(data), how: 'download'}}});
  } catch (e) {
    s.failed(`${name} could not be delivered: ${e instanceof Error ? e.message : String(e)}`);
  }
}

export function tooBig(s: Session, file: File): string | null {
  const hello = s.store.getState().hello;
  if (!hello) throw new Error("File upload before hello");
  return file.size > hello.limits.upload
    ? `${file.name}: ${hello.upload_error}`
    : null;
}

export async function addMissingFile(s: Session, toastId: number, file: File): Promise<void> {
  const action = s.store.getState().toasts.find(t => t.id === toastId)?.action;
  if (!action || !(await s.upload([{file, name: action.name}], null, false))) return;
  s.store.dispatch({type: 'dismiss', id: toastId});
  const {run} = action, state = s.store.getState();
  if (!run || state.busy) {
    s.store.dispatch({type: 'toast', kind: 'info', text: `${action.name} is in the model's folder now. Run the command again.`});
    return;
  }
  s.replayAnswers = run.answers.slice();
  s.replayDones = 1;
  s.send(run.cmd);
}
