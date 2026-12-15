export interface ImportedItem {
  assignment_id: string;
  track_id: string;
  artifact_id: string;
  frames: number;
  rate: number;
  basename: string;
  source_id: string;
  channels: number;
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
}

export interface PeaksResult {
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

export interface DropResult {
  token: string;
  names: string[];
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
  | keyof RequestsContract;

export interface Studio {
  call(method: StudioMethod, params?: Record<string, unknown>, opts?: CallOptions): Promise<unknown>;
  choose(kind: 'create' | 'open' | 'files' | 'folder' | 'target'): Promise<ChooseResult | null>;
  drop(files: File[]): Promise<DropResult>;
  media(artifact_id: string): Promise<string>;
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

export class RpcError extends Error {
  readonly code: string;
  constructor(code: string) {
    super(code);
    this.name = 'RpcError';
    this.code = code;
  }
}
