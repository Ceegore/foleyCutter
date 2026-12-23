// Sprache der App, in der echten Electron-App: ohne Vorgabe richtet sie sich
// nach dem Betriebssystem, die Wahl in den Einstellungen gilt sofort und
// bleibt ueber einen Neustart erhalten, und FOLEY_LANG geht allem vor.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createRun, texts, toolPath, until} from './e2e_harness.mjs';

const startLabel = (page) => page.getByTestId('project-create').innerText().then((text) => text.trim());
const htmlLang = (page) => page.locator('html').getAttribute('lang');

test('Sprache: Vorgabe des Systems, Umschalten, bleibt nach Neustart', {timeout: 600000}, async () => {
  const t = createRun('language', {lang: null});
  const {step} = t;
  try {
    await t.launch();
    let {page} = t;
    let chosen = null;

    await step('Erster Start folgt dem Betriebssystem', async () => {
      const system = await t.app.evaluate(({app}) => ({
        preferred: app.getPreferredSystemLanguages(),
        locale: app.getLocale(),
      }));
      const first = system.preferred[0] ?? system.locale;
      const expected = /^de(?:[-_]|$)/i.test(first) ? 'de' : 'en';
      assert.equal(await htmlLang(page), expected);
      assert.equal(await startLabel(page), texts(expected)('common.createProject'));
      chosen = expected === 'de' ? 'en' : 'de';
      return {system, expected};
    });

    await step('Einstellungen auf dem Startbildschirm stellen sofort um', async () => {
      await page.getByTestId('settings').click();
      const dialog = page.getByTestId('settings-dialog');
      await dialog.waitFor();
      // Beide Sprachen stehen in ihrer eigenen Sprache zur Wahl.
      assert.equal((await page.getByTestId('language-en').innerText()).trim(), 'English');
      assert.equal((await page.getByTestId('language-de').innerText()).trim(), 'Deutsch');
      await page.getByTestId(`language-${chosen}`).click();
      await until('Startbildschirm in der gewählten Sprache',
        async () => (await startLabel(page)) === texts(chosen)('common.createProject'));
      assert.equal(await htmlLang(page), chosen);
      // Die Beschriftung steht per Stylesheet in Grossbuchstaben da.
      assert.match(await dialog.innerText(), new RegExp(texts(chosen)('common.language'), 'i'));
      await page.keyboard.press('Escape');
      await dialog.waitFor({state: 'detached'});
      assert.equal(await page.locator('.toast--error').count(), 0, 'Das Umschalten meldet einen Fehler');
    });

    await step('Die Wahl bleibt nach einem Neustart', async () => {
      await t.close();
      await t.launch();
      page = t.page;
      assert.equal(await htmlLang(page), chosen);
      assert.equal(await startLabel(page), texts(chosen)('common.createProject'));
    });

    await step('Keine Fehler im Renderer', async () => {
      assert.deepEqual(t.rendererErrors, []);
    });
  } finally {
    await t.close();
  }
});

for (const lang of ['en', 'de']) {
  test(`Sprache: FOLEY_LANG=${lang} geht der gespeicherten Wahl und dem System vor`, {timeout: 300000}, async () => {
    const t = createRun(`language-${lang}`, {lang});
    try {
      await t.launch();
      await t.step(`Start in ${lang}`, async () => {
        assert.equal(await htmlLang(t.page), lang);
        assert.equal(await startLabel(t.page), texts(lang)('common.createProject'));
      });
      // Im Checkout legt die Einrichtung FFmpeg fest: anzeigen ja, aendern nein.
      await t.step(`Einstellungen zeigen das benutzte FFmpeg (${lang})`, async () => {
        await t.page.getByTestId('settings').click();
        const dialog = t.page.getByTestId('settings-dialog');
        await dialog.getByTestId('settings-ffmpeg-path').waitFor();
        assert.equal(await dialog.getByTestId('settings-ffmpeg-path').innerText(), toolPath('ffmpeg'));
        assert.equal(await dialog.getByTestId('settings-ffprobe-path').innerText(), toolPath('ffprobe'));
        assert.equal(await dialog.getByTestId('settings-ffmpeg-fixed').innerText(), texts(lang)('common.ffmpegFromSetup'));
        assert.equal(await dialog.getByTestId('settings-ffmpeg-change').count(), 0, 'im Checkout nicht aenderbar');
        assert.equal(await dialog.getByTestId('settings-ffmpeg-restart').count(), 0);
        await t.page.keyboard.press('Escape');
        await dialog.waitFor({state: 'detached'});
      });
    } finally {
      await t.close();
    }
  });
}
