// Nutzerweg-E2E: echte Electron-App, echte Engine, eine Aufnahme mit bekannten
// Ereignissen. Jeder Schritt wird gegen die Fixture geprueft, bis zum Vergleich
// der exportierten WAV-Dateien mit den Samples der Quelle.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {join, basename} from 'node:path';
import {ENGINE_MS, createRun, db, hits, listFiles, pcm24, readWav, texts, until, writeWav24} from './e2e_harness.mjs';

const RATE = 48000;
const ms = (value) => Math.round((value * RATE) / 1000);
const ONSETS = Array.from({length: 8}, (_, i) => ms(1500 + i * 2200) + i * 37);
const ROOM = db(-62); // RMS
const PEAK = db(-8);
const DECAY = 0.042; // s; nach 250 ms liegt der Schlag im Raumrauschen
const LONG_SECONDS = 7 * 60;

// Der Weg laeuft in beiden Sprachen der App. FOLEY_E2E_LANG=de oder =en
// beschraenkt ihn auf eine.
const LANGS = ['en', 'de'].filter((lang) => !process.env.FOLEY_E2E_LANG || process.env.FOLEY_E2E_LANG === lang);
const NAME = {en: 'English', de: 'Deutsch'};

// Dateinamen der Aufnahmen und der neue Clipname, passend zur Sprache: die
// Bilder dieses Laufs stehen in der Dokumentation.
const FILES = {
  de: {take: 'schritte', silence: 'stille', long: 'lang', renamed: 'metalltor'},
  en: {take: 'footsteps', silence: 'silence', long: 'long', renamed: 'metal_gate'},
};

// Was die App aus Zahlen zusammensetzt, woertlich und je Sprache.
const EXPECT = {
  de: {
    toast: 'Stapel abgeschlossen: 8 Varianten aus 1 Quelle, 1 ohne einzelne Ereignisse',
    summary: /Fehlgeschlagen 0 Ohne einzelne Ereignisse 1 Varianten 8/,
    history: '1/2 Quellen · 1 ohne einzelne Ereignisse',
    succeeded: 'Erfolgreich',
    done: 'Fertig',
    found: (n) => `${n} Varianten`,
    inPreview: /8 in Vorschau/,
    exported: /^Export fertig: .* · 8 Dateien · verifiziert$/,
    verified: /Alles in Ordnung \(8 Varianten geprüft\)/,
  },
  en: {
    toast: 'Batch finished: 8 clips from 1 source, 1 without separate sounds',
    summary: /Failed 0 Without separate sounds 1 Clips 8/,
    history: '1/2 sources · 1 without separate sounds',
    succeeded: 'Succeeded',
    done: 'Done',
    found: (n) => `${n} clips`,
    inPreview: /8 in preview/,
    exported: /^Export complete: .* · 8 files · verified$/,
    verified: /All good \(8 clips checked\)/,
  },
};

for (const lang of LANGS) test(`Nutzerweg (${NAME[lang]}): Aufnahme -> Clips -> Export, Sample fuer Sample geprueft`, {timeout: 1500000}, async () => {
  const t = createRun(`journey-${lang}`, {lang});
  const T = t.text;
  const X = EXPECT[lang];
  const F = FILES[lang];
  const {dirs, step, rows, row, active, pick, decided, range, listen} = t;
  const source = hits({rate: RATE, seconds: 20, onsets: ONSETS, room: ROOM, peak: PEAK, decay: DECAY});
  const take = join(dirs.input, `${F.take}.wav`);
  const silence = join(dirs.input, `${F.silence}.wav`);
  const long = join(dirs.input, `${F.long}.wav`);
  writeWav24(take, pcm24(source));
  writeWav24(silence, Buffer.alloc(2 * RATE * 3));
  // Eine leise Sekunde Stereo, wiederholt; hier zaehlt nur die Laenge.
  const second = pcm24(Int32Array.from({length: RATE * 2}, (_, i) => ((i * 7919) % 40000) - 20000));
  writeWav24(long, Buffer.concat(Array.from({length: LONG_SECONDS}, () => second)), {channels: 2});

  const clipName = (i) => `${F.take}_v${String(i + 1).padStart(3, '0')}.wav`;
  const summaryOf = async () => (await rows())
    .map(({id, name, decision, start, length}) => ({id, name, decision, start, length}));

  try {
    await t.launch();
    let {page} = t;

    await step('Projekt anlegen', async () => {
      await t.shot('start');
      await t.answerDialog([dirs.project]);
      await page.getByTestId('project-create').click();
      await page.getByTestId('import-files').waitFor();
      assert.equal((await page.locator('.app-header__sub').textContent()).trim(), 'project');
    });

    await step('Zwei Dateien importieren', async () => {
      await t.answerDialog([take, silence]);
      await page.getByTestId('import-files').click();
      const confirm = page.getByTestId('import-confirm').and(page.locator(':enabled'));
      await confirm.waitFor({timeout: ENGINE_MS});
      assert.match(await confirm.innerText(), /\(2\)/);
      await confirm.click();
      await page.locator('.source-row').nth(1).waitFor({timeout: ENGINE_MS});
      const seen = await page.locator('.source-row').evaluateAll((all) => all.map((r) => [
        r.querySelector('.source-row__name').textContent.trim(),
        r.querySelector('.source-row__meta').textContent.trim(),
      ]));
      assert.deepEqual(Object.fromEntries(seen), {
        [`${F.take}.wav`]: 'Mono · 20.000 s',
        [`${F.silence}.wav`]: 'Mono · 2.000 s',
      });
      return seen;
    });

    await step('Ereignisse erkennen', async () => {
      await page.getByTestId('import-detect-profile').selectOption('general');
      await page.getByTestId('import-detect').click();
      const toast = page.locator('.toast', {hasText: T('batch.button')}).first();
      await toast.waitFor({timeout: ENGINE_MS});
      const text = (await toast.innerText()).trim();
      assert.equal(text, X.toast);
      assert.equal(await page.locator('.toast--error').count(), 0, 'Stille wird als Fehler gemeldet');

      await page.getByTestId('batch-trigger').click();
      const dialog = page.getByRole('dialog');
      await dialog.locator('.bt-history__row').first().click();
      const counts = await dialog.locator('.bt-summary').innerText();
      assert.match(counts.replace(/\s+/g, ' '), X.summary);
      await dialog.locator('.bt-history__metric', {hasText: X.history}).waitFor();
      const items = await dialog.locator('.bt-item').evaluateAll((all) => all.map((li) => ({
        name: li.querySelector('.bt-item__name').textContent.trim(),
        state: li.querySelector('.bt-item__state').textContent.trim(),
        found: li.querySelector('.bt-item__cand').textContent.trim(),
        code: li.querySelector('.bt-item__err')?.dataset.code ?? null,
      })));
      assert.deepEqual(items.sort((a, b) => a.name.localeCompare(b.name)), [
        {name: `${F.take}.wav`, state: X.succeeded, found: X.found(8), code: null},
        {name: `${F.silence}.wav`, state: X.done, found: X.found(0), code: 'NO_EVENTS'},
      ]);
      assert.equal(await dialog.locator('.bt-errors').count(), 0, 'Stille steht unter den Fehlern');
      await page.keyboard.press('Escape');
      await dialog.waitFor({state: 'detached'});
      return {toast: text, items};
    });

    /** Name -> {start, length} der gerenderten Clips, laufend nachgefuehrt. */
    const clips = new Map();
    await step('Variantenliste', async () => {
      await until('8 Varianten', async () => (await rows()).length === 8);
      // Vorschaubilder laden erst, wenn ihre Zeile zu sehen ist.
      for (let i = 0; i < 8; i += 1) {
        await page.locator('.rr-row').nth(i).scrollIntoViewIfNeeded();
        await until(`Vorschaubild ${i + 1}`, async () => (await rows())[i].thumb.length > 100);
      }
      const list = await rows();
      assert.deepEqual(list.map((r) => r.name), ONSETS.map((_, i) => clipName(i)));
      for (const r of list) {
        assert.equal(r.warnings, 0, `${r.name} verlangt ein Warnhäkchen`);
        assert.equal(r.decision, 'unreviewed');
        clips.set(r.name, {start: r.start, length: r.length});
      }
      // Ein Bild mit gewaehltem Clip; die folgenden Schritte waehlen selbst.
      await pick(clipName(2));
      await t.silent();
      await t.shot('clips');
    });

    await step('Auswahl setzt den Bereich auf den Klang', async () => {
      // Der Schlag ist hoerbar, bis seine Huellkurve im Raumrauschen verschwindet.
      const audible = Math.round(DECAY * RATE * Math.log(PEAK / Math.sqrt(3) / ROOM));
      const facts = [];
      for (const [i, onset] of ONSETS.entries()) {
        await pick(clipName(i));
        const {start, end} = await range();
        const lead = onset - start;
        assert.ok(lead >= 0 && lead <= ms(12), `${clipName(i)}: Start ${lead} Frames vor dem Einsatz`);
        assert.ok(end >= onset + audible, `${clipName(i)}: endet ${onset + audible - end} Frames vor dem Ausklang`);
        assert.ok(end <= onset + ms(700), `${clipName(i)}: endet erst ${end - onset} Frames nach dem Einsatz`);
        assert.deepEqual({start, length: end - start}, clips.get(clipName(i)));
        facts.push({clip: clipName(i), onset, start, end, leadMs: lead / 48, tailMs: (end - onset - audible) / 48});
      }
      return facts;
    });

    await step('Clip mit der Leertaste hören', async () => {
      const auto = await listen(() => pick(clipName(1)));
      assert.equal(auto.plays, 1, 'Die Auswahl spielt nicht genau einmal von selbst');
      const {start, end} = await range();
      const {plays, times, frames} = await listen(() => page.keyboard.press('Space'));
      assert.equal(plays, 1, `play() ${plays}-mal aufgerufen`);
      const reached = Math.max(...times);
      assert.ok(reached > ((end - start) / RATE) * 0.7, `currentTime kam nur bis ${reached} s`);
      const outside = frames.filter((frame) => !(frame >= start && frame <= end));
      assert.deepEqual(outside, [], `Position außerhalb ${start}–${end}`);
      return {start, end, reached, observed: frames.length};
    });

    await step('Entscheiden mit A, D und Strg+Z', async () => {
      await pick(clipName(0));
      await page.keyboard.press('a');
      await decided(clipName(0), 'accepted');
      assert.equal(await active(), clipName(1), 'A geht nicht zum nächsten Clip');
      await page.keyboard.press('d');
      await decided(clipName(1), 'rejected');
      assert.equal(await active(), clipName(2), 'D geht nicht zum nächsten Clip');
      await t.shot('review');
      await page.keyboard.press('Control+z');
      await decided(clipName(1), 'unreviewed');
      await until('Strg+Z wählt den Clip wieder', async () => (await active()) === clipName(1));
      assert.equal((await row(clipName(0))).decision, 'accepted', 'Strg+Z nahm zu viel zurück');
      for (let i = 1; i < 8; i += 1) {
        assert.equal(await active(), clipName(i));
        await page.keyboard.press('a');
        await decided(clipName(i), 'accepted');
      }
      assert.match(await page.getByTestId('export').innerText(), /\(8\)/);
    });

    await step('Sprache umschalten und zurück, ohne etwas zu verlieren', async () => {
      const other = lang === 'de' ? 'en' : 'de';
      const O = texts(other);
      await pick(clipName(3));
      const before = {list: await summaryOf(), active: await active(), range: await range()};
      const body = () => page.locator('body').innerText();
      // Je ein Text aus Kopfzeile, Import, Liste und Editor.
      const probes = ['common.closeProject', 'import.chooseFiles', 'review.filter.accepted', 'editor.updateCut'];
      await page.getByTestId('settings').click();
      await page.getByTestId('settings-dialog').waitFor();
      await t.shot('settings');
      await page.getByTestId(`language-${other}`).click();
      await until('Oberfläche in der anderen Sprache', async () => (await body()).includes(O('common.closeProject')));
      const switched = await body();
      for (const key of probes) {
        assert.ok(switched.includes(O(key)), `${key} fehlt in der anderen Sprache`);
        // "Angenommen" darf in einer aelteren Meldung noch stehen; Meldungen
        // behalten die Sprache, in der sie erschienen sind.
        if (key !== 'review.filter.accepted') assert.ok(!switched.includes(T(key)), `${key} steht noch in der alten Sprache da`);
      }
      assert.equal(await page.locator('html').getAttribute('lang'), other);
      assert.deepEqual({list: await summaryOf(), active: await active(), range: await range()}, before);
      await page.getByTestId(`language-${lang}`).click();
      await until('Oberfläche wieder in der Ausgangssprache',
        async () => (await page.locator('.app-header').innerText()).includes(T('common.closeProject')));
      await page.keyboard.press('Escape');
      await page.getByTestId('settings-dialog').waitFor({state: 'detached'});
      assert.equal(await page.locator('html').getAttribute('lang'), lang);
      assert.deepEqual({list: await summaryOf(), active: await active(), range: await range()}, before);
      assert.equal(await page.locator('.toast--error').count(), 0, 'Das Umschalten meldet einen Fehler');
    });

    const trimmed = clipName(2);
    await step('Ende um 10 ms nach hinten, Schnitt aktualisieren', async () => {
      await pick(trimmed);
      const before = await row(trimmed);
      const was = await range();
      await page.keyboard.press('Shift+KeyR');
      assert.deepEqual(await range(), {start: was.start, end: was.end + ms(10)});
      await t.shot('edit');
      await page.getByTestId('clip-update').click();
      const after = await until('Clip neu gerendert', async () => {
        const now = await row(trimmed);
        return now.length !== before.length && now;
      }, ENGINE_MS);
      assert.deepEqual({id: after.id, start: after.start, length: after.length},
        {id: before.id, start: before.start, length: before.length + ms(10)});
      assert.equal((await rows()).length, 8, 'Es ist ein zusätzlicher Clip entstanden');
      assert.equal(after.warnings, 0, 'Der neue Schnitt trägt eine Warnung');
      assert.equal(after.decision, 'unreviewed', 'Eine neue Fassung muss neu entschieden werden');
      clips.set(trimmed, {start: after.start, length: after.length});
      await page.keyboard.press('a');
      await decided(trimmed, 'accepted');
      return {before: before.length, after: after.length};
    });

    const renamed = `${F.renamed}_v005.wav`; // die laufende Nummer bleibt
    await step('Clip umbenennen', async () => {
      const old = clipName(4);
      await page.locator('.app-header').getByRole('button', {name: T('requests.open'), exact: true}).click();
      const dialog = page.getByRole('dialog');
      const naming = dialog.locator('.rq-section', {hasText: T('requests.namingTitle')});
      await naming.getByRole('button', {name: T('requests.preview'), exact: true}).click();
      await naming.getByLabel(T('requests.newNameFor', {name: old})).fill(F.renamed);
      await naming.getByRole('button', {name: T('requests.rename'), exact: true}).click();
      await naming.getByText(T('requests.renamed', {name: ''}).trim()).waitFor({timeout: ENGINE_MS});
      await dialog.locator('.modal__foot').getByRole('button', {name: T('requests.close'), exact: true}).click();
      const now = await until('neuer Name in der Liste', async () => (await rows()).find((r) => r.name === renamed));
      assert.equal((await rows()).some((r) => r.name === old), false, 'Der alte Name steht noch in der Liste');
      assert.equal(now.decision, 'accepted', 'Umbenennen verwirft die Entscheidung');
      clips.set(renamed, clips.get(old));
      clips.delete(old);
    });

    await step('Export in einen Ordner, danach prüfen', async () => {
      await page.getByTestId('export').click();
      const dialog = page.getByRole('dialog');
      await t.answerDialog([dirs.export]);
      await dialog.getByRole('button', {name: T('export.chooseTarget'), exact: true}).click();
      await dialog.getByRole('button', {name: T('export.preview'), exact: true}).and(page.locator(':enabled')).click();
      const confirm = page.getByTestId('confirm-export').and(page.locator(':enabled'));
      await confirm.waitFor({timeout: ENGINE_MS});
      assert.match(await dialog.locator('.export-summary').textContent(), X.inPreview);
      await t.shot('export-preview');
      await confirm.click();
      const done = dialog.locator('.inline-success').first();
      await done.waitFor({timeout: ENGINE_MS});
      const text = (await done.innerText()).trim();
      assert.match(text, X.exported);
      await page.getByTestId('export-verify').click();
      const verdict = page.getByTestId('export-verify-result');
      await verdict.waitFor({timeout: ENGINE_MS});
      const verified = (await verdict.innerText()).trim();
      assert.match(verified, X.verified);
      await t.shot('export-done');
      await dialog.locator('.modal__foot').getByRole('button', {name: T('export.close'), exact: true}).click();
      await dialog.waitFor({state: 'detached'});
      return {text, verified};
    });

    await step('Exportierte Samples mit der Quelle vergleichen', async () => {
      const files = listFiles(dirs.export).filter((f) => f.endsWith('.wav'));
      assert.deepEqual(files.map((f) => basename(f)).sort(), [...clips.keys()].sort());
      const fadeIn = ms(2);
      const fadeOut = ms(5);
      const facts = [];
      for (const [name, {start, length}] of clips) {
        const {samples: out, ...format} = readWav(files.find((f) => basename(f) === name));
        assert.deepEqual(format, {channels: 1, rate: RATE, bits: 24}, `${name}: Format`);
        const differing = (from, to) => {
          let n = 0;
          for (let i = from; i < to; i += 1) if (out[i] !== source[start + i]) n += 1;
          return n;
        };
        assert.equal(out.length, length, `${name}: Länge`);
        assert.equal(out[0], 0, `${name}: erstes Sample`);
        assert.equal(out[length - 1], 0, `${name}: letztes Sample`);
        assert.equal(differing(fadeIn, length - fadeOut), 0, `${name}: Samples zwischen den Fades weichen von der Quelle ab`);
        const faded = [differing(0, fadeIn), differing(length - fadeOut, length)];
        assert.ok(faded.every((n) => n > 0), `${name}: ohne Fade exportiert`);
        facts.push({name, start, length, compared: length - fadeIn - fadeOut, faded});
      }
      return facts;
    });

    await step('Projekt schließen, App neu starten, erneut öffnen', async () => {
      const before = await summaryOf();
      await page.getByRole('button', {name: T('common.closeProject'), exact: true}).click();
      await page.getByTestId('project-recent').waitFor();
      await t.close();
      await t.launch();
      page = t.page;
      await page.getByTestId('project-recent').click();
      await page.locator('.rr-row').nth(7).waitFor({timeout: ENGINE_MS});
      assert.deepEqual(await summaryOf(), before);
      assert.equal(await page.locator('.source-row').count(), 2);
      assert.equal(await page.getByTestId('recovery').count(), 0, 'Ein abgeschlossener Export gilt als unterbrochen');
      return before;
    });

    await step('Sieben Minuten Stereo ab 6:30 hören', async () => {
      await t.answerDialog([long]);
      await page.getByTestId('import-files').click();
      const confirm = page.getByTestId('import-confirm').and(page.locator(':enabled'));
      await confirm.waitFor({timeout: ENGINE_MS});
      await confirm.click();
      const item = page.locator('.source-row.is-active', {hasText: `${F.long}.wav`});
      await item.waitFor({timeout: ENGINE_MS});
      assert.match(await item.innerText(), /Stereo · 7:00\.000/);
      const from = LONG_SECONDS - 30;
      await t.setRange('6:30', '6:31.5');
      assert.deepEqual(await range(), {start: from * RATE, end: (from + 1.5) * RATE});
      // Wie ein Nutzer: erst hoeren, wenn die Wellenform der langen Datei da ist.
      // Auf einem ausgelasteten Rechner dauert das laenger als die UI-Frist.
      await page.locator('.wavehost .busybar').waitFor({state: 'detached', timeout: ENGINE_MS});
      const {times} = await listen(() => page.keyboard.press('Space'));
      const playing = times.filter((time) => time > 0);
      assert.ok(playing.length > 1 && Math.min(...playing) >= from - 0.05, `spielt ab ${Math.min(...playing)} s`);
      assert.ok(Math.max(...playing) >= from + 1.3 && Math.max(...playing) <= from + 1.7, `spielt bis ${Math.max(...playing)} s`);
      return {from: Math.min(...playing), to: Math.max(...playing)};
    });

    await step('Keine Fehler im Renderer', async () => {
      assert.deepEqual(t.rendererErrors, []);
    });
  } finally {
    await t.close();
  }
});
