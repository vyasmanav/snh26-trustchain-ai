import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  api,
  type CaseSummary,
  type RecallScanResponse,
  type StressTestRequest,
  type StressTestResponse,
  type TimeMachineResponse,
  type TraceDetail,
} from '../api';
import { useToast } from '../components/ToastContext';

function decisionBadge(decision: string | null): string {
  if (decision === 'APPROVE') return 'badge badge-approve';
  if (decision === 'REJECT') return 'badge badge-reject';
  if (decision === 'REVIEW') return 'badge badge-review';
  return 'badge';
}

function severityPill(severity: string): string {
  if (severity === 'CRITICAL') return 'pill pill-fail';
  if (severity === 'HIGH') return 'pill pill-warn';
  return 'pill';
}

export default function AnalyticsPage() {
  const { showToast } = useToast();
  const [cases, setCases] = useState<CaseSummary[]>([]);

  // Decision Time Machine state
  const [tmCaseId, setTmCaseId] = useState('CASE-005');
  const [timeMachine, setTimeMachine] = useState<TimeMachineResponse | null>(null);
  const [tmLoading, setTmLoading] = useState(false);

  // Decision Recall Engine state
  const [recallSource, setRecallSource] = useState('applicant_stated');
  const [recallEvidenceId, setRecallEvidenceId] = useState('');
  const [recallResult, setRecallResult] = useState<RecallScanResponse | null>(null);
  const [recallLoading, setRecallLoading] = useState(false);

  // Stress Test state
  const [thresholds, setThresholds] = useState<StressTestRequest>({
    max_dti_pct: 40,
    min_credit_score: 650,
    min_employment_years: 1,
    max_lti: 5,
  });
  const [stress, setStress] = useState<StressTestResponse | null>(null);
  const [stressLoading, setStressLoading] = useState(false);

  // Side-by-Side Compare state
  const [leftTraceId, setLeftTraceId] = useState('');
  const [rightTraceId, setRightTraceId] = useState('');
  const [leftDetail, setLeftDetail] = useState<TraceDetail | null>(null);
  const [rightDetail, setRightDetail] = useState<TraceDetail | null>(null);

  const loadTimeMachine = useCallback((caseId: string) => {
    if (!caseId) return;
    setTmLoading(true);
    api
      .getTimeMachine(caseId)
      .then((res) => {
        setTimeMachine(res);
        setTmLoading(false);
      })
      .catch(() => setTmLoading(false));
  }, []);

  const handleRunRecall = useCallback(
    (sourceOverride?: string, evOverride?: string) => {
      const src = sourceOverride !== undefined ? sourceOverride : recallSource;
      const evId = evOverride !== undefined ? evOverride : recallEvidenceId;
      setRecallLoading(true);
      api
        .runRecallScan({
          faulty_source: src.trim() || null,
          faulty_evidence_id: evId.trim() || null,
          reliability_threshold: 0.6,
        })
        .then((res) => {
          setRecallResult(res);
          setRecallLoading(false);
        })
        .catch((err: unknown) => {
          setRecallLoading(false);
          showToast(err instanceof Error ? err.message : 'Recall scan failed.', 'error');
        });
    },
    [recallSource, recallEvidenceId, showToast]
  );

  useEffect(() => {
    api
      .getCases()
      .then((rows) => {
        setCases(rows);
        const decided = rows.filter((r) => r.latest_trace_id);
        if (decided.length >= 2) {
          setLeftTraceId(decided[1]?.latest_trace_id ?? decided[0]?.latest_trace_id ?? '');
          setRightTraceId(decided[4]?.latest_trace_id ?? decided[1]?.latest_trace_id ?? '');
        } else if (decided.length === 1) {
          setLeftTraceId(decided[0].latest_trace_id ?? '');
        }
        if (rows.length > 0) {
          const defaultCase = rows.find((r) => r.case_id === 'CASE-005')?.case_id ?? rows[0].case_id;
          setTmCaseId(defaultCase);
          loadTimeMachine(defaultCase);
        }
      })
      .catch(() => {});

    handleRunRecall('applicant_stated', '');

    setStressLoading(true);
    api
      .runStressTest({
        max_dti_pct: 40,
        min_credit_score: 650,
        min_employment_years: 1,
        max_lti: 5,
      })
      .then((res) => {
        setStress(res);
        setStressLoading(false);
      })
      .catch(() => {
        setStressLoading(false);
      });
  }, [loadTimeMachine, handleRunRecall]);

  useEffect(() => {
    if (!leftTraceId) {
      setLeftDetail(null);
      return;
    }
    api.getTraceDetail(leftTraceId).then(setLeftDetail).catch(() => setLeftDetail(null));
  }, [leftTraceId]);

  useEffect(() => {
    if (!rightTraceId) {
      setRightDetail(null);
      return;
    }
    api.getTraceDetail(rightTraceId).then(setRightDetail).catch(() => setRightDetail(null));
  }, [rightTraceId]);

  const handleCreateSnapshot = () => {
    if (!tmCaseId) return;
    setTmLoading(true);
    api
      .decideCase(tmCaseId)
      .then((newTrace) => {
        showToast(
          `Snapshot added for ${tmCaseId}: ${newTrace.decision} (${Math.round(newTrace.confidence * 100)}%)`,
          'success'
        );
        loadTimeMachine(tmCaseId);
        window.dispatchEvent(new Event('trustchain:refresh'));
      })
      .catch((err: unknown) => {
        setTmLoading(false);
        showToast(err instanceof Error ? err.message : 'Failed to create snapshot.', 'error');
      });
  };

  const handleRunStress = (next?: StressTestRequest) => {
    const req = next ?? thresholds;
    setStressLoading(true);
    api
      .runStressTest(req)
      .then((res) => {
        setStress(res);
        setStressLoading(false);
      })
      .catch((err: unknown) => {
        setStressLoading(false);
        showToast(err instanceof Error ? err.message : 'Stress test failed.', 'error');
      });
  };

  const applyQuickPreset = (mode: 'conservative' | 'standard' | 'growth') => {
    const next: StressTestRequest =
      mode === 'conservative'
        ? { max_dti_pct: 35, min_credit_score: 700, min_employment_years: 2, max_lti: 4 }
        : mode === 'growth'
          ? { max_dti_pct: 45, min_credit_score: 620, min_employment_years: 0.5, max_lti: 6 }
          : { max_dti_pct: 40, min_credit_score: 650, min_employment_years: 1, max_lti: 5 };
    setThresholds(next);
    handleRunStress(next);
  };

  const decidedCases = cases.filter((c) => c.latest_trace_id);

  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
      <section className="page-header">
        <div>
          <h1 className="hero-title">Decision Time Machine &amp; Recall Engine</h1>
          <p className="hero-tagline">
            Replay historical decisions across trust eras, recall faulty-evidence decisions, and stress-test underwriting policies.
          </p>
        </div>
      </section>

      {/* 1. Decision Recall Engine */}
      <section className="card section-gap">
        <div className="chart-head">
          <div>
            <h2>Decision Recall Engine (Faulty Evidence Blast Radius)</h2>
            <span className="meta">
              Automatically identify and quarantine past decisions affected by compromised or degraded sources
            </span>
          </div>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => handleRunRecall()}
            disabled={recallLoading}
          >
            {recallLoading ? 'Scanning Traces...' : 'Scan Affected Decisions'}
          </button>
        </div>

        <div className="form-row-3" style={{ marginBottom: 14 }}>
          <label className="field-label">
            <span>Target Faulty Source</span>
            <select
              className="input"
              value={recallSource}
              onChange={(e) => setRecallSource(e.target.value)}
            >
              <option value="">Auto-detect degraded sources (&lt;60% trust)</option>
              <option value="applicant_stated">applicant_stated (Self-Attested)</option>
              <option value="salary_slip">salary_slip (Payroll Document)</option>
              <option value="bank">bank (Bank Feed)</option>
              <option value="credit_bureau">credit_bureau (Credit Bureau)</option>
              <option value="id_provider">id_provider (KYC Registry)</option>
            </select>
          </label>
          <label className="field-label">
            <span>Or Target Specific Evidence ID</span>
            <input
              type="text"
              className="input mono"
              placeholder="e.g., EV-005-1"
              value={recallEvidenceId}
              onChange={(e) => setRecallEvidenceId(e.target.value)}
            />
          </label>
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 8 }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setRecallSource('');
                setRecallEvidenceId('');
                handleRunRecall('', '');
              }}
            >
              Auto-Scan Degraded
            </button>
          </div>
        </div>

        {recallResult && (
          <>
            <div className="stats-grid">
              <div className="stat-tile inner-tile">
                <span className="stat-label">Traces Scanned</span>
                <span className="stat-value mono">{recallResult.total_traces_scanned}</span>
              </div>
              <div className="stat-tile inner-tile">
                <span className="stat-label">Affected Decisions</span>
                <span className="stat-value mono" style={{ color: 'var(--amber)' }}>
                  {recallResult.affected_count}
                </span>
              </div>
              <div className="stat-tile inner-tile">
                <span className="stat-label">Critical Recalls</span>
                <span className="stat-value mono stat-value-bad">{recallResult.critical_count}</span>
              </div>
            </div>

            {recallResult.recalled_traces.length === 0 ? (
              <p className="muted">No historical decisions matched the selected recall criteria.</p>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table>
                  <thead>
                    <tr>
                      <th>Severity</th>
                      <th>Case / Trace</th>
                      <th>Original</th>
                      <th>If Quarantined</th>
                      <th>Faulty Evidence</th>
                      <th>Recommended Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recallResult.recalled_traces.map((item) => (
                      <tr key={item.trace_id}>
                        <td>
                          <span className={severityPill(item.severity)}>{item.severity}</span>
                        </td>
                        <td>
                          <div className="mono">{item.case_id} · {item.applicant_name}</div>
                          <Link to={`/trace/${item.trace_id}`} className="mono ev-id" style={{ fontSize: 12 }}>
                            {item.trace_id}
                          </Link>
                        </td>
                        <td className="mono">
                          <span className={decisionBadge(item.original_decision)}>
                            {item.original_decision}
                          </span>{' '}
                          ({Math.round(item.original_confidence * 100)}%)
                        </td>
                        <td className="mono">
                          <span className={decisionBadge(item.quarantined_decision)}>
                            {item.quarantined_decision}
                          </span>{' '}
                          ({Math.round(item.quarantined_confidence * 100)}%)
                        </td>
                        <td className="mono" style={{ fontSize: 12 }}>
                          {item.affected_evidence
                            .map((ev) => `${ev.id} (${ev.source} ${Math.round(ev.learned_reliability * 100)}%)`)
                            .join(', ')}
                        </td>
                        <td className="mono" style={{ fontSize: 12 }}>
                          <span className="tag tag-warn">{item.recommended_action}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>

      {/* 2. Decision Time Machine */}
      <section className="card section-gap">
        <div className="chart-head">
          <div>
            <h2>Decision Time Machine (Replay &amp; Historical Snapshots)</h2>
            <span className="meta">
              Compare how a case evaluates under Untrained Baseline (t=0) vs Learned Trust Engine (t=now)
            </span>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <select
              aria-label="Select Time Machine Case"
              className="input"
              style={{ width: 'auto' }}
              value={tmCaseId}
              onChange={(e) => {
                setTmCaseId(e.target.value);
                loadTimeMachine(e.target.value);
              }}
            >
              {cases.map((c) => (
                <option key={c.case_id} value={c.case_id}>
                  {c.case_id} — {c.applicant_name}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleCreateSnapshot}
              disabled={tmLoading}
            >
              {tmLoading ? 'Replaying...' : 'Re-Decide Snapshot Now'}
            </button>
          </div>
        </div>

        {timeMachine && (
          <>
            <div className="compare-grid" style={{ marginBottom: 16 }}>
              <div className="compare-card">
                <div className="stat-label">Era t=0 · Untrained Initial Weights</div>
                <div className="stat-value mono" style={{ marginTop: 6 }}>
                  {(timeMachine.era_comparison.baseline_confidence * 100).toFixed(1)}%
                </div>
                <div className="meta mono" style={{ marginTop: 6 }}>
                  Calibration ×1.000 · Epistemic {(timeMachine.era_comparison.baseline_breakdown.epistemic_uncertainty * 100).toFixed(1)}%
                </div>
              </div>
              <div className="compare-card">
                <div className="stat-label">Era t=Now · Learned Trust Engine</div>
                <div className="stat-value mono" style={{ marginTop: 6 }}>
                  {(timeMachine.era_comparison.learned_confidence * 100).toFixed(1)}%{' '}
                  <span
                    style={{ fontSize: 14 }}
                    className={
                      timeMachine.era_comparison.confidence_delta >= 0
                        ? 'stat-value-ok'
                        : 'stat-value-bad'
                    }
                  >
                    ({timeMachine.era_comparison.confidence_delta >= 0 ? '+' : ''}
                    {(timeMachine.era_comparison.confidence_delta * 100).toFixed(1)}%)
                  </span>
                </div>
                <div className="meta mono" style={{ marginTop: 6 }}>
                  Calibration ×{timeMachine.era_comparison.current_calibration_factor.toFixed(3)} · Epistemic {(timeMachine.era_comparison.learned_breakdown.epistemic_uncertainty * 100).toFixed(1)}%
                </div>
              </div>
            </div>

            {timeMachine.snapshots.length > 0 && (
              <div className="timeline-strip">
                {timeMachine.snapshots.map((snap) => (
                  <Link
                    key={snap.trace_id}
                    to={`/trace/${snap.trace_id}`}
                    className="timeline-snapshot-card"
                  >
                    <div className="mono" style={{ fontSize: 11, color: 'var(--muted)' }}>
                      v{snap.version} · {snap.trace_id}
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 4 }}>
                      <span className={decisionBadge(snap.decision)}>{snap.decision}</span>
                      <strong className="mono">{(snap.confidence * 100).toFixed(1)}%</strong>
                    </div>
                    <div className="mono" style={{ fontSize: 11, color: 'var(--muted)', marginTop: 6 }}>
                      Audit: {snap.audit_verdict ?? '—'} · Outcome: {snap.actual_outcome ?? 'Pending'}
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </>
        )}
      </section>

      {/* 3. Side-by-Side Trace Comparison */}
      <section className="card section-gap">
        <div className="chart-head">
          <h2>Side-by-Side Audit Trace Comparison</h2>
          <span className="meta">Inspect why two cases diverged in confidence or verdict</span>
        </div>

        {decidedCases.length === 0 ? (
          <p className="muted">Run Demo or decide at least two cases on the Audit Queue to compare traces.</p>
        ) : (
          <>
            <div className="form-row-2" style={{ marginBottom: 16 }}>
              <label className="field-label">
                <span>Trace A</span>
                <select
                  className="input"
                  value={leftTraceId}
                  onChange={(e) => setLeftTraceId(e.target.value)}
                >
                  {decidedCases.map((c) => (
                    <option key={c.case_id} value={c.latest_trace_id ?? ''}>
                      {c.case_id} — {c.applicant_name} ({c.latest_decision})
                    </option>
                  ))}
                </select>
              </label>
              <label className="field-label">
                <span>Trace B</span>
                <select
                  className="input"
                  value={rightTraceId}
                  onChange={(e) => setRightTraceId(e.target.value)}
                >
                  {decidedCases.map((c) => (
                    <option key={c.case_id} value={c.latest_trace_id ?? ''}>
                      {c.case_id} — {c.applicant_name} ({c.latest_decision})
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {leftDetail && rightDetail && (
              <div className="compare-grid">
                {[leftDetail, rightDetail].map((d, idx) => (
                  <div key={`${d.trace.trace_id}-${idx}`} className="compare-card">
                    <div className="compare-head">
                      <div>
                        <div className="mono ev-id">{d.case_id} · {d.trace.trace_id}</div>
                        <div className="applicant" style={{ fontSize: 16 }}>{d.applicant_name}</div>
                      </div>
                      <span className={decisionBadge(d.trace.decision)}>{d.trace.decision}</span>
                    </div>

                    <div className="compare-metrics mono">
                      <div><span>Confidence:</span><strong>{(d.trace.confidence * 100).toFixed(1)}%</strong></div>
                      <div><span>Risk Tier:</span><strong>{d.trace.risk_tier ?? '—'}</strong></div>
                      <div>
                        <span>Epistemic Unc:</span>
                        <strong>
                          {d.trace.confidence_breakdown
                            ? `${(d.trace.confidence_breakdown.epistemic_uncertainty * 100).toFixed(1)}%`
                            : '—'}
                        </strong>
                      </div>
                      <div>
                        <span>Aleatoric Unc:</span>
                        <strong>
                          {d.trace.confidence_breakdown
                            ? `${(d.trace.confidence_breakdown.aleatoric_uncertainty * 100).toFixed(1)}%`
                            : '—'}
                        </strong>
                      </div>
                      <div><span>Conflicts:</span><strong>{d.trace.conflicts.length}</strong></div>
                      <div>
                        <span>Self-Audit:</span>
                        <strong>
                          {d.trace.self_audit
                            ? `${d.trace.self_audit.audit_verdict} (${d.trace.self_audit.audit_risk_score})`
                            : '—'}
                        </strong>
                      </div>
                      <div>
                        <span>Actual Outcome:</span>
                        <strong>{d.outcome?.actual ?? 'Pending'}</strong>
                      </div>
                    </div>

                    {d.trace.self_audit && (
                      <div className="devils-advocate-box">
                        <span className="stat-label">Counter-Case</span>
                        <p style={{ margin: '4px 0 0' }}>{d.trace.self_audit.devils_advocate}</p>
                      </div>
                    )}

                    <div style={{ marginTop: 12 }}>
                      <Link to={`/trace/${d.trace.trace_id}`} className="btn btn-sm">
                        Open Full Trace &rarr;
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </section>

      {/* 4. Portfolio Policy Stress Test */}
      <section className="card section-gap">
        <div className="chart-head">
          <div>
            <h2>Portfolio Policy Stress-Test Simulator</h2>
            <span className="meta">Re-evaluate all cases under stricter or looser underwriting thresholds</span>
          </div>
          <div className="actions">
            <button type="button" className="btn btn-sm" onClick={() => applyQuickPreset('conservative')}>
              Conservative
            </button>
            <button type="button" className="btn btn-sm" onClick={() => applyQuickPreset('standard')}>
              Standard
            </button>
            <button type="button" className="btn btn-sm" onClick={() => applyQuickPreset('growth')}>
              Growth
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => handleRunStress()}
              disabled={stressLoading}
            >
              {stressLoading ? 'Evaluating...' : 'Run Stress Test'}
            </button>
          </div>
        </div>

        <div className="stress-controls-grid">
          <label className="field-label">
            <span>Max DTI Ratio: <strong className="mono">{thresholds.max_dti_pct}%</strong></span>
            <input
              type="range"
              min={20}
              max={60}
              step={1}
              value={thresholds.max_dti_pct}
              onChange={(e) =>
                setThresholds((p) => ({ ...p, max_dti_pct: Number(e.target.value) }))
              }
            />
          </label>
          <label className="field-label">
            <span>Min Credit Score: <strong className="mono">{thresholds.min_credit_score}</strong></span>
            <input
              type="range"
              min={520}
              max={800}
              step={10}
              value={thresholds.min_credit_score}
              onChange={(e) =>
                setThresholds((p) => ({ ...p, min_credit_score: Number(e.target.value) }))
              }
            />
          </label>
          <label className="field-label">
            <span>Min Tenure: <strong className="mono">{thresholds.min_employment_years} yr(s)</strong></span>
            <input
              type="range"
              min={0}
              max={5}
              step={0.5}
              value={thresholds.min_employment_years}
              onChange={(e) =>
                setThresholds((p) => ({ ...p, min_employment_years: Number(e.target.value) }))
              }
            />
          </label>
          <label className="field-label">
            <span>Max Loan-to-Income: <strong className="mono">{thresholds.max_lti}x</strong></span>
            <input
              type="range"
              min={1}
              max={10}
              step={0.5}
              value={thresholds.max_lti}
              onChange={(e) =>
                setThresholds((p) => ({ ...p, max_lti: Number(e.target.value) }))
              }
            />
          </label>
        </div>

        {stress && (
          <>
            <div className="stats-grid" style={{ marginTop: 16 }}>
              <div className="stat-tile inner-tile">
                <span className="stat-label">Decisions Flipped</span>
                <span className="stat-value mono">{stress.flipped_count} / {stress.total_cases}</span>
              </div>
              <div className="stat-tile inner-tile">
                <span className="stat-label">Approve / Review / Reject</span>
                <span className="stat-value mono" style={{ fontSize: 18 }}>
                  {stress.decision_counts.APPROVE} / {stress.decision_counts.REVIEW} / {stress.decision_counts.REJECT}
                </span>
              </div>
              <div className="stat-tile inner-tile">
                <span className="stat-label">Default Risk Flagged</span>
                <span className="stat-value mono stat-value-ok">
                  {stress.defaults_caught} / {stress.total_defaults}
                </span>
              </div>
            </div>

            <div style={{ overflowX: 'auto', marginTop: 12 }}>
              <table>
                <thead>
                  <tr>
                    <th>Case</th>
                    <th>Applicant</th>
                    <th>DTI</th>
                    <th>Score</th>
                    <th>LTI</th>
                    <th>Baseline</th>
                    <th>Stressed</th>
                    <th>Outcome</th>
                  </tr>
                </thead>
                <tbody>
                  {stress.items.map((item) => (
                    <tr key={item.case_id} className={item.changed ? 'row-highlighted' : ''}>
                      <td className="mono">{item.case_id}</td>
                      <td>{item.applicant_name}</td>
                      <td className="mono">{item.dti_pct !== null ? `${item.dti_pct}%` : '—'}</td>
                      <td className="mono">{item.credit_score ?? '—'}</td>
                      <td className="mono">{item.lti_ratio !== null ? `${item.lti_ratio}x` : '—'}</td>
                      <td>
                        {item.baseline_decision ? (
                          <span className={decisionBadge(item.baseline_decision)}>
                            {item.baseline_decision}
                          </span>
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                      <td>
                        <span className={decisionBadge(item.stressed_decision)}>
                          {item.stressed_decision}
                        </span>
                        {item.changed && (
                          <span className="tag tag-warn mono" style={{ marginLeft: 6 }}>
                            FLIPPED
                          </span>
                        )}
                      </td>
                      <td>
                        {item.actual_outcome ? (
                          <span className={item.actual_outcome === 'REPAID' ? 'pill pill-pass' : 'pill pill-fail'}>
                            {item.actual_outcome}
                          </span>
                        ) : (
                          <span className="muted">Pending</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </motion.div>
  );
}
