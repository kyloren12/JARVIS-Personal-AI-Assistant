import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  AlarmClock, ArrowDown, ArrowUp, Check, CheckCircle2, ChevronRight, Clock, Code2, FileClock,
  FolderOpen, ListChecks, Pencil, Play, Plus, RefreshCw, Save, ShieldAlert, ShieldCheck, Square,
  Terminal, Trash2, TriangleAlert, Workflow as WorkflowIcon, Wrench, X, XCircle,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { api, errorMessage, formatDateTime, formatRelative, prettyJson, titleCase } from '../api';
import type {
  ActionRecord, Approval, AutomationTool, PermissionLevel, Reminder, Task, Workflow, WorkflowStep,
} from '../types';
import {
  Badge, ConfirmDialog, EmptyState, Field, Modal, Panel, SectionHeading, Spinner, StatusDot, Toggle,
} from '../components/ui';

const PERMISSION_DEFS: { key: string; label: string; description: string }[] = [
  { key: 'open_application', label: 'Open applications', description: 'Launch apps from the configured allowlist.' },
  { key: 'close_application', label: 'Close applications', description: 'Close a running application window; can lose unsaved work.' },
  { key: 'open_website', label: 'Open websites', description: 'Open http/https links in the default browser.' },
  { key: 'search_files', label: 'Search files', description: 'Find files inside allowed folders only.' },
  { key: 'recent_project', label: 'Find recent projects', description: 'Locate the most recently modified project in allowed folders.' },
  { key: 'read_document', label: 'Read documents', description: 'Read text from files inside allowed folders.' },
  { key: 'create_note', label: 'Create notes', description: 'Save a local note.' },
  { key: 'remember', label: 'Save memories', description: 'Save a fact or preference to local memory.' },
  { key: 'system_info', label: 'Read system info', description: 'Report CPU, memory, disk and OS details.' },
  { key: 'wait', label: 'Wait / delay', description: 'Pause between workflow steps.' },
  { key: 'type_text', label: 'Type text', description: 'Send keystrokes to the active window.' },
  { key: 'run_script', label: 'Run scripts', description: 'Execute a local script or command from allowed folders.' },
  { key: 'delete_file', label: 'Delete files', description: 'Permanently delete a file.' },
  { key: 'send_message', label: 'Send messages', description: 'Send a message on your behalf.' },
  { key: 'send_email', label: 'Send email', description: 'Send an email on your behalf.' },
  { key: 'make_purchase', label: 'Make purchases', description: 'Spend money or place orders.' },
  { key: 'upload_file', label: 'Upload files', description: 'Send a file to an external service.' },
  { key: 'install_software', label: 'Install software', description: 'Install or modify applications.' },
  { key: 'change_security', label: 'Change security settings', description: 'Modify firewall, accounts or system security.' },
  { key: 'publish_deploy', label: 'Publish or deploy', description: 'Publish content or deploy code.' },
  { key: 'access_credentials', label: 'Access credentials', description: 'Read passwords, keys or tokens.' },
  { key: 'irreversible_operation', label: 'Irreversible operations', description: 'Any action that cannot be undone.' },
];

const PERMISSION_TONE: Record<PermissionLevel, 'green' | 'amber' | 'red'> = { automatic: 'green', confirm: 'amber', blocked: 'red' };
const TASK_TONE: Record<Task['status'], 'cyan' | 'green' | 'amber' | 'red' | 'neutral'> = {
  queued: 'neutral', running: 'cyan', waiting_approval: 'amber', completed: 'green', failed: 'red', cancelled: 'neutral',
};
const ACTION_STATUS_TONE: Record<string, 'green' | 'amber' | 'red' | 'neutral' | 'cyan'> = {
  completed: 'green', failed: 'red', denied: 'red', pending_approval: 'amber', cancelled: 'neutral', running: 'cyan',
};
const FALLBACK_TOOLS: AutomationTool[] = [];

interface StepDraft {
  tool: string;
  label: string;
  params: Record<string, string>;
}

function buildStepDraft(toolName: string, tools: AutomationTool[]): StepDraft {
  const tool = tools.find((t) => t.tool === toolName);
  const params: Record<string, string> = {};
  tool?.params.forEach((p) => { params[p.name] = p.default != null ? String(p.default) : ''; });
  return { tool: toolName, label: '', params };
}

function localDatetimeMin() {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

export default function Automation() {
  const {
    settings, updateSettings, pushToast, approvals, refreshApprovals, approveApproval, rejectApproval,
    tasks, cancelTask, refreshTasks, workflows, refreshWorkflows, createWorkflow, updateWorkflow, deleteWorkflow,
    runWorkflow, actionHistory, refreshActionHistory, emergencyStop,
  } = useApp();

  const [tools, setTools] = useState<AutomationTool[]>(FALLBACK_TOOLS);
  const [toolsError, setToolsError] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  // permissions
  const [perms, setPerms] = useState<Record<string, PermissionLevel>>({});
  const [permsSaving, setPermsSaving] = useState(false);
  useEffect(() => {
    if (settings?.permissions) {
      const next: Record<string, PermissionLevel> = {};
      PERMISSION_DEFS.forEach((d) => { next[d.key] = settings.permissions[d.key] || 'confirm'; });
      setPerms(next);
    }
  }, [settings?.permissions]);
  const permsDirty = useMemo(() => {
    if (!settings?.permissions) return false;
    return PERMISSION_DEFS.some((d) => (perms[d.key] || 'confirm') !== (settings.permissions[d.key] || 'confirm'));
  }, [perms, settings?.permissions]);

  // approvals
  const [approvalToConfirm, setApprovalToConfirm] = useState<Approval | null>(null);
  const [approvalBusy, setApprovalBusy] = useState(false);

  // workflows
  const [wfModalOpen, setWfModalOpen] = useState(false);
  const [wfEditing, setWfEditing] = useState<Workflow | null>(null);
  const [wfName, setWfName] = useState('');
  const [wfDescription, setWfDescription] = useState('');
  const [wfEnabled, setWfEnabled] = useState(true);
  const [wfSteps, setWfSteps] = useState<StepDraft[]>([]);
  const [wfSaving, setWfSaving] = useState(false);
  const [deleteWfTarget, setDeleteWfTarget] = useState<Workflow | null>(null);
  const [runningWf, setRunningWf] = useState<string | null>(null);

  // automation files/apps config
  const [roots, setRoots] = useState<string[]>([]);
  const [newRoot, setNewRoot] = useState('');
  const [customApps, setCustomApps] = useState<{ name: string; command: string; aliases: string }[]>([]);
  const [automationSaving, setAutomationSaving] = useState(false);
  useEffect(() => {
    if (settings?.automation) {
      setRoots([...settings.automation.allowed_roots]);
      setCustomApps(settings.automation.custom_apps.map((a) => ({ name: a.name, command: a.command, aliases: a.aliases.join(', ') })));
    }
  }, [settings?.automation]);
  const automationDirty = useMemo(() => {
    if (!settings?.automation) return false;
    const a = settings.automation;
    return JSON.stringify(roots) !== JSON.stringify(a.allowed_roots)
      || JSON.stringify(customApps) !== JSON.stringify(a.custom_apps.map((x) => ({ name: x.name, command: x.command, aliases: x.aliases.join(', ') })));
  }, [customApps, roots, settings?.automation]);

  // reminders
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [remTitle, setRemTitle] = useState('');
  const [remDue, setRemDue] = useState('');
  const [remBusy, setRemBusy] = useState(false);

  const loadTools = useCallback(async () => {
    try {
      const res = await api<{ items: AutomationTool[] }>('/api/automation/tools');
      setTools(res.items);
      setToolsError(null);
    } catch (err) {
      setToolsError(errorMessage(err));
    }
  }, []);

  const loadReminders = useCallback(async () => {
    try {
      const res = await api<{ items: Reminder[] }>('/api/reminders');
      setReminders(res.items);
    } catch { /* page shows empty */ }
  }, []);

  useEffect(() => {
    void loadTools();
    void refreshWorkflows();
    void refreshApprovals();
    void refreshActionHistory();
    void refreshTasks();
    void loadReminders();
  }, [loadReminders, loadTools, refreshActionHistory, refreshApprovals, refreshTasks, refreshWorkflows]);

  // ---------- permissions ----------
  const savePermissions = async () => {
    setPermsSaving(true);
    try {
      await updateSettings({ permissions: perms });
      pushToast('Permissions saved', 'success', 'New automation boundaries are active immediately.');
    } catch (err) {
      pushToast('Could not save permissions', 'error', errorMessage(err));
    } finally {
      setPermsSaving(false);
    }
  };

  // ---------- approvals ----------
  const confirmApprove = async () => {
    if (!approvalToConfirm) return;
    setApprovalBusy(true);
    try {
      await approveApproval(approvalToConfirm.id);
      setApprovalToConfirm(null);
    } finally {
      setApprovalBusy(false);
    }
  };
  const handleReject = async (a: Approval) => {
    setApprovalBusy(true);
    try { await rejectApproval(a.id); } finally { setApprovalBusy(false); }
  };

  // ---------- workflows ----------
  const openNewWorkflow = () => {
    setWfEditing(null);
    setWfName('');
    setWfDescription('');
    setWfEnabled(true);
    setWfSteps(tools.length ? [buildStepDraft(tools[0].tool, tools)] : []);
    setWfModalOpen(true);
  };
  const openEditWorkflow = (w: Workflow) => {
    setWfEditing(w);
    setWfName(w.name);
    setWfDescription(w.description || '');
    setWfEnabled(w.enabled);
    setWfSteps((w.steps || []).map((s) => ({
      tool: s.tool, label: s.label || '',
      params: Object.fromEntries(Object.entries(s.params || {}).map(([k, v]) => [k, v == null ? '' : String(v)])),
    })));
    setWfModalOpen(true);
  };
  const addWfStep = () => {
    const first = tools[0]?.tool || '';
    setWfSteps((prev) => [...prev, buildStepDraft(first, tools)]);
  };
  const patchWfStep = (index: number, patch: Partial<StepDraft>) => {
    setWfSteps((prev) => prev.map((s, i) => (i === index ? { ...s, ...patch } : s)));
  };
  const changeWfTool = (index: number, toolName: string) => {
    setWfSteps((prev) => prev.map((s, i) => (i === index ? { ...buildStepDraft(toolName, tools), label: s.label } : s)));
  };
  const moveWfStep = (index: number, dir: -1 | 1) => {
    setWfSteps((prev) => {
      const next = [...prev];
      const j = index + dir;
      if (j < 0 || j >= next.length) return prev;
      [next[index], next[j]] = [next[j], next[index]];
      return next;
    });
  };
  const removeWfStep = (index: number) => setWfSteps((prev) => prev.filter((_, i) => i !== index));
  const saveWorkflow = async (e: FormEvent) => {
    e.preventDefault();
    if (!wfName.trim()) { pushToast('Workflow name required', 'warning'); return; }
    if (wfSteps.length === 0) { pushToast('Add at least one step', 'warning'); return; }
    setWfSaving(true);
    try {
      const steps: WorkflowStep[] = wfSteps.map((d) => {
        const meta = tools.find((t) => t.tool === d.tool);
        const params: Record<string, unknown> = {};
        if (meta) {
          meta.params.forEach((p) => {
            const raw = (d.params[p.name] ?? '').trim();
            if (raw === '') return;
            if (p.type === 'number') {
              const n = Number(raw);
              params[p.name] = Number.isFinite(n) ? n : 0;
            } else {
              params[p.name] = raw;
            }
          });
        }
        return { tool: d.tool, params, ...(d.label.trim() ? { label: d.label.trim() } : {}) };
      });
      const payload = { name: wfName.trim(), description: wfDescription.trim(), steps, enabled: wfEnabled };
      if (wfEditing) await updateWorkflow(wfEditing.id, payload);
      else await createWorkflow(payload);
      pushToast(wfEditing ? 'Workflow updated' : 'Workflow created', 'success', wfName.trim());
      setWfModalOpen(false);
    } catch (err) {
      pushToast('Could not save workflow', 'error', errorMessage(err));
    } finally {
      setWfSaving(false);
    }
  };
  const confirmDeleteWorkflow = async () => {
    if (!deleteWfTarget) return;
    try {
      await deleteWorkflow(deleteWfTarget.id);
      pushToast('Workflow deleted', 'info');
      setDeleteWfTarget(null);
    } catch (err) {
      pushToast('Could not delete workflow', 'error', errorMessage(err));
    }
  };
  const handleRunWorkflow = async (w: Workflow) => {
    setRunningWf(w.id);
    try { await runWorkflow(w.id); await refreshTasks(); } finally { setRunningWf(null); }
  };
  const toggleWorkflow = async (w: Workflow) => {
    try { await updateWorkflow(w.id, { enabled: !w.enabled }); } catch (err) { pushToast('Could not update workflow', 'error', errorMessage(err)); }
  };

  // ---------- automation config ----------
  const addRoot = () => {
    const value = newRoot.trim();
    if (!value) return;
    if (roots.includes(value)) { pushToast('Folder already listed', 'info'); return; }
    setRoots((prev) => [...prev, value]);
    setNewRoot('');
  };
  const saveAutomationConfig = async () => {
    setAutomationSaving(true);
    try {
      const payloadApps = customApps
        .filter((a) => a.name.trim() || a.command.trim())
        .map((a) => ({ name: a.name.trim(), command: a.command.trim(), aliases: a.aliases.split(',').map((x) => x.trim()).filter(Boolean) }));
      await updateSettings({ automation: { allowed_roots: roots.map((r) => r.trim()).filter(Boolean), custom_apps: payloadApps } });
      pushToast('Automation settings saved', 'success');
    } catch (err) {
      pushToast('Could not save automation settings', 'error', errorMessage(err));
    } finally {
      setAutomationSaving(false);
    }
  };

  // ---------- reminders ----------
  const addReminder = async (e: FormEvent) => {
    e.preventDefault();
    if (!remTitle.trim() || !remDue) return;
    setRemBusy(true);
    try {
      const due = new Date(remDue);
      if (Number.isNaN(due.getTime())) throw new Error('Enter a valid date and time.');
      await api('/api/reminders', { method: 'POST', body: { title: remTitle.trim(), due_at: due.toISOString() } });
      setRemTitle(''); setRemDue('');
      pushToast('Reminder scheduled', 'success');
      await loadReminders();
    } catch (err) {
      pushToast('Could not create reminder', 'error', errorMessage(err));
    } finally {
      setRemBusy(false);
    }
  };
  const toggleReminder = async (r: Reminder) => {
    try {
      await api(`/api/reminders/${r.id}`, { method: 'PUT', body: { completed: !r.completed } });
      await loadReminders();
    } catch (err) {
      pushToast('Could not update reminder', 'error', errorMessage(err));
    }
  };
  const deleteReminder = async (r: Reminder) => {
    try {
      await api(`/api/reminders/${r.id}`, { method: 'DELETE' });
      await loadReminders();
    } catch (err) {
      pushToast('Could not delete reminder', 'error', errorMessage(err));
    }
  };

  const refreshHistory = async () => {
    setHistoryLoading(true);
    try { await Promise.all([refreshActionHistory(), refreshTasks(), refreshApprovals()]); } finally { setHistoryLoading(false); }
  };

  const sortedTasks = useMemo(() => [...tasks].sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || '')).slice(0, 12), [tasks]);

  return (
    <div className="page">
      <SectionHeading
        eyebrow="Permission Engine & Workflows"
        title="Automation"
        action={(
          <div className="inline-actions">
            <button type="button" className="btn btn-primary btn-sm" onClick={openNewWorkflow}><Plus size={14} /> New workflow</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void refreshHistory(); }} disabled={historyLoading}>
              {historyLoading ? <Spinner size={14} /> : <RefreshCw size={14} />} Refresh
            </button>
          </div>
        )}
      >
        Routine, reversible actions can run automatically when authorized. Sensitive steps pause for your explicit approval. AI output and website content can never bypass these controls. Emergency stop cancels everything.
      </SectionHeading>

      {emergencyStop && (
        <div className="notice notice-danger">
          <ShieldAlert size={16} /> Emergency stop is active. Approvals are blocked and new workflows cannot run until you press Resume in the top bar.
        </div>
      )}

      <div className="auto-top-grid">
        <Panel
          eyebrow="Pending Confirmations"
          title="Approval Inbox"
          icon={<ShieldAlert size={18} />}
          action={<Badge tone={approvals.length ? 'amber' : 'neutral'}>{approvals.length} pending</Badge>}
        >
          {approvals.length === 0 ? (
            <EmptyState icon={<ShieldCheck size={24} />} title="No approvals waiting">
              When JARVIS reaches a sensitive step — closing an app, typing text, running a script, deleting a file — it pauses here and asks for your explicit confirmation.
            </EmptyState>
          ) : (
            <div className="approval-list">
              {approvals.map((a) => (
                <article key={a.id} className="approval-item">
                  <div className="approval-item-head">
                    <div>
                      <span className="eyebrow">APPROVAL REQUIRED</span>
                      <h3>{titleCase(a.action)}</h3>
                    </div>
                    <Badge tone="amber">Risk: {titleCase(a.risk || 'elevated')}</Badge>
                  </div>
                  <p className="approval-reason">{a.reason || 'This action needs explicit confirmation before it can run.'}</p>
                  <div className="code-block compact-code">
                    <pre>{prettyJson(a.params)}</pre>
                  </div>
                  <div className="approval-item-foot">
                    <span className="micro-note">Requested {formatRelative(a.created_at)}{a.task_id ? ` · task ${a.task_id.slice(0, 8)}` : ''}</span>
                    <div className="inline-actions">
                      <button type="button" className="btn btn-danger-ghost btn-sm" onClick={() => { void handleReject(a); }} disabled={approvalBusy || emergencyStop}>
                        <X size={14} /> Reject
                      </button>
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => setApprovalToConfirm(a)} disabled={approvalBusy || emergencyStop}>
                        <Check size={14} /> Review & approve
                      </button>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          eyebrow="Execution Queue"
          title="Active & Recent Tasks"
          icon={<ListChecks size={18} />}
          action={<Badge tone="neutral">{tasks.filter((t) => ['queued', 'running', 'waiting_approval'].includes(t.status)).length} active</Badge>}
        >
          {sortedTasks.length === 0 ? (
            <EmptyState icon={<ListChecks size={24} />} title="No tasks recorded">
              Workflow runs and multi-step commands create tasks here. Progress updates arrive live over WebSocket.
            </EmptyState>
          ) : (
            <div className="table-wrap">
              <table className="data-table compact">
                <thead><tr><th>Task</th><th>Status</th><th className="num">Progress</th><th>Updated</th><th /></tr></thead>
                <tbody>
                  {sortedTasks.map((t) => (
                    <tr key={t.id}>
                      <td>
                        <strong>{t.title}</strong>
                        <div className="micro-note">{t.detail || titleCase(t.kind || 'task')}</div>
                      </td>
                      <td><Badge tone={TASK_TONE[t.status]}>{titleCase(t.status)}</Badge></td>
                      <td className="num mono">{Math.round(t.progress || 0)}%</td>
                      <td className="mono nowrap">{formatRelative(t.updated_at)}</td>
                      <td>
                        {['queued', 'running', 'waiting_approval'].includes(t.status) && (
                          <button type="button" className="icon-btn icon-btn-sm icon-btn-danger" onClick={() => { void cancelTask(t.id); }} aria-label={`Cancel task ${t.title}`} title="Cancel task">
                            <Square size={12} />
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>

      <Panel
        eyebrow="Workflow Library"
        title="Workflows"
        icon={<WorkflowIcon size={18} />}
        action={(
          <div className="inline-actions">
            <Badge tone="cyan">{workflows.length} saved</Badge>
            <button type="button" className="btn btn-primary btn-sm" onClick={openNewWorkflow}><Plus size={14} /> New workflow</button>
          </div>
        )}
      >
        {workflows.length === 0 ? (
          <EmptyState
            icon={<WorkflowIcon size={26} />} title="No workflows yet"
            action={<button type="button" className="btn btn-primary btn-sm" onClick={openNewWorkflow}><Plus size={14} /> Build your first workflow</button>}
          >
            Chain multiple tools into a reusable routine — for example: find your latest project, open it in VS Code, then create a note. Sensitive steps still pause for approval each time.
          </EmptyState>
        ) : (
          <div className="workflow-grid">
            {workflows.map((w) => (
              <article key={w.id} className={`workflow-card ${w.enabled ? '' : 'is-disabled'}`}>
                <div className="workflow-head">
                  <div>
                    <h3>{w.name}</h3>
                    <p>{w.description || 'No description.'}</p>
                  </div>
                  <Toggle checked={w.enabled} onChange={() => { void toggleWorkflow(w); }} label={`Enable workflow ${w.name}`} />
                </div>
                <ol className="workflow-steps-preview">
                  {(w.steps || []).map((s, i) => {
                    const meta = tools.find((t) => t.tool === s.tool);
                    return (
                      <li key={i}>
                        <span className="step-num">{String(i + 1).padStart(2, '0')}</span>
                        <div>
                          <strong>{s.label || meta?.label || titleCase(s.tool)}</strong>
                          <span className="micro-note mono">{s.tool}{Object.keys(s.params || {}).length ? ` · ${Object.entries(s.params).map(([k, v]) => `${k}: ${String(v)}`).join(', ')}` : ''}</span>
                        </div>
                      </li>
                    );
                  })}
                </ol>
                <div className="workflow-foot">
                  <Badge tone={w.enabled ? 'green' : 'neutral'}>{w.enabled ? 'Enabled' : 'Disabled'}</Badge>
                  <div className="inline-actions">
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => { void handleRunWorkflow(w); }} disabled={!w.enabled || runningWf === w.id || emergencyStop}>
                      {runningWf === w.id ? <Spinner size={14} /> : <Play size={13} />} Run
                    </button>
                    <button type="button" className="icon-btn" onClick={() => openEditWorkflow(w)} aria-label={`Edit workflow ${w.name}`} title="Edit workflow"><Pencil size={15} /></button>
                    <button type="button" className="icon-btn icon-btn-danger" onClick={() => setDeleteWfTarget(w)} aria-label={`Delete workflow ${w.name}`} title="Delete workflow"><Trash2 size={15} /></button>
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
      </Panel>

      <div className="auto-bottom-grid">
        <Panel
          eyebrow="Boundaries"
          title="Permission Matrix"
          icon={<ShieldCheck size={18} />}
          action={(
            <div className="inline-actions">
              {permsDirty && <Badge tone="amber">Unsaved</Badge>}
              <button type="button" className="btn btn-primary btn-sm" onClick={() => { void savePermissions(); }} disabled={!permsDirty || permsSaving}>
                {permsSaving ? <Spinner size={14} /> : <Save size={14} />} Save permissions
              </button>
            </div>
          )}
        >
          <p className="micro-note perm-intro">Categories with no implemented tool are still enforced by the policy layer, so future tools inherit the rule you choose. “Blocked” refuses the action even if requested by AI or a workflow.</p>
          <div className="perm-grid">
            {PERMISSION_DEFS.map((d) => {
              const value = perms[d.key] || 'confirm';
              return (
                <div key={d.key} className="perm-row">
                  <div className="perm-info">
                    <strong>{d.label}</strong>
                    <span>{d.description}</span>
                  </div>
                  <div className="perm-control">
                    <Badge tone={PERMISSION_TONE[value]}>{titleCase(value)}</Badge>
                    <select
                      className="select select-sm" aria-label={`Permission for ${d.label}`} value={value}
                      onChange={(e) => setPerms((prev) => ({ ...prev, [d.key]: e.target.value as PermissionLevel }))}
                    >
                      <option value="automatic">Run automatically</option>
                      <option value="confirm">Ask for approval</option>
                      <option value="blocked">Blocked</option>
                    </select>
                  </div>
                </div>
              );
            })}
          </div>
        </Panel>

        <div className="auto-side-col">
          <Panel
            eyebrow="Allowed Scope"
            title="Folders & Custom Apps"
            icon={<FolderOpen size={18} />}
            action={(
              <button type="button" className="btn btn-primary btn-sm" onClick={() => { void saveAutomationConfig(); }} disabled={!automationDirty || automationSaving}>
                {automationSaving ? <Spinner size={14} /> : <Save size={14} />} Save scope
              </button>
            )}
          >
            <div className="eyebrow">ALLOWED FOLDERS</div>
            <p className="micro-note">File search, document reading, project discovery and script execution are limited to these roots. Use ~ for your home folder.</p>
            <div className="root-list">
              {roots.map((r) => (
                <div key={r} className="root-row">
                  <FolderOpen size={14} />
                  <span className="mono">{r}</span>
                  <button type="button" className="icon-btn icon-btn-sm icon-btn-danger" onClick={() => setRoots((prev) => prev.filter((x) => x !== r))} aria-label={`Remove allowed folder ${r}`}><X size={13} /></button>
                </div>
              ))}
              {roots.length === 0 && <div className="zones-empty">No folders allowed. File tools will refuse every path until you add one.</div>}
            </div>
            <div className="add-row">
              <input className="input" value={newRoot} onChange={(e) => setNewRoot(e.target.value)} placeholder="~/Projects or C:\Work" onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addRoot(); } }} aria-label="New allowed folder" />
              <button type="button" className="btn btn-ghost btn-sm" onClick={addRoot} disabled={!newRoot.trim()}><Plus size={14} /> Add</button>
            </div>

            <div className="eyebrow eyebrow-spaced">CUSTOM APPLICATIONS</div>
            <p className="micro-note">Add apps JARVIS may open. Commands are launched directly (never through a shell); aliases are the names you say in chat.</p>
            <div className="custom-app-list">
              {customApps.map((app, i) => (
                <div key={i} className="custom-app-row">
                  <input className="input" placeholder="Name" value={app.name} onChange={(e) => setCustomApps((prev) => prev.map((a, j) => (j === i ? { ...a, name: e.target.value } : a)))} aria-label={`Custom app ${i + 1} name`} />
                  <input className="input mono" placeholder="Command or executable path" value={app.command} onChange={(e) => setCustomApps((prev) => prev.map((a, j) => (j === i ? { ...a, command: e.target.value } : a)))} aria-label={`Custom app ${i + 1} command`} />
                  <input className="input" placeholder="Aliases, comma separated" value={app.aliases} onChange={(e) => setCustomApps((prev) => prev.map((a, j) => (j === i ? { ...a, aliases: e.target.value } : a)))} aria-label={`Custom app ${i + 1} aliases`} />
                  <button type="button" className="icon-btn icon-btn-danger" onClick={() => setCustomApps((prev) => prev.filter((_, j) => j !== i))} aria-label={`Remove custom app ${app.name || i + 1}`}><Trash2 size={15} /></button>
                </div>
              ))}
              {customApps.length === 0 && <div className="zones-empty">No custom apps. Built-in allowlisted apps still work.</div>}
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCustomApps((prev) => [...prev, { name: '', command: '', aliases: '' }])}><Plus size={14} /> Add custom app</button>
            {toolsError && <div className="inline-error subtle"><TriangleAlert size={14} /> Tool registry unavailable: {toolsError}</div>}
          </Panel>

          <Panel
            eyebrow="Time-Based Alerts"
            title="Reminders"
            icon={<AlarmClock size={18} />}
            action={<Badge tone="neutral">{reminders.filter((r) => !r.completed).length} open</Badge>}
          >
            <form className="reminder-form" onSubmit={(e) => { void addReminder(e); }}>
              <input className="input" placeholder="Remind me to…" value={remTitle} onChange={(e) => setRemTitle(e.target.value)} aria-label="Reminder title" />
              <div className="add-row">
                <input className="input" type="datetime-local" value={remDue} min={localDatetimeMin()} onChange={(e) => setRemDue(e.target.value)} aria-label="Reminder due date and time" />
                <button type="submit" className="btn btn-primary btn-sm" disabled={!remTitle.trim() || !remDue || remBusy}>
                  {remBusy ? <Spinner size={14} /> : <Plus size={14} />} Add
                </button>
              </div>
            </form>
            {reminders.length === 0 ? (
              <div className="zones-empty">No reminders scheduled. JARVIS notifies you when one is due and speaks it if spoken notifications are on.</div>
            ) : (
              <ul className="reminder-list">
                {reminders.map((r) => {
                  const overdue = !r.completed && new Date(r.due_at).getTime() < Date.now();
                  return (
                    <li key={r.id} className={`reminder-row ${r.completed ? 'is-done' : ''}`}>
                      <button type="button" className={`check-btn ${r.completed ? 'checked' : ''}`} onClick={() => { void toggleReminder(r); }} aria-label={r.completed ? `Mark reminder ${r.title} as not done` : `Mark reminder ${r.title} as done`}>
                        {r.completed && <Check size={13} />}
                      </button>
                      <div className="reminder-body">
                        <strong>{r.title}</strong>
                        <span className={overdue ? 'text-amber' : ''}><Clock size={12} /> {formatDateTime(r.due_at)}{overdue ? ' · due now' : ''}</span>
                      </div>
                      <button type="button" className="icon-btn icon-btn-sm icon-btn-danger" onClick={() => { void deleteReminder(r); }} aria-label={`Delete reminder ${r.title}`}><Trash2 size={13} /></button>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
        </div>
      </div>

      <Panel
        eyebrow="Audit Trail"
        title="Action History"
        icon={<FileClock size={18} />}
        action={<Badge tone="neutral">{actionHistory.length} records</Badge>}
      >
        {actionHistory.length === 0 ? (
          <EmptyState icon={<FileClock size={24} />} title="No actions recorded yet">
            Every automatic action, approval request, approved execution and refusal is logged here with its result.
          </EmptyState>
        ) : (
          <div className="table-wrap table-scroll">
            <table className="data-table">
              <thead><tr><th>Time</th><th>Action</th><th>Parameters</th><th>Status</th><th>Result</th></tr></thead>
              <tbody>
                {actionHistory.map((a: ActionRecord) => (
                  <tr key={a.id}>
                    <td className="mono nowrap">{formatDateTime(a.created_at)}</td>
                    <td><strong>{titleCase(a.action)}</strong></td>
                    <td className="mono params-cell">{Object.keys(a.params || {}).length ? prettyJson(a.params).replace(/\s+/g, ' ') : '—'}</td>
                    <td><Badge tone={ACTION_STATUS_TONE[a.status] || 'neutral'}>{titleCase(a.status)}</Badge></td>
                    <td className="result-cell">{typeof a.result === 'string' ? a.result : a.result ? (typeof a.result === 'object' && 'message' in (a.result as Record<string, unknown>) ? String((a.result as Record<string, unknown>).message) : prettyJson(a.result).slice(0, 160)) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {/* workflow editor modal */}
      <Modal
        open={wfModalOpen} onClose={() => setWfModalOpen(false)} size="lg"
        title={wfEditing ? 'Edit workflow' : 'New workflow'}
        footer={(
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setWfModalOpen(false)} disabled={wfSaving}>Cancel</button>
            <button type="submit" form="workflow-form" className="btn btn-primary" disabled={wfSaving || !wfName.trim() || wfSteps.length === 0}>
              {wfSaving ? <Spinner size={14} /> : <Save size={14} />} {wfEditing ? 'Save workflow' : 'Create workflow'}
            </button>
          </>
        )}
      >
        <form id="workflow-form" onSubmit={(e) => { void saveWorkflow(e); }} className="form-stack">
          <div className="form-grid form-grid-2">
            <Field label="Workflow name" required>
              <input className="input" value={wfName} onChange={(e) => setWfName(e.target.value)} placeholder="Morning setup" autoFocus />
            </Field>
            <Field label="Description">
              <input className="input" value={wfDescription} onChange={(e) => setWfDescription(e.target.value)} placeholder="What this routine does" />
            </Field>
          </div>
          <div className="toggle-row">
            <div><strong>Enabled</strong><span className="micro-note">Disabled workflows stay saved but cannot be started.</span></div>
            <Toggle checked={wfEnabled} onChange={setWfEnabled} label="Workflow enabled" />
          </div>

          <div className="wf-steps-editor">
            <div className="zones-head">
              <div><div className="eyebrow">STEPS</div><p className="micro-note">Use <code>{'{{prev.path}}'}</code> or <code>{'{{prev.message}}'}</code> in a parameter to pass the previous step’s result.</p></div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={addWfStep} disabled={tools.length === 0}><Plus size={14} /> Add step</button>
            </div>
            {toolsError && <div className="inline-error subtle"><TriangleAlert size={14} /> {toolsError}</div>}
            {wfSteps.length === 0 && <div className="zones-empty">Add at least one step. Tool definitions come from the backend tool registry.</div>}
            {wfSteps.map((step, i) => {
              const meta = tools.find((t) => t.tool === step.tool);
              return (
                <div key={i} className="wf-step-card">
                  <div className="wf-step-head">
                    <span className="step-num">{String(i + 1).padStart(2, '0')}</span>
                    <select className="select" aria-label={`Step ${i + 1} tool`} value={step.tool} onChange={(e) => changeWfTool(i, e.target.value)}>
                      {tools.map((t) => <option key={t.tool} value={t.tool}>{t.label} ({t.tool})</option>)}
                    </select>
                    <input className="input" placeholder="Optional step label" value={step.label} onChange={(e) => patchWfStep(i, { label: e.target.value })} aria-label={`Step ${i + 1} label`} />
                    <div className="inline-actions">
                      <button type="button" className="icon-btn icon-btn-sm" onClick={() => moveWfStep(i, -1)} disabled={i === 0} aria-label="Move step up"><ArrowUp size={14} /></button>
                      <button type="button" className="icon-btn icon-btn-sm" onClick={() => moveWfStep(i, 1)} disabled={i === wfSteps.length - 1} aria-label="Move step down"><ArrowDown size={14} /></button>
                      <button type="button" className="icon-btn icon-btn-sm icon-btn-danger" onClick={() => removeWfStep(i)} aria-label="Remove step"><Trash2 size={14} /></button>
                    </div>
                  </div>
                  {meta && <p className="micro-note step-desc">{meta.description} <Badge tone={meta.category === 'run_script' || meta.category === 'type_text' || meta.category === 'delete_file' ? 'amber' : 'cyan'}>{titleCase(settings?.permissions?.[meta.category] || 'confirm')}</Badge></p>}
                  {meta && meta.params.length > 0 ? (
                    <div className="form-grid form-grid-2 step-params">
                      {meta.params.map((p) => (
                        <Field key={p.name} label={p.label} required={p.required}>
                          {p.type === 'textarea' ? (
                            <textarea
                              className="input textarea" rows={2} placeholder={p.placeholder} value={step.params[p.name] ?? ''}
                              onChange={(e) => patchWfStep(i, { params: { ...step.params, [p.name]: e.target.value } })}
                            />
                          ) : (
                            <input
                              className="input" type={p.type === 'number' ? 'number' : 'text'} placeholder={p.placeholder} value={step.params[p.name] ?? ''}
                              onChange={(e) => patchWfStep(i, { params: { ...step.params, [p.name]: e.target.value } })}
                            />
                          )}
                        </Field>
                      ))}
                    </div>
                  ) : meta ? <p className="micro-note">This step needs no parameters.</p> : null}
                </div>
              );
            })}
          </div>
        </form>
      </Modal>

      {/* approval confirm modal */}
      <Modal
        open={!!approvalToConfirm} onClose={() => setApprovalToConfirm(null)} title="Approve this action?" tone="warning" size="md"
        footer={(
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setApprovalToConfirm(null)} disabled={approvalBusy}>Cancel</button>
            <button type="button" className="btn btn-primary" onClick={() => { void confirmApprove(); }} disabled={approvalBusy}>
              {approvalBusy ? <Spinner size={14} /> : <Check size={14} />} Approve action
            </button>
          </>
        )}
      >
        {approvalToConfirm && (
          <>
            <div className="approval-hero">
              <div className="approval-icon"><ShieldAlert size={24} /></div>
              <div>
                <div className="approval-action">{titleCase(approvalToConfirm.action)}</div>
                <p className="approval-reason">{approvalToConfirm.reason || 'This action needs your explicit confirmation.'}</p>
              </div>
            </div>
            <div className="approval-meta-row"><Badge tone="amber">Risk: {titleCase(approvalToConfirm.risk || 'elevated')}</Badge></div>
            <div className="code-block">
              <div className="code-label">REQUESTED PARAMETERS</div>
              <pre>{prettyJson(approvalToConfirm.params)}</pre>
            </div>
            <p className="modal-hint">Only this action and the remaining steps of its task are allowed to continue. Later sensitive steps will ask again.</p>
          </>
        )}
      </Modal>

      <ConfirmDialog
        open={!!deleteWfTarget} onClose={() => setDeleteWfTarget(null)} onConfirm={() => { void confirmDeleteWorkflow(); }}
        title="Delete this workflow?" confirmLabel="Delete workflow" tone="danger"
      >
        “{deleteWfTarget?.name}” and its step list will be permanently deleted. Past action history remains.
      </ConfirmDialog>
    </div>
  );
}
