import { useCallback, useEffect, useState } from 'react';
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { AnimatePresence, MotionConfig, motion } from 'framer-motion';
import { api, type ChainStatus } from './api';
import { ThemeProvider, useTheme } from './components/ThemeContext';
import { ToastProvider } from './components/ToastContext';
import AnalyticsPage from './pages/AnalyticsPage';
import CasesPage from './pages/CasesPage';
import LearningPage from './pages/LearningPage';
import TracePage from './pages/TracePage';

function AppShell() {
  const location = useLocation();
  const { theme, toggleTheme } = useTheme();
  const [chainStatus, setChainStatus] = useState<ChainStatus | null>(null);

  const refreshChain = useCallback(() => {
    let active = true;
    api
      .verifyChain()
      .then((status) => {
        if (active) setChainStatus(status);
      })
      .catch(() => {
        if (active) setChainStatus(null);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    return refreshChain();
  }, [location.pathname, refreshChain]);

  useEffect(() => {
    const handler = () => refreshChain();
    window.addEventListener('trustchain:refresh', handler);
    return () => window.removeEventListener('trustchain:refresh', handler);
  }, [refreshChain]);

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="topbar-left">
            <Link to="/cases" className="brand">
              <span className="brand-dot" />
              <span>TrustChain AI</span>
              <span className="brand-tag mono">AUDIT ENGINE</span>
            </Link>
            <nav className="nav">
              <NavLink
                to="/cases"
                className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
              >
                Audit Queue
              </NavLink>
              <NavLink
                to="/compare"
                className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
              >
                Time Machine &amp; Recall
              </NavLink>
              <NavLink
                to="/learning"
                className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
              >
                Trust Engine
              </NavLink>
            </nav>
          </div>

          <div className="topbar-right">
            <button
              type="button"
              className="btn btn-sm"
              onClick={toggleTheme}
              title={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            >
              {theme === 'light' ? 'Dark Mode' : 'Light Mode'}
            </button>
            {chainStatus && (
              <span
                className={`chain-badge mono ${
                  chainStatus.valid ? 'chain-valid' : 'chain-broken'
                }`}
                title={
                  chainStatus.valid
                    ? 'Hash chain verified'
                    : `Broken at ${chainStatus.broken_at ?? 'unknown'}`
                }
              >
                {chainStatus.valid ? `Chain Valid (${chainStatus.count})` : 'Chain Broken'}
              </span>
            )}
          </div>
        </div>
      </header>

      <main className="container">
        <AnimatePresence mode="wait">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.16, ease: 'easeOut' }}
          >
            <Routes location={location}>
              <Route path="/" element={<Navigate to="/cases" replace />} />
              <Route path="/cases" element={<CasesPage />} />
              <Route path="/compare" element={<AnalyticsPage />} />
              <Route path="/trace/:id" element={<TracePage />} />
              <Route path="/learning" element={<LearningPage />} />
              <Route path="*" element={<Navigate to="/cases" replace />} />
            </Routes>
          </motion.div>
        </AnimatePresence>
      </main>
    </>
  );
}

export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <ThemeProvider>
        <ToastProvider>
          <AppShell />
        </ToastProvider>
      </ThemeProvider>
    </MotionConfig>
  );
}
