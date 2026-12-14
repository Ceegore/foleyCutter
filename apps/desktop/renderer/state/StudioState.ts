import type { Candidate, ImportedItem, PeaksResult } from './studio-api';

export interface SessionSummary {
  imported: number;
  errors: number;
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
  peaks: PeaksResult | null;
  peaksLoading: boolean;
  peaksError: string | null;
  playheadFrame: number | null;
  selection: { start: number; end: number } | null;
  lastRender: Candidate | null;
  lastImport: SessionSummary | null;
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
  peaks: null,
  peaksLoading: false,
  peaksError: null,
  playheadFrame: null,
  selection: null,
  lastRender: null,
  lastImport: null,
};
