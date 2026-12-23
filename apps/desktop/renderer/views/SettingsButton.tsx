import { useCallback, useEffect, useRef, useState } from 'react';
import { getLang, LANGS, setLang, t, type Lang } from '../i18n/index.ts';
import { rememberLang } from '../state/prefs';
import { useStudio } from '../state/StudioProvider';
import type { LanguageResult } from '../state/studio-api';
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
  const lang = getLang();

  useEffect(() => {
    dialogRef.current?.focus();
  }, []);
  useEscapeClose(true, onClose);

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
        </div>
      </div>
    </div>
  );
}
