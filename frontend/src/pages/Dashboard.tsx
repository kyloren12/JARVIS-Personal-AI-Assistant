import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Activity, ArrowUpRight, Bell, BellRing, BrainCircuit, Camera, ChevronRight, CircleAlert, Cpu,
  Eye, Gauge as GaugeIcon, Hand, ListChecks, Mic, MicOff, MoveUpRight, Radio, RefreshCw, Send, Square,
  Terminal, Timer, Trash2, TriangleAlert, Volume2, VolumeX, Waves, Workflow, X, Zap,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { formatDateTime, formatRelative, titleCase } from '../api';
import type { AssistantState, TaskStatus } from '../types';
import { AssistantCore, Waveform } from '../components/AssistantCore';
import { CameraPanel } from '../components/Camera';
import { Badge, EmptyState, Gauge, Meter, Panel, Spinner, StatusDot } from '../components/ui';

const QUICK_COMMANDS = [
  "What's happening in the room?",
  'What time is it?',
  'What do you remember about me?',
  'Find my most recently modified project',
  'Open calculator',
];

const STATE_HINT: Record<AssistantState, string> = {
  idle: 'Voice channel closed. Click the mic to talk, or type a command.',
  listening: 'Listening now — speak your command.',
  thinking: 'Routing your request through the local intelligence layer…',
  speaking: 'Speaking the response. Click stop or start a new command to interrupt.',
};

function messageTime(value?: string) {
  if (!value) return '';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function MotionPanel() {
  const { vision } = useApp();
  const running = !!vision?.running;
  const motion = vision?.motion;
  const moving = !!motion?.detected && running;
  return (
    <Panel
      eyebrow="Motion Array"
      title="Movement Monitor"
      icon={<Waves size={18} />}
      action={<Badge tone={moving ? 'amber' : running ? 'green' : 'neutral'}>{moving ? 'MOTION' : running ? 'STILL' : 'IDLE'}</Badge>}
    >
      <div className="metric-grid">
        <div className="metric">
          <span className="metric-label">MOTION SCORE</span>
          <strong className={moving ? 'text-amber' : ''}>{running ? Math.round(motion?.score ?? 0) : '—'}<small>{running ? '%' : ''}</small></strong>
        </div>
        <div className="metric">
          <span className="metric-label">DIRECTION</span>
          <strong>{running && motion?.direction ? titleCase(motion.direction) : '—'}</strong>
        </div>
        <div className="metric">
          <span className="metric-label">SPEED</span>
          <strong>{running && motion?.speed != null ? <>{Math.round(motion.speed)}<small> px/s</small></> : '—'}</strong>
        </div>
        <div className="metric">
          <span className="metric-label">TRACKS</span>
          <strong>{running ? motion?.tracks?.length ?? 0 : '—'}</strong>
        </div>
      </div>
      <div className="motion-status-lines">
        <div className="status-line">
          <span><Eye size={14} /> Person present</span>
          <Badge tone={running ? (vision?.person_present ? 'amber' : 'green') : 'neutral'}>
            {running ? (vision?.person_present ? 'YES' : 'NO') : '—'}
          </Badge>
        </div>
        <div className="status-line">
          <span><Timer size={14} /> Scene inactivity</span>
          <span className="mono">{running ? `${Math.round(vision?.inactivity_seconds ?? 0)}s` : '—'}</span>
        </div>
        <div className="status-line">
          <span><Hand size={14} /> Hand gestures</span>
          <span className="mono">
            {!running ? '—' : vision?.hands?.gestures?.length
              ? vision.hands.gestures.map((g) => g.label).join(', ')
              : vision?.hands?.available ? 'None detected' : 'Unavailable'}
          </span>
        </div>
        {running && (motion?.zones_triggered?.length ?? 0) > 0 && (
          <div className="status-line"><span><Radio size={14} /> Zones triggered</span><Badge tone="amber">{motion?.zones_triggered?.join(', ')}</Badge></div>
        )}
      </div>
      {!running && (
        <p className="micro-note">Start a camera in the monitor to the right or open the Vision console to configure detection zones.</p>
      )}
      <Link to="/environment" className="btn btn-ghost btn-sm btn-block">Open vision console <ChevronRight size={14} /></Link>
    </Panel>
  );
}

function SystemPanel() {
  const { resources, settings, vision } = useApp();
  const cpu = resources?.cpu_percent ?? 0;
  const mem = resources?.memory_percent ?? 0;
  const cpuTone = cpu > 85 ? 'red' : cpu > (settings?.resources.cpu_limit_percent ?? 60) ? 'amber' : 'cyan';
  const memTone = mem > 90 ? 'red' : mem > 75 ? 'amber' : 'cyan';
  return (
    <Panel
      eyebrow="Host Telemetry"
      title="System Resources"
      icon={<GaugeIcon size={18} />}
      action={<Link to="/computer" className="link-inline">Details <ArrowUpRight size={13} /></Link>}
    >
      {!resources ? (
        <div className="skeleton-block"><Spinner size={16} /> Waiting for the first resource sample…</div>
      ) : (
        <>
          <div className="gauge-row">
            <Gauge value={cpu} label="CPU" sublabel={`${resources.cpu_count} logical cores`} tone={cpuTone} />
            <Gauge value={mem} label="RAM" sublabel={`${Math.round(resources.memory_used_mb)} / ${Math.round(resources.memory_total_mb)} MB`} tone={memTone} />
          </div>
          <div className="mini-stat-row">
            <div><span>JARVIS PROCESS</span><strong>{Math.round(resources.process_memory_mb)} MB · {resources.process_cpu_percent.toFixed(1)}% CPU</strong></div>
            <div><span>POWER STATE</span><strong>{resources.low_power ? 'Low-power mode' : resources.idle ? 'Idle' : 'Active'}{vision?.paused ? ' · Vision paused' : ''}</strong></div>
          </div>
        </>
      )}
    </Panel>
  );
}

const TASK_TONE: Record<TaskStatus, 'cyan' | 'green' | 'amber' | 'red' | 'neutral'> = {
  queued: 'neutral', running: 'cyan', waiting_approval: 'amber', completed: 'green', failed: 'red', cancelled: 'neutral',
};
const TASK_LABEL: Record<TaskStatus, string> = {
  queued: 'Queued', running: 'Running', waiting_approval: 'Approval', completed: 'Completed', failed: 'Failed', cancelled: 'Cancelled',
};

function TasksPanel() {
  const { tasks, cancelTask } = useApp();
  const navigate = useNavigate();
  const sorted = useMemo(() => [...tasks].sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || '')), [tasks]);
  const visible = sorted.slice(0, 5);
  const activeCount = tasks.filter((t) => ['queued', 'running', 'waiting_approval'].includes(t.status)).length;
  return (
    <Panel
      eyebrow="Task Orchestrator"
      title="Active Tasks"
      icon={<ListChecks size={18} />}
      action={(
        <div className="inline-actions">
          {activeCount > 0 && <Badge tone="cyan">{activeCount} active</Badge>}
          <button type="button" className="link-inline" onClick={() => navigate('/automation')}>All tasks <ChevronRight size={13} /></button>
        </div>
      )}
    >
      {visible.length === 0 ? (
        <EmptyState icon={<Activity size={22} />} title="No tasks yet">
          Ask JARVIS to open an application, search files, or run a workflow. Task progress appears here in real time.
        </EmptyState>
      ) : (
        <div className="task-list">
          {visible.map((t) => (
            <div key={t.id} className={`task-item task-${t.status}`}>
              <div className="task-top">
                <div className="task-title">
                  <StatusDot tone={t.status === 'running' ? 'cyan' : t.status === 'waiting_approval' ? 'amber' : t.status === 'completed' ? 'green' : t.status === 'failed' ? 'red' : 'dim'} pulse={t.status === 'running'} />
                  <span>{t.title}</span>
                </div>
                <Badge tone={TASK_TONE[t.status]}>{TASK_LABEL[t.status]}</Badge>
              </div>
              {t.detail && <div className="task-detail">{t.detail}</div>}
              {['queued', 'running', 'waiting_approval'].includes(t.status) && (
                <div className="task-progress">
                  <Meter value={t.progress} tone={t.status === 'waiting_approval' ? 'amber' : 'cyan'} />
                  <button type="button" className="icon-btn icon-btn-sm" onClick={() => { void cancelTask(t.id); }} aria-label={`Cancel task ${t.title}`} title="Cancel task">
                    <X size={13} />
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

function AIStatusPanel() {
  const { providers } = useApp();
  if (!providers) {
    return <Panel eyebrow="Intelligence Layer" title="AI Providers" icon={<Cpu size={18} />}><div className="skeleton-block"><Spinner size={16} /> Reading provider status…</div></Panel>;
  }
  const list = Object.values(providers.providers);
  return (
    <Panel
      eyebrow="Intelligence Layer"
      title="AI Providers"
      icon={<Cpu size={18} />}
      action={<Link to="/ai" className="link-inline">Configure <ArrowUpRight size={13} /></Link>}
    >
      <div className="provider-mini-list">
        {list.map((p) => {
          const isReady = p.enabled && !!p.available;
          const state = !p.enabled ? 'Disabled' : isReady ? 'Available' : p.configured ? 'Unavailable' : 'Not configured';
          return (
            <div key={p.id} className={`provider-mini ${isReady ? 'is-ready' : ''}`}>
              <div className="provider-mini-left">
                <StatusDot tone={!p.enabled ? 'dim' : isReady ? 'green' : p.configured ? 'amber' : 'dim'} pulse={isReady} />
                <div>
                  <strong>{p.name}</strong>
                  <span className="mono provider-model">{p.model || 'No model set'}</span>
                </div>
              </div>
              <Badge tone={!p.enabled ? 'neutral' : isReady ? 'green' : p.configured ? 'amber' : 'neutral'}>{state}</Badge>
            </div>
          );
        })}
      </div>
      <div className="provider-routing-note">
        <Zap size={14} />
        <span>
          Routing: <strong>{providers.routing_mode === 'auto' ? 'Automatic local-first' : providers.routing_mode === 'local_only' ? 'Local only' : `Prefer ${providers.preferred_provider}`}</strong>
          {providers.allow_fallback ? ' · fallback on' : ' · no fallback'}
        </span>
      </div>
    </Panel>
  );
}

const EVENT_ICON: Record<string, typeof Activity> = {
  motion: Waves, person_entered: Eye, person_left: Eye, gesture: Hand, object: Eye, inactivity: Timer,
  camera_error: CircleAlert, system_resume: RefreshCw, system_suspend: RefreshCw, task: ListChecks, action: Terminal,
};

function EventsPanel() {
  const { events, refreshEvents } = useApp();
  return (
    <Panel
      eyebrow="Environmental Feed"
      title="Recent Events"
      icon={<Radio size={18} />}
      action={<button type="button" className="icon-btn icon-btn-sm" onClick={() => { void refreshEvents(); }} aria-label="Refresh events" title="Refresh"><RefreshCw size={14} /></button>}
    >
      {events.length === 0 ? (
        <EmptyState icon={<Radio size={22} />} title="No environmental events yet">
          Motion, person, gesture and system events from your sensors are logged here when monitoring is active.
        </EmptyState>
      ) : (
        <ul className="event-feed">
          {events.slice(0, 8).map((ev) => {
            const Icon = EVENT_ICON[ev.type] || Activity;
            return (
              <li key={ev.id} className={`event-row event-${ev.level}`}>
                <span className="event-icon"><Icon size={15} /></span>
                <div className="event-body">
                  <div className="event-top">
                    <span className="event-type">{titleCase(ev.type)}</span>
                    <span className="event-time">{formatRelative(ev.created_at)}</span>
                  </div>
                  <p>{ev.message}</p>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

function NotificationsPanel() {
  const { notifications, unreadCount, markAllNotificationsRead, markNotificationRead, refreshNotifications } = useApp();
  return (
    <Panel
      eyebrow="Alert Relay"
      title="Notifications"
      icon={<Bell size={18} />}
      action={(
        <div className="inline-actions">
          {unreadCount > 0 && <Badge tone="amber">{unreadCount} new</Badge>}
          {unreadCount > 0 && (
            <button type="button" className="link-inline" onClick={() => { void markAllNotificationsRead(); }}>
              <CheckCheckIcon /> Mark all read
            </button>
          )}
        </div>
      )}
    >
      {notifications.length === 0 ? (
        <EmptyState icon={<BellRing size={22} />} title="All quiet">
          Task completions, reminders and important system alerts will appear here.
          <button type="button" className="link-inline" onClick={() => { void refreshNotifications(); }}>Refresh feed</button>
        </EmptyState>
      ) : (
        <ul className="notif-feed">
          {notifications.slice(0, 6).map((n) => (
            <li key={n.id} className={`notif-row ${n.read ? 'is-read' : 'is-unread'} notif-${n.level}`}>
              <StatusDot tone={n.level === 'error' ? 'red' : n.level === 'warning' ? 'amber' : n.level === 'success' ? 'green' : 'cyan'} />
              <div className="notif-row-body">
                <div className="notif-row-top"><strong>{n.title}</strong><span>{formatRelative(n.created_at)}</span></div>
                <p>{n.message}</p>
              </div>
              {!n.read && (
                <button type="button" className="icon-btn icon-btn-sm" onClick={() => { void markNotificationRead(n.id); }} aria-label={`Mark ${n.title} as read`} title="Mark read">
                  <X size={13} />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="micro-note">Notification categories and quiet hours live in Settings.</div>
    </Panel>
  );
}

function CheckCheckIcon() {
  return <Bell size={13} />;
}

export default function Dashboard() {
  const {
    settings, activeConversation, assistantState, isListening, interimTranscript, micError, speechError,
    toggleListening, sendChat, newConversation, voiceEnabled, setVoiceEnabled, speak, stopSpeaking, chatError, approvals,
    emergencyStop, notifications, unreadCount,
  } = useApp();
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const assistantName = settings?.general.assistant_name || 'JARVIS';
  const userName = settings?.general.user_name || 'Sir';
  const messages = activeConversation?.messages || [];
  const thinking = assistantState === 'thinking' || sending;

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, interimTranscript, thinking]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes((e.target as HTMLElement)?.tagName || '')) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const submit = async (text?: string, e?: FormEvent) => {
    e?.preventDefault();
    const value = (text ?? input).trim();
    if (!value || thinking) return;
    setInput('');
    setSending(true);
    await sendChat(value);
    setSending(false);
    inputRef.current?.focus();
  };

  const onVoiceClick = () => {
    if (assistantState === 'speaking') stopSpeaking();
    toggleListening();
  };

  const latestEvent = messages[messages.length - 1];

  return (
    <div className="page dashboard-page">
      <div className="dash-grid">
        {/* HERO: assistant core + live conversation */}
        <section className="panel hero-panel">
          <div className="hero-topline">
            <div className="hero-id">
              <span className="hero-kicker">COMMAND CENTER</span>
              <h1>{assistantName} <span>//</span> ONLINE</h1>
            </div>
            <div className="hero-badges">
              <Badge tone={thinking ? 'cyan' : assistantState === 'speaking' ? 'green' : assistantState === 'listening' ? 'amber' : 'neutral'}>
                <StatusDot tone={thinking ? 'cyan' : assistantState === 'speaking' ? 'green' : assistantState === 'listening' ? 'amber' : 'dim'} pulse={assistantState !== 'idle'} />
                {assistantState === 'idle' ? 'STANDBY' : assistantState.toUpperCase()}
              </Badge>
              <span className="micro-note">HELLO, {userName.toUpperCase()}</span>
            </div>
          </div>

          <div className="hero-body">
            <div className="hero-core-col">
              <AssistantCore state={assistantState} name={assistantName} />
              <Waveform state={assistantState} />
              <div className="voice-controls">
                <button
                  type="button"
                  className={`voice-btn ${isListening ? 'is-listening' : ''} ${assistantState === 'thinking' ? 'is-thinking' : ''}`}
                  onClick={onVoiceClick}
                  aria-pressed={isListening}
                  aria-label={isListening ? 'Stop listening' : 'Start voice input'}
                >
                  <span className="voice-btn-ring" aria-hidden="true" />
                  {isListening ? <MicOff size={20} /> : thinking ? <Spinner size={20} /> : <Mic size={20} />}
                  <span>{isListening ? 'Stop listening' : thinking ? 'Processing…' : 'Activate voice'}</span>
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setVoiceEnabled(!voiceEnabled)}
                  aria-label={voiceEnabled ? 'Mute spoken replies' : 'Unmute spoken replies'}
                  title={voiceEnabled ? 'Click to mute spoken replies' : 'Click to unmute spoken replies'}
                >
                  {voiceEnabled ? <Volume2 size={15} /> : <VolumeX size={15} />} {voiceEnabled ? 'Voice on' : 'Voice muted'}
                </button>
              </div>
              <p className="voice-hint" aria-live="polite">{STATE_HINT[assistantState]}</p>
              {isListening && interimTranscript && (
                <div className="interim-box"><span>HEARD</span> “{interimTranscript}”</div>
              )}
              {micError && <div className="inline-error"><TriangleAlert size={14} /> {micError}</div>}
              {speechError && <div className="inline-error subtle"><TriangleAlert size={14} /> {speechError}</div>}
            </div>

            <div className="hero-chat-col">
              <div className="transcript-head">
                <div>
                  <div className="eyebrow">Live Conversation</div>
                  <h2 className="transcript-title">{activeConversation?.title || 'New session'}</h2>
                </div>
                <div className="transcript-actions">
                  {messages.length > 0 && <span className="micro-note">{messages.length} messages</span>}
                  <button type="button" className="btn btn-ghost btn-sm" onClick={newConversation} title="Start a new conversation">
                    <RefreshCw size={13} /> New chat
                  </button>
                </div>
              </div>

              <div className="transcript" ref={scrollRef} aria-live="polite">
                {messages.length === 0 && !thinking && (
                  <div className="transcript-empty">
                    <div className="transcript-empty-mark">{assistantName.charAt(0)}</div>
                    <h3>At your service, {userName}.</h3>
                    <p>Ask about your room, your computer, your notes, or anything you want to reason through. Local requests never leave this machine.</p>
                    <div className="quick-chips">
                      {QUICK_COMMANDS.slice(0, 3).map((cmd) => (
                        <button key={cmd} type="button" className="quick-chip" onClick={() => { void submit(cmd); }}>
                          {cmd}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {messages.map((m) => (
                  <div key={m.id} className={`msg msg-${m.role}`}>
                    {m.role === 'assistant' && <div className="msg-avatar">{assistantName.charAt(0)}</div>}
                    <div className="msg-content">
                      <div className="msg-meta">
                        <span>{m.role === 'assistant' ? assistantName : userName}</span>
                        <span className="msg-time">{messageTime(m.created_at)}</span>
                        {m.role === 'assistant' && m.route && <Badge tone={m.route === 'cloud' ? 'violet' : 'cyan'}>{titleCase(m.route)}</Badge>}
                        {m.role === 'assistant' && m.provider && <span className="msg-provider">{m.provider}{m.model ? ` · ${m.model}` : ''}</span>}
                      </div>
                      <div className="msg-text">{m.content}</div>
                    </div>
                  </div>
                ))}
                {isListening && interimTranscript && (
                  <div className="msg msg-user msg-ghost">
                    <div className="msg-content">
                      <div className="msg-meta"><span>{userName}</span><span className="msg-time">listening…</span></div>
                      <div className="msg-text">{interimTranscript}</div>
                    </div>
                  </div>
                )}
                {thinking && (
                  <div className="msg msg-assistant msg-thinking">
                    <div className="msg-avatar">{assistantName.charAt(0)}</div>
                    <div className="msg-content">
                      <div className="msg-meta"><span>{assistantName}</span><span className="msg-time">thinking…</span></div>
                      <div className="typing-dots" aria-label="JARVIS is thinking"><i /><i /><i /></div>
                    </div>
                  </div>
                )}
              </div>

              {chatError && (
                <div className="inline-error chat-error"><TriangleAlert size={14} /> {chatError}</div>
              )}

              <form className="composer" onSubmit={(e) => { void submit(undefined, e); }}>
                <span className="composer-prompt" aria-hidden="true">&gt;_</span>
                <input
                  ref={inputRef}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder={`Message ${assistantName}…  (press / to focus)`}
                  aria-label={`Message ${assistantName}`}
                  maxLength={4000}
                  autoComplete="off"
                />
                <button type="submit" className="composer-send" disabled={!input.trim() || thinking} aria-label="Send message">
                  {thinking ? <Spinner size={17} /> : <Send size={17} />}
                </button>
              </form>
              <div className="quick-row">
                {QUICK_COMMANDS.map((cmd) => (
                  <button key={cmd} type="button" className="quick-chip quick-chip-sm" disabled={thinking} onClick={() => { void submit(cmd); }}>
                    {cmd}
                  </button>
                ))}
              </div>
              {latestEvent?.role === 'assistant' && voiceEnabled && assistantState === 'idle' && (
                <div className="speak-again-row">
                  <button type="button" className="link-inline" onClick={() => speak(latestEvent.content)}>
                    <Volume2 size={13} /> Replay last reply
                  </button>
                </div>
              )}
            </div>
          </div>
        </section>

        <div className="dash-col-right dash-cell-camera"><CameraPanel /></div>
        <div className="dash-cell-motion"><MotionPanel /></div>
        <div className="dash-cell-system"><SystemPanel /></div>
        <div className="dash-cell-tasks"><TasksPanel /></div>
        <div className="dash-cell-ai"><AIStatusPanel /></div>
        <div className="dash-cell-events"><EventsPanel /></div>
        <div className="dash-cell-notifs"><NotificationsPanel /></div>
      </div>

      {approvals.length > 0 && !emergencyStop && (
        <div className="dashboard-alert-strip">
          <TriangleAlert size={15} />
          <span>{approvals.length} action{approvals.length > 1 ? 's need' : ' needs'} your approval. Open Automation to review.</span>
          <Link to="/automation" className="link-inline">Review approvals <ChevronRight size={14} /></Link>
        </div>
      )}
      {unreadCount > 0 && notifications.length > 0 && (
        <span className="sr-only" aria-live="polite">{unreadCount} unread notifications</span>
      )}
    </div>
  );
}

