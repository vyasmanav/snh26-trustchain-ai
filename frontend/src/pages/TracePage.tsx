import { Suspense, lazy, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  type ActualOutcomeType,
  api,
  type CounterfactualRequest,
  type CounterfactualResult,
  type CourtroomResponse,
  type PolicyProfileType,
  type TippingPointItem,
  type TraceDetail,
} from '../api';
import { useToast } from '../components/ToastContext';

const EvidenceGraph3D = lazy(() => import('../components/EvidenceGraph3D'));

const staggerContainer = {
  hidden: { opacity: 0 },
  show: {
    opacity: 1,
    transition: { staggerChildren: 0.045 },
  },
};

const cardItem = {
  hidden: { opacity: 0, y: 10 },
  show: { opacity: 1, y: 0, transition: { duration: 0.2 } },
};

const RING_RADIUS = 29;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

function badgeClass(decision: string): string {
  if (decision === 'APPROVE') return 'badge badge-approve';
  if (decision === 'REJECT') return 'badge badge-reject';
  return 'badge badge-review';
}

function auditBadgeClass(verdict: string): string {
  if (verdict === 'SOUND') return 'pill pill-pass';
  if (verdict === 'CAUTION') return 'pill pill-warn';
  return 'pill pill-fail';
}

function riskBadgeClass(tier?: string | null): string {
  if (tier === 'LOW') return 'pill pill-pass';
  if (tier === 'MEDIUM') return 'pill pill-warn';
  if (tier === 'HIGH' || tier === 'CRITICAL') return 'pill pill-fail';
  return 'pill';
}

function downloadTextFile(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function TracePage() {
  const { id } = useParams<{ id: string }>();
  const { showToast } = useToast();

  const [detail, setDetail] = useState<TraceDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [submittingOutcome, setSubmittingOutcome] = useState(false);
  const [showRawJson, setShowRawJson] = useState(false);
  const [graphMode, setGraphMode] = useState<'3d' | '2d'>('3d');
  const [highlightedCites, setHighlightedCites] = useState<string[]>([]);
  const [verifiedMsg, setVerifiedMsg] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  // What-if Counterfactual Simulator state
  const [cfReq, setCfReq] = useState<CounterfactualRequest>({
    resolve_conflicts: false,
    drop_unreliable_sources: false,
    supply_missing_info: false,
    policy_profile: 'standard',
  });
  const [cfIncome, setCfIncome] = useState('');
  const [cfEmi, setCfEmi] = useState('');
  const [cfScore, setCfScore] = useState('');
  const [cfTenure, setCfTenure] = useState('');
  const [cfResult, setCfResult] = useState<CounterfactualResult | null>(null);
  const [cfLoading, setCfLoading] = useState(false);
  const [tippingPoints, setTippingPoints] = useState<TippingPointItem[]>([]);
  const [courtroom, setCourtroom] = useState<CourtroomResponse | null>(null);
  const [courtroomLoading, setCourtroomLoading] = useState(false);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    setLoading(true);
    setErrorMsg(null);
    setCfResult(null);
    setCourtroom(null);
    setTippingPoints([]);
    api
      .getTraceDetail(id)
      .then((data) => {
        setDetail(data);
        setLoading(false);
      })
      .catch((err: unknown) => {
        const msg = err instanceof Error ? err.message : 'Failed to load trace.';
        setErrorMsg(msg);
        showToast(msg, 'error');
        setLoading(false);
      });
    api
      .getTippingPoints(id)
      .then((res) => setTippingPoints(res.tipping_points))
      .catch(() => {});
    api
      .getSavedCourtroom(id)
      .then((saved) => {
        if (saved) setCourtroom(saved);
      })
      .catch(() => {});
  }, [id, showToast]);

  const handleRecordOutcome = (actual: ActualOutcomeType) => {
    if (!detail || submittingOutcome) return;
    setSubmittingOutcome(true);
    setErrorMsg(null);
    api
      .submitOutcome(detail.trace.trace_id, actual)
      .then((outcome) => {
        setDetail((prev) => (prev ? { ...prev, outcome } : prev));
        setSubmittingOutcome(false);
        if (outcome.recalled_count && outcome.recalled_count > 0) {
          showToast(
            `Outcome recorded (${actual}) — Auto-Recall flagged ${outcome.recalled_count} affected trace(s)!`,
            'info'
          );
        } else {
          showToast(`Outcome recorded: ${actual}`, 'success');
        }
      })
      .catch((err: unknown) => {
        const msg = err instanceof Error ? err.message : 'Failed to submit outcome.';
        setErrorMsg(msg);
        showToast(msg, 'error');
        setSubmittingOutcome(false);
      });
  };

  const handleRunCourtroom = () => {
    if (!detail || courtroomLoading) return;
    setCourtroomLoading(true);
    api
      .runCourtroom(detail.trace.trace_id, Boolean(courtroom))
      .then((res) => {
        setCourtroom(res);
        setCourtroomLoading(false);
      })
      .catch((err: unknown) => {
        setCourtroomLoading(false);
        showToast(
          err instanceof Error ? err.message : 'AI Courtroom failed to convene.',
          'error'
        );
      });
  };

  const handleApplyTippingPoint = (tp: TippingPointItem) => {
    if (!detail) return;
    setCfLoading(true);
    setCfReq(tp.request);
    if (tp.request.monthly_income !== undefined) setCfIncome(String(tp.request.monthly_income));
    if (tp.request.emi !== undefined) setCfEmi(String(tp.request.emi));
    if (tp.request.credit_score !== undefined) setCfScore(String(tp.request.credit_score));
    if (tp.request.employment_years !== undefined) setCfTenure(String(tp.request.employment_years));
    api
      .runCounterfactual(detail.trace.trace_id, tp.request)
      .then((res) => {
        setCfResult(res);
        setCfLoading(false);
      })
      .catch(() => {
        setCfLoading(false);
      });
  };

  const handleRunCounterfactual = () => {
    if (!detail) return;
    setCfLoading(true);
    const payload: CounterfactualRequest = { ...cfReq };
    if (cfIncome.trim() !== '' && Number.isFinite(Number(cfIncome))) {
      payload.monthly_income = Number(cfIncome);
    }
    if (cfEmi.trim() !== '' && Number.isFinite(Number(cfEmi))) {
      payload.emi = Number(cfEmi);
    }
    if (cfScore.trim() !== '' && Number.isFinite(Number(cfScore))) {
      payload.credit_score = Number(cfScore);
    }
    if (cfTenure.trim() !== '' && Number.isFinite(Number(cfTenure))) {
      payload.employment_years = Number(cfTenure);
    }

    api
      .runCounterfactual(detail.trace.trace_id, payload)
      .then((res) => {
        setCfResult(res);
        setCfLoading(false);
      })
      .catch((err: unknown) => {
        setCfLoading(false);
        showToast(
          err instanceof Error ? err.message : 'Counterfactual simulation failed.',
          'error'
        );
      });
  };

  const handleExport = (format: 'json' | 'md') => {
    if (!detail || exporting) return;
    setExporting(true);
    api
      .exportTraceAudit(detail.trace.trace_id)
      .then((pkg) => {
        setExporting(false);
        if (format === 'json') {
          downloadTextFile(
            `${detail.trace.trace_id}-audit.json`,
            JSON.stringify(pkg, null, 2),
            'application/json'
          );
        } else {
          downloadTextFile(
            `${detail.trace.trace_id}-audit-brief.md`,
            pkg.markdown_brief,
            'text/markdown'
          );
        }
        showToast(`Exported ${format.toUpperCase()} audit trail`, 'success');
      })
      .catch((err: unknown) => {
        setExporting(false);
        showToast(
          err instanceof Error ? err.message : 'Failed to export audit report.',
          'error'
        );
      });
  };

  const breakdown = detail?.trace.confidence_breakdown;
  const selfAudit = detail?.trace.self_audit;
  const provenance = detail?.trace.provenance ?? [];
  const claimMatrix = detail?.claim_matrix ?? [];

  const pipelineStages = detail
    ? [
        { label: '1. Evidence', status: `${detail.evidence.length} items` },
        {
          label: '2. Reasoning',
          status: `${detail.trace.reasoning_steps.length} steps`,
        },
        {
          label: '3. Uncertainty',
          status: breakdown
            ? `${Math.round(breakdown.epistemic_uncertainty * 100)}% epi`
            : `${Math.round((1 - detail.trace.confidence) * 100)}%`,
        },
        {
          label: '4. Conflicts',
          status:
            detail.trace.conflicts.length > 0
              ? `${detail.trace.conflicts.length} detected`
              : 'Clean',
        },
        {
          label: '5. Policy Rules',
          status: `${detail.trace.policy_checks.filter((p) => p.passed).length}/${detail.trace.policy_checks.length} pass`,
        },
        {
          label: '6. Self-Audit',
          status: selfAudit ? selfAudit.audit_verdict : detail.trace.decision,
        },
        {
          label: '7. Outcome',
          status: detail.outcome ? detail.outcome.actual : 'Pending',
        },
      ]
    : [];

  return (
    <>
      <div className="back-row" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <Link to="/cases" className="back-link">
          &larr; Back to Cases
        </Link>
        {detail && (
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => handleExport('json')}
              disabled={exporting}
            >
              Export Audit JSON
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => handleExport('md')}
              disabled={exporting}
            >
              Download Audit Brief (.md)
            </button>
          </div>
        )}
      </div>

      {loading ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="skeleton skeleton-title" />
            <div className="skeleton skeleton-line" />
          </div>
          <div className="card">
            <div className="skeleton skeleton-box" style={{ height: 360 }} />
          </div>
        </div>
      ) : errorMsg && !detail ? (
        <div className="banner-error">{errorMsg}</div>
      ) : detail ? (
        <motion.div variants={staggerContainer} initial="hidden" animate="show">
          {errorMsg && <div className="banner-error">{errorMsg}</div>}

          {/* 7-Stage Technical Audit Trail Stepper */}
          <motion.section variants={cardItem} className="pipeline-strip card">
            {pipelineStages.map((stage, idx) => (
              <div key={stage.label} className="pipeline-node">
                <div className="pipeline-label">{stage.label}</div>
                <div className="pipeline-val mono">{stage.status}</div>
                {idx < pipelineStages.length - 1 && <span className="pipeline-arrow">&rarr;</span>}
              </div>
            ))}
          </motion.section>

          <motion.section variants={cardItem} className="card hero">
            <div className="hero-top">
              <div>
                <div className="trace-meta" style={{ flexWrap: 'wrap' }}>
                  <span className="mono trace-id">{detail.trace.trace_id}</span>
                  {detail.case_id && (
                    <span className="case-chip mono">{detail.case_id}</span>
                  )}
                  {detail.applicant_name && (
                    <span className="case-chip">{detail.applicant_name}</span>
                  )}
                  {detail.loan_amount && (
                    <span className="case-chip mono">
                      Loan {detail.loan_amount.toLocaleString()}
                    </span>
                  )}
                  {detail.trace.llm_model && (
                    <span className="tag mono">{detail.trace.llm_model}</span>
                  )}
                </div>
                <h1 className="hero-title">Decision Audit</h1>
                <div className="hero-submeta">
                  {detail.trace.predicted_outcome && (
                    <span className="mono">
                      Predicted: <strong>{detail.trace.predicted_outcome}</strong>
                    </span>
                  )}
                  {detail.trace.default_probability !== null &&
                    detail.trace.default_probability !== undefined && (
                      <span className="mono">
                        Default Risk: {(detail.trace.default_probability * 100).toFixed(1)}%
                      </span>
                    )}
                  {detail.trace.risk_tier && (
                    <span className={riskBadgeClass(detail.trace.risk_tier)}>
                      {detail.trace.risk_tier} RISK
                    </span>
                  )}
                  {detail.trace.initial_decision &&
                    detail.trace.initial_decision !== detail.trace.decision && (
                      <span className="tag tag-warn mono">
                        Guardrail Escalated: {detail.trace.initial_decision} &rarr;{' '}
                        {detail.trace.decision}
                      </span>
                    )}
                </div>
              </div>
              <div className="hero-right">
                <div className="conf-ring-wrap" title="Calibrated Confidence">
                  <svg className="conf-ring-svg" width="72" height="72" viewBox="0 0 72 72">
                    <defs>
                      <linearGradient id="confGradient" x1="0%" y1="0%" x2="100%" y2="100%">
                        <stop offset="0%" stopColor="#2563eb" />
                        <stop offset="100%" stopColor="#059669" />
                      </linearGradient>
                    </defs>
                    <circle className="conf-ring-bg" cx="36" cy="36" r={RING_RADIUS} />
                    <motion.circle
                      className="conf-ring-fg"
                      cx="36"
                      cy="36"
                      r={RING_RADIUS}
                      strokeDasharray={RING_CIRCUMFERENCE}
                      initial={{ strokeDashoffset: RING_CIRCUMFERENCE }}
                      animate={{
                        strokeDashoffset: RING_CIRCUMFERENCE * (1 - detail.trace.confidence),
                      }}
                      transition={{ duration: 0.55, ease: 'easeOut' }}
                    />
                  </svg>
                  <span className="conf-ring-label mono">
                    {Math.round(detail.trace.confidence * 100)}%
                  </span>
                </div>
                <span className={`${badgeClass(detail.trace.decision)} badge-lg`}>
                  {detail.trace.decision}
                </span>
              </div>
            </div>

            <div className="confidence-block">
              <div className="confidence-header">
                <span className="label">Calibrated Confidence</span>
                <span className="mono confidence-value">
                  {(detail.trace.confidence * 100).toFixed(1)}%
                </span>
              </div>
              <div className="confidence-bar">
                <div
                  className="confidence-fill"
                  style={{ width: `${detail.trace.confidence * 100}%` }}
                />
              </div>
            </div>
          </motion.section>

          {/* Self-Audit Critique & Confidence Decomposition */}
          {(selfAudit || breakdown) && (
            <motion.div variants={cardItem} className="grid section-gap">
              {selfAudit && (
                <section className="card">
                  <div className="chart-head">
                    <h2>Self-Audit Review</h2>
                    <span className={auditBadgeClass(selfAudit.audit_verdict)}>
                      {selfAudit.audit_verdict} ({selfAudit.audit_risk_score}/100)
                    </span>
                  </div>
                  <div className="audit-meta-row mono">
                    <span>Citation Check:</span>
                    <span>{selfAudit.citation_integrity}</span>
                  </div>
                  {selfAudit.guardrail_triggered && selfAudit.guardrail_reason && (
                    <div className="banner-error" style={{ marginTop: 10 }}>
                      {selfAudit.guardrail_reason}
                    </div>
                  )}
                  <div className="devils-advocate-box">
                    <span className="stat-label">Counter-Case</span>
                    <p style={{ margin: '6px 0 0' }}>{selfAudit.devils_advocate}</p>
                  </div>
                  <ul className="audit-findings-list">
                    {selfAudit.findings.map((finding, idx) => (
                      <li key={idx}>{finding}</li>
                    ))}
                  </ul>
                </section>
              )}

              {breakdown && (
                <section className="card">
                  <div className="chart-head">
                    <h2>Uncertainty &amp; Confidence Breakdown</h2>
                    <span className="meta mono">
                      Cal &times;{breakdown.calibration_multiplier.toFixed(3)}
                    </span>
                  </div>
                  <div className="breakdown-list">
                    {[
                      {
                        label: 'Evidence Coverage',
                        val: breakdown.evidence_coverage,
                        color: '#22d3ee',
                      },
                      {
                        label: 'Learned Source Trust',
                        val: breakdown.source_trust_score,
                        color: '#22c55e',
                      },
                      {
                        label: 'Policy Margin Safety',
                        val: breakdown.policy_margin_score,
                        color: '#38bdf8',
                      },
                      {
                        label: 'Epistemic Uncertainty (Data Gap)',
                        val: breakdown.epistemic_uncertainty,
                        color: '#f59e0b',
                      },
                      {
                        label: 'Aleatoric Uncertainty (Signal Noise)',
                        val: breakdown.aleatoric_uncertainty,
                        color: '#ef4444',
                      },
                    ].map((row) => (
                      <div key={row.label} className="breakdown-row">
                        <div className="breakdown-head">
                          <span>{row.label}</span>
                          <span className="mono">{(row.val * 100).toFixed(1)}%</span>
                        </div>
                        <div className="conf-track" style={{ width: '100%' }}>
                          <div
                            className="conf-fill"
                            style={{
                              width: `${Math.min(100, row.val * 100)}%`,
                              background: row.color,
                            }}
                          />
                        </div>
                      </div>
                    ))}
                    <div className="breakdown-penalties mono">
                      <span>Conflict Penalty: -{(breakdown.conflict_penalty * 100).toFixed(1)}%</span>
                      <span>Missing Info Penalty: -{(breakdown.missing_info_penalty * 100).toFixed(1)}%</span>
                    </div>
                  </div>
                </section>
              )}
            </motion.div>
          )}

          {/* Evidence Graph with 3D / 2D Toggle */}
          <motion.section variants={cardItem} className="card section-gap">
            <div className="graph-header">
              <h2>Evidence Graph</h2>
              <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
                <div className="legend">
                  <span className="legend-item">
                    <span className="dot dot-green" />
                    Supports
                  </span>
                  <span className="legend-item">
                    <span className="dot dot-red" />
                    Contradicts
                  </span>
                  <span className="legend-item">
                    <span className="dot dot-amber" />
                    Policy Failed
                  </span>
                </div>
                <div className="graph-mode-toggle">
                  <button
                    type="button"
                    className={`btn btn-sm ${graphMode === '3d' ? 'btn-primary' : ''}`}
                    onClick={() => setGraphMode('3d')}
                  >
                    3D Force
                  </button>
                  <button
                    type="button"
                    className={`btn btn-sm ${graphMode === '2d' ? 'btn-primary' : ''}`}
                    onClick={() => setGraphMode('2d')}
                  >
                    2D Graph
                  </button>
                </div>
              </div>
            </div>
            <Suspense fallback={<div className="graph-3d-wrap empty-state">Loading evidence graph...</div>}>
              <EvidenceGraph3D detail={detail} mode={graphMode} />
            </Suspense>
          </motion.section>

          <motion.div variants={cardItem} className="grid section-gap">
            <section className="card">
              <h2>Policy Checks</h2>
              <ul className="policy-list">
                {detail.trace.policy_checks.map((check) => (
                  <li key={check.rule} className="policy-item">
                    <div>
                      <div>{check.rule}</div>
                      {check.detail && (
                        <div className="meta mono" style={{ marginTop: 2 }}>
                          {check.detail}
                        </div>
                      )}
                    </div>
                    <span className={check.passed ? 'pill pill-pass' : 'pill pill-fail'}>
                      {check.passed ? 'PASS' : 'FAIL'}
                    </span>
                  </li>
                ))}
              </ul>
            </section>

            <section className="card">
              <h2>Post-Decision Outcome &amp; Attribution</h2>
              {!detail.outcome ? (
                <>
                  <p className="muted">
                    Record the actual loan outcome to update source reliability and
                    calibration:
                  </p>
                  <div className="outcome-actions">
                    <motion.button
                      type="button"
                      className="btn btn-success"
                      whileTap={{ scale: 0.96 }}
                      onClick={() => handleRecordOutcome('REPAID')}
                      disabled={submittingOutcome}
                    >
                      Repaid
                    </motion.button>
                    <motion.button
                      type="button"
                      className="btn btn-danger"
                      whileTap={{ scale: 0.96 }}
                      onClick={() => handleRecordOutcome('DEFAULTED')}
                      disabled={submittingOutcome}
                    >
                      Defaulted
                    </motion.button>
                  </div>
                </>
              ) : (
                <>
                  <div className="outcome-summary">
                    <span className="label">Predicted vs Actual:</span>
                    <span className="mono">{detail.trace.predicted_outcome ?? detail.trace.decision}</span>
                    <span>&rarr;</span>
                    <span
                      className={
                        detail.outcome.actual === 'REPAID'
                          ? 'pill pill-pass'
                          : 'pill pill-fail'
                      }
                    >
                      {detail.outcome.actual}
                    </span>
                  </div>
                  <div className="attribution-block">
                    <span className="label">Error Attribution:</span>
                    {detail.outcome.error_attribution.length === 0 ? (
                      <span className="muted">None (Decision validated)</span>
                    ) : (
                      <div className="tag-list">
                        {detail.outcome.error_attribution.map((attr) => (
                          <span key={attr} className="tag tag-warn mono">
                            {attr}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              )}
            </section>
          </motion.div>

          {/* AI Courtroom Multi-Agent Tribunal */}
          <motion.section variants={cardItem} className="card section-gap">
            <div className="chart-head">
              <div>
                <h2>AI Courtroom (Multi-Agent Tribunal)</h2>
                <span className="meta">
                  Prosecutor challenges, Defense Counsel advocates, and Judge &amp; Investigator issues a ruling
                </span>
              </div>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={handleRunCourtroom}
                disabled={courtroomLoading}
              >
                {courtroomLoading
                  ? 'Convening Tribunal...'
                  : courtroom
                    ? 'Re-run AI Courtroom'
                    : 'Convene AI Courtroom'}
              </button>
            </div>

            {!courtroom ? (
              <p className="muted">
                Click <strong>Convene AI Courtroom</strong> to run adversarial multi-agent cross-examination on this decision trace.
              </p>
            ) : (
              <div className="courtroom-grid">
                <div className="courtroom-card courtroom-prosecutor">
                  <div className="courtroom-role-head">
                    <strong>{courtroom.prosecutor.agent}</strong>
                    <span className="pill pill-fail">{courtroom.prosecutor.stance}</span>
                  </div>
                  <p className="courtroom-opening">{courtroom.prosecutor.opening_argument}</p>
                  <div className="tag-list" style={{ marginBottom: 8 }}>
                    {courtroom.prosecutor.key_exhibits.map((ex) => (
                      <span key={ex} className="tag mono">{ex}</span>
                    ))}
                  </div>
                  <ul className="audit-findings-list">
                    {courtroom.prosecutor.rebuttals.map((reb, i) => (
                      <li key={i}>{reb}</li>
                    ))}
                  </ul>
                </div>

                <div className="courtroom-card courtroom-defense">
                  <div className="courtroom-role-head">
                    <strong>{courtroom.defense.agent}</strong>
                    <span className="pill pill-pass">{courtroom.defense.stance}</span>
                  </div>
                  <p className="courtroom-opening">{courtroom.defense.opening_argument}</p>
                  <div className="tag-list" style={{ marginBottom: 8 }}>
                    {courtroom.defense.key_exhibits.map((ex) => (
                      <span key={ex} className="tag mono">{ex}</span>
                    ))}
                  </div>
                  <ul className="audit-findings-list">
                    {courtroom.defense.rebuttals.map((reb, i) => (
                      <li key={i}>{reb}</li>
                    ))}
                  </ul>
                </div>

                <div className="courtroom-card courtroom-judge">
                  <div className="courtroom-role-head">
                    <strong>{courtroom.investigator.agent}</strong>
                    <span
                      className={
                        courtroom.investigator.ruling === 'UPHOLD'
                          ? 'pill pill-pass'
                          : courtroom.investigator.ruling === 'REMAND_FOR_REVIEW'
                            ? 'pill pill-warn'
                            : 'pill pill-fail'
                      }
                    >
                      {courtroom.investigator.ruling} · {courtroom.investigator.burden_of_proof_score}%
                    </span>
                  </div>
                  <p className="courtroom-opening">{courtroom.investigator.final_opinion}</p>
                  <div className="stat-label" style={{ marginTop: 8 }}>Cross-Examination</div>
                  <ul className="audit-findings-list">
                    {courtroom.investigator.cross_examination_questions.map((q, i) => (
                      <li key={i}>{q}</li>
                    ))}
                  </ul>
                  <div className="stat-label" style={{ marginTop: 8 }}>Required Verification</div>
                  <ul className="audit-findings-list">
                    {courtroom.investigator.required_evidence.map((req, i) => (
                      <li key={i}>{req}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
          </motion.section>

          {/* What-If Simulator + Auto-Discovered Tipping Points */}
          <motion.section variants={cardItem} className="card section-gap">
            <div className="chart-head">
              <h2>What-If Simulator &amp; Tipping Points</h2>
              <span className="meta">
                Interactively discover what changes a decision or confidence score
              </span>
            </div>
            {tippingPoints.length > 0 && (
              <div className="tipping-points-wrap">
                <span className="stat-label">Auto-Discovered Tipping Points (Click to Simulate)</span>
                <div className="tipping-points-list">
                  {tippingPoints.map((tp, idx) => (
                    <button
                      key={idx}
                      type="button"
                      className="tipping-chip"
                      onClick={() => handleApplyTippingPoint(tp)}
                    >
                      <span>{tp.label}</span>
                      <span className="mono" style={{ fontWeight: 700 }}>
                        {tp.simulated_decision} ({tp.confidence_delta >= 0 ? '+' : ''}
                        {(tp.confidence_delta * 100).toFixed(1)}%)
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="cf-controls">
              <div className="cf-toggles">
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={Boolean(cfReq.resolve_conflicts)}
                    onChange={(e) =>
                      setCfReq((prev) => ({ ...prev, resolve_conflicts: e.target.checked }))
                    }
                  />
                  <span>Resolve conflicts (trust highest source)</span>
                </label>
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={Boolean(cfReq.drop_unreliable_sources)}
                    onChange={(e) =>
                      setCfReq((prev) => ({
                        ...prev,
                        drop_unreliable_sources: e.target.checked,
                      }))
                    }
                  />
                  <span>Drop unreliable sources (&lt;60%)</span>
                </label>
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={Boolean(cfReq.supply_missing_info)}
                    onChange={(e) =>
                      setCfReq((prev) => ({ ...prev, supply_missing_info: e.target.checked }))
                    }
                  />
                  <span>Supply missing verification</span>
                </label>
                <select
                  aria-label="Simulated Policy Profile"
                  className="input"
                  style={{ width: 'auto', padding: '5px 10px', fontSize: 12 }}
                  value={cfReq.policy_profile ?? 'standard'}
                  onChange={(e) =>
                    setCfReq((prev) => ({
                      ...prev,
                      policy_profile: e.target.value as PolicyProfileType,
                    }))
                  }
                >
                  <option value="standard">Standard Policy</option>
                  <option value="conservative">Conservative Policy</option>
                  <option value="growth">Growth Policy</option>
                </select>
              </div>
              <div className="form-row-4">
                <label className="field-label">
                  <span>Override Income</span>
                  <input
                    type="number"
                    className="input mono"
                    placeholder="e.g. 100000"
                    value={cfIncome}
                    onChange={(e) => setCfIncome(e.target.value)}
                  />
                </label>
                <label className="field-label">
                  <span>Override EMI</span>
                  <input
                    type="number"
                    className="input mono"
                    placeholder="e.g. 15000"
                    value={cfEmi}
                    onChange={(e) => setCfEmi(e.target.value)}
                  />
                </label>
                <label className="field-label">
                  <span>Override Credit Score</span>
                  <input
                    type="number"
                    className="input mono"
                    placeholder="e.g. 720"
                    value={cfScore}
                    onChange={(e) => setCfScore(e.target.value)}
                  />
                </label>
                <label className="field-label">
                  <span>Override Tenure (yrs)</span>
                  <input
                    type="number"
                    step="0.5"
                    className="input mono"
                    placeholder="e.g. 3"
                    value={cfTenure}
                    onChange={(e) => setCfTenure(e.target.value)}
                  />
                </label>
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleRunCounterfactual}
                  disabled={cfLoading}
                >
                  {cfLoading ? 'Simulating...' : 'Simulate Counterfactual'}
                </button>
              </div>
            </div>

            {cfResult && (
              <div className="cf-result-box">
                <div className="cf-result-head">
                  <span className="mono">{cfResult.summary}</span>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <span className={badgeClass(cfResult.simulated_decision)}>
                      {cfResult.simulated_decision}
                    </span>
                    <span className={riskBadgeClass(cfResult.simulated_risk_tier)}>
                      {cfResult.simulated_risk_tier} RISK
                    </span>
                  </div>
                </div>
                <div className="cf-result-stats mono">
                  <span>
                    Baseline: {(cfResult.baseline_confidence * 100).toFixed(1)}%
                  </span>
                  <span>
                    Simulated: {(cfResult.simulated_confidence * 100).toFixed(1)}% (
                    {cfResult.confidence_delta >= 0 ? '+' : ''}
                    {(cfResult.confidence_delta * 100).toFixed(1)}%)
                  </span>
                  <span>
                    Simulated Conflicts: {cfResult.simulated_conflicts.length}
                  </span>
                  {cfResult.flipped_policies.length > 0 && (
                    <span>Flipped Rules: {cfResult.flipped_policies.join(', ')}</span>
                  )}
                </div>
              </div>
            )}
          </motion.section>

          {/* Source Provenance & Claim Lineage Matrix */}
          {(provenance.length > 0 || claimMatrix.length > 0) && (
            <motion.div variants={cardItem} className="grid section-gap">
              {provenance.length > 0 && (
                <section className="card" style={{ overflowX: 'auto' }}>
                  <h2>Source Provenance Lineage</h2>
                  <table>
                    <thead>
                      <tr>
                        <th>Evidence</th>
                        <th>Origin</th>
                        <th>Status</th>
                        <th>Trust</th>
                        <th>Cited</th>
                      </tr>
                    </thead>
                    <tbody>
                      {provenance.map((p) => (
                        <tr key={p.evidence_id}>
                          <td className="mono ev-id">{p.evidence_id}</td>
                          <td>{p.origin_type}</td>
                          <td>
                            <span
                              className={
                                p.verification_status === 'VERIFIED'
                                  ? 'pill pill-pass'
                                  : p.verification_status === 'PARTIAL'
                                    ? 'pill pill-warn'
                                    : 'pill pill-fail'
                              }
                            >
                              {p.verification_status}
                            </span>
                          </td>
                          <td className="mono">
                            {Math.round(p.learned_reliability * 100)}%
                            {p.reliability_delta !== 0 && (
                              <span
                                className={
                                  p.reliability_delta < 0 ? 'stat-value-bad' : 'stat-value-ok'
                                }
                                style={{ marginLeft: 4 }}
                              >
                                ({p.reliability_delta > 0 ? '+' : ''}
                                {(p.reliability_delta * 100).toFixed(0)}%)
                              </span>
                            )}
                          </td>
                          <td className="mono">{p.used_in_reasoning ? 'YES' : 'NO'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              )}

              {claimMatrix.length > 0 && (
                <section className="card" style={{ overflowX: 'auto' }}>
                  <h2>Claim Arbitration Matrix</h2>
                  <table>
                    <thead>
                      <tr>
                        <th>Claim Field</th>
                        <th>Winning Value</th>
                        <th>Authoritative Source</th>
                        <th>Conflict</th>
                      </tr>
                    </thead>
                    <tbody>
                      {claimMatrix.map((row) => (
                        <tr key={row.field}>
                          <td className="mono">{row.field}</td>
                          <td className="mono">
                            <strong>{String(row.authoritative_value)}</strong>
                          </td>
                          <td className="mono">
                            {row.authoritative_evidence_id} ({row.authoritative_source})
                          </td>
                          <td>
                            <span className={row.has_conflict ? 'pill pill-fail' : 'pill pill-pass'}>
                              {row.has_conflict ? 'CONFLICT' : 'ALIGNED'}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              )}
            </motion.div>
          )}

          <motion.section variants={cardItem} className="card section-gap">
            <h2>Evidence Items ({detail.evidence.length})</h2>
            {detail.evidence.length === 0 ? (
              <p className="muted">No evidence items cited.</p>
            ) : (
                  <div className="evidence-list">
                {detail.evidence.map((ev) => {
                  const learned = ev.learned_reliability ?? ev.source_reliability;
                  const isHighlighted = highlightedCites.includes(ev.id);
                  return (
                    <div
                      key={ev.id}
                      className={`evidence-item ${isHighlighted ? 'evidence-highlighted' : ''}`}
                    >
                      <div className="evidence-head">
                        <span className="mono ev-id">{ev.id}</span>
                        <span className="ev-source">{ev.source}</span>
                        <span className="ev-rel mono">
                          Learned Trust: {Math.round(learned * 100)}%
                        </span>
                      </div>
                      <p className="ev-content">{ev.content}</p>
                    </div>
                  );
                })}
              </div>
            )}
          </motion.section>

          <motion.section variants={cardItem} className="card section-gap">
            <h2>Reasoning Path <span className="meta">(click a step to highlight cited evidence)</span></h2>
            {detail.trace.reasoning_steps.length === 0 ? (
              <p className="muted">No reasoning steps recorded.</p>
            ) : (
              <ol className="steps-list">
                {detail.trace.reasoning_steps.map((step) => (
                  <li
                    key={step.step}
                    className="step-item step-interactive"
                    onClick={() => setHighlightedCites(step.cites)}
                  >
                    <div className="step-num mono">{step.step}</div>
                    <div>
                      <p className="step-claim">{step.claim}</p>
                      {step.cites.length > 0 && (
                        <div className="tag-list">
                          {step.cites.map((cite) => (
                            <span key={cite} className="tag mono">
                              {cite}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </motion.section>

          <motion.div variants={cardItem} className="grid section-gap">
            <section className="card">
              <h2>Conflicting Evidence ({detail.trace.conflicts.length})</h2>
              {detail.trace.conflicts.length === 0 ? (
                <p className="muted">No conflicts detected.</p>
              ) : (
                <ul className="detail-list">
                  {detail.trace.conflicts.map((c, idx) => (
                    <li key={`${c.field}-${idx}`} className="conflict-item">
                      <div className="conflict-head">
                        <span className="mono">{c.field}</span>
                        <span className="muted mono">
                          {c.between.join(' vs ')}
                          {c.severity ? ` · ${c.severity}` : ''}
                        </span>
                      </div>
                      <div className="conflict-detail">{c.detail}</div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="card">
              <h2>Missing Information ({detail.trace.missing_info.length})</h2>
              {detail.trace.missing_info.length === 0 ? (
                <p className="muted">No missing information reported.</p>
              ) : (
                <ul className="detail-list">
                  {detail.trace.missing_info.map((item) => (
                    <li key={item} className="missing-item">
                      {item}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </motion.div>

          <motion.section variants={cardItem} className="card section-gap">
            <div className="raw-header">
              <div>
                <h2>Cryptographic Chain Integrity &amp; Machine-Readable Trace</h2>
                <div className="hash-preview mono">
                  <span>hash: {detail.trace.hash}</span>
                  <span>prev_hash: {detail.trace.prev_hash}</span>
                  {detail.trace.evidence_merkle_root && (
                    <span>evidence_merkle_root: {detail.trace.evidence_merkle_root}</span>
                  )}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    api.verifyChain().then((st) => {
                      const brokenHere = !st.valid && st.broken_at === detail.trace.trace_id;
                      setVerifiedMsg(
                        st.valid
                          ? `Verified: SHA-256 chain intact across ${st.count} traces.`
                          : brokenHere
                            ? `TAMPER ALERT: ${st.broken_reason ?? 'Hash mismatch'} on this trace.`
                            : `Chain broken at ${st.broken_at}.`
                      );
                    });
                  }}
                >
                  Verify Hash Chain
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setShowRawJson((v) => !v)}
                >
                  {showRawJson ? 'Hide Raw JSON' : 'Show Raw JSON'}
                </button>
              </div>
            </div>

            {verifiedMsg && (
              <div className="banner banner-info mono" style={{ marginTop: 12, marginBottom: 0 }}>
                {verifiedMsg}
              </div>
            )}

            {showRawJson && (
              <pre className="raw-json mono">
                {JSON.stringify(detail.trace, null, 2)}
              </pre>
            )}
          </motion.section>
        </motion.div>
      ) : null}
    </>
  );
}
