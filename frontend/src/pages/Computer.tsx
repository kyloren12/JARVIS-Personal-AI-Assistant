import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity, AppWindow, BatteryCharging, Cpu, Database, HardDrive, Info, Laptop, MemoryStick,
  Monitor, Play, RefreshCw, Terminal, TriangleAlert, Wrench,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { api, errorMessage, formatDateTime } from '../api';
import type { AutomationTool, ComputerApps, ComputerInfo } from '../types';
import { Badge, EmptyState, Gauge, LineChart, Panel, SectionHeading, Spinner, StatusDot } from '../components/ui';

function formatUptime(seconds: number) {
  const s = Math.max(0, Math.floor(seconds));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m ${s % 60}s`;
}

function formatMb(mb: number) {
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${Math.round(mb)} MB`;
}

export default function Computer() {
  const { resources, resourceHistory, capabilities, settings, vision } = useApp();
  const [info, setInfo] = useState<ComputerInfo | null>(null);
  const [apps, setApps] = useState<ComputerApps | null>(null);
  const [tools, setTools] = useState<AutomationTool[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [i, a, t] = await Promise.all([
        api<ComputerInfo>('/api/computer/info'),
        api<ComputerApps>('/api/computer/apps'),
        api<{ items: AutomationTool[] }>('/api/automation/tools'),
      ]);
      setInfo(i);
      setApps(a);
      setTools(t.items);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const cpuTone = (resources?.cpu_percent ?? 0) > 85 ? 'red' : (resources?.cpu_percent ?? 0) > 60 ? 'amber' : 'cyan';
  const memTone = (resources?.memory_percent ?? 0) > 90 ? 'red' : (resources?.memory_percent ?? 0) > 75 ? 'amber' : 'cyan';
  const diskTone = (info?.disk.percent ?? 0) > 90 ? 'red' : (info?.disk.percent ?? 0) > 75 ? 'amber' : 'cyan';

  return (
    <div className="page">
      <SectionHeading
        eyebrow="Host Integration"
        title="Computer"
        action={(
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void load(); }} disabled={loading}>
            {loading ? <Spinner size={14} /> : <RefreshCw size={14} />} Refresh host data
          </button>
        )}
      >
        Real system information, running applications, allowlisted apps and automation tools. Application control uses safe allowlists and the permission engine — never arbitrary shell execution.
      </SectionHeading>

      {error && <div className="inline-error"><TriangleAlert size={15} /> {error}</div>}

      <div className="stat-grid stat-grid-5">
        <div className="stat-card">
          <span className="stat-icon"><Monitor size={18} /></span>
          <div className="stat-label">OPERATING SYSTEM</div>
          <div className="stat-value stat-value-md">{info ? `${info.platform.system} ${info.platform.release}` : '—'}</div>
          <div className="stat-sub">{info ? `${info.platform.machine} · ${info.platform.hostname}` : 'Loading…'}</div>
        </div>
        <div className="stat-card">
          <span className="stat-icon"><Cpu size={18} /></span>
          <div className="stat-label">PROCESSOR</div>
          <div className="stat-value">{resources ? <>{Math.round(resources.cpu_percent)}<small>%</small></> : '—'}</div>
          <div className="stat-sub">{info ? `${info.cpu.count} cores${info.cpu.model ? ` · ${info.cpu.model}` : ''}` : 'Loading…'}</div>
        </div>
        <div className="stat-card">
          <span className="stat-icon"><MemoryStick size={18} /></span>
          <div className="stat-label">MEMORY</div>
          <div className="stat-value">{resources ? <>{Math.round(resources.memory_percent)}<small>%</small></> : '—'}</div>
          <div className="stat-sub">{resources ? `${formatMb(resources.memory_used_mb)} of ${formatMb(resources.memory_total_mb)} in use` : 'Loading…'}</div>
        </div>
        <div className="stat-card">
          <span className="stat-icon"><HardDrive size={18} /></span>
          <div className="stat-label">SYSTEM DISK</div>
          <div className="stat-value">{info ? <>{Math.round(info.disk.percent)}<small>%</small></> : '—'}</div>
          <div className="stat-sub">{info ? `${info.disk.used_gb.toFixed(1)} GB of ${info.disk.total_gb.toFixed(1)} GB used` : 'Loading…'}</div>
        </div>
        <div className="stat-card">
          <span className="stat-icon">{info?.battery ? <BatteryCharging size={18} /> : <Laptop size={18} />}</span>
          <div className="stat-label">{info?.battery ? 'BATTERY' : 'UPTIME'}</div>
          <div className="stat-value">{info?.battery ? <>{Math.round(info.battery.percent)}<small>%</small></> : '—'}</div>
          <div className="stat-sub">
            {info?.battery ? (info.battery.power_plugged ? 'Plugged in' : 'On battery') : info ? `Host since ${formatDateTime(info.boot_time)}` : 'Loading…'}
          </div>
        </div>
      </div>

      <div className="computer-grid">
        <Panel
          eyebrow="Live Telemetry"
          title="CPU & Memory History"
          icon={<Activity size={18} />}
          action={(
            <div className="inline-actions">
              <Badge tone={resources?.low_power ? 'amber' : 'cyan'}>{resources?.low_power ? 'LOW POWER' : 'LIVE SAMPLE'}</Badge>
              <Badge tone={resources?.idle ? 'neutral' : 'green'}><StatusDot tone={resources?.idle ? 'amber' : 'green'} pulse={!resources?.idle} /> {resources?.idle ? 'IDLE' : 'ACTIVE'}</Badge>
            </div>
          )}
        >
          <LineChart data={resourceHistory} height={190} />
          <div className="telemetry-gauges">
            <Gauge value={resources?.cpu_percent ?? 0} label="CPU" sublabel="system load" tone={cpuTone} />
            <Gauge value={resources?.memory_percent ?? 0} label="RAM" sublabel="system memory" tone={memTone} />
            <Gauge value={info?.disk.percent ?? 0} label="DISK" sublabel="used space" tone={diskTone} size={104} />
            <div className="telemetry-facts">
              <div><span>JARVIS PROCESS</span><strong>PID {info?.process.pid ?? '—'} · {info ? formatMb(info.process.memory_mb) : '—'} RAM</strong></div>
              <div><span>PROCESS CPU</span><strong>{resources ? `${resources.process_cpu_percent.toFixed(1)}%` : '—'}</strong></div>
              <div><span>SYSTEM UPTIME</span><strong>{info ? formatUptime(info.process.uptime_seconds) : '—'}</strong></div>
              <div><span>CPU LIMIT</span><strong>{settings?.resources.cpu_limit_percent ?? 60}% soft limit</strong></div>
              <div><span>VISION STATE</span><strong>{vision?.running ? `${vision.source === 'backend' ? 'Backend camera' : 'Browser camera'} · ${vision.paused ? 'paused' : 'active'}` : 'Camera off'}</strong></div>
            </div>
          </div>
          <p className="micro-note">
            Resource samples update every few seconds. Expensive vision work pauses when the computer is idle or low-power mode is on. JARVIS never prevents Windows from sleeping.
          </p>
        </Panel>

        <Panel
          eyebrow="Process Monitor"
          title="Running Applications"
          icon={<AppWindow size={18} />}
          action={<Badge tone="neutral">{apps ? `${apps.running.length} processes` : '…'}</Badge>}
        >
          {!apps ? (
            <div className="skeleton-block"><Spinner size={16} /> Reading running applications…</div>
          ) : apps.running.length === 0 ? (
            <EmptyState icon={<AppWindow size={22} />} title="No visible applications reported">The operating system did not return any accessible running processes.</EmptyState>
          ) : (
            <div className="table-wrap table-scroll">
              <table className="data-table">
                <thead><tr><th>Application</th><th>PID</th><th className="num">Memory</th><th className="num">CPU</th></tr></thead>
                <tbody>
                  {apps.running.slice(0, 40).map((p) => (
                    <tr key={`${p.pid}-${p.name}`}>
                      <td><span className="app-dot" /> {p.name}</td>
                      <td className="mono">{p.pid}</td>
                      <td className="num mono">{p.memory_mb != null ? `${Math.round(p.memory_mb)} MB` : '—'}</td>
                      <td className="num mono">{p.cpu_percent != null ? `${p.cpu_percent.toFixed(1)}%` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>

      <div className="computer-grid computer-grid-even">
        <Panel
          eyebrow="Allowlist"
          title="Applications JARVIS May Open"
          icon={<Play size={18} />}
          action={<Link to="/automation" className="link-inline">Edit custom apps</Link>}
        >
          {!apps ? (
            <div className="skeleton-block"><Spinner size={16} /> Loading allowlisted apps…</div>
          ) : (
            <div className="app-grid">
              {apps.available.map((a) => (
                <div key={a.id} className={`app-card ${a.available ? 'is-available' : 'is-missing'}`}>
                  <div className="app-card-top">
                    <strong>{a.name}</strong>
                    <Badge tone={a.available ? 'green' : 'neutral'}>{a.available ? 'Installed' : 'Not found'}</Badge>
                  </div>
                  <div className="app-card-cmd mono">{a.command}</div>
                  <div className="app-card-aliases">{a.aliases.slice(0, 4).join(' · ')}</div>
                </div>
              ))}
            </div>
          )}
          <div className="notice notice-info">
            <Info size={15} /> Opening apps and websites runs automatically when permitted. Closing apps, typing text, running scripts and deleting files ask for approval first.
          </div>
        </Panel>

        <Panel
          eyebrow="Tool Registry"
          title="Automation Tools"
          icon={<Wrench size={18} />}
          action={<Badge tone="cyan">{tools.length} tools</Badge>}
        >
          {tools.length === 0 ? (
            <div className="skeleton-block"><Spinner size={16} /> Loading tools…</div>
          ) : (
            <ul className="tool-list">
              {tools.map((t) => (
                <li key={t.tool}>
                  <div className="tool-icon"><Terminal size={15} /></div>
                  <div className="tool-body">
                    <div className="tool-top">
                      <strong>{t.label}</strong>
                      <span className="mono tool-id">{t.tool}</span>
                      <Badge tone={t.category === 'run_script' || t.category === 'type_text' || t.category === 'delete_file' ? 'amber' : 'cyan'}>
                        {settings?.permissions?.[t.category] || 'default'}
                      </Badge>
                    </div>
                    <p>{t.description}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
          <div className="capabilities-row">
            <Badge tone={capabilities?.automation.pyautogui ? 'green' : 'neutral'}>pyautogui {capabilities?.automation.pyautogui ? 'ready' : 'optional'}</Badge>
            <Badge tone={capabilities?.automation.pywinauto ? 'green' : 'neutral'}>pywinauto {capabilities?.automation.pywinauto ? 'ready' : 'optional'}</Badge>
            <Badge tone="cyan">Platform: {capabilities?.automation.platform || '—'}</Badge>
          </div>
        </Panel>
      </div>
    </div>
  );
}
