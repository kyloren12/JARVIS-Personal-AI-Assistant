import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity, BarChart3, Check, CheckCircle2, Cpu, ExternalLink, Eye, EyeOff, KeyRound, Link2,
  PlugZap, RefreshCw, Route, Save, ShieldCheck, Sparkles, TriangleAlert, XCircle, Zap,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { api, errorMessage, formatDateTime, titleCase } from '../api';
import type { ProviderId, ProviderInfo, RoutingInfo } from '../types';
import { Badge, ConfirmDialog, EmptyState, Field, Meter, Panel, SectionHeading, Spinner, StatusDot, Toggle } from '../components/ui';

const PROVIDER_ORDER: ProviderId[] = ['gemini', 'groq', 'ollama'];
const FALLBACK_INTENTS: RoutingInfo['local_intents'] = [
  { intent: 'time', examples: ['What time is it?'], description: 'Answered locally with no API call.' },
  { intent: 'math', examples: ['What is 18 * 7 + 4?'], description: 'Calculated locally in a safe parser.' },
  { intent: 'vision', examples: ["What's happening in the room?", 'Is someone in the room?'], description: 'Uses the local camera state, motion tracks and YOLO detections.' },
  { intent: 'automation', examples: ['Open calculator', 'Search my files for budget'], description: 'Runs allowlisted actions through the permission engine.' },
  { intent: 'memory', examples: ['Remember that I prefer …', 'What do you remember?'], description: 'Reads and writes local SQLite memory.' },
  { intent: 'planning', examples: ['Find my latest project and open it in VS Code'], description: 'Combines local steps; cloud AI is optional for complex plans.' },
  { intent: 'complex', examples: ['Explain quantum computing', 'Summarize this document'], description: 'Routed to your configured Gemini, Groq or Ollama model.' },
];

interface CardState {
  available: boolean | null; last_error?: string | null; configured: boolean; has_api_key: boolean;
  api_key_hint: string; model: string; base_url?: string; models: string[]; enabled: boolean;
}

function ProviderCard({
  provider, onClearKey,
}: {
  provider: ProviderInfo;
  onClearKey: (id: ProviderId) => void;
}) {
  const { updateSettings, saveApiKey, testProvider, refreshModels, refreshProviders, refreshUsage, pushToast } = useApp();
  const [model, setModel] = useState(provider.model || '');
  const [baseUrl, setBaseUrl] = useState(provider.base_url || '');
  const [keyInput, setKeyInput] = useState('');
  const [showKey, setShowKey] = useState(false);
  const [saving, setSaving] = useState(false);
  const [keyBusy, setKeyBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [modelsBusy, setModelsBusy] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string; latency_ms?: number; model?: string } | null>(null);
  const [enabledBusy, setEnabledBusy] = useState(false);

  useEffect(() => { setModel(provider.model || ''); }, [provider.model]);
  useEffect(() => { setBaseUrl(provider.base_url || ''); }, [provider.base_url]);

  const dirty = model.trim() !== (provider.model || '') || (provider.id === 'ollama' && baseUrl.trim() !== (provider.base_url || ''));
  const ready = provider.enabled && !!provider.available;
  const statusLabel = !provider.enabled ? 'Disabled' : ready ? 'Available' : provider.configured ? 'Unavailable' : 'Not configured';
  const statusTone = !provider.enabled ? 'neutral' : ready ? 'green' : provider.configured ? 'amber' : 'neutral';

  const saveModel = async (notify = true) => {
    if (!model.trim()) {
      pushToast('Model required', 'warning', 'Enter or select a model identifier first.');
      return false;
    }
    setSaving(true);
    try {
      const patch: Record<string, unknown> = { model: model.trim() };
      if (provider.id === 'ollama') patch.base_url = baseUrl.trim() || 'http://127.0.0.1:11434';
      await updateSettings({ ai: { [provider.id]: patch } });
      if (notify) pushToast('Model saved', 'success', `${provider.name}: ${model.trim()}`);
      return true;
    } catch (err) {
      pushToast('Could not save model', 'error', errorMessage(err));
      return false;
    } finally {
      setSaving(false);
    }
  };

  const toggleEnabled = async (value: boolean) => {
    setEnabledBusy(true);
    try {
      await updateSettings({ ai: { [provider.id]: { enabled: value } } });
      setTestResult(null);
    } catch (err) {
      pushToast('Could not update provider', 'error', errorMessage(err));
    } finally {
      setEnabledBusy(false);
    }
  };

  const handleSaveKey = async () => {
    if (!keyInput.trim()) return;
    setKeyBusy(true);
    try {
      await saveApiKey(provider.id, keyInput.trim());
      setKeyInput('');
      setTestResult(null);
      pushToast('API key saved securely', 'success', `${provider.name} key is encrypted at rest and never sent to the browser again.`);
    } catch (err) {
      pushToast('Could not save API key', 'error', errorMessage(err));
    } finally {
      setKeyBusy(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      if (dirty) {
        const ok = await saveModel(false);
        if (!ok) return;
      }
      const res = await testProvider(provider.id);
      setTestResult(res);
      await refreshProviders();
      void refreshUsage();
      pushToast(res.ok ? 'Connection OK' : 'Connection failed', res.ok ? 'success' : 'error', res.message);
    } catch (err) {
      const message = errorMessage(err);
      setTestResult({ ok: false, message });
      pushToast('Connection test failed', 'error', message);
    } finally {
      setTesting(false);
    }
  };

  const handleRefreshModels = async () => {
    setModelsBusy(true);
    try {
      const updated = await refreshModels(provider.id);
      const p = updated.providers[provider.id];
      if (p.last_error && p.models.length === 0) pushToast('Model list unavailable', 'warning', p.last_error);
      else pushToast('Models refreshed', 'success', `${p.models.length} model${p.models.length === 1 ? '' : 's'} reported by ${provider.name}.`);
    } catch (err) {
      pushToast('Could not fetch models', 'error', errorMessage(err));
    } finally {
      setModelsBusy(false);
    }
  };

  return (
    <article className={`provider-card ${ready ? 'is-ready' : ''} ${!provider.enabled ? 'is-disabled' : ''}`}>
      <header className="provider-card-head">
        <div className="provider-ident">
          <span className={`provider-logo logo-${provider.id}`}>
            {provider.id === 'gemini' ? <Sparkles size={20} /> : provider.id === 'groq' ? <Zap size={20} /> : <Cpu size={20} />}
          </span>
          <div>
            <h3>{provider.name}</h3>
            <span className="micro-note">
              {provider.id === 'gemini' ? 'Reasoning, planning, document analysis' : provider.id === 'groq' ? 'Fast responses and tool selection' : 'Local open-source models on this computer'}
            </span>
          </div>
        </div>
        <div className="provider-head-right">
          <Badge tone={statusTone}><StatusDot tone={!provider.enabled ? 'dim' : ready ? 'green' : provider.configured ? 'amber' : 'dim'} pulse={ready} /> {statusLabel}</Badge>
          <Toggle checked={provider.enabled} onChange={(v) => { void toggleEnabled(v); }} label={`Enable ${provider.name}`} disabled={enabledBusy} />
        </div>
      </header>

      {provider.last_error && provider.enabled && !ready && (
        <div className="inline-error subtle"><TriangleAlert size={14} /> {provider.last_error}</div>
      )}

      <div className="provider-form">
        {provider.id === 'ollama' && (
          <Field label="Ollama base URL" hint="Local server address. Keep it on 127.0.0.1 unless you secured it yourself.">
            <input className="input" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://127.0.0.1:11434" spellCheck={false} />
          </Field>
        )}

        <Field label="Model identifier" hint="Saved identifiers are verified against the provider; JARVIS never silently substitutes another model.">
          <div className="model-row">
            <input
              className="input mono" list={`models-${provider.id}`} value={model}
              onChange={(e) => setModel(e.target.value)} placeholder={provider.id === 'gemini' ? 'gemini-3.5-flash-lite' : provider.id === 'groq' ? 'llama-3.3-70b-versatile' : 'llama3.2:3b'}
              spellCheck={false}
            />
            <datalist id={`models-${provider.id}`}>
              {provider.models.map((m) => <option key={m} value={m} />)}
            </datalist>
            {provider.models.length > 0 && (
              <select className="select select-sm" aria-label={`Pick a fetched ${provider.name} model`} value="" onChange={(e) => { if (e.target.value) setModel(e.target.value); }}>
                <option value="">{provider.models.length} fetched models…</option>
                {provider.models.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            )}
          </div>
        </Field>

        <Field
          label={provider.id === 'ollama' ? 'API key (optional)' : 'API key'}
          hint={(
            <>
              {provider.has_api_key
                ? <>Stored encrypted on this computer as <code>{provider.api_key_hint || '••••••••'}</code>. The full key is never returned to the browser.</>
                : 'No key stored. You can also use the GEMINI_API_KEY or GROQ_API_KEY environment variable when starting the server.'}
            </>
          )}
        >
          <div className="key-row">
            <div className="key-input-wrap">
              <KeyRound size={15} />
              <input
                className="input input-flat mono" type={showKey ? 'text' : 'password'}
                value={keyInput} onChange={(e) => setKeyInput(e.target.value)}
                placeholder={provider.has_api_key ? `Enter a new key to replace ${provider.api_key_hint || 'the saved key'}…` : 'Paste API key…'}
                autoComplete="new-password" spellCheck={false} aria-label={`${provider.name} API key`}
              />
              <button type="button" className="icon-btn icon-btn-sm" onClick={() => setShowKey((s) => !s)} aria-label={showKey ? 'Hide key input' : 'Show key input'} title={showKey ? 'Hide' : 'Show'}>
                {showKey ? <EyeOff size={14} /> : <Eye size={14} />}
              </button>
            </div>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => { void handleSaveKey(); }} disabled={!keyInput.trim() || keyBusy}>
              {keyBusy ? <Spinner size={14} /> : <ShieldCheck size={14} />} Save key
            </button>
            {provider.has_api_key && (
              <button type="button" className="btn btn-danger-ghost btn-sm" onClick={() => onClearKey(provider.id)} title="Remove stored key">
                Clear
              </button>
            )}
          </div>
        </Field>
      </div>

      {testResult && (
        <div className={`test-result ${testResult.ok ? 'is-ok' : 'is-fail'}`}>
          {testResult.ok ? <CheckCircle2 size={16} /> : <XCircle size={16} />}
          <div>
            <strong>{testResult.ok ? 'Connection OK' : 'Connection failed'}</strong>
            <span>
              {testResult.message}
              {testResult.ok && testResult.latency_ms != null ? ` · ${testResult.latency_ms} ms` : ''}
              {testResult.ok && testResult.model ? ` · ${testResult.model}` : ''}
            </span>
          </div>
        </div>
      )}

      <footer className="provider-card-foot">
        <div className="inline-actions">
          <button type="button" className="btn btn-primary btn-sm" onClick={() => { void saveModel(); }} disabled={!dirty || saving || !model.trim()}>
            {saving ? <Spinner size={14} /> : <Save size={14} />} Save model
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void handleTest(); }} disabled={testing || saving || !provider.enabled}>
            {testing ? <Spinner size={14} /> : <PlugZap size={14} />} Test connection
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void handleRefreshModels(); }} disabled={modelsBusy || !provider.enabled}>
            {modelsBusy ? <Spinner size={14} /> : <RefreshCw size={14} />} Models
          </button>
        </div>
        <a className="link-inline" href={provider.setup_url} target="_blank" rel="noreferrer noopener">
          Get {provider.name} <ExternalLink size={13} />
        </a>
      </footer>
    </article>
  );
}

export default function AIPage() {
  const {
    settings, providers, usage, updateSettings, saveApiKey, refreshProviders, refreshUsage, refreshModels, pushToast,
  } = useApp();
  const [routingMode, setRoutingMode] = useState<'auto' | 'local_only' | 'prefer_provider'>('auto');
  const [preferred, setPreferred] = useState<ProviderId>('groq');
  const [allowFallback, setAllowFallback] = useState(true);
  const [savingRouting, setSavingRouting] = useState(false);
  const [refreshingAll, setRefreshingAll] = useState(false);
  const [routingInfo, setRoutingInfo] = useState<RoutingInfo | null>(null);
  const [clearKeyTarget, setClearKeyTarget] = useState<ProviderId | null>(null);
  const [clearBusy, setClearBusy] = useState(false);

  useEffect(() => {
    if (!providers) return;
    setRoutingMode((providers.routing_mode as 'auto' | 'local_only' | 'prefer_provider') || 'auto');
    setPreferred(providers.preferred_provider || 'groq');
    setAllowFallback(!!providers.allow_fallback);
  }, [providers?.routing_mode, providers?.preferred_provider, providers?.allow_fallback, providers]);

  const loadUsageAndInfo = useCallback(async () => {
    try {
      const [u, info] = await Promise.all([
        refreshUsage(),
        api<RoutingInfo>('/api/routing/info').catch(() => null),
      ]);
      void u;
      if (info && info.local_intents?.length) setRoutingInfo(info);
    } catch { /* page still works with cached data */ }
  }, [refreshUsage]);

  useEffect(() => {
    void loadUsageAndInfo();
    void refreshProviders();
  }, [loadUsageAndInfo, refreshProviders]);

  const routingDirty = !!providers && (
    routingMode !== providers.routing_mode || preferred !== providers.preferred_provider || allowFallback !== providers.allow_fallback
  );

  const saveRouting = async () => {
    setSavingRouting(true);
    try {
      await updateSettings({ ai: { routing_mode: routingMode, preferred_provider: preferred, allow_fallback: allowFallback } });
      pushToast('Routing preferences saved', 'success');
    } catch (err) {
      pushToast('Could not save routing', 'error', errorMessage(err));
    } finally {
      setSavingRouting(false);
    }
  };

  const refreshAllModels = async () => {
    setRefreshingAll(true);
    try {
      await refreshModels();
      pushToast('Model lists refreshed', 'info');
    } catch (err) {
      pushToast('Model refresh failed', 'error', errorMessage(err));
    } finally {
      setRefreshingAll(false);
    }
  };

  const confirmClearKey = async () => {
    if (!clearKeyTarget) return;
    setClearBusy(true);
    try {
      await saveApiKey(clearKeyTarget, '');
      pushToast('API key removed', 'info');
      setClearKeyTarget(null);
    } catch (err) {
      pushToast('Could not remove key', 'error', errorMessage(err));
    } finally {
      setClearBusy(false);
    }
  };

  const providerList = providers ? PROVIDER_ORDER.map((id) => providers.providers[id]).filter(Boolean) : [];
  const intents = routingInfo?.local_intents?.length ? routingInfo.local_intents : FALLBACK_INTENTS;
  const maxDayValue = useMemo(() => {
    if (!usage?.by_day?.length) return 1;
    return Math.max(1, ...usage.by_day.map((d) => Math.max(d.requests, d.tokens)));
  }, [usage]);

  return (
    <div className="page">
      <SectionHeading
        eyebrow="Multi-Provider Intelligence"
        title="AI Core"
        action={(
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void refreshAllModels(); }} disabled={refreshingAll}>
            {refreshingAll ? <Spinner size={14} /> : <RefreshCw size={14} />} Refresh all model lists
          </button>
        )}
      >
        A local routing layer decides which requests never need a cloud model. Gemini, Groq and Ollama are optional; local features keep working with no API key and no internet. Keys are encrypted on this computer and never exposed to the frontend.
      </SectionHeading>

      {!providers ? (
        <div className="skeleton-block"><Spinner size={18} /> Loading provider configuration…</div>
      ) : (
        <>
          <div className="ai-grid">
            <Panel
              eyebrow="Routing Policy"
              title="Intelligent Routing"
              icon={<Route size={18} />}
              action={<Badge tone={routingDirty ? 'amber' : 'cyan'}>{routingDirty ? 'UNSAVED' : routingMode === 'auto' ? 'LOCAL-FIRST' : routingMode === 'local_only' ? 'LOCAL ONLY' : 'PREFERRED'}</Badge>}
            >
              <div className="form-grid form-grid-2">
                <Field label="Routing mode" hint="Automatic sends simple work to local modules and only complex requests to an AI provider.">
                  <select className="input" value={routingMode} onChange={(e) => setRoutingMode(e.target.value as typeof routingMode)}>
                    <option value="auto">Automatic — local-first</option>
                    <option value="local_only">Local only — never call AI providers</option>
                    <option value="prefer_provider">Prefer a specific provider</option>
                  </select>
                </Field>
                <Field label="Preferred provider" hint="Used first for complex requests in automatic mode, and exclusively in preferred mode.">
                  <select className="input" value={preferred} onChange={(e) => setPreferred(e.target.value as ProviderId)}>
                    <option value="groq">Groq — fast responses</option>
                    <option value="gemini">Google Gemini — deep reasoning</option>
                    <option value="ollama">Ollama — fully local</option>
                  </select>
                </Field>
              </div>
              <div className="toggle-row setting-row">
                <div>
                  <strong>Allow fallback to another provider</strong>
                  <p className="micro-note">If the preferred provider is rate-limited or down, try the next available provider. The reply always shows which provider answered, and fallback is reported — never silent.</p>
                </div>
                <Toggle checked={allowFallback} onChange={setAllowFallback} label="Allow fallback to another AI provider" />
              </div>
              <div className="form-actions">
                <button type="button" className="btn btn-primary btn-sm" onClick={() => { void saveRouting(); }} disabled={!routingDirty || savingRouting}>
                  {savingRouting ? <Spinner size={14} /> : <Save size={14} />} Save routing
                </button>
                {routingMode === 'local_only' && <span className="micro-note">Complex questions will report that cloud providers are disabled instead of sending data out.</span>}
              </div>
            </Panel>

            <Panel
              eyebrow="Local Decision Layer"
              title="What Stays On This Computer"
              icon={<ShieldCheck size={18} />}
              className="routing-info-panel"
            >
              <ul className="intent-list">
                {intents.map((it) => (
                  <li key={it.intent}>
                    <div className="intent-head">
                      <span className="intent-name">{it.intent.toUpperCase()}</span>
                      <span className="intent-examples">{it.examples.slice(0, 2).map((ex) => `“${ex}”`).join(' · ')}</span>
                    </div>
                    <p>{it.description}</p>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>

          <div className="provider-grid">
            {providerList.map((p) => (
              <ProviderCard key={p.id} provider={p} onClearKey={(id) => setClearKeyTarget(id)} />
            ))}
          </div>

          <div className="usage-grid">
            <Panel
              eyebrow="API Accounting"
              title="Usage & Reliability"
              icon={<BarChart3 size={18} />}
              action={(
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void refreshUsage(); }}>
                  <RefreshCw size={13} /> Refresh usage
                </button>
              )}
            >
              {!usage ? (
                <div className="skeleton-block"><Spinner size={16} /> Loading usage data…</div>
              ) : (
                <>
                  <div className="usage-stat-row">
                    <div className="usage-stat"><span>TODAY</span><strong>{usage.today.requests}</strong><small>requests · {usage.today.tokens.toLocaleString()} tokens</small></div>
                    <div className="usage-stat"><span>ALL TIME</span><strong>{usage.total.requests}</strong><small>requests · {usage.total.tokens.toLocaleString()} tokens</small></div>
                    <div className="usage-stat"><span>ERRORS</span><strong>{usage.total.errors}</strong><small>{usage.total.requests > 0 ? `${Math.round((usage.total.errors / usage.total.requests) * 100)}% of calls` : 'no calls yet'}</small></div>
                  </div>

                  <div className="usage-chart" aria-label="Requests and tokens per day">
                    {usage.by_day.length === 0 && <div className="micro-note">No API calls recorded yet. Usage appears after your first cloud or Ollama request.</div>}
                    {usage.by_day.map((d) => (
                      <div key={d.date} className="usage-bar-col" title={`${d.date}: ${d.requests} requests, ${d.tokens} tokens`}>
                        <div className="usage-bars">
                          <span className="usage-bar bar-req" style={{ height: `${Math.max(3, (d.requests / maxDayValue) * 100)}%` }} />
                          <span className="usage-bar bar-tok" style={{ height: `${Math.max(3, (d.tokens / maxDayValue) * 100)}%` }} />
                        </div>
                        <span className="usage-day">{d.date.slice(5)}</span>
                      </div>
                    ))}
                  </div>
                  <div className="chart-legend usage-legend">
                    <span><i className="legend-dot legend-cpu" /> Requests</span>
                    <span><i className="legend-dot legend-tok" /> Tokens</span>
                  </div>

                  {usage.by_provider.length > 0 && (
                    <div className="table-wrap">
                      <table className="data-table compact">
                        <thead><tr><th>Provider</th><th className="num">Requests</th><th className="num">Tokens</th><th className="num">Avg latency</th><th className="num">Errors</th></tr></thead>
                        <tbody>
                          {usage.by_provider.map((p) => (
                            <tr key={p.provider}>
                              <td>{titleCase(p.provider)}</td>
                              <td className="num mono">{p.requests}</td>
                              <td className="num mono">{p.tokens.toLocaleString()}</td>
                              <td className="num mono">{Math.round(p.avg_latency_ms)} ms</td>
                              <td className="num mono">{p.errors}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              )}
            </Panel>

            <Panel
              eyebrow="Request Log"
              title="Recent AI Calls"
              icon={<Activity size={18} />}
              action={<Badge tone="neutral">{usage?.recent.length ?? 0} shown</Badge>}
            >
              {!usage || usage.recent.length === 0 ? (
                <EmptyState icon={<Activity size={22} />} title="No AI calls yet">
                  Ask JARVIS a complex question or summarize a document. Each provider call — successful or failed — is recorded here with tokens and latency.
                </EmptyState>
              ) : (
                <div className="table-wrap table-scroll">
                  <table className="data-table compact">
                    <thead><tr><th>Time</th><th>Provider / model</th><th className="num">Tokens</th><th className="num">Latency</th><th>Status</th></tr></thead>
                    <tbody>
                      {usage.recent.map((r) => (
                        <tr key={r.id}>
                          <td className="mono nowrap">{formatDateTime(r.created_at)}</td>
                          <td><strong>{titleCase(r.provider)}</strong><div className="micro-note mono">{r.model}</div></td>
                          <td className="num mono">{r.total_tokens}</td>
                          <td className="num mono">{Math.round(r.latency_ms)} ms</td>
                          <td>
                            {r.ok ? <Badge tone="green"><Check size={11} /> OK</Badge> : <span title={r.error || 'failed'}><Badge tone="red">Error</Badge></span>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {usage && usage.total.requests > 0 && (
                <div className="usage-foot-meter">
                  <span className="micro-note">Success rate</span>
                  <Meter value={usage.total.requests ? ((usage.total.requests - usage.total.errors) / usage.total.requests) * 100 : 0} tone="green" />
                  <span className="mono">{usage.total.requests ? Math.round(((usage.total.requests - usage.total.errors) / usage.total.requests) * 100) : 0}%</span>
                </div>
              )}
            </Panel>
          </div>
        </>
      )}

      <ConfirmDialog
        open={!!clearKeyTarget} onClose={() => setClearKeyTarget(null)} onConfirm={() => { void confirmClearKey(); }}
        title="Remove stored API key?" confirmLabel="Remove key" tone="warning" busy={clearBusy}
      >
        <p>The encrypted key for <strong>{clearKeyTarget ? titleCase(clearKeyTarget) : ''}</strong> will be deleted from local storage. That provider will stop working until you add a new key. Other local features are not affected.</p>
      </ConfirmDialog>
    </div>
  );
}
