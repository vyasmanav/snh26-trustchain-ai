export type DecisionType = 'APPROVE' | 'REJECT' | 'REVIEW';
export type ActualOutcomeType = 'REPAID' | 'DEFAULTED';
export type RiskTierType = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
export type AuditVerdictType = 'SOUND' | 'CAUTION' | 'FLAGGED_FOR_REVIEW';

export interface CaseSummary {
  case_id: string;
  applicant_name: string;
  loan_amount: number;
  is_custom?: boolean;
  latest_trace_id: string | null;
  latest_decision: DecisionType | null;
  latest_confidence: number | null;
  latest_risk_tier?: RiskTierType | null;
  latest_audit_verdict?: AuditVerdictType | null;
  latest_outcome?: ActualOutcomeType | null;
}

export interface Claim {
  field: string;
  value: unknown;
}

export interface EvidenceItem {
  id: string;
  type: string;
  source: string;
  source_reliability: number;
  raw_reliability?: number;
  learned_reliability?: number;
  timestamp: string;
  content: string;
  claims: Claim[];
}

export interface ReasoningStep {
  step: number;
  claim: string;
  cites: string[];
}

export interface Conflict {
  between: string[];
  field: string;
  detail: string;
  severity?: 'LOW' | 'MEDIUM' | 'HIGH' | null;
}

export interface PolicyCheck {
  rule: string;
  passed: boolean;
  detail?: string;
  margin?: number | null;
}

export interface ConfidenceBreakdown {
  evidence_coverage: number;
  source_trust_score: number;
  conflict_penalty: number;
  missing_info_penalty: number;
  policy_margin_score: number;
  epistemic_uncertainty: number;
  aleatoric_uncertainty: number;
  calibration_multiplier: number;
  raw_score: number;
  calibrated_score: number;
}

export interface SelfAuditReport {
  audit_verdict: AuditVerdictType;
  audit_risk_score: number;
  citation_integrity: string;
  devils_advocate: string;
  ignored_evidence: string[];
  reliability_inversions: string[];
  guardrail_triggered: boolean;
  guardrail_reason: string | null;
  findings: string[];
}

export interface ProvenanceRecord {
  evidence_id: string;
  source: string;
  origin_type: string;
  verification_status: 'VERIFIED' | 'PARTIAL' | 'UNVERIFIED';
  raw_reliability: number;
  learned_reliability: number;
  reliability_delta: number;
  used_in_reasoning: boolean;
}

export interface Trace {
  trace_id: string;
  prev_hash: string;
  decision: DecisionType;
  initial_decision?: DecisionType | null;
  confidence: number;
  predicted_outcome?: 'REPAID' | 'DEFAULTED' | 'UNCERTAIN' | null;
  default_probability?: number | null;
  risk_tier?: RiskTierType | null;
  evidence_used: string[];
  reasoning_steps: ReasoningStep[];
  conflicts: Conflict[];
  missing_info: string[];
  policy_checks: PolicyCheck[];
  confidence_breakdown?: ConfidenceBreakdown | null;
  self_audit?: SelfAuditReport | null;
  provenance?: ProvenanceRecord[];
  evidence_merkle_root?: string | null;
  hash: string;
  llm_model?: string | null;
  created_at?: string | null;
}

export interface Outcome {
  trace_id: string;
  actual: ActualOutcomeType;
  error_attribution: string[];
  recalled_count?: number;
  recalled_trace_ids?: string[];
}

export interface ClaimObservation {
  evidence_id: string;
  source: string;
  value: unknown;
  learned_reliability: number;
}

export interface ClaimMatrixRow {
  field: string;
  authoritative_value: unknown;
  authoritative_source: string | null;
  authoritative_evidence_id: string | null;
  has_conflict: boolean;
  observations: ClaimObservation[];
}

export interface TraceDetail {
  trace: Trace;
  case_id: string | null;
  applicant_name?: string | null;
  loan_amount?: number | null;
  evidence: EvidenceItem[];
  claim_matrix?: ClaimMatrixRow[];
  outcome: Outcome | null;
}

export interface DemoRunItem {
  case_id: string;
  decision: DecisionType;
  confidence: number;
  correct: boolean | null;
  risk_tier?: RiskTierType | null;
  audit_verdict?: AuditVerdictType | null;
}

export interface ResetResponse {
  seeded: boolean;
  cases: number;
  evidence: number;
}

export interface CalibrationEntry {
  trace_id: string;
  confidence: number;
  correct: boolean | null;
}

export interface ReliabilityPoint {
  reliability: number;
  delta: number;
  reason: string;
  trace_id: string | null;
  timestamp: string;
}

export type ReliabilityHistory = Record<string, ReliabilityPoint[]>;

export interface ChainStatus {
  valid: boolean;
  count: number;
  broken_at: string | null;
  broken_reason?: string | null;
  expected_hash?: string | null;
  actual_hash?: string | null;
}

export interface SliceMetrics {
  count: number;
  accuracy: number | null;
  brier: number | null;
  ece?: number | null;
}

export interface CalibrationBin {
  bin_key: string;
  min_conf: number;
  max_conf: number;
  sample_count: number;
  multiplier: number;
}

export interface LearningMetrics {
  total_scored: number;
  calibration_factor?: number;
  calibration_bins?: CalibrationBin[];
  overall?: SliceMetrics;
  first_half: SliceMetrics;
  second_half: SliceMetrics;
}

export interface RecallAlert {
  trigger_trace_id: string | null;
  flagged_sources: string[];
  affected_count: number;
  critical_count: number;
  recalled_trace_ids: string[];
  created_at: string;
}

export interface TamperResponse {
  trace_id: string;
  original_decision: DecisionType;
  tampered_decision: DecisionType;
}

export interface RepairResponse {
  repaired: number;
}

export interface LearningEvent {
  timestamp: string;
  trace_id: string;
  source: string;
  old: number;
  new: number;
  reason: string;
}

export type PolicyProfileType = 'standard' | 'conservative' | 'growth';

export interface CounterfactualRequest {
  resolve_conflicts?: boolean;
  drop_unreliable_sources?: boolean;
  supply_missing_info?: boolean;
  policy_profile?: PolicyProfileType;
  monthly_income?: number;
  emi?: number;
  credit_score?: number;
  employment_years?: number;
  loan_amount?: number;
}

export interface CounterfactualResult {
  trace_id: string;
  baseline_decision: DecisionType;
  simulated_decision: DecisionType;
  decision_changed: boolean;
  baseline_confidence: number;
  simulated_confidence: number;
  confidence_delta: number;
  simulated_predicted_outcome: 'REPAID' | 'DEFAULTED' | 'UNCERTAIN';
  simulated_default_probability: number;
  simulated_risk_tier: RiskTierType;
  flipped_policies: string[];
  simulated_policy_checks: PolicyCheck[];
  simulated_conflicts: Conflict[];
  simulated_breakdown: ConfidenceBreakdown;
  summary: string;
}

export interface CasePreset {
  preset_id: string;
  title: string;
  description: string;
  applicant_name: string;
  loan_amount: number;
  evidence: {
    id: string;
    type: string;
    source: string;
    source_reliability: number;
    content: string;
    claims: Claim[];
  }[];
}

export interface CreateCasePayload {
  applicant_name: string;
  loan_amount: number;
  auto_decide: boolean;
  evidence: {
    id?: string;
    type: string;
    source: string;
    source_reliability?: number;
    content: string;
    claims: Claim[];
  }[];
}

export interface CreateCaseResponse {
  case: {
    case_id: string;
    applicant_name: string;
    loan_amount: number;
    evidence: EvidenceItem[];
  };
  trace: Trace | null;
}

export interface SourcesSummaryItem {
  source: string;
  baseline_reliability: number;
  current_reliability: number;
  delta: number;
  updates: number;
}

export interface LearningReplayItem {
  case_id: string;
  trace_id: string;
  decision: DecisionType;
  actual: ActualOutcomeType;
  correct: boolean;
  original_confidence: number;
  replayed_confidence: number;
  confidence_shift: number;
  error_attribution: string[];
}

export interface LearningReplayResponse {
  calibration_factor: number;
  count: number;
  before: SliceMetrics;
  after: SliceMetrics;
  items: LearningReplayItem[];
}

export interface AuditExportResponse {
  exported_at: string;
  chain_status: ChainStatus;
  audit_bundle: TraceDetail;
  markdown_brief: string;
}

export interface StressTestRequest {
  max_dti_pct: number;
  min_credit_score: number;
  min_employment_years: number;
  max_lti: number;
}

export interface StressTestItem {
  case_id: string;
  applicant_name: string;
  loan_amount: number;
  baseline_decision: DecisionType | null;
  stressed_decision: DecisionType;
  changed: boolean;
  dti_pct: number | null;
  credit_score: number | null;
  employment_years: number | null;
  lti_ratio: number | null;
  conflicts_count: number;
  actual_outcome: ActualOutcomeType | null;
  baseline_confidence: number | null;
}

export interface StressTestResponse {
  thresholds: StressTestRequest;
  total_cases: number;
  flipped_count: number;
  defaults_caught: number;
  total_defaults: number;
  decision_counts: Record<DecisionType, number>;
  items: StressTestItem[];
}

export interface CourtroomAdvocate {
  agent: string;
  stance: string;
  opening_argument: string;
  key_exhibits: string[];
  rebuttals: string[];
}

export interface CourtroomJudge {
  agent: string;
  ruling: 'UPHOLD' | 'REMAND_FOR_REVIEW' | 'OVERTURN_TO_REVIEW';
  burden_of_proof_score: number;
  cross_examination_questions: string[];
  required_evidence: string[];
  final_opinion: string;
}

export interface CourtroomResponse {
  trace_id: string;
  case_id: string;
  applicant_name: string;
  decision: DecisionType;
  confidence: number;
  mode: string;
  prosecutor: CourtroomAdvocate;
  defense: CourtroomAdvocate;
  investigator: CourtroomJudge;
}

export interface TippingPointItem {
  label: string;
  request: CounterfactualRequest;
  simulated_decision: DecisionType;
  decision_changed: boolean;
  simulated_confidence: number;
  confidence_delta: number;
  summary: string;
}

export interface TippingPointsResponse {
  trace_id: string;
  baseline_decision: DecisionType;
  baseline_confidence: number;
  tipping_points: TippingPointItem[];
}

export interface RecallScanRequest {
  faulty_source?: string | null;
  faulty_evidence_id?: string | null;
  reliability_threshold?: number;
}

export interface RecalledTraceItem {
  trace_id: string;
  case_id: string;
  applicant_name: string;
  original_decision: DecisionType;
  original_confidence: number;
  quarantined_decision: DecisionType;
  quarantined_confidence: number;
  decision_changed: boolean;
  confidence_shift: number;
  used_in_reasoning: boolean;
  affected_evidence: {
    id: string;
    source: string;
    learned_reliability: number;
  }[];
  severity: 'CRITICAL' | 'HIGH' | 'MODERATE';
  recommended_action: string;
}

export interface RecallScanResponse {
  flagged_sources: string[];
  faulty_evidence_id: string | null;
  reliability_threshold: number;
  total_traces_scanned: number;
  affected_count: number;
  critical_count: number;
  recalled_traces: RecalledTraceItem[];
}

export interface TimeMachineSnapshot {
  version: number;
  seq: number;
  trace_id: string;
  decision: DecisionType;
  confidence: number;
  risk_tier: RiskTierType | null;
  predicted_outcome: string | null;
  actual_outcome: ActualOutcomeType | null;
  audit_verdict: AuditVerdictType | null;
  audit_risk_score: number | null;
  created_at: string | null;
  llm_model: string | null;
  confidence_breakdown: ConfidenceBreakdown | null;
}

export interface TimeMachineResponse {
  case_id: string;
  applicant_name: string;
  loan_amount: number;
  snapshot_count: number;
  snapshots: TimeMachineSnapshot[];
  era_comparison: {
    baseline_confidence: number;
    learned_confidence: number;
    confidence_delta: number;
    current_calibration_factor: number;
    baseline_breakdown: ConfidenceBreakdown;
    learned_breakdown: ConfidenceBreakdown;
    source_weight_shifts: {
      source: string;
      baseline_reliability: number;
      learned_reliability: number;
      delta: number;
    }[];
  };
}

const BASE_URL = 'http://localhost:8000';

type RetryNotifier = (msg: string) => void;
let retryNotifier: RetryNotifier | null = null;

export function setApiRetryNotifier(fn: RetryNotifier | null): void {
  retryNotifier = fn;
}

async function request<T>(path: string, init?: RequestInit, retries = 3): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, init);
  if (res.status === 429 && retries > 0) {
    retryNotifier?.('Gemini rate limit hit, retrying...');
    await new Promise((resolve) => setTimeout(resolve, 5000));
    return request<T>(path, init, retries - 1);
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      msg = data?.detail || data?.error || msg;
    } catch {
      // ignore non-JSON error body
    }
    if (res.status === 429 || msg.includes('429') || msg.includes('Too Many Requests')) {
      msg = 'Gemini rate limit hit, retrying...';
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getCases(): Promise<CaseSummary[]> {
    return request<CaseSummary[]>('/cases');
  },

  getPresets(): Promise<CasePreset[]> {
    return request<CasePreset[]>('/cases/presets');
  },

  createCase(payload: CreateCasePayload): Promise<CreateCaseResponse> {
    return request<CreateCaseResponse>('/cases', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },

  extractClaims(text: string): Promise<{ claims: Claim[] }> {
    return request<{ claims: Claim[] }>('/cases/extract-claims', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
  },

  uploadDocument(
    file: File
  ): Promise<{ filename: string; extracted_text: string; claims: Claim[] }> {
    const form = new FormData();
    form.append('file', file);
    return request<{ filename: string; extracted_text: string; claims: Claim[] }>(
      '/cases/upload-document',
      {
        method: 'POST',
        body: form,
      }
    );
  },

  decideCase(caseId: string, policyProfile: PolicyProfileType = 'standard'): Promise<Trace> {
    return request<Trace>('/decide', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ case_id: caseId, policy_profile: policyProfile }),
    });
  },

  runDemo(): Promise<DemoRunItem[]> {
    return request<DemoRunItem[]>('/demo/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
  },

  resetDemo(): Promise<ResetResponse> {
    return request<ResetResponse>('/demo/reset', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
  },

  getTraces(): Promise<Trace[]> {
    return request<Trace[]>('/traces');
  },

  getTraceDetail(traceId: string): Promise<TraceDetail> {
    return request<TraceDetail>(`/traces/${traceId}/detail`);
  },

  runCounterfactual(
    traceId: string,
    payload: CounterfactualRequest
  ): Promise<CounterfactualResult> {
    return request<CounterfactualResult>(`/traces/${traceId}/counterfactual`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },

  exportTraceAudit(traceId: string): Promise<AuditExportResponse> {
    return request<AuditExportResponse>(`/traces/${traceId}/export`);
  },

  submitOutcome(traceId: string, actual: ActualOutcomeType): Promise<Outcome> {
    return request<Outcome>('/outcome', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ trace_id: traceId, actual }),
    });
  },

  getCalibration(): Promise<CalibrationEntry[]> {
    return request<CalibrationEntry[]>('/calibration');
  },

  getReliability(): Promise<ReliabilityHistory> {
    return request<ReliabilityHistory>('/reliability');
  },

  getSourcesSummary(): Promise<SourcesSummaryItem[]> {
    return request<SourcesSummaryItem[]>('/sources');
  },

  verifyChain(): Promise<ChainStatus> {
    return request<ChainStatus>('/verify-chain');
  },

  getMetrics(): Promise<LearningMetrics> {
    return request<LearningMetrics>('/metrics');
  },

  getLearningReplay(): Promise<LearningReplayResponse> {
    return request<LearningReplayResponse>('/learning/replay');
  },

  tamperTrace(traceId: string): Promise<TamperResponse> {
    return request<TamperResponse>(`/demo/tamper/${traceId}`, {
      method: 'POST',
    });
  },

  repairDemo(): Promise<RepairResponse> {
    return request<RepairResponse>('/demo/repair', {
      method: 'POST',
    });
  },

  getLearningEvents(): Promise<LearningEvent[]> {
    return request<LearningEvent[]>('/learning-events');
  },

  runStressTest(payload: StressTestRequest): Promise<StressTestResponse> {
    return request<StressTestResponse>('/analytics/stress-test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },

  getSavedCourtroom(traceId: string): Promise<CourtroomResponse | null> {
    return request<CourtroomResponse | null>(`/traces/${traceId}/courtroom`);
  },

  runCourtroom(traceId: string, refresh = false): Promise<CourtroomResponse> {
    return request<CourtroomResponse>(
      `/traces/${traceId}/courtroom${refresh ? '?refresh=true' : ''}`,
      {
        method: 'POST',
      }
    );
  },

  getLatestRecall(): Promise<RecallAlert | null> {
    return request<RecallAlert | null>('/recall/latest');
  },

  getTippingPoints(traceId: string): Promise<TippingPointsResponse> {
    return request<TippingPointsResponse>(`/traces/${traceId}/tipping-points`);
  },

  runRecallScan(payload: RecallScanRequest): Promise<RecallScanResponse> {
    return request<RecallScanResponse>('/recall/scan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },

  getTimeMachine(caseId: string): Promise<TimeMachineResponse> {
    return request<TimeMachineResponse>(`/time-machine/${caseId}`);
  },
};
