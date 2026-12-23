import type { Candidate, ImportedItem, PeaksResult } from './studio-api';

/** auto = nach Einstellung abspielen, force = immer, none = nie. */
export type FocusPlay = 'auto' | 'force' | 'none';

export interface FocusRequest {
  nonce: number;
  start: number;
  end: number;
  play: FocusPlay;
}

export interface StudioSnapshot {
  projectId: string | null;
  projectName: string;
  projectRoot: string;
  items: ImportedItem[];
  itemsLoading: boolean;
  itemsError: string | null;
  selectedAssignmentId: string | null;
  candidates: Candidate[];
  candidatesLoading: boolean;
  candidatesError: string | null;
  selectedCandidateId: string | null;
  /** Letzte ausdrückliche Auswahl einer Variante (Ansicht und Wiedergabe). */
  focus: FocusRequest | null;
  /** Bestätigte Warnungen, Schlüssel siehe `ackKey`. */
  acks: Readonly<Record<string, true>>;
  undoCount: number;
  peaks: PeaksResult | null;
  peaksLoading: boolean;
  peaksError: string | null;
  selection: { start: number; end: number } | null;
  lastRender: Candidate | null;
}

export const initialSnapshot: StudioSnapshot = {
  projectId: null,
  projectName: '',
  projectRoot: '',
  items: [],
  itemsLoading: false,
  itemsError: null,
  selectedAssignmentId: null,
  candidates: [],
  candidatesLoading: false,
  candidatesError: null,
  selectedCandidateId: null,
  focus: null,
  acks: {},
  undoCount: 0,
  peaks: null,
  peaksLoading: false,
  peaksError: null,
  selection: null,
  lastRender: null,
};

/** Bestätigungen gelten je Revision und verfallen damit bei jedem neuen Schnitt. */
export function ackKey(revisionId: string, code: string): string {
  return `${revisionId}:${code}`;
}
