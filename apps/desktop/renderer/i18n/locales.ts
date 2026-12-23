// Alle Textbereiche beider Sprachen. Ein neuer Bereich braucht je eine Datei
// unter ./locales/de und ./locales/en und hier zwei Zeilen.
import deCommon from './locales/de/common.json' with { type: 'json' };
import deErrors from './locales/de/errors.json' with { type: 'json' };
import dePlayer from './locales/de/player.json' with { type: 'json' };
import deReview from './locales/de/review.json' with { type: 'json' };
import deEditor from './locales/de/editor.json' with { type: 'json' };
import deImport from './locales/de/import.json' with { type: 'json' };
import deBatch from './locales/de/batch.json' with { type: 'json' };
import deLoop from './locales/de/loop.json' with { type: 'json' };
import deExport from './locales/de/export.json' with { type: 'json' };
import deRequests from './locales/de/requests.json' with { type: 'json' };
import enCommon from './locales/en/common.json' with { type: 'json' };
import enErrors from './locales/en/errors.json' with { type: 'json' };
import enPlayer from './locales/en/player.json' with { type: 'json' };
import enReview from './locales/en/review.json' with { type: 'json' };
import enEditor from './locales/en/editor.json' with { type: 'json' };
import enImport from './locales/en/import.json' with { type: 'json' };
import enBatch from './locales/en/batch.json' with { type: 'json' };
import enLoop from './locales/en/loop.json' with { type: 'json' };
import enExport from './locales/en/export.json' with { type: 'json' };
import enRequests from './locales/en/requests.json' with { type: 'json' };

export type Table = Record<string, string>;

export const LOCALES: Record<'en' | 'de', Record<string, Table>> = {
  de: {
    common: deCommon,
    errors: deErrors,
    player: dePlayer,
    review: deReview,
    editor: deEditor,
    'import': deImport,
    batch: deBatch,
    loop: deLoop,
    'export': deExport,
    requests: deRequests,
  },
  en: {
    common: enCommon,
    errors: enErrors,
    player: enPlayer,
    review: enReview,
    editor: enEditor,
    'import': enImport,
    batch: enBatch,
    loop: enLoop,
    'export': enExport,
    requests: enRequests,
  },
};
