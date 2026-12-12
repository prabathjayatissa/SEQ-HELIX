export type Molecule = "dna" | "rna" | "protein" | "mixed" | "unknown";

export interface LengthStats {
  count: number;
  total_bases: number;
  min: number;
  max: number;
  mean: number;
  median: number;
  n50: number;
}

export interface Alternative {
  engine: string;
  preset: string;
  why: string;
}

export interface Recommendation {
  engine: string | null;
  preset: string | null;
  why: string;
  warnings: string[];
  alternatives: Alternative[];
}

export interface Detection {
  format: string;
  compression: string;
  molecule: Molecule;
  n_records: number;
  lengths: LengthStats;
  platform_guess: string;
  evidence: string[];
  has_ambiguity: boolean;
  recommendation: Recommendation;
  ruo: boolean;
}

export interface FileObject {
  id: string;
  original_name: string | null;
  format: string;
  molecule: Molecule;
  n_records: number;
  total_bases: number;
  size_bytes: number;
  created_at: string;
}

export interface EngineInfo {
  id: string;
  name: string;
  version_pin: string;
  resolved_version: string | null;
  available: boolean;
  unavailable_reason: string;
  capabilities: string[];
  molecules: string[];
  presets: Record<string, { description: string; params: Record<string, unknown> }>;
  params_schema: Record<string, unknown>;
  licence: { spdx: string; commercial_ok: boolean; verified_on: string };
  citation: string;
  notes: string;
}

export interface RunError {
  code: string;
  message: string;
  hint: string;
  stderr_tail?: string;
}

export type RunStatus = "queued" | "admitted" | "running" | "succeeded" | "failed" | "cancelled";

export interface Run {
  id: string;
  project_id: string;
  engine: string;
  engine_version: string;
  status: RunStatus;
  params: Record<string, unknown>;
  inputs: Array<Record<string, unknown>>;
  recommendation: Recommendation | null;
  override_reason: string | null;
  error: RunError | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  ruo: boolean;
}

export interface Artifact {
  id: string;
  run_id: string;
  role: string;
  format: string;
  filename: string;
  size_bytes: number;
  sha256: string;
  metadata: Record<string, unknown>;
  content_url: string;
}

export interface WindowData {
  n_rows: number;
  n_cols: number;
  row_start: number;
  col_start: number;
  col_end: number;
  rows: Array<{ id: string; seq: string }>;
  consensus: string;
  conservation: number[];
  gaps: Array<{ col: number; fraction: number }>;
  molecule: Molecule | null;
}

export interface PairwiseMetrics {
  engine: string;
  engine_version: string;
  mode: string;
  matrix: string;
  score: number;
  identity: number;
  identity_excluding_gaps: number;
  similarity: number;
  matches: number;
  mismatches: number;
  gap_columns: number;
  aligned_columns: number;
  query_id: string;
  target_id: string;
  query_length: number;
  target_length: number;
  query_aligned: [number, number];
  target_aligned: [number, number];
  evalue: number | null;
  evalue_note?: string;
  mode_note?: string;
  iupac_policy?: string;
  cigar: string;
}

export interface MsaSummary {
  n_rows: number;
  n_cols: number;
  sequence_ids?: string[];
  molecule: Molecule;
  consensus: string;
  conservation: number[];
  gap_fraction: number[];
  variable_sites: number;
  gap_fraction_overall: number;
  identities: number[];
}

export interface RunEvent {
  stage?: string;
  pct?: number;
  message?: string;
  status?: RunStatus;
  error?: RunError | null;
}
