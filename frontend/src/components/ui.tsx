import { useEffect, type ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, ChevronRight, Info, Loader2, X, XCircle } from 'lucide-react';
import { useApp } from '../context/AppContext';

export function Panel({
  title, eyebrow, icon, action, children, className = '', bodyClass = '', tone,
}: {
  title?: ReactNode; eyebrow?: string; icon?: ReactNode; action?: ReactNode;
  children: ReactNode; className?: string; bodyClass?: string; tone?: 'danger' | 'warning';
}) {
  return (
    <section className={`panel ${tone ? `panel-${tone}` : ''} ${className}`}>
      {(title || eyebrow || action) && (
        <header className="panel-head">
          <div className="panel-title-wrap">
            {icon && <span className="panel-icon">{icon}</span>}
            <div>
              {eyebrow && <div className="eyebrow">{eyebrow}</div>}
              {title && <h2 className="panel-title">{title}</h2>}
            </div>
          </div>
          {action && <div className="panel-action">{action}</div>}
        </header>
      )}
      <div className={`panel-body ${bodyClass}`}>{children}</div>
    </section>
  );
}

export function StatusDot({ tone = 'cyan', pulse = false }: { tone?: 'cyan' | 'green' | 'amber' | 'red' | 'dim'; pulse?: boolean }) {
  return <span className={`status-dot dot-${tone} ${pulse ? 'dot-pulse' : ''}`} aria-hidden="true" />;
}

export function Badge({ children, tone = 'neutral', className = '' }: { children: ReactNode; tone?: 'cyan' | 'green' | 'amber' | 'red' | 'neutral' | 'violet'; className?: string }) {
  return <span className={`badge badge-${tone} ${className}`}>{children}</span>;
}

export function Toggle({
  checked, onChange, label, disabled = false,
}: { checked: boolean; onChange: (value: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button
      type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled}
      className={`toggle ${checked ? 'toggle-on' : ''}`} onClick={() => onChange(!checked)}
    >
      <span className="toggle-knob" />
    </button>
  );
}

export function Spinner({ size = 16 }: { size?: number }) {
  return <Loader2 size={size} className="spin" aria-hidden="true" />;
}

export function Gauge({ value, label, sublabel, tone = 'cyan', size = 104 }: {
  value: number; label: string; sublabel?: string; tone?: 'cyan' | 'amber' | 'red' | 'green'; size?: number;
}) {
  const pct = Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
  const r = 42;
  const c = 2 * Math.PI * r;
  const dash = (pct / 100) * c;
  return (
    <div className={`gauge gauge-${tone}`} style={{ width: size }}>
      <svg viewBox="0 0 100 100" width={size} height={size} aria-hidden="true">
        <circle cx="50" cy="50" r={r} className="gauge-track" />
        <circle
          cx="50" cy="50" r={r} className="gauge-value"
          strokeDasharray={`${dash} ${c - dash}`} strokeDashoffset={c * 0.25}
          transform="rotate(0 50 50)"
        />
      </svg>
      <div className="gauge-center">
        <strong>{Math.round(pct)}<small>%</small></strong>
        <span>{label}</span>
      </div>
      {sublabel && <div className="gauge-sub">{sublabel}</div>}
    </div>
  );
}

export function Meter({ value, tone = 'cyan' }: { value: number; tone?: 'cyan' | 'amber' | 'red' | 'green' }) {
  const pct = Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
  return (
    <div className={`meter meter-${tone}`} role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
      <span style={{ width: `${pct}%` }} />
    </div>
  );
}

export function LineChart({ data, height = 150 }: {
  data: { t: number; cpu: number; mem: number }[]; height?: number;
}) {
  const W = 560;
  const H = height;
  const padL = 28; const padR = 8; const padT = 10; const padB = 18;
  const innerW = W - padL - padR; const innerH = H - padT - padB;
  const points = data.slice(-60);
  const pathFor = (key: 'cpu' | 'mem') => {
    if (points.length === 0) return '';
    return points.map((p, i) => {
      const x = padL + (points.length === 1 ? innerW : (i / (points.length - 1)) * innerW);
      const y = padT + innerH - (Math.max(0, Math.min(100, p[key])) / 100) * innerH;
      return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');
  };
  return (
    <div className="chart-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="line-chart" role="img" aria-label="CPU and memory usage history">
        {[0, 25, 50, 75, 100].map((g) => {
          const y = padT + innerH - (g / 100) * innerH;
          return (
            <g key={g}>
              <line x1={padL} x2={W - padR} y1={y} y2={y} className="chart-grid" />
              <text x={padL - 6} y={y + 3} textAnchor="end" className="chart-label">{g}</text>
            </g>
          );
        })}
        {points.length > 0 && (
          <>
            <path d={`${pathFor('mem')} L${padL + innerW},${padT + innerH} L${padL},${padT + innerH} Z`} className="chart-area-mem" />
            <path d={pathFor('mem')} className="chart-line chart-line-mem" />
            <path d={pathFor('cpu')} className="chart-line chart-line-cpu" />
            {points.length > 1 && (
              <circle
                cx={padL + innerW}
                cy={padT + innerH - (Math.max(0, Math.min(100, points[points.length - 1].cpu)) / 100) * innerH}
                r="3" className="chart-dot-cpu"
              />
            )}
          </>
        )}
        {points.length === 0 && (
          <text x={W / 2} y={H / 2} textAnchor="middle" className="chart-empty">Waiting for live resource samples…</text>
        )}
        <text x={padL} y={H - 4} className="chart-label">-60 samples</text>
        <text x={W - padR} y={H - 4} textAnchor="end" className="chart-label">now</text>
      </svg>
      <div className="chart-legend">
        <span><i className="legend-dot legend-cpu" /> CPU %</span>
        <span><i className="legend-dot legend-mem" /> Memory %</span>
      </div>
    </div>
  );
}

export function Modal({
  open, onClose, title, children, footer, size = 'md', tone,
}: {
  open: boolean; onClose: () => void; title: ReactNode; children: ReactNode;
  footer?: ReactNode; size?: 'sm' | 'md' | 'lg'; tone?: 'danger' | 'warning';
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`modal modal-${size} ${tone ? `modal-${tone}` : ''}`} role="dialog" aria-modal="true" aria-label={typeof title === 'string' ? title : 'Dialog'}>
        <header className="modal-head">
          <h3>{title}</h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close dialog"><X size={18} /></button>
        </header>
        <div className="modal-body">{children}</div>
        {footer && <footer className="modal-foot">{footer}</footer>}
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open, onClose, onConfirm, title, children, confirmLabel = 'Confirm', tone = 'warning', busy = false,
}: {
  open: boolean; onClose: () => void; onConfirm: () => void; title: string; children: ReactNode;
  confirmLabel?: string; tone?: 'danger' | 'warning'; busy?: boolean;
}) {
  return (
    <Modal
      open={open} onClose={onClose} title={title} tone={tone} size="sm"
      footer={(
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="button" className={`btn ${tone === 'danger' ? 'btn-danger' : 'btn-primary'}`} onClick={onConfirm} disabled={busy}>
            {busy && <Spinner size={14} />} {confirmLabel}
          </button>
        </>
      )}
    >
      {children}
    </Modal>
  );
}

export function EmptyState({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty-state">
      {icon && <div className="empty-icon">{icon}</div>}
      <h4>{title}</h4>
      {children && <div className="empty-text">{children}</div>}
      {action && <div className="empty-action">{action}</div>}
    </div>
  );
}

const toastIcons = {
  info: <Info size={17} />,
  success: <CheckCircle2 size={17} />,
  warning: <AlertTriangle size={17} />,
  error: <XCircle size={17} />,
};

export function ToastStack() {
  const { toasts, dismissToast } = useApp();
  return (
    <div className="toast-stack" aria-live="polite" aria-atomic="false">
      {toasts.map((t) => (
        <div key={t.id} className={`toast toast-${t.level}`} role="status">
          <span className="toast-icon">{toastIcons[t.level]}</span>
          <div className="toast-body">
            <strong>{t.title}</strong>
            {t.message && <p>{t.message}</p>}
          </div>
          <button type="button" className="icon-btn icon-btn-sm" onClick={() => dismissToast(t.id)} aria-label="Dismiss notification">
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

export function SectionHeading({ eyebrow, title, children, action }: { eyebrow?: string; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="page-heading">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {children && <p className="page-sub">{children}</p>}
      </div>
      {action && <div className="page-heading-action">{action}</div>}
    </div>
  );
}

export function Field({ label, hint, children, required }: { label: string; hint?: ReactNode; children: ReactNode; required?: boolean }) {
  return (
    <label className="field">
      <span className="field-label">{label}{required && <em>*</em>}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

export function LinkButton({ children, onClick, className = '' }: { children: ReactNode; onClick: () => void; className?: string }) {
  return (
    <button type="button" className={`link-inline ${className}`} onClick={onClick}>
      {children} <ChevronRight size={14} />
    </button>
  );
}
