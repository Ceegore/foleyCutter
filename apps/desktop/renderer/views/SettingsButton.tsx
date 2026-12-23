import { useCallback, useEffect, useRef, useState } from 'react';
import { getLang, LANGS, setLang, t, type Lang } from '../i18n/index.ts';
import { rememberLang } from '../state/prefs';
import { useStudio } from '../state/StudioProvider';
import type { LanguageResult, ToolsInfo } from '../state/studio-api';
import { useEscapeClose } from '../state/useEscapeClose';
import { Icon } from '../components/Icon';

/** Jede Sprache steht in ihrer eigenen Sprache da. */
const LANG_NAMES: Record<Lang, string> = { en: 'English', de: 'Deutsch' };

export function SettingsButton(): JSX.Element {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const close = useCallback(() => {
    setOpen(false);
    buttonRef.current?.focus();
  }, []);

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="btn btn--icon btn--ghost"
        onClick={() => setOpen(true)}
        aria-label={t('common.settings')}
        title={t('common.settings')}
        aria-haspopup="dialog"
        aria-expanded={open}
        data-testid="settings"
      >
        <Icon name="gear" size={16} />
      </button>
      {open ? <SettingsDialog onClose={close} /> : null}
    </>
  );
}

function SettingsDialog({ onClose }: { onClose(): void }): JSX.Element {
  const { studio, notify } = useStudio();
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const busyRef = useRef(false);
  const [busy, setBusy] = useState(false);
  const [tools, setTools] = useState<ToolsInfo | null>(null);
  /** Ergebnis der letzten Ordnerwahl: Schlüssel und Werte der Meldung. */
  const [toolsNote, setToolsNote] = useState<{ key: string; code?: string } | null>(null);
  const lang = getLang();

  useEffect(() => {
    dialogRef.current?.focus();
  }, []);
  useEscapeClose(true, onClose);

  useEffect(() => {
    let alive = true;
    // Ältere Fenster ohne diese Funktion zeigen den Abschnitt nicht.
    if (!studio || typeof studio.tools !== 'function') return undefined;
    studio.tools().then(
      (info) => {
        if (alive) setTools(info);
      },
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [studio]);

  const changeTools = async () => {
    if (!studio || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setToolsNote({ key: 'common.ffmpegChecking' });
    try {
      const res = await studio.chooseTools();
      if (res.changed) setToolsNote(null);
      else if (res.reason === 'CANCELLED') setToolsNote(null);
      else if (res.reason === 'NOT_IN_FOLDER') setToolsNote({ key: 'common.ffmpegNotInFolder' });
      else setToolsNote({ key: 'common.ffmpegRefused', code: res.reason });
      setTools(await studio.tools());
    } catch (e) {
      setToolsNote({ key: 'common.ffmpegRefused', code: errorCode(e) });
    }
    busyRef.current = false;
    setBusy(false);
  };

  const restart = () => {
    if (!studio || busyRef.current) return;
    void studio.restart().catch(() => undefined);
  };

  const choose = async (next: Lang) => {
    if (!studio || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    let problem: string | null = null;
    try {
      const res = (await studio.call('ui.language', { lang: next })) as LanguageResult;
      if (!res?.engine) problem = 'common.engineLanguageStale';
    } catch {
      problem = 'common.languageNotSaved';
    }
    rememberLang(next);
    setLang(next);
    if (problem) notify(t(problem));
    busyRef.current = false;
    setBusy(false);
  };

  /** Hält die Tabulatortaste im Dialog. */
  const keepFocus = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'Tab') return;
    const stops = e.currentTarget.querySelectorAll<HTMLElement>('button:not(:disabled)');
    const first = stops[0];
    const last = stops[stops.length - 1];
    const at = document.activeElement;
    if (e.shiftKey && (at === first || at === e.currentTarget)) {
      e.preventDefault();
      last?.focus();
    } else if (!e.shiftKey && at === last) {
      e.preventDefault();
      first?.focus();
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="modal modal--small"
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
        aria-busy={busy}
        tabIndex={-1}
        onKeyDown={keepFocus}
        data-testid="settings-dialog"
      >
        <header className="modal__head">
          <h2 id="settings-title">
            <Icon name="gear" size={16} /> {t('common.settings')}
          </h2>
          <button
            type="button"
            className="btn btn--icon btn--ghost"
            onClick={onClose}
            aria-label={t('common.closeSettings')}
          >
            <Icon name="close" size={14} />
          </button>
        </header>
        <div className="modal__body">
          <div className="field field--inline" role="group" aria-labelledby="settings-language">
            <span className="field__label" id="settings-language">
              {t('common.language')}
            </span>
            <span className="seg">
              {LANGS.map((l) => (
                <button
                  key={l}
                  type="button"
                  lang={l}
                  aria-pressed={lang === l}
                  className={`seg__btn ${lang === l ? 'is-active' : ''}`}
                  onClick={() => void choose(l)}
                  data-testid={`language-${l}`}
                >
                  {LANG_NAMES[l]}
                </button>
              ))}
            </span>
          </div>
          {tools ? (
            <div className="settings-tools" role="group" aria-labelledby="settings-ffmpeg">
              <div className="settings-tools__head">
                <span className="field__label" id="settings-ffmpeg">
                  {t('common.ffmpeg')}
                </span>
                {tools.changeable ? (
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => void changeTools()}
                    disabled={busy}
                    title={t('common.ffmpegChangeHint')}
                    data-testid="settings-ffmpeg-change"
                  >
                    {t('common.ffmpegChange')}
                  </button>
                ) : null}
              </div>
              {tools.ffmpeg ? (
                <>
                  {tools.ffmpeg.version ? (
                    <div className="settings-tools__version" data-testid="settings-ffmpeg-version">
                      {tools.ffmpeg.version}
                    </div>
                  ) : null}
                  <code className="settings-tools__path" data-testid="settings-ffmpeg-path">
                    {tools.ffmpeg.path}
                  </code>
                  {tools.ffprobe ? (
                    <code className="settings-tools__path" data-testid="settings-ffprobe-path">
                      {tools.ffprobe.path}
                    </code>
                  ) : null}
                </>
              ) : (
                <div className="settings-tools__note">{t('common.ffmpegNone')}</div>
              )}
              {tools.mode === 'checkout' ? (
                <div className="settings-tools__note" data-testid="settings-ffmpeg-fixed">
                  {t('common.ffmpegFromSetup')}
                </div>
              ) : null}
              {toolsNote ? (
                <div className="settings-tools__note" role="status" data-testid="settings-ffmpeg-note">
                  {t(toolsNote.key, toolsNote.code ? { code: toolsNote.code } : {})}
                </div>
              ) : null}
              {tools.restart ? (
                <div className="settings-tools__restart" role="status" data-testid="settings-ffmpeg-restart-note">
                  <span>{t('common.ffmpegRestartNeeded')}</span>
                  <button
                    type="button"
                    className="btn btn--sm btn--primary"
                    onClick={restart}
                    disabled={busy}
                    data-testid="settings-ffmpeg-restart"
                  >
                    {t('common.ffmpegRestart')}
                  </button>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

/** Code eines Fehlers der Brücke; steht vorn in der Meldung. */
function errorCode(e: unknown): string {
  const raw = e instanceof Error ? e.message : '';
  return /^[A-Z0-9_]{1,80}/.exec(raw)?.[0] ?? 'INTERNAL_ERROR';
}
