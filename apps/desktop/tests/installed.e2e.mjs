// The installed application on its own: what the setup .exe puts on a machine
// has to start without a checkout, find FFmpeg by itself, ask when there is
// none, and leave its install folder alone.
//
// Opt-in, because it needs an installation:
//   FOLEY_E2E_EXE="<install dir>\Foley Sound Studio.exe" node --test apps/desktop/tests/installed.e2e.mjs
// The journey runs against the same installation with the same variable:
//   FOLEY_E2E_EXE=... node --test apps/desktop/tests/journey.e2e.mjs
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname, join, relative, resolve} from 'node:path';
import {ENGINE_MS, createRun, toolPath, until} from './e2e_harness.mjs';
import {mainText, setMainLang} from '../main/lib/main_text.mjs';

const EXE = process.env.FOLEY_E2E_EXE ? resolve(process.env.FOLEY_E2E_EXE) : null;
const skip = EXE ? false : 'FOLEY_E2E_EXE is not set';
const SHA = /^[0-9a-f]{64}$/;
// From "the app asked to exit" to "the Windows process is gone". Measured on a
// busy computer: mostly 1 to 10 s, sometimes 45 to 61 s.
const PROCESS_END_MS = 240000;

/** Every file below `root` with its size: what an app that writes there would change. */
function tree(root) {
  return readdirSync(root, {recursive: true, withFileTypes: true})
    .filter((e) => e.isFile())
    .map((e) => { const p = join(e.parentPath, e.name); return `${relative(root, p)}|${statSync(p).size}`; })
    .sort();
}

/**
 * Titles, texts and buttons of the windows of one process, read through UI
 * Automation; with `invoke`, the button of that name is pressed. Native dialogs
 * are outside the reach of the page automation the other tests use.
 */
function windowsOf(pid, invoke = '') {
  const label = Buffer.from(invoke, 'utf8').toString('base64');
  const script = `
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$invoke = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('${label}'))
$auto = [System.Windows.Automation.AutomationElement]
$cond = New-Object System.Windows.Automation.PropertyCondition($auto::ProcessIdProperty, ${Number(pid)})
$out = @()
foreach ($w in $auto::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)) {
  $texts = @(); $buttons = @()
  foreach ($e in $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)) {
    $kind = $e.Current.ControlType.ProgrammaticName
    if ($kind -eq 'ControlType.Text') { $texts += [string]$e.Current.Name }
    # The buttons of a Windows task dialog are custom-drawn and report themselves
    # as panes of the class CCPushButton.
    elseif ($kind -eq 'ControlType.Button' -or $e.Current.ClassName -eq 'CCPushButton') {
      $buttons += [string]$e.Current.Name
      if ($invoke -and $e.Current.Name -eq $invoke) {
        $pattern = $null
        if ($e.Current.AutomationId -match '^CommandButton_(\\d+)$') {
          # The documented way to press a task-dialog button: TDM_CLICK_BUTTON with
          # the button's id. A simulated mouse click only works while the dialog is
          # the active window, which a test cannot count on.
          $user32 = Add-Type -Name User32 -Namespace FoleyTest -PassThru -MemberDefinition '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr w, IntPtr l);'
          [void]$user32::PostMessage([IntPtr]$w.Current.NativeWindowHandle, 0x0466, [IntPtr][int]$Matches[1], [IntPtr]::Zero)
        }
        elseif ($e.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) { $pattern.Invoke() }
        else { throw "button cannot be pressed: $invoke" }
      }
    }
  }
  $out += [pscustomobject]@{ title = [string]$w.Current.Name; texts = $texts; buttons = $buttons }
}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
ConvertTo-Json -InputObject @($out) -Depth 4 -Compress
`;
  const raw = execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-EncodedCommand',
    Buffer.from(script, 'utf16le').toString('base64')], {encoding: 'utf8', windowsHide: true, timeout: 120000});
  const line = raw.split(/\r?\n/).map((l) => l.trim()).filter((l) => l.startsWith('[') || l.startsWith('{')).pop();
  const list = line ? JSON.parse(line) : [];
  return (Array.isArray(list) ? list : [list]).map((w) => ({
    title: w.title ?? '', texts: [].concat(w.texts ?? []), buttons: [].concat(w.buttons ?? []),
  }));
}

/** Main processes of the app (not its helper processes) whose command line contains `marker`. */
function appProcesses(marker) {
  const script = `
$ErrorActionPreference = 'Stop'
$marker = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('${Buffer.from(marker, 'utf8').toString('base64')}'))
$found = @(Get-CimInstance Win32_Process -Filter "Name = 'Foley Sound Studio.exe'" |
  Where-Object { $_.CommandLine -and $_.CommandLine.Contains($marker) -and -not $_.CommandLine.Contains('--type=') } |
  ForEach-Object { [int]$_.ProcessId })
ConvertTo-Json -InputObject @($found) -Compress
`;
  const raw = execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-EncodedCommand',
    Buffer.from(script, 'utf16le').toString('base64')], {encoding: 'utf8', windowsHide: true, timeout: 120000});
  const line = raw.split(/\r?\n/).map((l) => l.trim()).filter((l) => l.startsWith('[')).pop();
  return line ? [].concat(JSON.parse(line)) : [];
}

test('installed: the first start registers FFmpeg by itself, the second start reads no tool again',
  {skip, timeout: 1500000}, async () => {
    const installDir = dirname(EXE);
    const before = tree(installDir);
    const t = createRun('installed', {lang: 'en'});
    const config = join(t.dirs.userdata, 'tools.json');
    const cache = join(t.dirs.userdata, 'tools-cache.json');
    try {
      let started = Date.now();
      await t.launch();
      const first = Date.now() - started;
      assert.equal(await t.page.getByTestId('project-create').isEnabled(), true, 'engine connected');

      const doc = JSON.parse(readFileSync(config, 'utf8'));
      assert.equal(doc.registered_by, 'app');
      assert.deepEqual(Object.keys(doc.tools).sort(), ['ffmpeg', 'ffprobe']);
      for (const name of ['ffmpeg', 'ffprobe']) {
        assert.match(doc.tools[name].sha256, SHA);
        assert.equal(statSync(doc.tools[name].path).isFile(), true);
        assert.ok(doc.tools[name].version.startsWith(`${name} version `), doc.tools[name].version);
      }
      assert.equal(Object.keys(JSON.parse(readFileSync(cache, 'utf8')).tools).length, 2);
      assert.equal(existsSync(join(t.dirs.userdata, 'contract-check.json')), true);
      const configText = readFileSync(config, 'utf8');
      const cacheTime = statSync(cache).mtimeMs;
      await t.close();

      started = Date.now();
      await t.launch();
      const second = Date.now() - started;
      assert.equal(await t.page.getByTestId('project-create').isEnabled(), true);
      assert.equal(readFileSync(config, 'utf8'), configText, 'the registration is kept');
      assert.equal(statSync(cache).mtimeMs, cacheTime, 'the second start must not hash the tools again');
      await t.close();

      process.stderr.write(`[installed] first start ${first} ms (FFmpeg is read once), second start ${second} ms\n`);
      assert.deepEqual(tree(installDir), before, 'the app must not write into its install folder');
    } finally {
      await t.close().catch(() => {});
    }
  });

test('installed: Settings show the FFmpeg in use and change it; the change applies after a restart',
  {skip, timeout: 1500000}, async (ctx) => {
    const t = createRun('installed-settings', {lang: 'en'});
    const config = join(t.dirs.userdata, 'tools.json');
    const read = () => JSON.parse(readFileSync(config, 'utf8')).tools;
    // The checkout's pinned FFmpeg: the same programs as the ones the app finds
    // on PATH, but reached through another folder.
    const other = dirname(toolPath('ffmpeg'));
    const empty = mkdtempSync(join(tmpdir(), 'foley-no-ffmpeg-'));
    ctx.after(() => rmSync(empty, {recursive: true, force: true}));
    const openSettings = async () => {
      await t.page.getByTestId('settings').click();
      const dialog = t.page.getByTestId('settings-dialog');
      await dialog.getByTestId('settings-ffmpeg-path').waitFor();
      return dialog;
    };
    try {
      await t.launch();
      const before = read();
      let dialog = await openSettings();
      assert.equal(await dialog.getByTestId('settings-ffmpeg-path').innerText(), before.ffmpeg.path);
      assert.equal(await dialog.getByTestId('settings-ffprobe-path').innerText(), before.ffprobe.path);
      assert.match(await dialog.getByTestId('settings-ffmpeg-version').innerText(), /^ffmpeg version \S+$/);
      assert.equal(await dialog.getByTestId('settings-ffmpeg-fixed').count(), 0);
      assert.equal(await dialog.getByTestId('settings-ffmpeg-restart').count(), 0);
      const change = dialog.getByTestId('settings-ffmpeg-change');
      assert.equal(await change.isEnabled(), true);

      // A folder without the programs: said so, nothing changed.
      const untouched = readFileSync(config, 'utf8');
      await t.answerDialog([empty]);
      await change.click();
      const note = dialog.getByTestId('settings-ffmpeg-note');
      await until('Hinweis falscher Ordner', async () =>
        (await note.count()) === 1 && (await note.innerText()) === t.text('common.ffmpegNotInFolder'), ENGINE_MS);
      assert.equal(readFileSync(config, 'utf8'), untouched);
      assert.equal(await dialog.getByTestId('settings-ffmpeg-restart').count(), 0);

      // A closed folder dialog: the note goes, nothing changed.
      await t.answerDialog(null);
      await change.click();
      await until('Hinweis weg', async () => (await note.count()) === 0 && (await change.isEnabled()), ENGINE_MS);
      assert.equal(readFileSync(config, 'utf8'), untouched);

      // Another folder with FFmpeg: registered, shown, and a restart is offered.
      assert.notEqual(dirname(before.ffmpeg.path).toLowerCase(), other.toLowerCase(),
        'the test needs two different folders with FFmpeg');
      await t.answerDialog([other]);
      await change.click();
      await dialog.getByTestId('settings-ffmpeg-restart').waitFor({timeout: ENGINE_MS});
      const after = read();
      assert.equal(after.ffmpeg.path, join(other, 'ffmpeg.exe'));
      assert.equal(after.ffprobe.path, join(other, 'ffprobe.exe'));
      assert.match(after.ffmpeg.sha256, SHA);
      assert.equal(await dialog.getByTestId('settings-ffmpeg-path').innerText(), after.ffmpeg.path);
      assert.equal(await dialog.getByTestId('settings-ffmpeg-restart').isEnabled(), true);
      assert.ok((await dialog.getByTestId('settings-ffmpeg-restart-note').innerText())
        .startsWith(t.text('common.ffmpegRestartNeeded')));
      // The running app keeps working with the FFmpeg it started with.
      await t.page.keyboard.press('Escape');
      await dialog.waitFor({state: 'detached'});
      assert.equal(await t.page.getByTestId('project-create').isEnabled(), true);

      // "Restart now" ends this instance and starts a new one with the same
      // arguments. The new one is found by its user-data folder and stopped
      // again: started with the test's arguments it waits for a test driver
      // that is not there, so what it shows is checked with the next launch.
      const marker = `--user-data-dir=${t.dirs.userdata}`;
      const oldPid = t.app.process().pid;
      const ended = t.app.waitForEvent('close', {timeout: PROCESS_END_MS});
      dialog = await openSettings();
      await dialog.getByTestId('settings-ffmpeg-restart').click();
      await ended;
      const relaunched = await until('neu gestartete Anwendung',
        async () => appProcesses(marker).filter((pid) => pid !== oldPid)[0] ?? null, 120000);
      execFileSync('taskkill', ['/PID', String(relaunched), '/T', '/F'], {windowsHide: true, stdio: 'ignore'});
      await until('neu gestartete Anwendung beendet', async () => appProcesses(marker).length === 0, PROCESS_END_MS);
      await t.close().catch(() => {});
      assert.deepEqual(read(), after, 'the restart did not change the registration');

      // After the restart the app runs with the new one and offers no restart.
      await t.launch();
      assert.equal(await t.page.getByTestId('project-create').isEnabled(), true, 'engine connected with the new FFmpeg');
      dialog = await openSettings();
      assert.equal(await dialog.getByTestId('settings-ffmpeg-path').innerText(), after.ffmpeg.path);
      assert.equal(await dialog.getByTestId('settings-ffmpeg-restart').count(), 0);
      assert.deepEqual(read(), after, 'the start did not register anything again');
    } finally {
      await t.close().catch(() => {});
    }
  });

test('installed: without FFmpeg the app says what it needs; Quit ends it and leaves nothing behind',
  {skip, timeout: 900000}, async (ctx) => {
    for (const lang of ['en', 'de']) {
      setMainLang(lang);
      const wanted = {
        headline: mainText('toolsNeeded'),
        buttons: [mainText('toolsChoose'), mainText('toolsRetry'), mainText('toolsQuit')],
      };
      const root = mkdtempSync(join(tmpdir(), 'foley-installed-'));
      ctx.after(() => rmSync(root, {recursive: true, force: true}));
      const empty = join(root, 'no ffmpeg here');
      const userdata = join(root, 'userdata');
      mkdirSync(empty);
      const env = {...process.env, FOLEY_LANG: lang, FOLEY_FFMPEG_DIR: empty};
      delete env.ELECTRON_RUN_AS_NODE;
      const child = spawn(EXE, [`--user-data-dir=${userdata}`, '--disable-gpu'], {env, stdio: 'ignore', cwd: dirname(EXE)});
      const exited = new Promise((done) => child.once('exit', (code) => done(code)));
      try {
        const dialog = await until(`Hinweis ${lang}`, async () => {
          if (child.exitCode !== null) throw new Error(`the app ended by itself with code ${child.exitCode}`);
          return windowsOf(child.pid).find((w) => w.texts.includes(wanted.headline)) ?? null;
        }, 300000);
        assert.deepEqual(dialog.buttons.filter((b) => wanted.buttons.includes(b)), wanted.buttons, lang);
        assert.ok(dialog.texts.some((line) => line.includes('winget install Gyan.FFmpeg')), 'says how to get FFmpeg');
        assert.equal(existsSync(join(userdata, 'tools.json')), false, 'nothing registered while asking');

        windowsOf(child.pid, mainText('toolsQuit'));
        // Two things, checked apart. The dialog goes and no window follows it:
        // that is the app's answer to Quit. Then the Windows process ends with
        // code 0; that takes as long as Electron needs to tear itself down. On
        // a busy computer a process that had already asked to exit was still
        // there a minute later, with no window and no open handle, and an
        // Electron app without any code of ours did the same.
        await until(`Dialog geschlossen ${lang}`,
          async () => child.exitCode !== null || windowsOf(child.pid).length === 0, 60000);
        const code = await Promise.race([exited, new Promise((done) => setTimeout(() => done('still running'), PROCESS_END_MS))]);
        assert.equal(code, 0, `Quit ends the app cleanly (${lang})`);
        assert.equal(existsSync(join(userdata, 'tools.json')), false, 'Quit registers nothing');
      } finally {
        if (child.exitCode === null) child.kill();
      }
    }
  });
