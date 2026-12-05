import { Component, type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import ForceGraph3D from 'react-force-graph-3d';
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape';
import { type TraceDetail } from '../api';
import { isWebGLAvailable } from '../utils/webgl';
import { useTheme } from './ThemeContext';

interface GraphNode {
  id: string;
  label: string;
  kind: 'evidence' | 'claim' | 'policy' | 'decision';
  color: string;
  val: number;
  subtitle?: string;
  description?: string;
}

interface GraphLink {
  source: string;
  target: string;
  edgeKind: 'supports' | 'contradicts' | 'policy_failed';
  color: string;
}

class WebGLErrorBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) return this.props.fallback;
    return this.props.children;
  }
}

function CytoscapeFallback({ detail, isLight }: { detail: TraceDetail; isLight: boolean }) {
  const graphRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);

  useEffect(() => {
    if (!graphRef.current) return;
    const { trace, evidence } = detail;
    const elements: ElementDefinition[] = [];
    const addedNodes = new Set<string>();

    const addNode = (nodeId: string, label: string, kind: string) => {
      if (addedNodes.has(nodeId)) return;
      addedNodes.add(nodeId);
      elements.push({ data: { id: nodeId, label, kind } });
    };

    const decisionId = `DEC:${trace.decision}`;
    addNode(decisionId, trace.decision, 'decision');

    for (const ev of evidence) {
      addNode(ev.id, `${ev.id}\n(${ev.source})`, 'evidence');
    }
    for (const evId of trace.evidence_used) {
      addNode(evId, evId, 'evidence');
    }

    for (const step of trace.reasoning_steps) {
      const claimId = `CLM:${step.step}`;
      const shortClaim =
        step.claim.length > 34 ? `${step.claim.slice(0, 31)}...` : step.claim;
      addNode(claimId, `S${step.step}: ${shortClaim}`, 'claim');
      elements.push({
        data: {
          id: `edge-${claimId}-${decisionId}`,
          source: claimId,
          target: decisionId,
          edgeKind: 'supports',
        },
      });
      for (const cite of step.cites) {
        addNode(cite, cite, 'evidence');
        elements.push({
          data: {
            id: `edge-${cite}-${claimId}`,
            source: cite,
            target: claimId,
            edgeKind: 'supports',
          },
        });
      }
    }

    trace.policy_checks.forEach((check, idx) => {
      const ruleId = `POL:${idx}`;
      addNode(ruleId, check.rule, 'policy');
      elements.push({
        data: {
          id: `edge-${ruleId}-${decisionId}`,
          source: ruleId,
          target: decisionId,
          edgeKind: check.passed ? 'supports' : 'policy_failed',
        },
      });
    });

    trace.conflicts.forEach((conflict, idx) => {
      if (conflict.between.length >= 2) {
        const [a, b] = conflict.between;
        addNode(a, a, 'evidence');
        addNode(b, b, 'evidence');
        elements.push({
          data: {
            id: `edge-conflict-${idx}-${a}-${b}`,
            source: a,
            target: b,
            edgeKind: 'contradicts',
          },
        });
      }
    });

    const cy = cytoscape({
      container: graphRef.current,
      elements,
      style: [
        {
          selector: 'node',
          style: {
            label: 'data(label)',
            color: isLight ? '#0f172a' : '#e5e7eb',
            'font-size': '10px',
            'text-valign': 'center',
            'text-halign': 'center',
            'text-wrap': 'wrap',
            'text-max-width': '95px',
            'background-color': isLight ? '#ffffff' : '#1e293b',
            'border-width': 1.5,
            'border-color': isLight ? '#94a3b8' : '#475569',
            width: 'label',
            height: 'label',
            padding: '7px',
            shape: 'round-rectangle',
          },
        },
        {
          selector: 'node[kind = "evidence"]',
          style: {
            'background-color': isLight ? '#eff6ff' : '#0f2942',
            'border-color': isLight ? '#2563eb' : '#38bdf8',
          },
        },
        {
          selector: 'node[kind = "claim"]',
          style: {
            'background-color': isLight ? '#f8fafc' : '#1e293b',
            'border-color': isLight ? '#64748b' : '#94a3b8',
          },
        },
        {
          selector: 'node[kind = "policy"]',
          style: {
            'background-color': isLight ? '#fffbeb' : '#27221b',
            'border-color': isLight ? '#d97706' : '#f59e0b',
          },
        },
        {
          selector: 'node[kind = "decision"]',
          style: {
            'background-color': isLight ? '#ecfdf5' : '#14532d',
            'border-color': isLight ? '#059669' : '#22c55e',
            'font-weight': 'bold',
          },
        },
        {
          selector: 'edge',
          style: {
            width: 2,
            'curve-style': 'bezier',
            'target-arrow-shape': 'triangle',
            'arrow-scale': 0.8,
          },
        },
        {
          selector: 'edge[edgeKind = "supports"]',
          style: { 'line-color': '#22c55e', 'target-arrow-color': '#22c55e' },
        },
        {
          selector: 'edge[edgeKind = "contradicts"]',
          style: {
            'line-color': '#ef4444',
            'target-arrow-color': '#ef4444',
            'source-arrow-shape': 'triangle',
            'source-arrow-color': '#ef4444',
            'line-style': 'dashed',
          },
        },
        {
          selector: 'edge[edgeKind = "policy_failed"]',
          style: { 'line-color': '#f59e0b', 'target-arrow-color': '#f59e0b' },
        },
      ],
      layout: {
        name: 'cose',
        animate: false,
        fit: true,
        padding: 20,
        nodeRepulsion: () => 8000,
      },
    });

    cy.fit(undefined, 20);
    cy.center();
    cyRef.current = cy;

    const handleResize = () => {
      cy.resize();
      cy.fit(undefined, 20);
      cy.center();
    };
    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      if (cyRef.current) {
        cyRef.current.destroy();
        cyRef.current = null;
      }
    };
  }, [detail, isLight]);

  return <div ref={graphRef} className="graph-canvas graph-canvas-tall" />;
}

export default function EvidenceGraph3D({
  detail,
  mode = '3d',
}: {
  detail: TraceDetail;
  mode?: '3d' | '2d';
}) {
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(760);
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const webglOk = useMemo(() => isWebGLAvailable(), []);

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const updateWidth = () => {
      if (el.clientWidth > 0) setWidth(el.clientWidth);
    };
    updateWidth();
    const ro = new ResizeObserver(updateWidth);
    ro.observe(el);
    return () => ro.disconnect();
  }, [selected, mode]);

  const graphData = useMemo(() => {
    const { trace, evidence } = detail;
    const nodes: GraphNode[] = [];
    const links: GraphLink[] = [];
    const nodeMap = new Set<string>();

    const addNode = (node: GraphNode) => {
      if (nodeMap.has(node.id)) return;
      nodeMap.add(node.id);
      nodes.push(node);
    };

    const decisionColor =
      trace.decision === 'APPROVE'
        ? '#22c55e'
        : trace.decision === 'REJECT'
          ? '#ef4444'
          : '#f59e0b';

    const decisionId = `DEC:${trace.decision}`;
    addNode({
      id: decisionId,
      label: trace.decision,
      kind: 'decision',
      color: decisionColor,
      val: 11,
      subtitle: `Confidence ${Math.round(trace.confidence * 100)}%`,
      description: `Final underwriting decision: ${trace.decision}`,
    });

    for (const ev of evidence) {
      const rel = ev.learned_reliability ?? ev.source_reliability;
      addNode({
        id: ev.id,
        label: `${ev.id} (${ev.source})`,
        kind: 'evidence',
        color: '#38bdf8',
        val: 3 + rel * 10,
        subtitle: `${ev.source} · Reliability ${Math.round(rel * 100)}%`,
        description: ev.content,
      });
    }

    for (const evId of trace.evidence_used) {
      addNode({
        id: evId,
        label: evId,
        kind: 'evidence',
        color: '#38bdf8',
        val: 6,
      });
    }

    for (const step of trace.reasoning_steps) {
      const claimId = `CLM:${step.step}`;
      addNode({
        id: claimId,
        label: `Step ${step.step}`,
        kind: 'claim',
        color: '#8b5cf6',
        val: 6,
        subtitle: `Cites: ${step.cites.join(', ') || 'None'}`,
        description: step.claim,
      });
      links.push({
        source: claimId,
        target: decisionId,
        edgeKind: 'supports',
        color: '#22c55e',
      });
      for (const cite of step.cites) {
        addNode({
          id: cite,
          label: cite,
          kind: 'evidence',
          color: '#38bdf8',
          val: 6,
        });
        links.push({
          source: cite,
          target: claimId,
          edgeKind: 'supports',
          color: '#22c55e',
        });
      }
    }

    trace.policy_checks.forEach((check, idx) => {
      const ruleId = `POL:${idx}`;
      addNode({
        id: ruleId,
        label: check.rule,
        kind: 'policy',
        color: check.passed ? '#22d3ee' : '#f59e0b',
        val: 6,
        subtitle: check.passed ? 'Policy Passed' : 'Policy Failed',
        description: check.detail || check.rule,
      });
      links.push({
        source: ruleId,
        target: decisionId,
        edgeKind: check.passed ? 'supports' : 'policy_failed',
        color: check.passed ? '#22c55e' : '#f59e0b',
      });
    });

    trace.conflicts.forEach((conflict) => {
      if (conflict.between.length >= 2) {
        const [a, b] = conflict.between;
        addNode({ id: a, label: a, kind: 'evidence', color: '#38bdf8', val: 6 });
        addNode({ id: b, label: b, kind: 'evidence', color: '#38bdf8', val: 6 });
        links.push({
          source: a,
          target: b,
          edgeKind: 'contradicts',
          color: '#ef4444',
        });
      }
    });

    return { nodes, links };
  }, [detail]);

  const fallback = <CytoscapeFallback detail={detail} isLight={isLight} />;

  if (!webglOk || mode === '2d') {
    return fallback;
  }

  return (
    <WebGLErrorBoundary fallback={fallback}>
      <div className={`graph-3d-layout ${selected ? 'has-selection' : ''}`}>
        <div ref={wrapRef} className="graph-3d-wrap">
          <ForceGraph3D
            width={width}
            height={360}
            graphData={graphData}
            backgroundColor={isLight ? '#f1f5f9' : '#050810'}
            nodeLabel={(n) => (n as GraphNode).label}
            nodeColor={(n) => (n as GraphNode).color}
            nodeVal={(n) => (n as GraphNode).val}
            linkColor={(l) => (l as GraphLink).color}
            linkWidth={1.6}
            linkDirectionalParticles={(l) =>
              (l as GraphLink).edgeKind === 'supports' ? 3 : 0
            }
            linkDirectionalParticleWidth={2.2}
            linkDirectionalParticleSpeed={0.006}
            linkDirectionalParticleColor={() => '#4ade80'}
            onNodeClick={(node) => setSelected(node as GraphNode)}
          />
        </div>

        {selected && (
          <aside className="node-side-card">
            <div className="node-side-head">
              <span className="tag mono">{selected.kind}</span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setSelected(null)}
              >
                Close
              </button>
            </div>
            <div className="node-side-title">{selected.label}</div>
            {selected.subtitle && (
              <div className="mono" style={{ fontSize: 12, color: 'var(--accent)' }}>
                {selected.subtitle}
              </div>
            )}
            {selected.description && (
              <p className="node-side-detail">{selected.description}</p>
            )}
          </aside>
        )}
      </div>
    </WebGLErrorBoundary>
  );
}
