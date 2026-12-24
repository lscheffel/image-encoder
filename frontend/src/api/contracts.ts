/**
 * Typed frontend API contracts aligned with the standalone loopback API (ADR-011 / GUI-1 / GUI-2).
 */

export type AssuranceScope = "structural_only";

export type ProgressState = "started" | "running" | "completed" | "failed" | "cancelled";

export type OperationKind = "scan" | "ingest" | "dedup" | "encode" | "archive";

export type ProgressGranularity = "per_item" | "terminal_only";

export type JobState = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface CommandError {
  code: string;
  message: string;
}

export interface CommandResult<TData = Record<string, unknown>, TSummary = Record<string, unknown>> {
  schema_version: string;
  command: string;
  ok: boolean;
  exit_code: number;
  dry_run: boolean;
  summary: TSummary;
  data: TData;
  warnings: string[];
  errors: CommandError[];
}

export interface ProgressEvent {
  command: string;
  message: string;
  operation_id: string | null;
  stage: string;
  state: ProgressState;
  current: number | null;
  total: number | null;
  determinate: boolean;
  warnings_count: number;
}

export interface PageEnvelope<TItem = Record<string, unknown>> {
  items: TItem[];
  next_cursor: string | null;
  total_estimate: number | null;
  snapshot_ts: string;
  consistency: "per_page_read_snapshot";
  query_fingerprint_sha256: string;
  assurance_scope: AssuranceScope;
}

export interface OperationCapabilities {
  cancellable: boolean;
  progress_granularity: ProgressGranularity;
}

export interface OperationStatus extends OperationCapabilities {
  operation_id: string;
  kind: OperationKind;
  state: JobState;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  cancellation_requested: boolean;
  promotion_active: boolean;
  result: CommandResult | null;
  error: string | null;
}

export interface BootstrapInfoResponse {
  nonce: string;
}

export interface BootstrapExchangeResponse {
  session_token: string;
  expires_in_seconds: number;
  assurance_scope: AssuranceScope;
}

export type WorkspaceId = "acervo" | "operacoes" | "inspecao" | "sistema";

export type ThemeId = "darkroom" | "midnight" | "light";

export interface GovernanceSnapshot {
  assurance_scope: AssuranceScope;
  parameters_calibrated: false;
  min_savings_pct: null;
  hdr_strict_operational: false;
}

export const CURRENT_GOVERNANCE_SNAPSHOT: GovernanceSnapshot = {
  assurance_scope: "structural_only",
  parameters_calibrated: false,
  min_savings_pct: null,
  hdr_strict_operational: false,
};

export type RootSource = "cli" | "gui";

export interface RootEntry {
  root_id: string;
  path: string;
  label: string;
  source: RootSource;
  accessible: boolean;
  removable: boolean;
  active_leases: number;
  resolved_from_symlink: boolean;
  redundant_under: string | null;
}

export interface RootsListResponse {
  roots: RootEntry[];
}

export interface AddRootResponse {
  root: RootEntry;
  already_registered: boolean;
}

export interface PickRootResponse {
  status: "selected" | "cancelled";
  picker_mode: string;
  root?: RootEntry;
  already_registered?: boolean;
}

export interface RemoveRootResponse {
  removed: boolean;
  root_id: string;
}

export interface CatalogStatusData {
  catalog_path?: string;
  exists?: boolean;
  schema_version?: string | number | null;
  counts?: Record<string, number>;
  [key: string]: unknown;
}

export interface DoctorToolEntry {
  available?: boolean;
  version?: string | null;
  path?: string | null;
  [key: string]: unknown;
}

export interface DoctorData {
  python?: Record<string, unknown>;
  sqlite?: Record<string, unknown>;
  tools?: Record<string, DoctorToolEntry>;
  feature_availability?: Record<string, Record<string, unknown>>;
  catalog?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface InspectionProfile {
  profile_id: string;
  version?: string;
  assurance_scope?: string;
  parameters_calibrated?: boolean;
  min_savings_pct?: number | null;
  operational?: boolean;
  description?: string;
  [key: string]: unknown;
}

export interface ScanPayload {
  root_dir: string;
  volume_id?: string;
  dry_run: boolean;
}

export interface IngestPayload {
  in_dir: string;
  work_dir: string;
  out_dir: string;
  dry_run: boolean;
}

export interface DedupPayload {
  dry_run: boolean;
}

export interface EncodePayload {
  plan_path: string;
  source_root: string;
  work_root: string;
  dest_root: string;
  journal_dir: string;
  is_resume: boolean;
}

export interface ArchivePayload {
  dry_run: boolean;
  archive_dir?: string;
}

export interface OperationPayloadMap {
  scan: ScanPayload;
  ingest: IngestPayload;
  dedup: DedupPayload;
  encode: EncodePayload;
  archive: ArchivePayload;
}

export interface OperationSubmitResponse extends OperationCapabilities {
  operation_id: string;
  kind: OperationKind;
  state: JobState;
}

export interface OperationCancelResponse extends OperationStatus {
  cancellation_accepted: boolean;
  already_terminal?: boolean;
}

export type OperationStreamEvent =
  | { type: "progress"; seq: number | null; event: ProgressEvent }
  | { type: "truncated"; truncated_before_seq: number }
  | { type: "session_expired"; code: string; message: string }
  | { type: "shutdown"; reason: string }
  | { type: "malformed"; rawEvent: string; rawData: string };

export const TERMINAL_JOB_STATES: ReadonlySet<JobState> = new Set<JobState>([
  "completed",
  "failed",
  "cancelled",
]);

export interface ReviewQueueItem {
  evaluation_id: string;
  asset_id: string;
  derivation_id?: string | null;
  profile_id: string;
  profile_version?: string;
  integrity_verdict?: string;
  efficiency_verdict?: string;
  original_validity?: string;
  reason_codes?: string[];
  warnings?: string[];
  evaluated_at?: string;
  assurance_scope?: string;
  parameters_calibrated?: boolean;
}

export interface ReviewQueueQuery {
  profile_id?: string;
  reason?: string;
  limit?: number;
  cursor?: string;
}

export interface DerivationItem {
  derivation_id: string;
  asset_id: string;
  parent_blob_sha256?: string;
  child_blob_sha256?: string;
  kind?: string;
  tool?: string;
  tool_version?: string | null;
  fallback_reason?: string | null;
  created_at?: string;
}

export interface DerivationsQuery {
  asset_id?: string;
  kind?: string;
  tool?: string;
  limit?: number;
  cursor?: string;
}

export interface CreateHandoffPayload {
  handoff_root: string;
  request_id?: string;
  image_encoder_asset_id: string;
  source_path: string;
  source_blob_sha256: string;
  requested_ops: string[];
  dry_run: boolean;
}

export interface HandoffStatusData {
  request_id?: string;
  state?: string;
  manifest_path?: string;
  request_fingerprint?: string;
  image_encoder_asset_id?: string;
  source_blob_sha256?: string;
  source_rel_path?: string;
  requested_ops?: string[];
  gate_integrity_verdict?: string | null;
  created_at?: string;
  updated_at?: string;
  [key: string]: unknown;
}
