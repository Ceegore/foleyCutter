import { useEffect, useId, useState } from 'react';
import type { FormatChoice } from '../state/recipes';
import { t } from '../i18n/index.ts';
import './format.css';

interface Props {
  value: FormatChoice;
  onChange: (v: FormatChoice) => void;
}

type FadeKey = 'fade_in_ms' | 'fade_out_ms';

const MAX_FADE_MS = 30000;
const MAX_GAIN_ABS = 12;

function parseFadeMs(raw: string): number | null {
  const text = raw.trim().replace(',', '.');
  if (!/^\d{1,5}(\.\d{0,3})?$/.test(text)) return null;
  const ms = Number(text);
  return ms <= MAX_FADE_MS ? ms : null;
}

function formatFadeMs(ms: number): string {
  return String(Number(ms.toFixed(2)));
}

function parsePeakTargetDb(raw: string): number | null | 'invalid' {
  const text = raw.trim().replace(',', '.');
  if (text === '') return null;
  if (!/^-?\d{1,2}(\.\d{1,3})?$/.test(text)) return 'invalid';
  const db = Number(text);
  if (!Number.isFinite(db) || db < -60 || db > -3) return 'invalid';
  return Math.round(db * 1000);
}

function formatPeakTarget(mdb: number | null): string {
  if (mdb === null) return '';
  return String(mdb / 1000);
}

function channelLossDb(oldChannels: number, newChannels: number): number {
  if (oldChannels === newChannels) return 0;
  if (oldChannels === 2 && newChannels === 1) return -3.010299956639812;
  if (oldChannels === 1 && newChannels === 2) return -3.010299956639812;
  return 0;
}

export default function FormatControls({ value, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const [fadeDraft, setFadeDraft] = useState<Record<FadeKey, string>>(() => ({
    fade_in_ms: formatFadeMs(value.fade_in_ms),
    fade_out_ms: formatFadeMs(value.fade_out_ms),
  }));
  const [peakDraft, setPeakDraft] = useState<string>(formatPeakTarget(value.peak_target_mdb));
  const [notices, setNotices] = useState<string[]>([]);
  const baseId = useId();

  const update = (patch: Partial<FormatChoice>) => {
    onChange({ ...value, ...patch });
  };

  // Eine andere Variante bringt ihr eigenes Rezept mit. Eigene Eingaben bleiben
  // stehen, solange sie denselben Wert bedeuten (z. B. „2,0“).
  useEffect(() => {
    setFadeDraft((d) => ({
      fade_in_ms:
        parseFadeMs(d.fade_in_ms) === value.fade_in_ms ? d.fade_in_ms : formatFadeMs(value.fade_in_ms),
      fade_out_ms:
        parseFadeMs(d.fade_out_ms) === value.fade_out_ms ? d.fade_out_ms : formatFadeMs(value.fade_out_ms),
    }));
  }, [value.fade_in_ms, value.fade_out_ms]);
  useEffect(() => {
    setPeakDraft((d) =>
      parsePeakTargetDb(d) === value.peak_target_mdb ? d : formatPeakTarget(value.peak_target_mdb),
    );
  }, [value.peak_target_mdb]);

  const changeFade = (key: FadeKey, raw: string) => {
    setFadeDraft((d) => ({ ...d, [key]: raw }));
    const parsed = parseFadeMs(raw);
    if (parsed === null) {
      setNotices([t('editor.format.fadeInvalid', { max: MAX_FADE_MS })]);
      return;
    }
    update({ [key]: parsed } as Partial<FormatChoice>);
    setNotices([]);
  };

  const changePeakTarget = (raw: string) => {
    setPeakDraft(raw);
    const parsed = parsePeakTargetDb(raw);
    if (parsed === 'invalid') {
      setNotices([t('editor.format.peakInvalid')]);
      return;
    }
    update({ peak_target_mdb: parsed });
    setNotices([]);
  };

  const changeChannels = (channels: 'native' | 'mono') => {
    if (channels === 'mono') {
      const loss = channelLossDb(2, 1);
      setNotices([
        t('editor.format.noticeMono'),
        t('editor.format.noticeMonoLoss', { loss: loss.toFixed(1) }),
      ]);
    } else {
      setNotices([]);
    }
    update({ channels });
  };

  const changeDc = (dc_remove: boolean) => {
    if (dc_remove) {
      setNotices([
        t('editor.format.noticeDc'),
      ]);
    } else {
      setNotices([]);
    }
    update({ dc_remove });
  };

  const changeRate = (rate: 'native' | '48000') => {
    if (rate === '48000') {
      setNotices([
        t('editor.format.noticeRate'),
      ]);
    } else {
      setNotices([]);
    }
    update({ rate });
  };

  const changeBits = (bits: 16 | 24) => {
    if (bits === 16) {
      setNotices([t('editor.format.noticeBits')]);
    } else {
      setNotices([]);
    }
    update({ bits });
  };

  const changeContainer = (container: 'wav' | 'flac') => {
    if (container === 'flac') {
      setNotices([t('editor.format.noticeFlac')]);
    } else {
      setNotices([]);
    }
    update({ container });
  };

  const summary = [
    `${value.container.toUpperCase()}${value.bits}`,
    value.rate === 'native' ? t('editor.format.summary.nativeRate') : '48 kHz',
    t(value.channels === 'mono' ? 'editor.format.summary.mono' : 'editor.format.summary.nativeChannels'),
    t('editor.format.summary.fades', {
      in: formatFadeMs(value.fade_in_ms),
      out: formatFadeMs(value.fade_out_ms),
    }),
    ...(value.peak_target_mdb !== null
      ? [t('editor.format.summary.peak', { value: formatPeakTarget(value.peak_target_mdb) })]
      : []),
  ].join(' · ');

  return (
    <section className="format-controls" aria-label={t('editor.format.aria')}>
      <button
        type="button"
        className="format-controls__header"
        aria-expanded={open}
        aria-controls={`${baseId}-panel`}
        id={`${baseId}-toggle`}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="format-controls__chev" aria-hidden="true">
          {open ? '▾' : '▸'}
        </span>
        <span className="format-controls__title">{t('editor.format.title')}</span>
        <span className="format-controls__summary">{summary}</span>
      </button>

      {open && (
        <div className="format-controls__panel" id={`${baseId}-panel`} role="region" aria-labelledby={`${baseId}-toggle`}>
          <div className="format-controls__grid">
            <div className="format-controls__field">
              <span className="format-controls__label">{t('editor.format.container')}</span>
              <span className="format-controls__seg" role="group" aria-label={t('editor.format.container')}>
                {(['wav', 'flac'] as const).map((c) => (
                  <button
                    key={c}
                    type="button"
                    className={`format-controls__segbtn${value.container === c ? ' is-active' : ''}`}
                    aria-pressed={value.container === c}
                    onClick={() => changeContainer(c)}
                  >
                    {c.toUpperCase()}
                  </button>
                ))}
              </span>
            </div>

            <div className="format-controls__field">
              <span className="format-controls__label">{t('editor.format.bits')}</span>
              <span className="format-controls__seg" role="group" aria-label={t('editor.format.bits')}>
                {([16, 24] as const).map((b) => (
                  <button
                    key={b}
                    type="button"
                    className={`format-controls__segbtn${value.bits === b ? ' is-active' : ''}`}
                    aria-pressed={value.bits === b}
                    onClick={() => changeBits(b)}
                  >
                    PCM{b}
                  </button>
                ))}
              </span>
            </div>

            <div className="format-controls__field">
              <span className="format-controls__label">{t('editor.format.rate')}</span>
              <span className="format-controls__seg" role="group" aria-label={t('editor.format.rate')}>
                <button
                  type="button"
                  className={`format-controls__segbtn${value.rate === 'native' ? ' is-active' : ''}`}
                  aria-pressed={value.rate === 'native'}
                  onClick={() => changeRate('native')}
                >
                  {t('editor.format.native')}
                </button>
                <button
                  type="button"
                  className={`format-controls__segbtn${value.rate === '48000' ? ' is-active' : ''}`}
                  aria-pressed={value.rate === '48000'}
                  onClick={() => changeRate('48000')}
                >
                  48 kHz
                </button>
              </span>
            </div>

            <div className="format-controls__field">
              <span className="format-controls__label">{t('editor.format.channels')}</span>
              <span className="format-controls__seg" role="group" aria-label={t('editor.format.channels')}>
                <button
                  type="button"
                  className={`format-controls__segbtn${value.channels === 'native' ? ' is-active' : ''}`}
                  aria-pressed={value.channels === 'native'}
                  onClick={() => changeChannels('native')}
                >
                  {t('editor.format.native')}
                </button>
                <button
                  type="button"
                  className={`format-controls__segbtn${value.channels === 'mono' ? ' is-active' : ''}`}
                  aria-pressed={value.channels === 'mono'}
                  onClick={() => changeChannels('mono')}
                >
                  {t('editor.format.mono')}
                </button>
              </span>
            </div>

            <div className="format-controls__field format-controls__field--wide">
              <label className="format-controls__check">
                <input
                  type="checkbox"
                  checked={value.dc_remove}
                  onChange={(e) => changeDc(e.target.checked)}
                />
                <span>{t('editor.format.dcRemove')}</span>
              </label>
            </div>

            <label className="format-controls__field">
              <span className="format-controls__label">{t('editor.format.fadeIn')}</span>
              <span className="format-controls__num">
                <input
                  type="text"
                  inputMode="decimal"
                  value={fadeDraft.fade_in_ms}
                  onChange={(e) => changeFade('fade_in_ms', e.target.value)}
                  disabled={value.mode === 'loop'}
                  aria-label={t('editor.format.fadeInAria')}
                />
                <span className="format-controls__suffix">ms</span>
              </span>
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">{t('editor.format.fadeOut')}</span>
              <span className="format-controls__num">
                <input
                  type="text"
                  inputMode="decimal"
                  value={fadeDraft.fade_out_ms}
                  onChange={(e) => changeFade('fade_out_ms', e.target.value)}
                  disabled={value.mode === 'loop'}
                  aria-label={t('editor.format.fadeOutAria')}
                />
                <span className="format-controls__suffix">ms</span>
              </span>
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">{t('editor.format.peakTarget')}</span>
              <span className="format-controls__num">
                <input
                  type="text"
                  inputMode="decimal"
                  placeholder={t('editor.format.peakOff')}
                  value={peakDraft}
                  onChange={(e) => changePeakTarget(e.target.value)}
                  aria-label={t('editor.format.peakTargetAria')}
                />
                <span className="format-controls__suffix">dBFS</span>
              </span>
            </label>
          </div>

          {value.peak_target_mdb !== null && (
            <p className="format-controls__hint">
              {t('editor.format.gainHint', { max: MAX_GAIN_ABS })}
            </p>
          )}

          {notices.length > 0 && (
            <ul className="format-controls__notices" role="status">
              {notices.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
