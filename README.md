# TrustChain AI

Self-auditing loan underwriting decision engine built for SNH'26 (AI Track / SNH-AI-05).

## Core Engines

1. **AI Courtroom** (`backend/courtroom.py`, `POST /traces/{trace_id}/courtroom`): Three specialized agents—**Prosecutor** (risk challenger), **Defense Counsel** (decision advocate), and **Judge & Investigator** (arbiter)—cross-examine cited evidence, conflicts, and policy margins to issue an `UPHOLD`, `REMAND_FOR_REVIEW`, or `OVERTURN_TO_REVIEW` ruling with a burden-of-proof score.
2. **Decision Time Machine** (`GET /time-machine/{case_id}`): Replays and compares historical decision snapshots (`v1, v2, ...`) and contrasts **Untrained Initial Weights (`t=0`)** against the **Learned Trust Engine (`t=now`)** side-by-side.
3. **What-If Simulator & Tipping Points** (`POST /traces/{trace_id}/counterfactual`, `GET /traces/{trace_id}/tipping-points`): Interactively test conflict resolution, dropping weak sources, policy profiles (`standard` / `conservative` / `growth`), or numeric overrides, with auto-discovered minimal tipping points.
4. **Decision Recall Engine** (`POST /recall/scan`): Scans every historical trace to detect blast radius whenever an evidence source degrades or a document is flagged faulty, simulating quarantined verdicts and recommending recall actions.
5. **Self-Learning Trust Engine** (`backend/learning.py`): Uses verified real-world outcomes (`REPAID` / `DEFAULTED`) to attribute errors, penalize overruled conflicting claims rather than rewarding them, update live `source_reliability` and `calibration_factor`, and measure Brier Score & Expected Calibration Error (ECE).

## Supporting Capabilities

- **Raw-Text Claim Extractor** (`backend/parser.py`, `POST /cases/extract-claims`): Parses unstructured bank/payslip/bureau text snippets into structured quantitative claims inside the New Case modal.
- **Cryptographic Hash Chain & Evidence Merkle Root** (`backend/chain.py`): SHA-256 linked trace ledger + binary SHA-256 Merkle root over evidence items, tamper simulation/repair, and downloadable JSON/Markdown audit briefs.
- **Portfolio Policy Stress Test** (`POST /analytics/stress-test`): Live sliders to re-evaluate all cases under stricter or looser DTI, credit score, tenure, and LTI thresholds.
- **Light-First Theme UI** (`frontend/src/`): React 19 + TypeScript workbench with Light/Dark mode toggle, 3D SHA-256 chain viewer (`@react-three/fiber`), toggleable 3D ForceGraph / 2D Cytoscape evidence graph, and Chart.js calibration analytics.

## Local Setup

### Backend (`http://localhost:8000`)

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `backend/.env.example` to `backend/.env` and set `GEMINI_API_KEY` and `GEMINI_MODELS`, then start FastAPI:

```bash
python -m uvicorn main:app --reload --port 8000
```

### Frontend (`http://localhost:4200`)

```bash
cd frontend
npm install
npm run dev -- --port 4200
```

### Tests

```bash
cd backend
python -m unittest discover -s tests -v
```
