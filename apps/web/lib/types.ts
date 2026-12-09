/** Types mirroring the FastAPI contract in services/api/src/falsify_api/app.py. */

export interface UserRef {
  id: string;
  email: string;
  name: string;
}

export interface TenantRef {
  id: string;
  name: string;
  role?: string;
}

export interface Me {
  user: UserRef;
  tenant: TenantRef;
  role: string;
  tenants?: TenantRef[];
  auth_kind?: string;
}

export interface SessionResponse {
  user: UserRef;
  tenant: TenantRef;
  role: string;
  access_token: string;
  csrf_token: string;
  token_type: string;
}

export type SummaryCounts = {
  completed: number;
  pass: number;
  fail: number;
  invalid: number;
  inconclusive: number;
  timed_out: number;
  cancelled: number;
  infra_error: number;
  queued_or_running: number;
};

export interface Summary {
  planned: number;
  counts: SummaryCounts;
  strict_completion: number | null;
  strict_completion_wilson: [number, number] | null;
  conditional_success: number | null;
  evidence_coverage: number | null;
  policy_violation_rate: number | null;
  policy_violation_trials: number;
  recovery_rate: number | null;
  recovery_denominator: number;
  total_cost_usd: number | null;
  cost_coverage_complete: boolean;
  cost_per_verified_success: number | null;
  latency_p50_s: number | null;
  latency_p95_s: number | null;
  latency_n: number;
  distinct_scenarios: number;
}

export interface OverviewResponse {
  summary: Summary;
  trials_considered: number;
}

export interface ExperimentListItem {
  id: string;
  name: string;
  status: string;
  manifest_digest: string;
  created_at: string | null;
  summary: Summary;
}

export interface ExperimentDetail extends Omit<ExperimentListItem, "summary"> {
  manifest: Record<string, unknown> | null;
  limits: Record<string, unknown> | null;
  simulator: string | null;
  cancel_requested: boolean;
  summary: Summary;
}

export interface Trial {
  id: string;
  tenant_id: string;
  experiment_id: string;
  agent_version_id: string;
  scenario_version_id: string;
  seed: number;
  replicate: number;
  status: string;
  verdict: string | null;
  attempt_id: string | null;
  attempt_no: number | null;
  evidence_coverage: number;
  evidence_complete: boolean;
  policy_violations: number;
  policy_telemetry: boolean | null;
  fault_injected: boolean;
  cost_usd: number | null;
  latency_s: number | null;
  created_at: string | null;
}

export interface TrialAttempt {
  id: string;
  attempt_no: number;
  status: string;
  verdict: string | null;
  evidence_coverage: number;
  created_at: string | null;
  finished_at: string | null;
}

export interface TrialDetail extends Trial {
  attempts: TrialAttempt[];
  manifest_digest: string | null;
}

export interface TrialEvent {
  seq: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string | null;
}

export interface TrialEventsResponse {
  attempt_id?: string;
  events: TrialEvent[];
  total?: number;
}

export interface Predicate {
  predicate_id: string;
  status: string;
  required: boolean;
  detail: string;
  expected?: string;
  actual?: string;
}

export interface StateDiffEntry {
  table: string;
  id: string | number;
  kind: string;
  before?: Record<string, unknown>;
  after?: Record<string, unknown>;
}

export interface PolicyDecision {
  seq: number;
  rule: string;
  action: string;
  reason: string;
}

export interface Evidence {
  trial_id: string;
  attempt_id?: string;
  status?: string;
  verdict?: string | null;
  evidence_complete: boolean;
  predicates: Predicate[];
  state_diff: StateDiffEntry[];
  policy_decisions?: PolicyDecision[];
  reason?: string;
}

export interface ReplayRecordedResponse {
  mode: string;
  trial_id: string;
  events: number;
  evidence: Evidence;
  note: string;
}

export interface ReplayReexecuteResponse {
  mode: string;
  source_trial_id: string;
  experiment_id: string;
  status: string;
  note: string;
}

export interface AgentVersion {
  id: string;
  agent_id?: string;
  version_no: number;
  config: Record<string, unknown>;
  config_hash: string;
  model_id: string | null;
  metering_coverage: string;
  created_at?: string | null;
}

export interface Agent {
  id: string;
  name: string;
  adapter_kind: string;
  archived: boolean;
  created_at: string | null;
  versions: AgentVersion[];
}

export interface EnvOperation {
  args?: Record<string, string>;
  required?: string[];
  mutation?: boolean;
}

export interface EnvSchema {
  domain: string;
  version: string;
  tables?: Record<string, Record<string, string>>;
  operations?: Record<string, EnvOperation>;
  fault_actions?: string[];
  fault_stages?: string[];
  digest?: string;
  [key: string]: unknown;
}

export interface Environment {
  id: string;
  domain: string;
  version: string;
  digest: string;
  schema: EnvSchema;
  builtin: boolean;
}

export interface ScenarioVersion {
  id: string;
  scenario_id: string;
  version_no: number;
  status: string;
  family: string;
  split: string;
  environment: string;
  digest: string;
  visible: Record<string, unknown>;
  created_at: string | null;
  hidden?: Record<string, unknown>;
  spec?: Record<string, unknown>;
}

export interface Scenario {
  id: string;
  key: string;
  created_at: string | null;
  versions: ScenarioVersion[];
}

export interface CreateExperimentResponse {
  id: string;
  status: string;
  planned_trials: number;
  manifest_digest: string;
  created_at: string | null;
}

export interface ExportResponse {
  artifact_id: string;
  format: string;
  checksum: string;
  download_url: string;
  expires_at: number;
}

export interface BootstrapCI {
  low: number;
  high: number;
  resamples: number;
  seed: number;
  method: string;
}

export interface ComparisonMatrixRow {
  scenario_version_id: string;
  seed: number;
  replicate: number;
  baseline_verdict: string | null;
  baseline_status: string;
  candidate_verdict: string | null;
  candidate_status: string;
  paired_diff: number;
}

export interface ComparisonResult {
  paired_trials: number;
  unpaired_baseline: number;
  unpaired_candidate: number;
  distinct_paired_scenarios: number;
  confounded_note: string;
  baseline: Summary;
  candidate: Summary;
  paired_baseline_strict_completion: number | null;
  paired_candidate_strict_completion: number | null;
  paired_difference: number | null;
  paired_difference_bootstrap_ci: BootstrapCI | null;
  baseline_wilson: [number, number] | null;
  candidate_wilson: [number, number] | null;
  matrix: ComparisonMatrixRow[];
}

export interface Gate {
  verdict: string;
  exit_code: number;
  config: Record<string, unknown>;
  reasons: string[];
  warnings: string[];
}

export interface Comparison {
  id: string;
  baseline_experiment_id: string;
  candidate_experiment_id: string;
  result: ComparisonResult;
  gate: Gate;
  created_at?: string | null;
}

export interface RegressionSuite {
  id: string;
  name: string;
  scenario_version_ids: string[];
  created_at?: string | null;
}

export interface ApiKeyRow {
  id: string;
  prefix: string;
  revoked: boolean;
  created_at: string | null;
  last_used_at: string | null;
}

export interface CreatedApiKey {
  id: string;
  api_key: string;
  prefix: string;
  warning: string;
}

export interface Member {
  id: string;
  user_id: string;
  email: string | null;
  name: string | null;
  role: string;
}

export interface AuditEvent {
  id: string;
  actor_id: string;
  operation: string;
  target: string;
  decision: string;
  request_id: string;
  created_at: string | null;
}
