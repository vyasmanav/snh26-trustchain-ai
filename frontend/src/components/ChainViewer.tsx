import { Component, type ReactNode, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Canvas } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import { useReducedMotion } from 'framer-motion';
import { type ChainStatus, type Trace } from '../api';
import { isWebGLAvailable } from '../utils/webgl';
import { useTheme } from './ThemeContext';

interface ChainViewerProps {
  traces: Trace[];
  chainStatus: ChainStatus | null;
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

function PlainChainList({
  items,
}: {
  items: { trace: Trace; broken: boolean }[];
}) {
  return (
    <ul className="chain-fallback-list">
      {items.map(({ trace, broken }) => (
        <li key={trace.trace_id} className="chain-fallback-item">
          <Link to={`/trace/${trace.trace_id}`} className="mono ev-id">
            {trace.trace_id}
          </Link>
          <span className="muted mono">{trace.decision}</span>
          <span className="muted mono">{trace.hash.slice(0, 12)}...</span>
          <span className={broken ? 'pill pill-fail' : 'pill pill-pass'}>
            {broken ? 'BROKEN' : 'VALID'}
          </span>
        </li>
      ))}
    </ul>
  );
}

function ChainScene({
  items,
  onSelect,
  onHover,
}: {
  items: { trace: Trace; broken: boolean }[];
  onSelect: (traceId: string) => void;
  onHover: (item: { trace: Trace; broken: boolean } | null) => void;
}) {
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const spacing = 1.65;
  const startX = -((items.length - 1) * spacing) / 2;

  return (
    <>
      <ambientLight intensity={0.45} />
      <pointLight position={[6, 6, 6]} intensity={1.4} color="#38bdf8" />
      <pointLight position={[-6, -4, 4]} intensity={1.1} color="#8b5cf6" />

      {items.map((item, idx) => {
        const { trace, broken } = item;
        const x = startX + idx * spacing;
        const isHovered = hoveredId === trace.trace_id;
        const color = broken ? '#ef4444' : '#22c55e';
        const beamBroken = broken || (idx > 0 && items[idx - 1].broken);

        return (
          <group key={trace.trace_id}>
            {idx > 0 && (
              <mesh position={[x - spacing / 2, 0, 0]} rotation={[0, 0, Math.PI / 2]}>
                <cylinderGeometry args={[0.045, 0.045, spacing - 0.72, 12]} />
                <meshStandardMaterial
                  color={beamBroken ? '#ef4444' : '#38bdf8'}
                  emissive={beamBroken ? '#ef4444' : '#8b5cf6'}
                  emissiveIntensity={beamBroken ? 0.9 : 0.7}
                />
              </mesh>
            )}

            <mesh
              position={[x, 0, 0]}
              scale={isHovered ? 1.16 : 1}
              onClick={() => onSelect(trace.trace_id)}
              onPointerOver={(e) => {
                e.stopPropagation();
                setHoveredId(trace.trace_id);
                onHover(item);
                document.body.style.cursor = 'pointer';
              }}
              onPointerOut={() => {
                setHoveredId(null);
                onHover(null);
                document.body.style.cursor = 'auto';
              }}
            >
              <boxGeometry args={[0.72, 0.72, 0.72]} />
              <meshStandardMaterial
                color={color}
                emissive={color}
                emissiveIntensity={isHovered ? 1.25 : 0.75}
                roughness={0.25}
                metalness={0.35}
              />
            </mesh>
          </group>
        );
      })}

      <OrbitControls enableZoom={false} enablePan={false} autoRotate autoRotateSpeed={0.9} />
    </>
  );
}

export default function ChainViewer({ traces, chainStatus }: ChainViewerProps) {
  const navigate = useNavigate();
  const { theme } = useTheme();
  const reducedMotion = useReducedMotion();
  const webglOk = useMemo(() => isWebGLAvailable(), []);
  const [hoveredItem, setHoveredItem] = useState<{ trace: Trace; broken: boolean } | null>(null);
  const isLight = theme === 'light';

  const items = useMemo(() => {
    const brokenIdx =
      chainStatus && !chainStatus.valid && chainStatus.broken_at
        ? traces.findIndex((t) => t.trace_id === chainStatus.broken_at)
        : -1;
    return traces.map((trace, idx) => ({
      trace,
      broken: brokenIdx !== -1 && idx >= brokenIdx,
    }));
  }, [traces, chainStatus]);

  if (traces.length === 0) {
    return (
      <section className="card chain-viewer-card">
        <div className="chain-viewer-head">
          <h2>Audit Hash Chain (3D)</h2>
          <span className="muted">No traces yet — decide a case or run demo.</span>
        </div>
      </section>
    );
  }

  const fallback = <PlainChainList items={items} />;

  return (
    <section className="card chain-viewer-card">
      <div className="chain-viewer-head">
        <h2>Audit Hash Chain ({traces.length} SHA-256 Blocks)</h2>
        <div className="legend">
          <span className="legend-item">
            <span className="dot dot-green" />
            Valid
          </span>
          <span className="legend-item">
            <span className="dot dot-red" />
            Broken
          </span>
        </div>
      </div>

      {chainStatus && !chainStatus.valid && (
        <div className="chain-tamper-alert mono">
          <strong>Tamper Detected at {chainStatus.broken_at}:</strong>{' '}
          {chainStatus.broken_reason ?? 'Hash mismatch'}
          {chainStatus.expected_hash && chainStatus.actual_hash && (
            <div className="chain-tamper-hashes">
              <span>expected: {chainStatus.expected_hash.slice(0, 24)}...</span>
              <span>stored: {chainStatus.actual_hash.slice(0, 24)}...</span>
            </div>
          )}
        </div>
      )}

      {!webglOk || reducedMotion ? (
        fallback
      ) : (
        <WebGLErrorBoundary fallback={fallback}>
          <div className="chain-canvas-wrap" style={{ position: 'relative' }}>
            <Canvas
              camera={{ position: [0, 1.8, 7.5], fov: 45 }}
              style={{ background: isLight ? '#eef2f7' : '#050810' }}
            >
              <ChainScene
                items={items}
                onSelect={(id) => navigate(`/trace/${id}`)}
                onHover={setHoveredItem}
              />
            </Canvas>
            <div className="chain-hover-hud mono">
              {hoveredItem ? (
                <>
                  <span style={{ color: 'var(--accent)', fontWeight: 700 }}>
                    {hoveredItem.trace.trace_id}
                  </span>
                  <span>{hoveredItem.trace.decision}</span>
                  <span>{Math.round(hoveredItem.trace.confidence * 100)}% conf</span>
                  <span>hash:{hoveredItem.trace.hash.slice(0, 10)}...</span>
                  <span className={hoveredItem.broken ? 'pill pill-fail' : 'pill pill-pass'}>
                    {hoveredItem.broken ? 'BROKEN' : 'VALID'}
                  </span>
                </>
              ) : (
                <span className="muted">Hover a block to inspect hash · Click to open trace</span>
              )}
            </div>
          </div>
        </WebGLErrorBoundary>
      )}
    </section>
  );
}
