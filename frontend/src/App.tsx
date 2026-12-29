import { Component, type ErrorInfo, type ReactNode, useState } from 'react';
import { Route, Routes } from 'react-router-dom';
import { RadioTower, RefreshCw, TriangleAlert } from 'lucide-react';
import { useApp } from './context/AppContext';
import Layout from './components/Layout';
import Dashboard from './pages/Dashboard';
import Environment from './pages/Environment';
import Computer from './pages/Computer';
import MemoryPage from './pages/Memory';
import AIPage from './pages/AIPage';
import Automation from './pages/Automation';
import Settings from './pages/Settings';
import { Spinner } from './components/ui';

class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  constructor(props: { children: ReactNode }) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('JARVIS UI error', error, info);
  }
  render() {
    if (this.state.error) {
      return (
        <div className="boot-screen">
          <div className="boot-card">
            <TriangleAlert size={30} />
            <h1>Interface error</h1>
            <p>The dashboard hit an unexpected error: {this.state.error.message}</p>
            <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
              <RefreshCw size={15} /> Reload interface
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function BootScreen() {
  const { booted, bootError, refreshBootstrap } = useApp();
  const [retrying, setRetrying] = useState(false);

  if (!booted) {
    return (
      <div className="boot-screen">
        <div className="boot-core" aria-hidden="true">
          <div className="boot-ring r1" />
          <div className="boot-ring r2" />
          <div className="boot-ring r3" />
          <div className="boot-letter">J</div>
        </div>
        <div className="boot-title">INITIALIZING JARVIS</div>
        <div className="boot-sub"><Spinner size={14} /> Connecting to local services…</div>
      </div>
    );
  }

  if (bootError) {
    return (
      <div className="boot-screen">
        <div className="boot-card">
          <div className="boot-error-icon"><RadioTower size={30} /></div>
          <div className="eyebrow">LOCAL SERVICE UNREACHABLE</div>
          <h1>JARVIS backend is not answering</h1>
          <p>{bootError}</p>
          <p className="boot-hint">Start the local backend with <code>python backend/run.py</code> (or run <code>start_jarvis.bat</code> on Windows) and make sure port 8000 is free. Then retry.</p>
          <button
            type="button" className="btn btn-primary"
            disabled={retrying}
            onClick={async () => { setRetrying(true); await refreshBootstrap(); setRetrying(false); }}
          >
            {retrying ? <Spinner size={15} /> : <RefreshCw size={15} />} Retry connection
          </button>
        </div>
      </div>
    );
  }
  return null;
}

function Shell() {
  const { booted, bootError } = useApp();
  if (!booted || bootError) return <BootScreen />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="environment" element={<Environment />} />
        <Route path="computer" element={<Computer />} />
        <Route path="memory" element={<MemoryPage />} />
        <Route path="ai" element={<AIPage />} />
        <Route path="automation" element={<Automation />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<Dashboard />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <Shell />
    </ErrorBoundary>
  );
}
