// Funktions-E2E neben dem Nutzerweg (journey.e2e.mjs): Video mit 44,1 kHz Stereo,
// Dateien mit mehreren Tonspuren, Schnitte von Hand, Warnungen, Vorschlaege,
// Loops, Sammelaktionen, Auftraege und Namen, ZIP-, Delta- und verwalteter Export.
// Echte App, echte Engine; ersetzt werden nur der Dateidialog und, wo genannt,
// die Antwort einer einzelnen Anfrage.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {appendFileSync, existsSync, mkdirSync, writeFileSync} from 'node:fs';
import {join, basename} from 'node:path';
import {
  ENGINE_MS, createRun, db, framesOf, hits, listFiles, noise, pcm24, readWav, toolPath, until, writeWav24,
} from './e2e_harness.mjs';

const VIDEO_RATE = 44100;
const DOOR_ONSETS = [1.0, 3.5, 6.0].map((s) => Math.round(s * VIDEO_RATE));

function tool(name, args) {
  const res = spawnSync(name, args, {windowsHide: true, maxBuffer: 1 << 28});
  assert.equal(res.status, 0, `${basename(name)}: ${res.error ?? res.stderr?.toString().slice(-1000)}`);
  return res.stdout;
}

test('Produkt: Import, Schnitt, Pruefung, Loop, Auftraege, Exportarten', {timeout: 1800000}, async () => {
  const t = createRun('e2e');
  const {dirs, step, rows, row, active, pick, decided, range, listen, dialog, enabled} = t;
  const ffmpeg = toolPath('ffmpeg');

  // ---- Fixture ----
  const folder = join(dirs.input, 'Geräusche', 'Unterordner');
  mkdirSync(folder, {recursive: true});
  const raw = join(dirs.input, 'raw');
  mkdirSync(raw);
  const left = hits({rate: VIDEO_RATE, seconds: 8, onsets: DOOR_ONSETS, seed: 3});
  const right = hits({rate: VIDEO_RATE, seconds: 8, onsets: DOOR_ONSETS, seed: 4, peak: db(-14)});
  const door = Int32Array.from({length: left.length * 2}, (_, i) => (i % 2 ? right : left)[i >> 1]);
  writeWav24(join(raw, 'tuer.wav'), pcm24(door), {channels: 2, rate: VIDEO_RATE});
  writeWav24(join(raw, 'leer.wav'), Buffer.alloc(3 * 48000 * 3));
  writeWav24(join(raw, 'schlag.wav'), pcm24(hits({rate: 48000, seconds: 3, onsets: [48000], seed: 5})));
  const video = ['-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=320x240:r=25'];
  const encode = ['-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'pcm_s24le', '-shortest'];
  tool(ffmpeg, [...video, '-i', join(raw, 'tuer.wav'), '-map', '0:v', '-map', '1:a', ...encode, join(folder, 'Tür.mkv')]);
  const twoTracks = join(dirs.input, 'zwei_spuren.mkv');
  tool(ffmpeg, [...video, '-i', join(raw, 'leer.wav'), '-i', join(raw, 'schlag.wav'),
    '-map', '0:v', '-map', '1:a', '-map', '2:a', ...encode, twoTracks]);
  const rain = noise(6);
  writeWav24(join(folder, 'regen.wav'), pcm24(Int32Array.from({length: 12 * 48000}, () => Math.round(rain() * db(-15) * 2 ** 23))));
  writeFileSync(join(folder, 'kaputt.wav'), 'das ist kein Ton'.repeat(100));
  writeFileSync(join(folder, 'notiz.txt'), 'gehört nicht dazu');

  const sourceNames = async () => (await t.page.locator('.source-row__name').allTextContents()).map((s) => s.trim());
  const closeDialog = async () => {
    // Solange eine Aktion laeuft, ist der Dialog gesperrt.
    await enabled(dialog().getByRole('button', {name: /schließen$/i}).first()).waitFor();
    await t.page.keyboard.press('Escape');
    await dialog().waitFor({state: 'detached'});
  };
  const pickSource = async (name) => {
    await t.page.locator('.source-row', {hasText: name}).click();
    await t.page.locator('.source-row.is-active', {hasText: name}).waitFor();
  };
  const format = async (choices) => {
    const {page} = t;
    const toggle = page.locator('.format-controls').getByRole('button', {name: /Format & Render/});
    if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
    for (const [group, value] of Object.entries(choices.buttons ?? {})) {
      await page.getByRole('group', {name: group, exact: true}).getByRole('button', {name: value, exact: true}).click();
    }
    for (const [label, value] of Object.entries(choices.fields ?? {})) {
      await page.getByLabel(label, {exact: true}).fill(value);
      await page.getByLabel(label, {exact: true}).press('Tab');
    }
  };
  const render = async (baseName) => {
    const before = new Set((await rows()).map((r) => r.id));
    await t.page.getByLabel('Basisname', {exact: true}).fill(baseName);
    await enabled(t.page.getByTestId('render')).click();
    const clip = await until(`${baseName} gerendert`, async () =>
      (await rows()).find((r) => !before.has(r.id)), ENGINE_MS);
    await until(`${clip.name} gewählt`, async () => (await active()) === clip.name);
    return clip;
  };
  /** Exportdialog oeffnen, Art waehlen, Vorschau berechnen. */
  const openExport = async (kind, mode = 'Voll') => {
    await enabled(t.page.getByTestId('export')).click();
    await dialog().getByRole('button', {name: kind, exact: true}).click();
    await dialog().getByRole('button', {name: mode, exact: true}).click();
  };
  const chooseTarget = async (label, path) => {
    mkdirSync(path, {recursive: true});
    await t.answerDialog([path]);
    await dialog().getByRole('button', {name: label, exact: true}).click();
    await dialog().locator('.field__path', {hasText: basename(path)}).first().waitFor();
  };
  const preview = async () => {
    await enabled(dialog().getByRole('button', {name: 'Vorschau', exact: true})).click();
    await dialog().locator('.export-summary .badge--ok').waitFor({timeout: ENGINE_MS});
    return (await dialog().locator('.export-summary').textContent()).replace(/\s+/g, ' ');
  };
  const confirmExport = async () => {
    await enabled(t.page.getByTestId('confirm-export')).click();
    const done = dialog().locator('.inline-success', {hasText: /Export fertig|keine Änderungen/});
    await done.waitFor({timeout: ENGINE_MS});
    return (await done.innerText()).trim();
  };
  const verify = async () => {
    await enabled(t.page.getByTestId('export-verify')).click();
    const verdict = t.page.getByTestId('export-verify-result');
    await verdict.waitFor({timeout: ENGINE_MS});
    return (await verdict.innerText()).trim();
  };

  try {
    await t.launch();
    const {page} = t;

    await step('Abgebrochene Dialoge ändern nichts', async () => {
      await t.answerDialog(null);
      await page.getByTestId('project-create').click();
      await enabled(page.getByTestId('project-create')).waitFor();
      assert.equal(await page.locator('.inline-error').count(), 0);
      await t.answerDialog([dirs.project]);
      await page.getByTestId('project-create').click();
      await page.getByTestId('import-folder').waitFor();
      await t.answerDialog(null);
      await page.getByTestId('import-folder').click();
      await enabled(page.getByTestId('import-folder')).waitFor();
      assert.equal(await page.locator('.panel--import .inline-error').count(), 0);
    });

    await step('Ordner importieren, defekte Datei benennen', async () => {
      await t.answerDialog([dirs.input + '\\Geräusche']);
      await page.getByTestId('import-folder').click();
      await enabled(page.getByTestId('import-confirm')).waitFor({timeout: ENGINE_MS});
      const problems = await page.locator('.import-preview .import-problems--error li').allInnerTexts();
      assert.equal(problems.length, 2, JSON.stringify(problems));
      assert.ok(problems.some((p) => p.includes('kaputt.wav')) && problems.some((p) => p.includes('notiz.txt')));
      assert.ok(problems.every((p) => !/[A-Z]{3,}_[A-Z]/.test(p)), `Rohcode sichtbar: ${problems}`);
      await page.getByTestId('import-confirm').click();
      await page.locator('.import-summary').waitFor({timeout: ENGINE_MS});
      await until('zwei Quellen', async () => (await sourceNames()).length === 2);
      assert.deepEqual((await sourceNames()).sort(), ['Tür.mkv', 'regen.wav'].sort());
      const meta = await page.locator('.source-row', {hasText: 'Tür.mkv'}).locator('.source-row__meta').innerText();
      assert.match(meta, /Stereo · 8\.0\d\d s/);
      return {problems};
    });

    await step('Datei hineinziehen und zweite Tonspur wählen', async () => {
      await enabled(page.getByTestId('import-files')).waitFor();
      await page.evaluate(() => {
        const input = Object.assign(document.createElement('input'), {type: 'file', id: 'e2e-drop'});
        document.body.append(input);
      });
      await page.setInputFiles('#e2e-drop', twoTracks);
      await page.evaluate(() => {
        const input = document.getElementById('e2e-drop');
        const dataTransfer = new DataTransfer();
        dataTransfer.items.add(input.files[0]);
        input.remove();
        document.querySelector('.dropzone')
          .dispatchEvent(new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer}));
      });
      const stream = page.getByTestId('import-stream');
      await stream.waitFor({timeout: ENGINE_MS});
      const options = await stream.locator('option').allInnerTexts();
      assert.equal(options.length, 2, JSON.stringify(options));
      await stream.selectOption({index: 1});
      await page.getByTestId('import-confirm').click();
      await until('dritte Quelle', async () => (await sourceNames()).includes('zwei_spuren.mkv'), ENGINE_MS);
      return {options};
    });

    await step('Stapel aus dem Dialog: nur echte Ereignisse, auf der richtigen Tonspur', async () => {
      await page.getByTestId('batch-trigger').click();
      for (const name of ['Tür.mkv', 'zwei_spuren.mkv']) {
        await dialog().locator('.bt-row', {hasText: name}).getByRole('checkbox').check();
      }
      await enabled(page.getByTestId('batch-start')).click();
      await closeDialog();
      await page.locator('.toast', {hasText: 'Stapel abgeschlossen: 4 Varianten aus 2 Quellen'}).waitFor({timeout: ENGINE_MS});
      const list = await until('4 Varianten', async () => {
        const now = await rows();
        return now.length === 4 && now;
      });
      const doors = list.filter((r) => !r.name.startsWith('zwei')).sort((a, b) => a.start - b.start);
      assert.equal(doors.length, 3);
      for (const [i, onset] of DOOR_ONSETS.entries()) {
        const lead = ((onset - doors[i].start) * 1000) / VIDEO_RATE;
        assert.ok(lead >= 0 && lead <= 12, `${doors[i].name}: ${lead} ms vor dem Einsatz`);
        assert.equal(doors[i].warnings, 0);
      }
      const hit = list.find((r) => r.name.startsWith('zwei'));
      assert.ok(hit.start < 48000 && hit.start > 48000 - 600, `Schlag bei ${hit.start}`);
      return list.map(({name, start, length}) => ({name, start, length}));
    });
    const doorClips = (await rows()).filter((r) => !r.name.startsWith('zwei')).sort((a, b) => a.start - b.start);

    let handmade;
    await step('Schnitt von Hand: FLAC, native Rate, ohne Fades', async () => {
      await pickSource('Tür.mkv');
      await t.setRange('0.500', '2.000');
      assert.deepEqual(await range(), {start: 22050, end: 88200});
      await format({
        buttons: {Container: 'FLAC', 'Sample-Rate': 'Native'},
        fields: {'Fade-In in Millisekunden': '0', 'Fade-Out in Millisekunden': '0'},
      });
      handmade = await render('klinke');
      assert.match(handmade.name, /^klinke_v\d{3}\.flac$/); // die Nummer zählt je Quelle
      assert.deepEqual([handmade.start, handmade.length], [22050, 66150]);
      await page.keyboard.press('a');
      await decided(handmade.name, 'accepted');
      await format({
        buttons: {Container: 'WAV', 'Sample-Rate': '48 kHz'},
        fields: {'Fade-In in Millisekunden': '2', 'Fade-Out in Millisekunden': '10'},
      });
      assert.equal((await row(handmade.name)).length, 66150, 'Formatwahl hat die fertige Variante verändert');
    });

    let cut;
    await step('Schnitt im Klang: Warnung muss bestätigt werden', async () => {
      await pickSource('Tür.mkv');
      await t.setRange('1.020', '1.150');
      cut = await render('anschnitt');
      assert.equal(cut.warnings, 1);
      await page.keyboard.press('a');
      await page.locator('.toast', {hasText: 'Alle Warnungen'}).waitFor();
      assert.equal((await row(cut.name)).decision, 'unreviewed');
      assert.ok(await page.getByTestId('accept').isDisabled());
      await page.getByTestId('ack-ATTACK_TAIL_RISK').check();
      await enabled(page.getByTestId('accept')).click();
      await decided(cut.name, 'accepted');
    });

    await step('Vorschlag: verwerfen lässt alles, übernehmen ersetzt den Schnitt', async () => {
      await pick(cut.name);
      await t.setRange('0.980', '1.400');
      await page.getByTestId('revision-tools-trigger').click();
      const offers = dialog().locator('.rv-item').filter({has: page.getByRole('button', {name: 'Verwerfen', exact: true})});
      await enabled(page.getByTestId('proposal-create')).click();
      await offers.waitFor({timeout: ENGINE_MS});
      await offers.getByRole('button', {name: 'Verwerfen', exact: true}).click();
      await dialog().locator('[data-state="dismissed"]').waitFor();
      assert.deepEqual((await row(cut.name)).length, cut.length);
      await enabled(page.getByTestId('proposal-create')).click();
      await offers.waitFor({timeout: ENGINE_MS});
      await offers.getByRole('button', {name: 'Nur übernehmen', exact: true}).click();
      await dialog().locator('[data-state="adopted"]').waitFor({timeout: ENGINE_MS});
      const states = await dialog().locator('.rv-state').allInnerTexts();
      assert.ok(states.every((s) => !/adopted|dismissed|ready|pending/i.test(s)), `englischer Zustand: ${states}`);
      await closeDialog();
      const now = await until('neue Fassung in der Liste', async () => {
        const r = await row(cut.name);
        return r.length !== cut.length && r;
      });
      assert.deepEqual([now.id, now.length, now.warnings, now.decision],
        [cut.id, Math.round(0.42 * VIDEO_RATE), 0, 'unreviewed']);
      cut = now;
    });

    let loop;
    await step('Loop vorschlagen, rendern, verlängern, wiederholt hören', async () => {
      await pickSource('regen.wav');
      await t.header('Loop').click();
      await page.getByTestId('loop-propose').click();
      await page.getByTestId('loop-seam').waitFor({timeout: ENGINE_MS});
      const seam = (await page.getByTestId('loop-seam').innerText()).replace(/\s+/g, ' ');
      await dialog().getByLabel('Basisname', {exact: true}).fill('regen_loop');
      await dialog().getByTestId('loop-start').fill('2');
      await dialog().getByTestId('loop-start').press('Enter');
      await dialog().getByTestId('loop-end').fill('5');
      await dialog().getByTestId('loop-end').press('Enter');
      await dialog().getByLabel('Crossfade für Render (ms)', {exact: true}).fill('200');
      await enabled(page.getByTestId('loop-render')).click();
      await dialog().locator('.lp-success').waitFor({timeout: ENGINE_MS});
      await closeDialog();
      loop = await until('Loop in der Liste', async () => (await rows()).find((r) => r.name.startsWith('regen_loop')));
      await pick(loop.name);
      // Ein neuer Schnitt muss die Ueberblendung des Loops behalten.
      await page.keyboard.press('Shift+KeyR');
      await enabled(page.getByTestId('clip-update')).click();
      await until('Loop neu gerendert', async () => (await row(loop.name)).length !== loop.length, ENGINE_MS);
      for (const box of await page.locator('input[data-testid^="ack-"]').all()) await box.check();
      await page.keyboard.press('a');
      await decided(loop.name, 'accepted');
      await pick(loop.name);
      await page.keyboard.press('Escape');
      await t.silent();
      await page.keyboard.press('l');
      const frames = new Set();
      await until('Schleife läuft', async () => {
        const at = framesOf(await page.locator('.editor-strip__tc', {hasText: 'Position'}).locator('code').getAttribute('title'));
        if (at) frames.add(at);
        return frames.size > 3;
      });
      await page.keyboard.press('Escape');
      await t.silent();
      return {seam};
    });

    await step('Suche, Sammelaktion und Rücknahme', async () => {
      const search = page.getByLabel('Varianten durchsuchen');
      await search.fill('zwei');
      await until('Suche greift', async () => (await rows()).length === 1);
      await page.getByRole('button', {name: 'Alle gefilterten', exact: true}).click();
      await search.fill('');
      await until('alle Varianten', async () => (await rows()).length === 7);
      await page.locator('.rr-bulk').getByRole('button', {name: 'Ablehnen (1)', exact: true}).click();
      await page.getByTestId('rr-bulk-confirm').click();
      const hit = (await rows()).find((r) => r.name.startsWith('zwei')).name;
      await decided(hit, 'rejected');
      await page.getByTestId('rr-undo').click();
      await decided(hit, 'unreviewed');
      await page.getByRole('tab', {name: 'Angenommen', exact: true}).click();
      await until('Filter Angenommen', async () => (await rows()).every((r) => r.decision === 'accepted'));
      const accepted = (await rows()).map((r) => r.name).sort();
      await page.getByRole('tab', {name: 'Alle', exact: true}).click();
      await until('alle Varianten', async () => (await rows()).length === 7);
      assert.deepEqual(accepted, [handmade.name, loop.name].sort());
    });

    await step('Sequenz spielt die markierten Clips nacheinander', async () => {
      const wanted = doorClips.slice(0, 2).map((r) => r.name);
      for (const name of wanted) await page.getByLabel(`Variante ${name} markieren`).check();
      const order = [];
      const {plays} = await listen(async () => {
        await page.getByRole('button', {name: 'Sequenz', exact: true}).click();
        await until('beide Clips an der Reihe', async () => {
          const name = await active();
          if (wanted.includes(name) && order.at(-1) !== name) order.push(name);
          return order.length === 2;
        });
      });
      assert.deepEqual(order, wanted);
      assert.equal(plays, 2);
      await page.getByRole('button', {name: 'Leeren', exact: true}).click();
    });

    await step('Fehler der Engine erscheinen auf Deutsch und ändern nichts', async () => {
      const name = doorClips[0].name;
      await pick(name);
      await t.failNext('review.bulk', 'DISK_FULL');
      await page.keyboard.press('a');
      await page.locator('.toast--error[data-code="DISK_FULL"]', {hasText: 'Der Datenträger ist voll.'}).waitFor();
      await t.failNext('review.bulk', 'GANZ_NEU', 'Text, den nur die Engine kennt.');
      await pick(name);
      await page.keyboard.press('a');
      await page.locator('.toast--error', {hasText: 'Text, den nur die Engine kennt.'}).waitFor();
      assert.equal((await row(name)).decision, 'unreviewed');
    });

    await step('Auftrag einlesen, Quelle zuordnen, Clips umbenennen', async () => {
      await t.header('Aufträge').click();
      const read = dialog().locator('.rq-section').first();
      await read.getByRole('tab', {name: 'Markdown', exact: true}).click();
      await dialog().getByLabel('Auftragstext').fill('| ID | Dateiname | Anzahl |\n| --- | --- | --- |\n| T-1 | tuer_zu.wav | 3 |');
      await read.getByRole('button', {name: 'Vorschau', exact: true}).click();
      await enabled(read.getByRole('button', {name: 'Übernehmen', exact: true})).click();
      const mapping = dialog().locator('.rq-section', {hasText: 'Zuordnung'}).locator('tr[data-status]', {hasText: 'Tür.mkv'});
      await mapping.click();
      await dialog().getByLabel('Auftragskennung').fill('T-1');
      await page.getByTestId('assign-move').check();
      await enabled(dialog().getByRole('button', {name: 'Zuordnen', exact: true})).click();
      await dialog().locator('tr[data-status="matched"][data-rule="manual"]', {hasText: 'T-1'}).waitFor({timeout: ENGINE_MS});
      await closeDialog();
      const names = await until('Clips tragen den Auftragsnamen', async () => {
        const all = await rows();
        const moved = doorClips.map((c) => all.find((r) => r.id === c.id).name);
        return moved.every((n) => n.startsWith('tuer_zu_v')) && moved;
      });
      assert.equal(new Set(names).size, 3);
      return {names};
    });

    await step('Alles annehmen', async () => {
      await page.getByRole('button', {name: 'Alle gefilterten', exact: true}).click();
      await page.locator('.rr-bulk').getByRole('button', {name: /^Annehmen \(7\)$/}).click();
      // Der Loop kann einen Hinweis tragen, der hier schon bestaetigt ist.
      await enabled(page.getByTestId('rr-bulk-confirm')).click();
      await until('alle angenommen', async () => (await rows()).every((r) => r.decision === 'accepted'));
    });
    const clips = await rows();

    const zipDir = join(dirs.export, 'zip');
    await step('ZIP-Export', async () => {
      await openExport('ZIP');
      await chooseTarget('Ziel wählen', zipDir);
      const name = dialog().getByLabel('ZIP-Dateiname');
      await name.fill('a:b.zip');
      assert.ok(await dialog().getByRole('button', {name: 'Vorschau', exact: true}).isDisabled());
      await name.fill('lieferung.zip');
      assert.match(await preview(), /7 in Vorschau/);
      const text = await confirmExport();
      assert.match(text, /7 Dateien · verifiziert/);
      assert.match(await verify(), /Alles in Ordnung \(7 Varianten geprüft\)/);
      await closeDialog();
      const out = join(dirs.input, 'ausgepackt');
      mkdirSync(out);
      tool(join(process.env.SystemRoot, 'System32', 'tar.exe'), ['-xf', join(zipDir, 'lieferung.zip'), '-C', out]);
      const files = listFiles(out).filter((f) => /\.(wav|flac)$/.test(f));
      assert.deepEqual(files.map((f) => basename(f)).sort(), clips.map((c) => c.name).sort());

      // FLAC, native Rate, ohne Fades: jedes Sample beider Kanaele wie im Video.
      const pcm = tool(ffmpeg, ['-loglevel', 'error', '-i', files.find((f) => f.endsWith('.flac')), '-f', 's24le', '-']);
      const {start, length} = clips.find((c) => c.id === handmade.id);
      assert.equal(pcm.length, length * 6);
      assert.ok(pcm.equals(pcm24(door.subarray(start * 2, (start + length) * 2))), 'FLAC weicht von der Quelle ab');

      // 44,1 kHz Stereo nach 48 kHz: Laenge und Lage des Einsatzes bleiben.
      for (const [i, onset] of DOOR_ONSETS.entries()) {
        const clip = clips.find((c) => c.id === doorClips[i].id);
        const wav = readWav(files.find((f) => basename(f) === clip.name));
        assert.deepEqual([wav.channels, wav.rate, wav.bits], [2, 48000, 24]);
        assert.ok(Math.abs(wav.samples.length / 2 - (clip.length * 48000) / VIDEO_RATE) <= 1, `${clip.name}: Länge`);
        const loud = wav.samples.findIndex((v) => Math.abs(v) > db(-30) * 2 ** 23) >> 1;
        const expected = ((onset - clip.start) * 48000) / VIDEO_RATE;
        assert.ok(Math.abs(loud - expected) < 48, `${clip.name}: Einsatz bei ${loud}, erwartet ${expected}`);
      }

      // Der verlaengerte Loop: 3,01 s Ausschnitt minus 200 ms Ueberblendung, Naht ohne Sprung.
      const wav = readWav(files.find((f) => basename(f) === loop.name));
      assert.equal(wav.samples.length, 144480 - 9600);
      let step1 = 0;
      for (let i = 1; i < wav.samples.length; i += 1) step1 = Math.max(step1, Math.abs(wav.samples[i] - wav.samples[i - 1]));
      assert.ok(Math.abs(wav.samples[0] - wav.samples.at(-1)) <= step1, 'Sprung an der Loop-Naht');
      return {text};
    });

    await step('Ordner-Export, danach Delta ohne Änderungen', async () => {
      const target = join(dirs.export, 'ordner');
      await openExport('Ordner');
      await chooseTarget('Ziel wählen', target);
      await preview();
      await confirmExport();
      await dialog().getByRole('button', {name: 'Delta', exact: true}).click();
      await enabled(dialog().getByRole('button', {name: 'Vorschau', exact: true})).click();
      await enabled(page.getByTestId('confirm-export')).waitFor({timeout: ENGINE_MS});
      assert.match(await confirmExport(), /keine Änderungen/);
      await closeDialog();
      assert.equal(listFiles(target).filter((f) => /\.(wav|flac)$/.test(f)).length, 7);
    });

    const managed = join(dirs.export, 'verwaltet');
    await step('Verwaltetes Ziel: liefern, zurückziehen, Veränderung erkennen', async () => {
      await openExport('Verwaltet');
      await chooseTarget('Ziel wählen', managed);
      await chooseTarget('Arbeitsverzeichnis wählen', join(dirs.export, 'arbeit'));
      await preview();
      assert.ok(await page.getByTestId('confirm-export').isDisabled(), 'Hinweise nicht bestätigt');
      await dialog().getByLabel('Hinweise verstanden und bestätigt').check();
      await confirmExport();
      const delivered = () => listFiles(managed).map((f) => basename(f)).filter((f) => /\.(wav|flac)$/.test(f)).sort();
      assert.deepEqual(delivered(), clips.map((c) => c.name).sort());
      await closeDialog();

      const gone = clips.find((c) => c.id === cut.id).name;
      await pick(gone);
      await page.keyboard.press('d');
      await decided(gone, 'rejected');
      await enabled(page.getByTestId('export')).click();
      // Ziel und Arbeitsverzeichnis merkt sich die Anwendung.
      await dialog().locator('.field__path', {hasText: 'verwaltet'}).waitFor();
      assert.match(await preview(), /1 zurückgezogen/);
      await dialog().getByLabel('Hinweise verstanden und bestätigt').check();
      await confirmExport();
      assert.equal(delivered().includes(gone), false, 'Abgelehnte Variante liegt noch im Ziel');
      assert.match(await verify(), /Alles in Ordnung/);
      const victim = clips.find((c) => c.id === doorClips[0].id).name;
      appendFileSync(listFiles(managed).find((f) => basename(f) === victim), 'x');
      const report = await verify();
      assert.match(report, /1 Problem gefunden/);
      assert.ok(report.includes(victim), report);
      return {report};
    });

    await step('Unterbrochener Export wird angeboten und aufgelöst', async () => {
      const pending = {kind: 'managed', pending: true, run_id: null, state: 'preparing', work_root_remembered: true};
      await t.answerNext('export.status', pending);
      await closeDialog();
      await page.getByTestId('recovery').waitFor();
      await t.answerNext('export.status', pending);
      await page.getByTestId('recovery').click();
      const offer = page.getByTestId('export-recovery');
      await offer.waitFor();
      assert.ok(await page.getByTestId('confirm-export').isDisabled());
      await offer.getByRole('button', {name: 'Unterbrochenen Export abschließen'}).click();
      await dialog().getByText('Kein unterbrochener Export mehr vorhanden.').waitFor({timeout: ENGINE_MS});
      await closeDialog();
      await page.getByTestId('recovery').waitFor({state: 'detached'});
    });

    await step('Ohne angenommene Variante bleibt der Export erreichbar', async () => {
      await page.getByRole('button', {name: 'Alle gefilterten', exact: true}).click();
      await page.locator('.rr-bulk').getByRole('button', {name: /^Ablehnen \(7\)$/}).click();
      await enabled(page.getByTestId('rr-bulk-confirm')).click();
      await until('nichts angenommen', async () => (await rows()).every((r) => r.decision === 'rejected'));
      await enabled(page.getByTestId('export')).click();
      await dialog().locator('.field__path', {hasText: 'verwaltet'}).waitFor();
      assert.equal(await page.getByTestId('export-verify').isEnabled(), true);
      await dialog().getByRole('button', {name: 'Ordner', exact: true}).click();
      assert.equal(await dialog().getByRole('button', {name: 'Vorschau', exact: true}).isDisabled(), true);
      await closeDialog();
      assert.ok(existsSync(managed));
    });

    await step('Keine Fehler im Renderer', async () => {
      assert.deepEqual(t.rendererErrors, []);
    });
  } finally {
    await t.close();
  }
});
