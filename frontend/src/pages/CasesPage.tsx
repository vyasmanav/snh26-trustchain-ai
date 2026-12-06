import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import {
  api,
  type CaseSummary,
  type ChainStatus,
  type CreateCaseResponse,
  type PolicyProfileType,
  type RecallAlert,
  type Trace,
} from '../api';
import NewCaseModal from '../components/NewCaseModal';
import { useToast } from '../components/ToastContext';

const ChainViewer = lazy(() => import('../components/ChainViewer'));

type CaseFilter = 'ALL' | 'APPROVE' | 'REJECT' | 'REVIEW' | 'FLAGGED' | 'CUSTOM';

function badgeClass(decision: string | null): string {
  if (decision === 'APPROVE') return 'badge badge-approve';
  if (decision === 'REJECT') return 'badge badge-reject';
  return 'badge badge-review';
}

function riskBadgeClass(tier: string | null | undefined): string {
  if (tier === 'LOW') return 'pill pill-pass';
  if (tier === 'MEDIUM') return 'pill pill-warn';
  if (tier === 'HIGH' || tier === 'CRITICAL') return 'pill pill-fail';
  return 'pill';
}

function auditBadgeClass(verdict: string | null | undefined): string {
  if (verdict === 'SOUND') return 'pill pill-pass';
  if (verdict === 'CAUTION') return 'pill pill-warn';
  if (verdict === 'FLAGGED_FOR_REVIEW') return 'pill pill-fail';
  return 'pill';
}

function useCountUp(target: number, durationMs = 380): number {
  const reduced = useReducedMotion();
  const [val, setVal] = useState(target);

  useEffect(() => {
    if (reduced) {
      setVal(target);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const from = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - t, 3);
      setVal(Math.round(from + (target - from) * eased));
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, durationMs, reduced]);

  return val;
}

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

export default function CasesPage() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [chainStatus, setChainStatus] = useState<ChainStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [runningDemo, setRunningDemo] = useState(false);
  const [demoProgress, setDemoProgress] = useState(0);
  const [resetting, setResetting] = useState(false);
  const [tampering, setTampering] = useState(false);
  const [repairing, setRepairing] = useState(false);
  const [decidingCaseId, setDecidingCaseId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [filterMode, setFilterMode] = useState<CaseFilter>('ALL');
  const [policyProfile, setPolicyProfile] = useState<PolicyProfileType>('standard');
  const [recallAlert, setRecallAlert] = useState<RecallAlert | null>(null);
  const [newCaseOpen, setNewCaseOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadCases = useCallback(() => {
    setLoading(true);
    setErrorMsg(null);
    Promise.all([
      api.getCases(),
      api.verifyChain().catch(() => null),
      api.getTraces().catch(() => [] as Trace[]),
      api.getLatestRecall().catch(() => null),
    ])
      .then(([rows, chain, traceList, latestRecall]) => {
        setCases(rows);
        setChainStatus(chain);
        setTraces(traceList);
        setRecallAlert(latestRecall);
        setLoading(false);
        window.dispatchEvent(new Event('trustchain:refresh'));
      })
      .catch((err: unknown) => {
        const msg = err instanceof Error ? err.message : 'Failed to load cases.';
        setErrorMsg(msg);
        showToast(msg, 'error');
        setLoading(false);
      });
  }, [showToast]);

  useEffect(() => {
    loadCases();
  }, [loadCases]);

  useEffect(() => {
    if (!runningDemo) return;
    const baseline = traces.length;
    setDemoProgress(0);
    const timer = setInterval(() => {
      api
        .getTraces()
        .then((list) => {
          const added = Math.max(0, list.length - baseline);
          setDemoProgress(Math.min(cases.length || 15, added));
        })
        .catch(() => {
          // ignore transient poll error
        });
    }, 1200);
    return () => clearInterval(timer);
  }, [runningDemo, cases.length, traces.length]);

  const handleDecide = (caseId: string) => {
    setDecidingCaseId(caseId);
    setErrorMsg(null);
    setStatusMsg(null);
    api
      .decideCase(caseId, policyProfile)
      .then((trace) => {
        setDecidingCaseId(null);
        setStatusMsg(
          `Case ${caseId} decided: ${trace.decision} (${Math.round(trace.confidence * 100)}%).`
        );
        loadCases();
      })
      .catch((err: unknown) => {
        setDecidingCaseId(null);
        const msg = err instanceof Error ? err.message : `Failed to decide ${caseId}.`;
        setErrorMsg(msg);
        showToast(msg, 'error');
      });
  };

  const handleRunDemo = () => {
    setRunningDemo(true);
    setErrorMsg(null);
    setStatusMsg(null);
    api
      .runDemo()
      .then((results) => {
        setRunningDemo(false);
        setDemoProgress(results.length);
        const scored = results.filter((r) => r.correct !== null);
        const correct = scored.filter((r) => r.correct === true).length;
        setStatusMsg(
          `Demo complete: ${results.length} cases processed (${correct}/${scored.length} non-review decisions correct).`
        );
        loadCases();
      })
      .catch((err: unknown) => {
        setRunningDemo(false);
        const msg = err instanceof Error ? err.message : 'Demo run failed.';
        setErrorMsg(msg);
        showToast(msg, 'error');
      });
  };

  const handleReset = () => {
    setResetting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    api
      .resetDemo()
      .then((res) => {
        setResetting(false);
        setStatusMsg(
          `Reset complete: ${res.cases} cases and ${res.evidence} evidence items seeded.`
        );
        loadCases();
      })
      .catch((err: unknown) => {
        setResetting(false);
        const msg = err instanceof Error ? err.message : 'Reset failed.';
        setErrorMsg(msg);
        showToast(msg, 'error');
      });
  };

  const handleTamper = () => {
    if (traces.length === 0) return;
    const targetTrace = traces[Math.floor(traces.length / 2)] ?? traces[0];
    setTampering(true);
    setErrorMsg(null);
    api
      .tamperTrace(targetTrace.trace_id)
      .then((res) => {
        setTampering(false);
        const msg = `Tampered ${res.trace_id}: ${res.original_decision} -> ${res.tampered_decision}.`;
        setStatusMsg(msg);
        showToast(msg, 'info');
        loadCases();
      })
      .catch((err: unknown) => {
        setTampering(false);
        const msg = err instanceof Error ? err.message : 'Tamper failed.';
        setErrorMsg(msg);
        showToast(msg, 'error');
      });
  };

  const handleRepair = () => {
    setRepairing(true);
    setErrorMsg(null);
    api
      .repairDemo()
      .then((res) => {
        setRepairing(false);
        const msg = `Repaired ${res.repaired} tampered trace(s).`;
        setStatusMsg(msg);
        showToast(msg, 'success');
        loadCases();
      })
      .catch((err: unknown) => {
        setRepairing(false);
        const msg = err instanceof Error ? err.message : 'Repair failed.';
        setErrorMsg(msg);
        showToast(msg, 'error');
      });
  };

  const handleCaseCreated = (res: CreateCaseResponse) => {
    loadCases();
    if (res.trace) {
      navigate(`/trace/${res.trace.trace_id}`);
    }
  };

  const filteredCases = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return cases.filter((c) => {
      if (q) {
        const hay = `${c.case_id} ${c.applicant_name} ${c.latest_trace_id ?? ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (filterMode === 'APPROVE') return c.latest_decision === 'APPROVE';
      if (filterMode === 'REJECT') return c.latest_decision === 'REJECT';
      if (filterMode === 'REVIEW') return c.latest_decision === 'REVIEW';
      if (filterMode === 'FLAGGED') {
        return (
          c.latest_audit_verdict === 'CAUTION' ||
          c.latest_audit_verdict === 'FLAGGED_FOR_REVIEW'
        );
      }
      if (filterMode === 'CUSTOM') return Boolean(c.is_custom);
      return true;
    });
  }, [cases, searchQuery, filterMode]);

  const busy =
    runningDemo || resetting || tampering || repairing || decidingCaseId !== null;
  const totalDemoCases = cases.length || 15;
  const decidedList = cases.filter((c) => c.latest_decision !== null);
  const decidedTotal = decidedList.length;
  const approveTotal = decidedList.filter((c) => c.latest_decision === 'APPROVE').length;
  const reviewTotal = decidedList.filter((c) => c.latest_decision === 'REVIEW').length;
  const rejectTotal = decidedList.filter((c) => c.latest_decision === 'REJECT').length;
  const avgConfidence =
    decidedTotal > 0
      ? decidedList.reduce((acc, c) => acc + (c.latest_confidence ?? 0), 0) / decidedTotal
      : 0;
  const totalVolume = cases.reduce((acc, c) => acc + c.loan_amount, 0);
  const flaggedTotal = cases.filter(
    (c) =>
      c.latest_audit_verdict === 'CAUTION' ||
      c.latest_audit_verdict === 'FLAGGED_FOR_REVIEW'
  ).length;
  const casesCount = useCountUp(cases.length);
  const decidedCount = useCountUp(decidedTotal);
  const flaggedCount = useCountUp(flaggedTotal);
  const chainCount = useCountUp(chainStatus?.count ?? 0);

  return (
    <motion.div variants={staggerContainer} initial="hidden" animate="show">
      <motion.section variants={cardItem} className="page-header">
        <div>
          <h1 className="hero-title">Loan Underwriting Audit Queue</h1>
          <p className="hero-tagline">
            Inspect evidence provenance, conflict checks, calibrated confidence, and tamper-evident decision hashes.
          </p>
        </div>
        <div className="actions" style={{ flexWrap: 'wrap' }}>
          <motion.button
            type="button"
            className="btn btn-primary"
            whileTap={{ scale: 0.96 }}
            onClick={handleRunDemo}
            disabled={busy}
          >
            {runningDemo ? 'Running Demo...' : 'Run Demo'}
          </motion.button>
          <motion.button
            type="button"
            className="btn"
            whileTap={{ scale: 0.96 }}
            onClick={() => setNewCaseOpen(true)}
            disabled={busy}
          >
            + New Case
          </motion.button>
          <motion.button
            type="button"
            className="btn"
            whileTap={{ scale: 0.96 }}
            onClick={handleTamper}
            disabled={busy || traces.length === 0}
          >
            {tampering ? 'Tampering...' : 'Tamper with a record'}
          </motion.button>
          <motion.button
            type="button"
            className="btn btn-success"
            whileTap={{ scale: 0.96 }}
            onClick={handleRepair}
            disabled={busy || chainStatus?.valid !== false}
          >
            {repairing ? 'Repairing...' : 'Repair'}
          </motion.button>
          <motion.button
            type="button"
            className="btn btn-danger"
            whileTap={{ scale: 0.96 }}
            onClick={handleReset}
            disabled={busy}
          >
            {resetting ? 'Resetting...' : 'Reset'}
          </motion.button>
        </div>
      </motion.section>

      {runningDemo && (
        <div className="card demo-progress-card">
          <div className="demo-progress-head">
            <span>Running sequential demo...</span>
            <span className="mono">
              Case {Math.max(1, demoProgress)} of {totalDemoCases}
            </span>
          </div>
          <div className="demo-progress-track">
            <div
              className="demo-progress-fill"
              style={{
                width: `${Math.min(100, Math.round((Math.max(1, demoProgress) / totalDemoCases) * 100))}%`,
              }}
            />
          </div>
        </div>
      )}

      {loading && cases.length === 0 ? (
        <div className="stats-grid">
          {[1, 2, 3, 4].map((k) => (
            <div key={k} className="card stat-tile">
              <div className="skeleton skeleton-line" style={{ width: '45%' }} />
              <div className="skeleton skeleton-title" />
            </div>
          ))}
        </div>
      ) : (
        <motion.div variants={cardItem} className="stats-grid">
          <div className="card stat-tile">
            <span className="stat-label">Cases in Queue</span>
            <span className="stat-value mono">{casesCount}</span>
            <span className="stat-sub mono">Volume: {totalVolume.toLocaleString()}</span>
          </div>
          <div className="card stat-tile">
            <span className="stat-label">Decisions Audited</span>
            <span className="stat-value mono">{decidedCount}</span>
            <span className="stat-sub mono">Avg Conf: {(avgConfidence * 100).toFixed(1)}%</span>
          </div>
          <div className="card stat-tile">
            <span className="stat-label">Self-Audit Flags</span>
            <span className="stat-value mono" style={{ color: flaggedCount > 0 ? 'var(--amber)' : undefined }}>
              {flaggedCount}
            </span>
            <span className="stat-sub mono">Caution or escalated</span>
          </div>
          <div className="card stat-tile">
            <span className="stat-label">Chain Integrity</span>
            <span
              className={`stat-value mono ${
                chainStatus === null
                  ? ''
                  : chainStatus.valid
                    ? 'stat-value-ok'
                    : 'stat-value-bad'
              }`}
            >
              {chainStatus === null
                ? '—'
                : chainStatus.valid
                  ? `Valid (${chainCount})`
                  : 'Broken'}
            </span>
            <span className="stat-sub mono">SHA-256 + Merkle Root</span>
          </div>
        </motion.div>
      )}

      {decidedTotal > 0 && (
        <motion.section variants={cardItem} className="card portfolio-mix-card">
          <div className="portfolio-mix-head">
            <span className="stat-label">Decision Distribution ({decidedTotal} decided)</span>
            <div className="portfolio-mix-legend mono">
              <span className="stat-value-ok">Approve: {approveTotal}</span>
              <span style={{ color: 'var(--amber)' }}>Review: {reviewTotal}</span>
              <span className="stat-value-bad">Reject: {rejectTotal}</span>
            </div>
          </div>
          <div className="mix-bar-track">
            {approveTotal > 0 && (
              <div
                className="mix-bar-seg mix-approve"
                style={{ width: `${(approveTotal / decidedTotal) * 100}%` }}
                title={`APPROVE: ${approveTotal}`}
              />
            )}
            {reviewTotal > 0 && (
              <div
                className="mix-bar-seg mix-review"
                style={{ width: `${(reviewTotal / decidedTotal) * 100}%` }}
                title={`REVIEW: ${reviewTotal}`}
              />
            )}
            {rejectTotal > 0 && (
              <div
                className="mix-bar-seg mix-reject"
                style={{ width: `${(rejectTotal / decidedTotal) * 100}%` }}
                title={`REJECT: ${rejectTotal}`}
              />
            )}
          </div>
        </motion.section>
      )}

      <motion.div variants={cardItem} className="chain-viewer-wrap">
        {loading && cases.length === 0 ? (
          <div className="card">
            <div className="skeleton skeleton-box" />
          </div>
        ) : (
          <Suspense fallback={<div className="card empty-state">Loading 3D chain...</div>}>
            <ChainViewer traces={traces} chainStatus={chainStatus} />
          </Suspense>
        )}
      </motion.div>

      {statusMsg && <div className="banner banner-info">{statusMsg}</div>}
      {recallAlert && recallAlert.affected_count > 0 && (
        <div className="banner banner-warn">
          <strong>Auto-Recall Alert:</strong> Degraded source(s){' '}
          <span className="mono">{recallAlert.flagged_sources.join(', ')}</span> affect{' '}
          <strong>{recallAlert.affected_count}</strong> historical decision(s) ({recallAlert.critical_count}{' '}
          critical).{' '}
          <Link to="/compare" style={{ fontWeight: 600 }}>
            Inspect in Recall Engine &rarr;
          </Link>
        </div>
      )}
      {errorMsg && <div className="banner-error">{errorMsg}</div>}

      <motion.div variants={cardItem} className="filter-bar card">
        <input
          type="search"
          className="input filter-search"
          placeholder="Search case ID, applicant, or trace ID..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
        />
        <div className="filter-pills">
          <select
            aria-label="Policy Profile"
            className="input"
            style={{ width: 'auto', padding: '5px 10px', fontSize: 12 }}
            value={policyProfile}
            onChange={(e) => setPolicyProfile(e.target.value as PolicyProfileType)}
          >
            <option value="standard">Policy: Standard (DTI 40% / Score 650)</option>
            <option value="conservative">Policy: Conservative (DTI 35% / Score 700)</option>
            <option value="growth">Policy: Growth (DTI 45% / Score 620)</option>
          </select>
          {(['ALL', 'APPROVE', 'REJECT', 'REVIEW', 'FLAGGED', 'CUSTOM'] as CaseFilter[]).map(
            (mode) => (
              <button
                key={mode}
                type="button"
                className={`btn btn-sm ${filterMode === mode ? 'btn-primary' : ''}`}
                onClick={() => setFilterMode(mode)}
              >
                {mode === 'FLAGGED' ? 'Audit Flagged' : mode}
              </button>
            )
          )}
        </div>
      </motion.div>

      <motion.div variants={cardItem} className="card table-card">
        {loading && cases.length === 0 ? (
          <div style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
            {[1, 2, 3, 4, 5].map((r) => (
              <div key={r} className="skeleton skeleton-line" />
            ))}
          </div>
        ) : filteredCases.length === 0 ? (
          <div className="empty-state">
            {cases.length === 0
              ? 'No cases found. Click Reset to seed the database.'
              : 'No cases match the current search or filter.'}
          </div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>Applicant</th>
                <th>Loan Amount</th>
                <th>Decision</th>
                <th>Confidence</th>
                <th>Risk &amp; Audit</th>
                <th>Outcome</th>
                <th className="col-action">Action</th>
              </tr>
            </thead>
            <tbody>
              {filteredCases.map((c) => (
                <tr key={c.case_id}>
                  <td className="mono">
                    {c.case_id}
                    {c.is_custom && <span className="tag" style={{ marginLeft: 6 }}>USER</span>}
                  </td>
                  <td className="applicant">{c.applicant_name}</td>
                  <td className="mono">{c.loan_amount.toLocaleString()}</td>
                  <td>
                    {c.latest_decision && c.latest_trace_id ? (
                      <Link
                        to={`/trace/${c.latest_trace_id}`}
                        className={badgeClass(c.latest_decision)}
                      >
                        {c.latest_decision}
                      </Link>
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td>
                    {c.latest_confidence !== null ? (
                      <div className="conf-cell">
                        <div className="conf-track">
                          <div
                            className="conf-fill"
                            style={{ width: `${c.latest_confidence * 100}%` }}
                          />
                        </div>
                        <span className="mono">
                          {(c.latest_confidence * 100).toFixed(1)}%
                        </span>
                      </div>
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td>
                    {c.latest_risk_tier || c.latest_audit_verdict ? (
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {c.latest_risk_tier && (
                          <span className={riskBadgeClass(c.latest_risk_tier)}>
                            {c.latest_risk_tier}
                          </span>
                        )}
                        {c.latest_audit_verdict && (
                          <span className={auditBadgeClass(c.latest_audit_verdict)}>
                            {c.latest_audit_verdict === 'FLAGGED_FOR_REVIEW'
                              ? 'FLAGGED'
                              : c.latest_audit_verdict}
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td>
                    {c.latest_outcome ? (
                      <span
                        className={
                          c.latest_outcome === 'REPAID' ? 'pill pill-pass' : 'pill pill-fail'
                        }
                      >
                        {c.latest_outcome}
                      </span>
                    ) : (
                      <span className="muted">Pending</span>
                    )}
                  </td>
                  <td className="col-action">
                    <div className="row-actions">
                      {c.latest_trace_id && (
                        <Link to={`/trace/${c.latest_trace_id}`} className="btn btn-sm">
                          Audit Trace
                        </Link>
                      )}
                      <motion.button
                        type="button"
                        className="btn btn-sm btn-primary"
                        whileTap={{ scale: 0.96 }}
                        onClick={() => handleDecide(c.case_id)}
                        disabled={busy}
                      >
                        {decidingCaseId === c.case_id ? 'Deciding...' : 'Decide'}
                      </motion.button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </motion.div>

      <NewCaseModal
        open={newCaseOpen}
        onClose={() => setNewCaseOpen(false)}
        onCreated={handleCaseCreated}
      />
    </motion.div>
  );
}
