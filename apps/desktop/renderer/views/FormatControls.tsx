import { useId, useState } from 'react';
import './format.css';

export interface FormatChoice {
  container: 'wav' | 'flac';
  bits: 16 | 24;
  rate: 'native' | '48000';
  channels: 'native' | 'mono';
  dc_remove: boolean;
  fade_in: number;
  fade_out: number;
  safe_pre: number;
  safe_tail: number;
  peak_target_mdb: number | null;
  mode: 'one_shot';
  crossfade: 0;
}

export const initialFormat: FormatChoice = {
  container: 'wav',
  bits: 24,
  rate: '48000',
  channels: 'native',
  dc_remove: false,
  fade_in: 0,
  fade_out: 0,
  safe_pre: 0,
  safe_tail: 0,
  peak_target_mdb: null,
  mode: 'one_shot',
  crossfade: 0,
};

interface Props {
  value: FormatChoice;
  onChange: (v: FormatChoice) => void;
}

const MAX_FRAMES = 2880000;
const MAX_GAIN_ABS = 12;

function parseFrameCount(raw: string): number | null {
  if (!/^\d{1,8}$/.test(raw)) return null;
  const n = Number(raw);
  if (!Number.isInteger(n) || n < 0 || n > MAX_FRAMES) return null;
  return n;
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
  const db = mdb / 1000;
  return Number.isInteger(db) ? String(db) : db.toFixed(1);
}

function channelLossDb(oldChannels: number, newChannels: number): number {
  if (oldChannels === newChannels) return 0;
  if (oldChannels === 2 && newChannels === 1) return -3.010299956639812;
  if (oldChannels === 1 && newChannels === 2) return -3.010299956639812;
  return 0;
}

export default function FormatControls({ value, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const [framesDraft, setFramesDraft] = useState<Record<'fade_in' | 'fade_out' | 'safe_pre' | 'safe_tail', string>>({
    fade_in: String(value.fade_in),
    fade_out: String(value.fade_out),
    safe_pre: String(value.safe_pre),
    safe_tail: String(value.safe_tail),
  });
  const [peakDraft, setPeakDraft] = useState<string>(formatPeakTarget(value.peak_target_mdb));
  const [notices, setNotices] = useState<string[]>([]);
  const baseId = useId();

  const update = (patch: Partial<FormatChoice>) => {
    onChange({ ...value, ...patch });
  };

  const changeFrames = (key: 'fade_in' | 'fade_out' | 'safe_pre' | 'safe_tail', raw: string) => {
    setFramesDraft((d) => ({ ...d, [key]: raw }));
    const parsed = parseFrameCount(raw);
    if (parsed === null) {
      setNotices([`${key}: ganze Framezahl 0–${MAX_FRAMES} nötig; Vorschlag bleibt unverändert.`]);
      return;
    }
    update({ [key]: parsed } as Partial<FormatChoice>);
    const nextNotices: string[] = [];
    if (key === 'fade_in' && parsed > value.safe_pre) {
      nextNotices.push('Fade-In überschreitet die verfügbare Vorlauf-Region; Review nötig.');
    }
    if (key === 'fade_out' && parsed > value.safe_tail) {
      nextNotices.push('Fade-Out überschreitet die verfügbare Tail-Region; Review nötig.');
    }
    if (key === 'fade_in' && value.fade_in > 0 && value.fade_out > 0) {
      nextNotices.push('Beide Fades aktiv: Länge wird erst mit der tatsächlichen Clip-Länge geprüft.');
    }
    setNotices(nextNotices);
  };

  const changePeakTarget = (raw: string) => {
    setPeakDraft(raw);
    const parsed = parsePeakTargetDb(raw);
    if (parsed === 'invalid') {
      setNotices(['Peak-Ziel zwischen -60 und -3 dBFS angeben oder leer lassen (Gain aus).']);
      return;
    }
    update({ peak_target_mdb: parsed });
    setNotices([]);
  };

  const changeChannels = (channels: 'native' | 'mono') => {
    if (channels === 'mono') {
      const loss = channelLossDb(2, 1);
      setNotices([
        'Mono-Mittelung: bei Stereo-Quellen wird Stereo-Energie gemittelt; Phasenauslöschung wird beim Render geprüft.',
        `Möglicher Mono-Verlust bis ${loss.toFixed(1)} dB bei Phasengegensatz (Hinweis, kein Qualitätsstandard).`,
      ]);
    } else {
      setNotices([]);
    }
    update({ channels });
  };

  const changeDc = (dc_remove: boolean) => {
    if (dc_remove) {
      setNotices([
        'DC-Korrektur: Mittelwert je Kanal wird abgezogen; kurze asymmetrische Impulse können dadurch verändert werden.',
      ]);
    } else {
      setNotices([]);
    }
    update({ dc_remove });
  };

  const changeRate = (rate: 'native' | '48000') => {
    if (rate === '48000') {
      setNotices([
        '48 kHz: rationales Resampling (Kaiser, gcd); Ziel-Framezahl ceil(N·out/in), kein verstecktes Trimmen.',
      ]);
    } else {
      setNotices([]);
    }
    update({ rate });
  };

  const changeBits = (bits: 16 | 24) => {
    if (bits === 16) {
      setNotices(['PCM16: Dither aus; neue Übersteuerung oder neu entstandene Stille blockieren den Export.']);
    } else {
      setNotices([]);
    }
    update({ bits });
  };

  const changeContainer = (container: 'wav' | 'flac') => {
    if (container === 'flac') {
      setNotices(['FLAC: lossless, Bytegleichheit zum gewählten Integerformat wird nach Encode geprüft.']);
    } else {
      setNotices([]);
    }
    update({ container });
  };

  const summary = `${value.container.toUpperCase()}${value.bits} · ${value.rate === 'native' ? 'native Rate' : '48 kHz'} · ${value.channels === 'mono' ? 'Mono' : 'native Kanäle'}`;

  return (
    <section className="format-controls" aria-label="Exportformat und Render-Details">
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
        <span className="format-controls__title">Format &amp; Render</span>
        <span className="format-controls__summary">{summary}</span>
      </button>

      {open && (
        <div className="format-controls__panel" id={`${baseId}-panel`} role="region" aria-labelledby={`${baseId}-toggle`}>
          <div className="format-controls__grid">
            <label className="format-controls__field">
              <span className="format-controls__label">Container</span>
              <span className="format-controls__seg" role="group" aria-label="Container">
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
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">Bit-Tiefe</span>
              <span className="format-controls__seg" role="group" aria-label="Bit-Tiefe">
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
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">Sample-Rate</span>
              <span className="format-controls__seg" role="group" aria-label="Sample-Rate">
                <button
                  type="button"
                  className={`format-controls__segbtn${value.rate === 'native' ? ' is-active' : ''}`}
                  aria-pressed={value.rate === 'native'}
                  onClick={() => changeRate('native')}
                >
                  Native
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
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">Kanäle</span>
              <span className="format-controls__seg" role="group" aria-label="Kanäle">
                <button
                  type="button"
                  className={`format-controls__segbtn${value.channels === 'native' ? ' is-active' : ''}`}
                  aria-pressed={value.channels === 'native'}
                  onClick={() => changeChannels('native')}
                >
                  Native
                </button>
                <button
                  type="button"
                  className={`format-controls__segbtn${value.channels === 'mono' ? ' is-active' : ''}`}
                  aria-pressed={value.channels === 'mono'}
                  onClick={() => changeChannels('mono')}
                >
                  Mono
                </button>
              </span>
            </label>

            <div className="format-controls__field format-controls__field--wide">
              <label className="format-controls__check">
                <input
                  type="checkbox"
                  checked={value.dc_remove}
                  onChange={(e) => changeDc(e.target.checked)}
                />
                <span>DC-Offset entfernen (Mittelwert je Kanal)</span>
              </label>
            </div>

            <label className="format-controls__field">
              <span className="format-controls__label">Fade-In</span>
              <span className="format-controls__num">
                <input
                  type="text"
                  inputMode="numeric"
                  value={framesDraft.fade_in}
                  onChange={(e) => changeFrames('fade_in', e.target.value)}
                  aria-label="Fade-In in Frames"
                />
                <span className="format-controls__suffix">F</span>
              </span>
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">Fade-Out</span>
              <span className="format-controls__num">
                <input
                  type="text"
                  inputMode="numeric"
                  value={framesDraft.fade_out}
                  onChange={(e) => changeFrames('fade_out', e.target.value)}
                  aria-label="Fade-Out in Frames"
                />
                <span className="format-controls__suffix">F</span>
              </span>
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">Sicherer Vorlauf</span>
              <span className="format-controls__num">
                <input
                  type="text"
                  inputMode="numeric"
                  value={framesDraft.safe_pre}
                  onChange={(e) => changeFrames('safe_pre', e.target.value)}
                  aria-label="Verifizierter Vorlauf in Frames"
                />
                <span className="format-controls__suffix">F</span>
              </span>
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">Sicherer Tail</span>
              <span className="format-controls__num">
                <input
                  type="text"
                  inputMode="numeric"
                  value={framesDraft.safe_tail}
                  onChange={(e) => changeFrames('safe_tail', e.target.value)}
                  aria-label="Verifizierter Tail in Frames"
                />
                <span className="format-controls__suffix">F</span>
              </span>
            </label>

            <label className="format-controls__field">
              <span className="format-controls__label">Peak-Ziel</span>
              <span className="format-controls__num">
                <input
                  type="text"
                  inputMode="decimal"
                  placeholder="aus"
                  value={peakDraft}
                  onChange={(e) => changePeakTarget(e.target.value)}
                  aria-label="Peak-Ziel in dBFS (leer = Gain aus)"
                />
                <span className="format-controls__suffix">dBFS</span>
              </span>
            </label>
          </div>

          {value.peak_target_mdb !== null && (
            <p className="format-controls__hint">
              Konstanter Gain auf max. +{MAX_GAIN_ABS} dB begrenzt; Zielbereich -60 bis -3 dBFS. Stille und
              nicht darstellbare Samples blockieren statt heimlich zu sättigen.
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
