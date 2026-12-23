import type { Lang } from '../i18n/index.ts';

export interface ImportedItem {
  assignment_id: string;
  track_id: string;
  artifact_id: string;
  frames: number;
  rate: number;
  basename: string;
  source_id: string;
  channels: number;
  /** Gewählte Tonspur der Datei. */
  stream_index?: number;
  source_channels?: number;
  /** Fassung dieser Quelle, wenn dieselbe Datei verändert erneut importiert wurde. */
  version?: number;
  versions?: number;
  warnings?: string[];
}

export interface Candidate {
  candidate_id: string;
  revision_id: string;
  state_version: number;
  assignment_id: string;
  track_id: string;
  start_frame: number;
  end_frame_exclusive: number;
  frames: number;
  rate: number;
  name: string;
  decision: 'unreviewed' | 'accepted' | 'rejected' | 'deferred';
  warnings: string[];
  artifact_id: string;
  proposal_id?: string | null;
  /** Render-Rezept der aktuellen Fassung; vor Gebrauch durch `parseRecipe`. */
  recipe?: unknown;
}

export interface PeaksResult {
  start_frame?: number;
  end_frame_exclusive?: number;
  min: number[];
  max: number[];
  frames: number;
  rate: number;
}

export interface ProjectInfo {
  project_id?: string;
  name?: string;
  [key: string]: unknown;
}

export interface ChooseResult {
  token: string;
  names: string[];
}

export interface DropResult extends ChooseResult {
  kind: 'files' | 'folder';
}

export interface RecentProject {
  id: string;
  name: string;
  folder: string;
}

/** Letztes Exportziel des offenen Projekts. */
export interface ExportMemory {
  kind: string;
  target: ChooseResult | null;
  work: ChooseResult | null;
}

export interface CallOptions {
  signal?: AbortSignal;
}

type RpcContract = typeof import('../../../../engine/contracts/rpc.json');
type BatchContract = typeof import('../../../../engine/contracts/batch.json');
type ExtrasContract = typeof import('../../../../engine/contracts/extras.json');
type RequestsContract = typeof import('../../../../engine/contracts/requests.json');

export type StudioMethod =
  | keyof RpcContract
  | keyof BatchContract
  | keyof ExtrasContract
  | keyof RequestsContract
  | 'ui.language';

/** Antwort auf `ui.language`; `engine` sagt, ob auch die Engine umgestellt hat. */
export interface LanguageResult {
  lang: Lang;
  engine: boolean;
}

/** Ein Werkzeug, wie es die Einstellungen zeigen. */
export interface ToolEntry {
  path: string;
  /** Versionszeile des Programms; leer, wenn die Konfiguration keine nennt. */
  version: string;
}

/** Welches FFmpeg benutzt wird und ob es sich hier ändern lässt. */
export interface ToolsInfo {
  mode: 'installed' | 'checkout';
  changeable: boolean;
  /** Ein anderes FFmpeg ist eingetragen und gilt nach dem Neustart. */
  restart: boolean;
  ffmpeg: ToolEntry | null;
  ffprobe: ToolEntry | null;
}

/** Ergebnis der Ordnerwahl; `reason` nennt, warum nichts geändert wurde. */
export interface ToolsChange {
  changed: boolean;
  reason: string;
}

export interface Studio {
  /** Sprache beim Öffnen des Fensters. */
  readonly lang: Lang;
  call(method: StudioMethod, params?: Record<string, unknown>, opts?: CallOptions): Promise<unknown>;
  choose(kind: 'create' | 'open' | 'files' | 'folder' | 'target'): Promise<ChooseResult | null>;
  drop(files: File[]): Promise<DropResult>;
  media(artifact_id: string): Promise<string>;
  recent(): Promise<RecentProject[]>;
  openRecent(id: string): Promise<ChooseResult | null>;
  forgetRecent(id: string): Promise<RecentProject[]>;
  exportMemory(): Promise<ExportMemory | null>;
  importProgress(): Promise<{ done: number; total: number } | null>;
  tools(): Promise<ToolsInfo | null>;
  chooseTools(): Promise<ToolsChange>;
  restart(): Promise<void>;
}

export interface ReviewSetResult {
  decision_id: string;
  decision_no: number;
  decision: 'accepted' | 'rejected' | 'deferred' | 'undone';
  revision_id: string;
  candidate_id: string;
  state_version: number;
}

export interface CandidatesListResult {
  items: Candidate[];
  total: number;
}

export function readStudio(): Studio | undefined {
  const candidate = (window as unknown as { studio?: Studio }).studio;
  return candidate ?? undefined;
}
