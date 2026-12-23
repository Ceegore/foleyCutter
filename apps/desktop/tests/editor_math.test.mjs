import test from 'node:test';
import assert from 'node:assert/strict';
import * as t from '../renderer/state/timing.ts';
import * as r from '../renderer/state/recipes.ts';
import {isTextEntry, keyLegend, nudgeFor} from '../renderer/state/keyboard.ts';
import {setLang} from '../renderer/i18n/index.ts';
import {describeError, describeExportReason, describeImportWarning, describeWarning, codeOf} from '../renderer/state/errors.ts';

setLang('de');

test('times format and parse back to the same frame', () => {
  assert.equal(t.formatTime(592560, 48000), '12.345 s');
  assert.equal(t.formatTime(48000 * 123.456, 48000), '2:03.456');
  assert.equal(t.formatTime(48000 * 59.9999, 48000), '1:00.000');
  assert.equal(t.formatTime(null, 48000), '—');
  assert.equal(t.parseTime('12.345 s', 48000), 592560);
  assert.equal(t.parseTime('12,345', 48000), 592560);
  assert.equal(t.parseTime('2:03.456', 48000), 48000 * 123.456);
  assert.equal(t.parseTime('250 ms', 44100), 11025);
  assert.equal(t.parseTime('5000 f', 44100), 5000);
  assert.equal(t.parseTime('2 min', 48000), 120 * 48000);
  assert.equal(t.parseTime('1,5min', 48000), 90 * 48000);
  assert.equal(t.parseTime('1:30 min', 48000), 90 * 48000);
  for (const bad of ['', 'abc', '-1', '1:75', '1.2.3']) assert.equal(t.parseTime(bad, 48000), null, bad);
});
test('end field accepts a value before validation, start carries the length', () => {
  const sel = {start: 1000, end: 5000};
  assert.equal(typeof t.commitEnd(sel, 900, 48000), 'string');
  assert.equal(typeof t.commitEnd(sel, 48001, 48000), 'string');
  assert.deepEqual(t.commitEnd(sel, 24000, 48000), {start: 1000, end: 24000});
  assert.deepEqual(t.commitStart(sel, 12000, 48000), {start: 12000, end: 16000});
  assert.deepEqual(t.commitStart(sel, 2000, 48000), {start: 2000, end: 5000});
  assert.equal(typeof t.commitStart(sel, 48000, 48000), 'string');
});
test('nudge moves one edge and never crosses or leaves the source', () => {
  const sel = {start: 100, end: 200};
  assert.deepEqual(t.nudgeEdge(sel, 'end', 1, 48000, 48000), {start: 100, end: 248});
  assert.deepEqual(t.nudgeEdge(sel, 'start', -10, 48000, 48000), {start: 0, end: 200});
  assert.deepEqual(t.nudgeEdge(sel, 'start', 10, 48000, 48000), {start: 199, end: 200});
  assert.deepEqual(t.nudgeEdge(sel, 'end', -10, 48000, 48000), {start: 100, end: 101});
  assert.deepEqual(t.nudgeEdge(sel, 'end', 10, 48000, 210), {start: 100, end: 210});
});
test('drag: full file creates, edges stay reachable when narrow', () => {
  const total = 100000;
  const full = {start: 0, end: total};
  assert.equal(t.dragKindAt(400, full, full, 800, total), 'create');
  assert.equal(t.dragKindAt(2, full, full, 800, total), 'create');
  const wide = {start: 25000, end: 75000};
  assert.equal(t.dragKindAt(400, wide, full, 800, total), 'move');
  assert.equal(t.dragKindAt(195, wide, full, 800, total), 'start');
  assert.equal(t.dragKindAt(604, wide, full, 800, total), 'end');
  assert.equal(t.dragKindAt(100, wide, full, 800, total), 'create');
  assert.equal(t.dragKindAt(400, wide, full, 800, total, true), 'create');
  const narrow = {start: 50000, end: 50500}; // 4 px
  assert.equal(t.dragKindAt(400, narrow, full, 800, total), 'start');
  assert.equal(t.dragKindAt(404, narrow, full, 800, total), 'end');
  assert.equal(t.dragKindAt(412, narrow, full, 800, total), 'end');
  assert.equal(t.dragKindAt(392, narrow, full, 800, total), 'start');
});
test('playhead uses the source rate from the clip start', () => {
  assert.equal(t.playheadFrame(441000, 0.3, 44100), 441000 + 13230);
  assert.equal(t.playheadFrame(0, 2, 48000), 96000);
});
test('context view and roll stay inside the source', () => {
  assert.deepEqual(t.contextView({start: 0, end: 4800}, 48000, 48000), {start: 0, end: 12000});
  assert.deepEqual(t.withRoll({start: 10000, end: 20000}, 48000, 30000), {start: 0, end: 30000});
  assert.equal(t.viewShows({start: 0, end: 10000}, {start: 1000, end: 5000}), true);
  assert.equal(t.viewShows({start: 0, end: 100000}, {start: 1000, end: 5000}), false);
});
test('detail range covers the view and resolves far below one overview bin', () => {
  const total = 48000 * 600;
  assert.equal(t.detailRange({start: 0, end: total}, total, 2400), null);
  const view = {start: 1000000, end: 1024000};
  const range = t.detailRange(view, total, 2400);
  assert.ok(range.start <= view.start && range.end >= view.end);
  assert.ok((range.end - range.start) / 4096 < 24, 'finer than 0.5 ms per bin');
  assert.deepEqual(t.detailRange({start: 1000100, end: 1024100}, total, 2400), range);
  assert.equal(t.detailRange({start: 0, end: 100}, 2000, 2400), null);
});
test('rendered length guesses try the larger one first', () => {
  assert.deepEqual(t.renderedFrameGuesses(48000, 48000), [48000]);
  assert.deepEqual(t.renderedFrameGuesses(44100, 44100), [48000, 44100]);
  assert.deepEqual(t.renderedFrameGuesses(96000, 96000), [96000, 48000]);
});
test('quiet edges are measured relative to the clip peak', () => {
  const p = {min: [0, -0.001, -0.5, -0.3, -0.001], max: [0.001, 0, 0.5, 0.2, 0.002]};
  assert.deepEqual(t.quietEdges(p, 1000), {pre: 400, tail: 200});
  assert.deepEqual(t.quietEdges({min: [0, 0], max: [0, 0]}, 10), {pre: 0, tail: 0});
  assert.deepEqual(t.quietEdges({min: [-1, 0], max: [1, 1]}, 10), {pre: 0, tail: 0});
});
test('fade milliseconds become output-rate frames and survive a round trip', () => {
  const def = r.toRecipe(r.initialFormat, 44100, {pre: 441, tail: 0});
  assert.equal(def.fade_in, 96);
  assert.equal(def.fade_out, 480);
  assert.equal(def.safe_pre, 480);
  const native = r.toRecipe({...r.initialFormat, rate: 'native'}, 44100);
  assert.equal(native.fade_in, 88);
  assert.equal(native.fade_out, 441);
  for (const rate of ['native', '48000']) {
    for (const fade of [0, 1, 7, 88, 12345]) {
      const recipe = {...def, rate, fade_in: fade, fade_out: fade, safe_pre: 0};
      assert.deepEqual(r.toRecipe(r.fromRecipe(recipe, 44100), 44100), recipe);
    }
  }
  const loop = r.toRecipe({...r.initialFormat, mode: 'loop', crossfade: 1200}, 48000, {pre: 9, tail: 9});
  assert.deepEqual([loop.fade_in, loop.fade_out, loop.safe_pre, loop.crossfade], [0, 0, 0, 1200]);
});
test('foreign recipes are validated', () => {
  assert.equal(r.parseRecipe(null), null);
  assert.equal(r.parseRecipe({bits: 32}), null);
  assert.equal(r.parseRecipe({fade_in: -1}), null);
  assert.equal(r.parseRecipe({peak_target_mdb: 0}), null);
  assert.equal(r.parseRecipe({container: 'flac', fade_in: 96}).container, 'flac');
});
test('only text entry blocks shortcuts', () => {
  assert.equal(isTextEntry({tagName: 'INPUT', type: 'checkbox'}), false);
  assert.equal(isTextEntry({tagName: 'BUTTON'}), false);
  assert.equal(isTextEntry(null), false);
  for (const el of [{tagName: 'INPUT', type: 'search'}, {tagName: 'INPUT'}, {tagName: 'TEXTAREA'},
    {tagName: 'SELECT'}, {tagName: 'DIV', isContentEditable: true}]) assert.equal(isTextEntry(el), true);
  assert.deepEqual(nudgeFor('KeyQ', false), {edge: 'start', ms: -1});
  assert.deepEqual(nudgeFor('KeyR', true), {edge: 'end', ms: 10});
  assert.equal(nudgeFor('KeyA', false), null);
});
test('codes get German text, readable text passes through', () => {
  assert.match(describeError(new Error('CLIP_TOO_LONG')), /5 Minuten/);
  assert.match(describeError('RECIPE_FRAMES:fade_in'), /Fade/);
  assert.match(describeError('SOME_NEW_CODE'), /SOME_NEW_CODE/);
  assert.equal(describeError('SOME_NEW_CODE: Text der Engine'), 'Text der Engine');
  assert.match(describeError('SOME_NEW_CODE:feld'), /SOME_NEW_CODE:feld/);
  assert.match(describeError('MEDIA_TOO_LARGE'), /zu groß/);
  assert.doesNotMatch(describeImportWarning('MULTICHANNEL_DOWNMIXED'), /_/);
  assert.doesNotMatch(describeExportReason('artifact_missing'), /_/);
  assert.equal(describeError('Kein Bereich gewählt'), 'Kein Bereich gewählt');
  assert.equal(describeError({}), 'Unbekannter Fehler');
  assert.equal(codeOf('RECIPE_FRAMES:fade_in'), 'RECIPE_FRAMES');
  assert.equal(codeOf('A B'), null);
  assert.doesNotMatch(describeWarning('ATTACK_TAIL_RISK'), /_/);
});
test('editor texts follow the language, typed times do not', (ctx) => {
  ctx.after(() => setLang('de'));
  const sel = {start: 1000, end: 5000};
  const typed = ['2 min', '1:30', '250 ms', '12,345 s', '5000 f', '5000 Frames'];
  setLang('de');
  const german = typed.map((x) => t.parseTime(x, 48000));
  assert.equal(t.frameTitle(48000), '48.000 Frames');
  assert.equal(t.commitEnd(sel, 900, 48000), 'Ende muss nach dem Start liegen.');
  assert.equal(t.commitStart(sel, 48000, 48000), 'Start liegt hinter dem Ende der Quelle.');
  assert.deepEqual(keyLegend()[0], ['Leertaste', 'Hören / Pause']);
  assert.deepEqual(keyLegend().at(-1), ['Strg+Z', 'Entscheidung zurück']);
  const germanLegend = keyLegend();
  setLang('en');
  assert.deepEqual(german, [5760000, 4320000, 12000, 592560, 5000, 5000]);
  assert.deepEqual(typed.map((x) => t.parseTime(x, 48000)), german);
  assert.equal(t.formatTime(592560, 48000), '12.345 s');
  assert.equal(t.frameTitle(48000), '48,000 frames');
  assert.equal(t.frameTitle(1), '1 frame');
  assert.equal(t.frameTitle(null), '');
  assert.equal(t.commitEnd(sel, 900, 48000), 'The end must be after the start.');
  assert.equal(t.commitEnd(sel, 48001, 48000), 'The end is past the end of the source.');
  assert.equal(t.commitStart(sel, 48000, 48000), 'The start is past the end of the source.');
  assert.deepEqual(keyLegend()[0], ['Space', 'Play / Pause']);
  assert.deepEqual(keyLegend().at(-1), ['Ctrl+Z', 'Undo decision']);
  assert.equal(keyLegend().length, germanLegend.length);
  for (const [keys, text] of keyLegend()) assert.doesNotMatch(keys + text, /\w\.\w/, 'missing text');
});
