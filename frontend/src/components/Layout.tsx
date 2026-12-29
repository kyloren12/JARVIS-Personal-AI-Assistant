import { useEffect, useMemo, useRef, useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  Bell, BellOff, BrainCircuit, Check, CheckCheck, Cpu, Eye, LayoutDashboard, Maximize2, Minimize2,
  Monitor, OctagonX, Play, Settings as SettingsIcon, ShieldAlert, Trash2, Volume2, VolumeX, Workflow, X, Zap,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { formatRelative, prettyJson, titleCase } from '../api';
import { Badge, ConfirmDialog, Modal, Spinner, StatusDot, ToastStack } from './ui';

const NAV_ITEMS = [
  { to: '/', label: 'Command Center', icon: LayoutDashboard, end: true },
  { to: '/environment', label: 'Environment', icon: Eye },
  { to: '/computer', label: 'Computer', icon: Monitor },
  { to: '/memory', label: 'Memory', icon: BrainCircuit },
  { to: '/ai', label: 'AI Core', icon: Cpu },
  { to: '/automation', label: 'Automation', icon: Workflow },
  { to: '/settings', label: 'Settings', icon: SettingsIcon },
];

function BrandMark() {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg viewBox="0 0 40 40" width="34" height="34">
        <polygon points="20,2 37,11 37,29 20,38 3,29 3,11" className="brand-hex" />
        <polygon points="20,7 32,13.5 32,26.5 20,33 8,26.5 8,13.5" className="brand-hex-inner" />
        <circle cx="20" cy="20" r="5.5" className="brand-core" />
        <path d="M20 5 L20 11 M20 29 L20 35 M5 12 L10 15 M30 25 L35 28" className="brand-rays" />
      </svg>
    </span>
  );
}

function Sidebar() {
  const { version, wsConnected, emergencyStop } = useApp();
  return (
    <aside className="sidebar" aria-label="Main navigation">
      <nav className="nav-list">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
              <span className="nav-icon"><Icon size={19} strokeWidth={1.7} /></span>
              <span className="nav-label">{item.label}</span>
              <span className="nav-marker" aria-hidden="true" />
            </NavLink>
          );
        })}
      </nav>
      <div className="sidebar-foot">
        <div className="rail-status">
          <div className="rail-status-row">
            <StatusDot tone={wsConnected ? 'green' : 'amber'} pulse={wsConnected} />
            <span>{wsConnected ? 'LINK STABLE' : 'RECONNECTING'}</span>
          </div>
          <div className="rail-status-row">
            <StatusDot tone={emergencyStop ? 'red' : 'cyan'} pulse={emergencyStop} />
            <span>{emergencyStop ? 'STOP ACTIVE' : 'SYSTEMS NOMINAL'}</span>
          </div>
          <div className="rail-version">JARVIS OS · v{version} · LOCAL-FIRST</div>
        </div>
      </div>
    </aside>
  );
}

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);
  const time = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
  const date = now.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
  return (
    <div className="topbar-clock" aria-label={`Current time ${time}, ${date}`}>
      <span className="clock-time">{time}</span>
      <span className="clock-date">{date}</span>
    </div>
  );
}

function TopBar({ onOpenNotifications }: { onOpenNotifications: () => void }) {
  const {
    providers, vision, wsConnected, unreadCount, emergencyStop, emergencyStopNow, clearEmergencyStop,
    voiceEnabled, setVoiceEnabled, assistantState, stopSpeaking, booted, settings,
  } = useApp();
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const [stopBusy, setStopBusy] = useState(false);

  useEffect(() => {
    const handler = () => setIsFullscreen(!!document.fullscreenElement);
    document.addEventListener('fullscreenchange', handler);
    return () => document.removeEventListener('fullscreenchange', handler);
  }, []);

  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch { /* browser may block fullscreen without a user gesture */ }
  };

  const aiStatus = useMemo(() => {
    if (!providers) return { text: 'AI —', tone: 'dim' as const };
    if (providers.routing_mode === 'local_only') return { text: 'LOCAL ROUTING', tone: 'cyan' as const };
    const list = Object.values(providers.providers);
    const pref = providers.providers[providers.preferred_provider];
    if (pref?.available && pref.enabled) return { text: `${pref.name.toUpperCase()} READY`, tone: 'green' as const };
    const ready = list.filter((p) => p.enabled && p.available);
    if (ready.length) return { text: `${ready[0].name.toUpperCase()} READY`, tone: 'green' as const };
    return { text: 'LOCAL MODE', tone: 'amber' as const };
  }, [providers]);

  const camLive = !!vision?.running;
  const voiceMuted = !voiceEnabled;

  return (
    <header className="topbar">
      <div className="topbar-brand">
        <BrandMark />
        <div className="brand-text">
          <span className="brand-name">{settings?.general.assistant_name?.trim() || 'JARVIS'}</span>
          <span className="brand-sub">PERSONAL AI SYSTEM</span>
        </div>
      </div>

      <div className="topbar-center">
        <div className="status-chip">
          <StatusDot tone={wsConnected ? 'green' : 'amber'} pulse={wsConnected} />
          <span>{wsConnected ? 'LINKED' : 'OFFLINE'}</span>
        </div>
        <div className={`status-chip chip-${aiStatus.tone}`}>
          <Cpu size={13} />
          <span>{aiStatus.text}</span>
        </div>
        <div className={`status-chip ${camLive ? 'chip-live' : ''}`}>
          <StatusDot tone={camLive ? 'green' : 'dim'} pulse={camLive} />
          <span>{camLive ? 'CAM LIVE' : 'CAM OFF'}</span>
        </div>
        <div className="topbar-clock-wrap"><Clock /></div>
      </div>

      <div className="topbar-actions">
        {assistantState === 'speaking' && (
          <button type="button" className="icon-btn" onClick={stopSpeaking} aria-label="Stop speaking" title="Stop speaking">
            <VolumeX size={18} />
          </button>
        )}
        <button
          type="button" className={`icon-btn ${voiceMuted ? 'is-muted' : ''}`}
          onClick={() => setVoiceEnabled(!voiceEnabled)}
          aria-label={voiceMuted ? 'Unmute spoken replies' : 'Mute spoken replies'}
          title={voiceMuted ? 'Voice output is muted — click to unmute' : 'Voice output on — click to mute'}
        >
          {voiceMuted ? <VolumeX size={18} /> : <Volume2 size={18} />}
        </button>
        <button type="button" className="icon-btn bell-btn" onClick={onOpenNotifications} aria-label={`Notifications, ${unreadCount} unread`} title="Notifications">
          <Bell size={18} />
          {unreadCount > 0 && <span className="bell-count">{unreadCount > 99 ? '99+' : unreadCount}</span>}
        </button>
        <button type="button" className="icon-btn hide-sm" onClick={() => { void toggleFullscreen(); }} aria-label={isFullscreen ? 'Exit full screen' : 'Enter full screen'} title={isFullscreen ? 'Exit full screen' : 'Full screen'}>
          {isFullscreen ? <Minimize2 size={18} /> : <Maximize2 size={18} />}
        </button>
        {emergencyStop ? (
          <button
            type="button" className="btn btn-resume btn-sm"
            onClick={() => { void clearEmergencyStop(); }}
            title="Resume automation after emergency stop"
          >
            <Play size={14} /> Resume
          </button>
        ) : (
          <button type="button" className="btn btn-emergency btn-sm" onClick={() => setConfirmStop(true)}>
            <OctagonX size={15} /> <span>Emergency stop</span>
          </button>
        )}
      </div>

      <ConfirmDialog
        open={confirmStop} onClose={() => setConfirmStop(false)}
        onConfirm={async () => {
          setStopBusy(true);
          await emergencyStopNow();
          setStopBusy(false);
          setConfirmStop(false);
        }}
        title="Activate emergency stop?"
        confirmLabel="Stop everything" tone="danger" busy={stopBusy}
      >
        <p>This cancels all running tasks, rejects pending approvals, and blocks new automation until you resume.</p>
        <div className="notice notice-danger"><ShieldAlert size={16} /> Camera and voice settings are not changed by emergency stop.</div>
      </ConfirmDialog>

      {!booted && (
        <span className="sr-only" role="status">Loading JARVIS</span>
      )}
    </header>
  );
}

function NotificationsDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const {
    notifications, unreadCount, markNotificationRead, markAllNotificationsRead, deleteNotification, refreshNotifications,
  } = useApp();
  useEffect(() => {
    if (open) void refreshNotifications();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    if (open) window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose, refreshNotifications]);
  if (!open) return null;
  return (
    <div className="drawer-backdrop" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Notifications">
        <header className="drawer-head">
          <div>
            <div className="eyebrow">Notification Feed</div>
            <h3>Alerts & Updates</h3>
          </div>
          <div className="drawer-head-actions">
            {unreadCount > 0 && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void markAllNotificationsRead(); }}>
                <CheckCheck size={14} /> Mark all read
              </button>
            )}
            <button type="button" className="icon-btn" onClick={onClose} aria-label="Close notifications"><X size={18} /></button>
          </div>
        </header>
        <div className="drawer-body">
          {notifications.length === 0 && (
            <div className="empty-state compact-empty">
              <BellOff size={26} />
              <h4>No notifications</h4>
              <div className="empty-text">Alerts about tasks, motion and system events will appear here.</div>
            </div>
          )}
          {notifications.map((n) => (
            <article key={n.id} className={`notif-item notif-${n.level} ${n.read ? 'is-read' : 'is-unread'}`}>
              <div className="notif-top">
                <span className="notif-title">{n.title}</span>
                <Badge tone={n.level === 'error' ? 'red' : n.level === 'warning' ? 'amber' : n.level === 'success' ? 'green' : 'cyan'}>
                  {titleCase(n.category || 'system')}
                </Badge>
              </div>
              <p className="notif-msg">{n.message}</p>
              <div className="notif-meta">
                <span>{formatRelative(n.created_at)}</span>
                <div className="notif-actions">
                  {!n.read && (
                    <button type="button" className="link-inline" onClick={() => { void markNotificationRead(n.id); }}>
                      <Check size={13} /> Mark read
                    </button>
                  )}
                  <button type="button" className="link-inline danger-link" onClick={() => { void deleteNotification(n.id); }}>
                    <Trash2 size={13} /> Delete
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      </aside>
    </div>
  );
}

function ApprovalModal() {
  const { approvalPrompt, dismissApprovalPrompt, approveApproval, rejectApproval, emergencyStop } = useApp();
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const approval = approvalPrompt;
  useEffect(() => { setError(null); setBusy(null); }, [approval?.id]);
  if (!approval) return null;

  const onApprove = async () => {
    setBusy('approve'); setError(null);
    try { await approveApproval(approval.id); } finally { setBusy(null); }
  };
  const onReject = async () => {
    setBusy('reject'); setError(null);
    try { await rejectApproval(approval.id); } finally { setBusy(null); }
  };

  return (
    <Modal
      open onClose={dismissApprovalPrompt} title="Action approval required" tone="warning" size="md"
      footer={(
        <>
          <button type="button" className="btn btn-ghost" onClick={dismissApprovalPrompt} disabled={!!busy}>Decide later</button>
          <button type="button" className="btn btn-danger-ghost" onClick={() => { void onReject(); }} disabled={!!busy || emergencyStop}>
            {busy === 'reject' ? <Spinner size={14} /> : <X size={14} />} Reject
          </button>
          <button type="button" className="btn btn-primary" onClick={() => { void onApprove(); }} disabled={!!busy || emergencyStop}>
            {busy === 'approve' ? <Spinner size={14} /> : <Check size={14} />} Approve action
          </button>
        </>
      )}
    >
      <div className="approval-hero">
        <div className="approval-icon"><ShieldAlert size={24} /></div>
        <div>
          <div className="approval-action">{titleCase(approval.action)}</div>
          <p className="approval-reason">{approval.reason || 'This action is marked as requiring your explicit confirmation.'}</p>
        </div>
      </div>
      <div className="approval-meta-row">
        <Badge tone="amber">Risk: {titleCase(approval.risk || 'elevated')}</Badge>
        <span className="micro-note">Requested {formatRelative(approval.created_at)}</span>
      </div>
      <div className="code-block">
        <div className="code-label">REQUESTED PARAMETERS</div>
        <pre>{prettyJson(approval.params)}</pre>
      </div>
      {error && <div className="inline-error">{error}</div>}
      {emergencyStop && <div className="inline-error">Emergency stop is active. Resume automation before approving actions.</div>}
      <p className="modal-hint">Approval allows only this action and its remaining workflow steps. Each later sensitive step asks again.</p>
    </Modal>
  );
}

function FullscreenDefault() {
  const { settings, booted } = useApp();
  const applied = useRef(false);
  useEffect(() => {
    if (!booted || !settings || applied.current) return;
    applied.current = true;
    if (settings.appearance.fullscreen_default && !document.fullscreenElement) {
      document.documentElement.requestFullscreen?.().catch(() => undefined);
    }
  }, [booted, settings]);
  return null;
}

export default function Layout() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const navigate = useNavigate();
  const { approvals, emergencyStop } = useApp();

  // keyboard shortcut: "/" focuses chat input when not typing (handled in Dashboard); Escape closes drawer via component
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && drawerOpen) setDrawerOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [drawerOpen]);

  return (
    <div className="app-shell">
      <TopBar onOpenNotifications={() => setDrawerOpen(true)} />
      <Sidebar />
      <main className="app-main" id="main-content">
        {emergencyStop && (
          <div className="emergency-banner" role="alert">
            <OctagonX size={16} />
            <span><strong>EMERGENCY STOP ACTIVE.</strong> Automation is blocked and pending approvals were rejected. Use Resume in the top bar to restore it.</span>
          </div>
        )}
        <Outlet />
      </main>
      <NotificationsDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />
      <ApprovalModal />
      <ToastStack />
      <FullscreenDefault />
      {/* quick access: pending approvals lead users to automation inbox */}
      {approvals.length > 0 && !emergencyStop && (
        <button type="button" className="floating-approval" onClick={() => navigate('/automation')}>
          <ShieldAlert size={15} /> {approvals.length} approval{approvals.length > 1 ? 's' : ''} waiting
        </button>
      )}
      <span className="sr-only" aria-live="polite">{emergencyStop ? 'Emergency stop active' : ''}</span>
    </div>
  );
}
