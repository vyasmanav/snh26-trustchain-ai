import { useEffect, useState } from 'react';
import { api, type CasePreset, type Claim, type CreateCaseResponse } from '../api';
import { useToast } from './ToastContext';

interface EditableEvidence {
  type: string;
  source: string;
  source_reliability: number;
  content: string;
  monthly_income: string;
  emi: string;
  credit_score: string;
  employment_years: string;
}

const SOURCE_DEFAULTS: Record<string, number> = {
  credit_bureau: 0.9,
  bank: 0.85,
  id_provider: 0.85,
  salary_slip: 0.7,
  tax_return: 0.88,
  applicant_stated: 0.45,
};

function makeEmptyEvidence(): EditableEvidence {
  return {
    type: 'bank_statement',
    source: 'bank',
    source_reliability: 0.85,
    content: '',
    monthly_income: '',
    emi: '',
    credit_score: '',
    employment_years: '',
  };
}

export default function NewCaseModal({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (res: CreateCaseResponse) => void;
}) {
  const { showToast } = useToast();
  const [presets, setPresets] = useState<CasePreset[]>([]);
  const [applicantName, setApplicantName] = useState('');
  const [loanAmount, setLoanAmount] = useState('450000');
  const [evidenceList, setEvidenceList] = useState<EditableEvidence[]>([
    {
      type: 'bank_statement',
      source: 'bank',
      source_reliability: 0.85,
      content: '6-month bank statement with 95000 monthly credits and 14000 EMI.',
      monthly_income: '95000',
      emi: '14000',
      credit_score: '',
      employment_years: '',
    },
    {
      type: 'credit_report',
      source: 'credit_bureau',
      source_reliability: 0.9,
      content: 'Credit bureau report showing score 755 and 14000 active EMI.',
      monthly_income: '',
      emi: '14000',
      credit_score: '755',
      employment_years: '',
    },
  ]);
  const [submitting, setSubmitting] = useState(false);
  const [extractingIdx, setExtractingIdx] = useState<number | null>(null);

  useEffect(() => {
    if (!open) return;
    api
      .getPresets()
      .then(setPresets)
      .catch(() => {
        // presets are optional convenience
      });
  }, [open]);

  if (!open) return null;

  const applyPreset = (preset: CasePreset) => {
    setApplicantName(preset.applicant_name);
    setLoanAmount(String(preset.loan_amount));
    setEvidenceList(
      preset.evidence.map((ev) => {
        const getClaim = (field: string) => {
          const found = ev.claims.find((c) => c.field === field);
          return found ? String(found.value) : '';
        };
        return {
          type: ev.type,
          source: ev.source,
          source_reliability: ev.source_reliability,
          content: ev.content,
          monthly_income: getClaim('monthly_income'),
          emi: getClaim('emi'),
          credit_score: getClaim('credit_score'),
          employment_years: getClaim('employment_years'),
        };
      })
    );
  };

  const updateRow = (idx: number, patch: Partial<EditableEvidence>) => {
    setEvidenceList((prev) =>
      prev.map((row, i) => (i === idx ? { ...row, ...patch } : row))
    );
  };

  const handleUploadDoc = (idx: number, file: File | undefined) => {
    if (!file) return;
    setExtractingIdx(idx);
    api
      .uploadDocument(file)
      .then((res) => {
        setExtractingIdx(null);
        const patch: Partial<EditableEvidence> = {
          content: res.extracted_text.slice(0, 500),
        };
        for (const c of res.claims) {
          if (c.field === 'monthly_income') patch.monthly_income = String(c.value);
          if (c.field === 'emi') patch.emi = String(c.value);
          if (c.field === 'credit_score') patch.credit_score = String(c.value);
          if (c.field === 'employment_years') patch.employment_years = String(c.value);
        }
        updateRow(idx, patch);
        showToast(
          `Parsed ${res.filename}: extracted ${res.claims.length} claim(s).`,
          'success'
        );
      })
      .catch((err: unknown) => {
        setExtractingIdx(null);
        showToast(err instanceof Error ? err.message : 'Document upload failed.', 'error');
      });
  };

  const handleExtractClaims = (idx: number) => {
    const row = evidenceList[idx];
    if (!row || !row.content.trim()) {
      showToast('Paste document text in Evidence Summary first.', 'info');
      return;
    }
    setExtractingIdx(idx);
    api
      .extractClaims(row.content)
      .then((res) => {
        setExtractingIdx(null);
        if (res.claims.length === 0) {
          showToast('No numeric claims matched; enter fields manually.', 'info');
          return;
        }
        const patch: Partial<EditableEvidence> = {};
        for (const c of res.claims) {
          if (c.field === 'monthly_income') patch.monthly_income = String(c.value);
          if (c.field === 'emi') patch.emi = String(c.value);
          if (c.field === 'credit_score') patch.credit_score = String(c.value);
          if (c.field === 'employment_years') patch.employment_years = String(c.value);
        }
        updateRow(idx, patch);
        showToast(`Extracted ${res.claims.length} claim(s) from text.`, 'success');
      })
      .catch(() => {
        setExtractingIdx(null);
      });
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const amount = Number(loanAmount);
    if (!applicantName.trim() || !Number.isFinite(amount) || amount <= 0) {
      showToast('Enter a valid applicant name and loan amount.', 'error');
      return;
    }

    const mappedEvidence = evidenceList
      .filter((row) => row.content.trim().length > 0)
      .map((row) => {
        const claims: Claim[] = [];
        const numericPairs: [string, string][] = [
          ['monthly_income', row.monthly_income],
          ['emi', row.emi],
          ['credit_score', row.credit_score],
          ['employment_years', row.employment_years],
        ];
        for (const [field, raw] of numericPairs) {
          const num = Number(raw);
          if (raw.trim() !== '' && Number.isFinite(num)) {
            claims.push({ field, value: num });
          }
        }
        return {
          type: row.type,
          source: row.source,
          source_reliability: row.source_reliability,
          content: row.content.trim(),
          claims,
        };
      });

    if (mappedEvidence.length === 0) {
      showToast('Add at least one evidence item with description.', 'error');
      return;
    }

    setSubmitting(true);
    api
      .createCase({
        applicant_name: applicantName.trim(),
        loan_amount: amount,
        auto_decide: true,
        evidence: mappedEvidence,
      })
      .then((res) => {
        setSubmitting(false);
        showToast(
          `Case ${res.case.case_id} audited: ${res.trace?.decision ?? 'CREATED'}`,
          'success'
        );
        onCreated(res);
        onClose();
      })
      .catch((err: unknown) => {
        setSubmitting(false);
        showToast(
          err instanceof Error ? err.message : 'Failed to create custom case.',
          'error'
        );
      });
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="New Underwriting Case">
      <div className="modal-panel card">
        <div className="modal-head">
          <div>
            <h2>New Underwriting Case &amp; Adversarial Lab</h2>
            <p className="muted">
              Load an adversarial test scenario or author custom evidence to audit live.
            </p>
          </div>
          <button type="button" className="btn btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        {presets.length > 0 && (
          <div className="preset-section">
            <span className="stat-label">Adversarial Presets</span>
            <div className="preset-grid">
              {presets.map((p) => (
                <button
                  key={p.preset_id}
                  type="button"
                  className="preset-card"
                  onClick={() => applyPreset(p)}
                >
                  <div className="preset-title">{p.title}</div>
                  <div className="preset-desc">{p.description}</div>
                </button>
              ))}
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit} className="modal-form">
          <div className="form-row-2">
            <label className="field-label">
              <span>Applicant Name</span>
              <input
                type="text"
                className="input"
                placeholder="e.g., Devansh Kapoor"
                value={applicantName}
                onChange={(e) => setApplicantName(e.target.value)}
                required
              />
            </label>
            <label className="field-label">
              <span>Loan Amount</span>
              <input
                type="number"
                min={1000}
                step={1000}
                className="input mono"
                value={loanAmount}
                onChange={(e) => setLoanAmount(e.target.value)}
                required
              />
            </label>
          </div>

          <div className="evidence-builder-head">
            <span className="stat-label">Evidence Items ({evidenceList.length})</span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setEvidenceList((prev) => [...prev, makeEmptyEvidence()])}
            >
              + Add Evidence
            </button>
          </div>

          <div className="evidence-builder-list">
            {evidenceList.map((row, idx) => (
              <div key={idx} className="evidence-builder-card">
                <div className="form-row-3">
                  <label className="field-label">
                    <span>Document Type</span>
                    <select
                      className="input"
                      value={row.type}
                      onChange={(e) => updateRow(idx, { type: e.target.value })}
                    >
                      <option value="bank_statement">bank_statement</option>
                      <option value="credit_report">credit_report</option>
                      <option value="salary_slip">salary_slip</option>
                      <option value="tax_return">tax_return</option>
                      <option value="id_proof">id_proof</option>
                    </select>
                  </label>
                  <label className="field-label">
                    <span>Source Provenance</span>
                    <select
                      className="input"
                      value={row.source}
                      onChange={(e) => {
                        const src = e.target.value;
                        updateRow(idx, {
                          source: src,
                          source_reliability: SOURCE_DEFAULTS[src] ?? 0.5,
                        });
                      }}
                    >
                      <option value="credit_bureau">credit_bureau</option>
                      <option value="bank">bank</option>
                      <option value="tax_return">tax_return</option>
                      <option value="id_provider">id_provider</option>
                      <option value="salary_slip">salary_slip</option>
                      <option value="applicant_stated">applicant_stated</option>
                    </select>
                  </label>
                  <label className="field-label">
                    <span>Reliability ({Math.round(row.source_reliability * 100)}%)</span>
                    <input
                      type="range"
                      min={0.1}
                      max={0.95}
                      step={0.05}
                      value={row.source_reliability}
                      onChange={(e) =>
                        updateRow(idx, { source_reliability: Number(e.target.value) })
                      }
                    />
                  </label>
                </div>

                <div className="field-label">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span>Evidence Text / Document Upload (.pdf, .txt, .csv, .json)</span>
                    <div style={{ display: 'flex', gap: 6 }}>
                      <label className="btn btn-sm" style={{ margin: 0 }}>
                        <span>Upload File</span>
                        <input
                          type="file"
                          accept=".pdf,.txt,.csv,.json"
                          style={{ display: 'none' }}
                          onChange={(e) => {
                            handleUploadDoc(idx, e.target.files?.[0]);
                            e.target.value = '';
                          }}
                        />
                      </label>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => handleExtractClaims(idx)}
                        disabled={extractingIdx === idx}
                      >
                        {extractingIdx === idx ? 'Parsing...' : 'Auto-Extract Claims'}
                      </button>
                    </div>
                  </div>
                  <input
                    type="text"
                    className="input"
                    placeholder="e.g., Bank feed shows Rs 95,000 monthly salary, 14,000 EMI, score 760..."
                    value={row.content}
                    onChange={(e) => updateRow(idx, { content: e.target.value })}
                  />
                </div>

                <div className="form-row-4">
                  <label className="field-label">
                    <span>Monthly Income</span>
                    <input
                      type="number"
                      className="input mono"
                      placeholder="optional"
                      value={row.monthly_income}
                      onChange={(e) => updateRow(idx, { monthly_income: e.target.value })}
                    />
                  </label>
                  <label className="field-label">
                    <span>Monthly EMI</span>
                    <input
                      type="number"
                      className="input mono"
                      placeholder="optional"
                      value={row.emi}
                      onChange={(e) => updateRow(idx, { emi: e.target.value })}
                    />
                  </label>
                  <label className="field-label">
                    <span>Credit Score</span>
                    <input
                      type="number"
                      className="input mono"
                      placeholder="300-900"
                      value={row.credit_score}
                      onChange={(e) => updateRow(idx, { credit_score: e.target.value })}
                    />
                  </label>
                  <label className="field-label">
                    <span>Employment Yrs</span>
                    <input
                      type="number"
                      step="0.5"
                      className="input mono"
                      placeholder="optional"
                      value={row.employment_years}
                      onChange={(e) => updateRow(idx, { employment_years: e.target.value })}
                    />
                  </label>
                </div>

                {evidenceList.length > 1 && (
                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      onClick={() =>
                        setEvidenceList((prev) => prev.filter((_, i) => i !== idx))
                      }
                    >
                      Remove
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="modal-actions">
            <button type="button" className="btn" onClick={onClose} disabled={submitting}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Auditing Decision...' : 'Create & Audit Decision'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
