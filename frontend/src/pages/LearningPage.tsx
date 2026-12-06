import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import { Chart as ChartJS, type ChartData, type ChartOptions, registerables } from 'chart.js';
import { Chart, Line } from 'react-chartjs-2';
import {
  api,
  type CalibrationEntry,
  type LearningEvent,
  type LearningMetrics,
  type LearningReplayResponse,
  type ReliabilityHistory,
  type SourcesSummaryItem,
} from '../api';
import { useToast } from '../components/ToastContext';
import { useTheme } from '../components/ThemeContext';

ChartJS.register(...registerables);

const SOURCE_COLORS: Record<string, string> = {
  credit_bureau: '#22d3ee',
  bank: '#22c55e',
  id_provider: '#8b5cf6',
  salary_slip: '#f59e0b',
  tax_return: '#38bdf8',
  applicant_stated: '#ef4444',
};

const BUCKETS = [
  { label: '0–20%', min: 0, max: 0.2 },
  { label: '20–40%', min: 0.2, max: 0.4 },
  { label: '40–60%', min: 0.4, max: 0.6 },
  { label: '60–80%', min: 0.6, max: 0.8 },
  { label: '80–100%', min: 0.8, max: 1.01 },
];

const staggerContainer = {
  hidden: { opacity: 0 },
  show: {
    opacity: 1,
    transition: { staggerChildren: 0.05 },
  },
};

const cardItem = {
  hidden: { opacity: 0, y: 10 },
  show: { opacity: 1, y: 0, transition: { duration: 0.2 } },
};

function useFloatCountUp(target: number | null, decimals = 1, durationMs = 420): string {
  const reduced = useReducedMotion();
  const [val, setVal] = useState<number | null>(target);

  useEffect(() => {
    if (target === null) {
      setVal(null);
      return;
    }
    if (reduced) {
      setVal(target);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - t, 3);
      setVal(target * eased);
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, durationMs, reduced]);

  if (val === null) return '—';
  return val.toFixed(decimals);
}

export default function LearningPage() {
  const { showToast } = useToast();
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const [calibration, setCalibration] = useState<CalibrationEntry[]>([]);
  const [reliability, setReliability] = useState<ReliabilityHistory>({});
  const [metrics, setMetrics] = useState<LearningMetrics | null>(null);
  const [events, setEvents] = useState<LearningEvent[]>([]);
  const [sourcesSummary, setSourcesSummary] = useState<SourcesSummaryItem[]>([]);
  const [replay, setReplay] = useState<LearningReplayResponse | null>(null);
  const [correctionsOnly, setCorrectionsOnly] = useState(true);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadData = useCallback(() => {
    setLoading(true);
    setErrorMsg(null);
    Promise.all([
      api.getCalibration(),
      api.getReliability(),
      api.getMetrics(),
      api.getLearningEvents(),
      api.getSourcesSummary().catch(() => [] as SourcesSummaryItem[]),
      api.getLearningReplay().catch(() => null),
    ])
      .then(([cal, rel, met, evs, srcSum, rep]) => {
        setCalibration(cal);
        setReliability(rel);
        setMetrics(met);
        setEvents(evs);
        setSourcesSummary(srcSum);
        setReplay(rep);
        setLoading(false);
      })
      .catch((err: unknown) => {
        const msg =
          err instanceof Error ? err.message : 'Failed to load learning metrics.';
        setErrorMsg(msg);
        showToast(msg, 'error');
        setLoading(false);
      });
  }, [showToast]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const scoredCount = calibration.filter((c) => c.correct !== null).length;
  const sources = Object.keys(reliability);
  const changedEvents = events.filter((ev) => ev.new !== ev.old);
  const displayedEvents = (
    correctionsOnly
      ? changedEvents.filter((ev) => ev.new < ev.old)
      : changedEvents
  ).slice(0, 12);

  const accBefore = useFloatCountUp(
    metrics?.first_half.accuracy !== null && metrics?.first_half.accuracy !== undefined
      ? metrics.first_half.accuracy * 100
      : null,
    1
  );
  const accAfter = useFloatCountUp(
    metrics?.second_half.accuracy !== null && metrics?.second_half.accuracy !== undefined
      ? metrics.second_half.accuracy * 100
      : null,
    1
  );
  const brierBefore = useFloatCountUp(metrics?.first_half.brier ?? null, 3);
  const brierAfter = useFloatCountUp(metrics?.second_half.brier ?? null, 3);
  const eceBefore = useFloatCountUp(metrics?.first_half.ece ?? null, 3);
  const eceAfter = useFloatCountUp(metrics?.second_half.ece ?? null, 3);

  const accuracyData = BUCKETS.map((b) => {
    const inBucket = calibration.filter(
      (e) => e.correct !== null && e.confidence >= b.min && e.confidence < b.max
    );
    if (inBucket.length === 0) return null;
    const ok = inBucket.filter((e) => e.correct === true).length;
    return Math.round((ok / inBucket.length) * 100);
  });

  const calibrationData: ChartData<'bar' | 'line', (number | null)[], string> = {
    labels: BUCKETS.map((b) => b.label),
    datasets: [
      {
        type: 'bar',
        label: 'Actual Accuracy (%)',
        data: accuracyData,
        backgroundColor: 'rgba(56, 189, 248, 0.55)',
        borderColor: '#22d3ee',
        borderWidth: 1.5,
        borderRadius: 6,
      },
      {
        type: 'line',
        label: 'Ideal Calibration (%)',
        data: [10, 30, 50, 70, 90],
        borderColor: '#8b5cf6',
        backgroundColor: '#8b5cf6',
        borderDash: [5, 5],
        pointRadius: 3.5,
        tension: 0.15,
      },
    ],
  };

  const sharedScales = {
    gridColor: isLight ? 'rgba(15, 23, 42, 0.08)' : 'rgba(148, 163, 184, 0.12)',
    tickColor: isLight ? '#475569' : '#94a3b8',
    legendColor: isLight ? '#0f172a' : '#e8eef8',
    tooltipBg: isLight ? 'rgba(255, 255, 255, 0.96)' : 'rgba(15, 23, 42, 0.92)',
    tooltipTitle: isLight ? '#0f172a' : '#e8eef8',
    tooltipBody: isLight ? '#334155' : '#bae6fd',
  };

  const calibrationOptions: ChartOptions<'bar' | 'line'> = {
    responsive: true,
    maintainAspectRatio: false,
    scales: {
      y: {
        min: 0,
        max: 100,
        ticks: { color: sharedScales.tickColor },
        grid: { color: sharedScales.gridColor },
      },
      x: {
        ticks: { color: sharedScales.tickColor },
        grid: { color: sharedScales.gridColor },
      },
    },
    plugins: {
      legend: { labels: { color: sharedScales.legendColor } },
      tooltip: {
        backgroundColor: sharedScales.tooltipBg,
        borderColor: 'rgba(37, 99, 235, 0.35)',
        borderWidth: 1,
        titleColor: sharedScales.tooltipTitle,
        bodyColor: sharedScales.tooltipBody,
      },
    },
  };

  const maxLen = Math.max(1, ...sources.map((s) => reliability[s].length));
  const reliabilityData: ChartData<'line', number[], string> = {
    labels: Array.from({ length: maxLen }, (_, i) =>
      i === 0 ? 'Initial' : `Update ${i}`
    ),
    datasets: sources.map((source, idx) => {
      const color = SOURCE_COLORS[source] ?? `hsl(${(idx * 67) % 360}, 75%, 50%)`;
      return {
        label: source,
        data: reliability[source].map((p) => p.reliability),
        borderColor: color,
        backgroundColor: color,
        tension: 0.25,
        pointRadius: 3.5,
      };
    }),
  };

  const reliabilityOptions: ChartOptions<'line'> = {
    responsive: true,
    maintainAspectRatio: false,
    scales: {
      y: {
        min: 0,
        max: 1,
        ticks: { color: sharedScales.tickColor },
        grid: { color: sharedScales.gridColor },
      },
      x: {
        ticks: { color: sharedScales.tickColor },
        grid: { color: sharedScales.gridColor },
      },
    },
    plugins: {
      legend: { labels: { color: sharedScales.legendColor } },
      tooltip: {
        backgroundColor: sharedScales.tooltipBg,
        borderColor: 'rgba(37, 99, 235, 0.35)',
        borderWidth: 1,
        titleColor: sharedScales.tooltipTitle,
        bodyColor: sharedScales.tooltipBody,
      },
    },
  };

  return (
    <motion.div variants={staggerContainer} initial="hidden" animate="show">
      <motion.section variants={cardItem} className="page-header">
        <div>
          <h1 className="hero-title">Self-Learning Trust Engine</h1>
          <p className="subtitle">
            Improve confidence calibration and live source reliability weights using verified real-world outcomes.
          </p>
        </div>
        <motion.button
          type="button"
          className="btn"
          whileTap={{ scale: 0.96 }}
          onClick={loadData}
          disabled={loading}
        >
          {loading ? 'Refreshing...' : 'Refresh'}
        </motion.button>
      </motion.section>

      {errorMsg && <div className="banner-error">{errorMsg}</div>}

      {loading && calibration.length === 0 ? (
        <>
          <div className="card impact-card">
            <div className="skeleton skeleton-line" style={{ width: '35%', marginBottom: 14 }} />
            <div className="impact-grid">
              <div className="skeleton skeleton-box" style={{ height: 74 }} />
              <div className="skeleton skeleton-box" style={{ height: 74 }} />
              <div className="skeleton skeleton-box" style={{ height: 74 }} />
            </div>
          </div>
          <div className="charts-grid">
            <div className="card"><div className="skeleton skeleton-box" style={{ height: 300 }} /></div>
            <div className="card"><div className="skeleton skeleton-box" style={{ height: 300 }} /></div>
          </div>
        </>
      ) : (
        <>
          <motion.section variants={cardItem} className="card impact-card">
            <div className="chart-head">
              <h2>Learning Impact</h2>
              <span className="meta mono">
                Scored: {metrics?.total_scored ?? 0} · First half ({metrics?.first_half.count ?? 0}) vs Second half ({metrics?.second_half.count ?? 0}) · Calibration ×{metrics?.calibration_factor?.toFixed(3) ?? '1.000'}
              </span>
            </div>
            <div className="impact-grid">
              <div className="impact-metric">
                <span className="stat-label">Decision Accuracy</span>
                <div className="impact-values mono">
                  <span className="impact-before">
                    {accBefore === '—' ? '—' : `${accBefore}%`}
                  </span>
                  <span className="impact-arrow">&rarr;</span>
                  <span className="impact-after">
                    {accAfter === '—' ? '—' : `${accAfter}%`}
                  </span>
                </div>
              </div>
              <div className="impact-metric">
                <span className="stat-label">Brier Score (lower is better)</span>
                <div className="impact-values mono">
                  <span className="impact-before">{brierBefore}</span>
                  <span className="impact-arrow">&rarr;</span>
                  <span className="impact-after">{brierAfter}</span>
                </div>
              </div>
              <div className="impact-metric">
                <span className="stat-label">Expected Calibration Error (ECE)</span>
                <div className="impact-values mono">
                  <span className="impact-before">{eceBefore}</span>
                  <span className="impact-arrow">&rarr;</span>
                  <span className="impact-after">{eceAfter}</span>
                </div>
              </div>
            </div>
            {metrics?.calibration_bins && metrics.calibration_bins.length > 0 && (
              <div className="cal-bins-strip mono">
                <span className="stat-label">Per-Bucket Multipliers:</span>
                {metrics.calibration_bins.map((b) => (
                  <span key={b.bin_key} className="tag">
                    {b.bin_key}: &times;{b.multiplier.toFixed(2)} (n={b.sample_count})
                  </span>
                ))}
              </div>
            )}
          </motion.section>

          {sourcesSummary.length > 0 && (
            <motion.section variants={cardItem} className="card section-gap">
              <div className="chart-head">
                <h2>Source Trust Leaderboard (Live Weights Used by Engine)</h2>
                <span className="meta mono">{sourcesSummary.length} active sources</span>
              </div>
              <div className="source-leaderboard-grid">
                {sourcesSummary.map((s) => (
                  <div key={s.source} className="source-tile">
                    <div className="source-tile-head">
                      <span className="ev-source mono">{s.source}</span>
                      <span
                        className={`mono ${
                          s.delta > 0
                            ? 'stat-value-ok'
                            : s.delta < 0
                              ? 'stat-value-bad'
                              : 'muted'
                        }`}
                      >
                        {s.delta > 0 ? '+' : ''}
                        {(s.delta * 100).toFixed(1)}%
                      </span>
                    </div>
                    <div className="source-tile-val mono">
                      {(s.baseline_reliability * 100).toFixed(0)}% &rarr;{' '}
                      <strong>{(s.current_reliability * 100).toFixed(1)}%</strong>
                    </div>
                    <div className="conf-track" style={{ width: '100%' }}>
                      <div
                        className="conf-fill"
                        style={{ width: `${s.current_reliability * 100}%` }}
                      />
                    </div>
                    <span className="meta mono">{s.updates} outcome updates</span>
                  </div>
                ))}
              </div>
            </motion.section>
          )}

          <motion.div variants={cardItem} className="charts-grid section-gap">
            <section className="card">
              <div className="chart-head">
                <h2>Calibration (Confidence vs Accuracy)</h2>
                <span className="meta mono">
                  {scoredCount} scored / {calibration.length} total
                </span>
              </div>
              <div className="chart-wrap">
                <Chart type="bar" data={calibrationData} options={calibrationOptions} />
              </div>
            </section>

            <section className="card">
              <div className="chart-head">
                <h2>Source Reliability Over Time</h2>
                <span className="meta mono">{sources.length} sources</span>
              </div>
              <div className="chart-wrap">
                <Line data={reliabilityData} options={reliabilityOptions} />
              </div>
            </section>
          </motion.div>

          {replay && replay.count > 0 && (
            <motion.section variants={cardItem} className="card section-gap">
              <div className="chart-head">
                <h2>Counterfactual Learning Replay (Before vs After Calibration)</h2>
                <span className="meta mono">
                  Brier: {replay.before.brier ?? '—'} &rarr; {replay.after.brier ?? '—'} · ECE:{' '}
                  {replay.before.ece ?? '—'} &rarr; {replay.after.ece ?? '—'}
                </span>
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table>
                  <thead>
                    <tr>
                      <th>Case</th>
                      <th>Trace</th>
                      <th>Decision</th>
                      <th>Actual</th>
                      <th>Original Conf</th>
                      <th>Replayed Conf</th>
                      <th>Shift</th>
                      <th>Attribution</th>
                    </tr>
                  </thead>
                  <tbody>
                    {replay.items.map((item) => (
                      <tr key={item.trace_id}>
                        <td className="mono">{item.case_id}</td>
                        <td className="mono">
                          <Link to={`/trace/${item.trace_id}`}>{item.trace_id}</Link>
                        </td>
                        <td className="mono">{item.decision}</td>
                        <td>
                          <span className={item.correct ? 'pill pill-pass' : 'pill pill-fail'}>
                            {item.actual}
                          </span>
                        </td>
                        <td className="mono">{(item.original_confidence * 100).toFixed(1)}%</td>
                        <td className="mono">{(item.replayed_confidence * 100).toFixed(1)}%</td>
                        <td
                          className={`mono ${
                            item.confidence_shift < 0 ? 'stat-value-bad' : 'stat-value-ok'
                          }`}
                        >
                          {item.confidence_shift >= 0 ? '+' : ''}
                          {(item.confidence_shift * 100).toFixed(1)}%
                        </td>
                        <td>
                          {item.error_attribution.length > 0 ? (
                            <div className="tag-list">
                              {item.error_attribution.map((tag) => (
                                <span key={tag} className="tag tag-warn mono">
                                  {tag}
                                </span>
                              ))}
                            </div>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </motion.section>
          )}

          <motion.section variants={cardItem} className="card section-gap">
            <div className="chart-head">
              <h2>What the system learned</h2>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={correctionsOnly}
                    onChange={(e) => setCorrectionsOnly(e.target.checked)}
                  />
                  <span>Corrections only</span>
                </label>
                <span className="meta mono">
                  Showing {displayedEvents.length} of{' '}
                  {correctionsOnly
                    ? changedEvents.filter((e) => e.new < e.old).length
                    : changedEvents.length}
                </span>
              </div>
            </div>
            {displayedEvents.length === 0 ? (
              <p className="muted">
                {correctionsOnly
                  ? 'No corrections yet'
                  : 'No reliability updates recorded yet.'}
              </p>
            ) : (
              <ul className="learning-events-list">
                {displayedEvents.map((ev, idx) => {
                  const isDrop = ev.new < ev.old;
                  return (
                    <li key={`${ev.trace_id}-${ev.source}-${idx}`} className="learning-event-item">
                      <span className="ev-source mono">{ev.source}</span>
                      {isDrop ? (
                        <span className="mono event-delta">
                          <span className="muted">{ev.old.toFixed(2)}</span>{' '}
                          <span className="stat-value-bad">&darr; {ev.new.toFixed(2)}</span>
                        </span>
                      ) : (
                        <span className="mono event-delta stat-value-ok">
                          {ev.old.toFixed(2)} &rarr; {ev.new.toFixed(2)}
                        </span>
                      )}
                      <span className="event-reason">{ev.reason}</span>
                      <Link to={`/trace/${ev.trace_id}`} className="mono ev-id">
                        {ev.trace_id}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
          </motion.section>
        </>
      )}
    </motion.div>
  );
}
