import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  BellRing, Camera, Check, ChevronRight, Clock3, Cpu, Eye, EyeOff, Gauge, KeyRound, Laptop,
  Lock, Mic, MonitorSmartphone, Play, Power, RefreshCw, RotateCcw, Save, Shield, ShieldCheck,
  Smartphone, Sparkles, Trash2, TriangleAlert, User, Volume2, Wifi, X,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { api, errorMessage, formatDateTime } from '../api';
import type { Device, PublicSettings, VoiceStatus } from '../types';
import {
  Badge, ConfirmDialog, EmptyState, Field, Panel, SectionHeading, Spinner, StatusDot, Toggle,
} from '../components/ui';

function cloneSettings(s: PublicSettings): PublicSettings {
  return JSON.parse(JSON.stringify(s)) as PublicSettings;
}

function editablePatch(s: PublicSettings): Record<string, unknown> {
  return {
    general: s.general,
    voice: s.voice,
    notifications: s.notifications,
    appearance: s.appearance,
    startup: s.startup,
    resources: s.resources,
    privacy: s.privacy,
    remote: s.remote,
  };
}

export default function Settings() {
  const {
    settings, updateSettings, pushToast, capabilities, platform, version, devices, refreshDevices,
    voices, selectedVoiceURI, setSelectedVoiceURI, providers,
  } = useApp();
  const [draft, setDraft] = useState<PublicSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus | null>(null);
  const [voiceStatusError, setVoiceStatusError] = useState<string | null>(null);
  const [audioDevices, setAudioDevices] = useState<{ kind: string; label: string }[] | null>(null);
  const [audioScanError, setAudioScanError] = useState<string | null>(null);

  // pairing
  const [pairing, setPairing] = useState<{ code: string; expires_at: string; expires_in_seconds: number } | null>(null);
  const [pairingBusy, setPairingBusy] = useState(false);
  const [pairingError, setPairingError] = useState<string | null>(null);
  const [nowTick, setNowTick] = useState(Date.now());
  const [revokeTarget, setRevokeTarget] = useState<Device | null>(null);
  const [revokeBusy, setRevokeBusy] = useState(false);
  const pairingTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (settings) setDraft(cloneSettings(settings));
  }, [settings]);

  useEffect(() => {
    api<VoiceStatus>('/api/voice/status').then(setVoiceStatus).catch((err) => setVoiceStatusError(errorMessage(err)));
    void refreshDevices().catch(() => undefined);
  }, [refreshDevices]);

  const dirty = useMemo(() => {
    if (!draft || !settings) return false;
    return JSON.stringify(editablePatch(draft)) !== JSON.stringify(editablePatch(settings));
  }, [draft, settings]);

  function updateSection<K extends keyof PublicSettings>(section: K, patch: Partial<PublicSettings[K]>) {
    setDraft((prev) => {
      if (!prev) return prev;
      return { ...prev, [section]: { ...(prev[section] as object), ...patch } } as PublicSettings;
    });
  }

  const saveAll = async () => {
    if (!draft) return;
    setSaving(true);
    try {
      await updateSettings(editablePatch(draft));
      pushToast('Settings saved', 'success', 'Your preferences are active.');
    } catch (err) {
      pushToast('Could not save settings', 'error', errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const resetDraft = () => {
    if (settings) setDraft(cloneSettings(settings));
  };

  const scanAudioDevices = async () => {
    setAudioScanError(null);
    try {
      if (!navigator.mediaDevices?.enumerateDevices) throw new Error('Audio device listing is not supported in this browser.');
      const list = await navigator.mediaDevices.enumerateDevices();
      setAudioDevices(
        list.filter((d) => d.kind === 'audioinput' || d.kind === 'audiooutput')
          .map((d) => ({ kind: d.kind, label: d.label || (d.kind === 'audioinput' ? 'Microphone (permission needed for label)' : 'Speaker (permission needed for label)') })),
      );
    } catch (err) {
      setAudioScanError(errorMessage(err));
    }
  };

  // pairing countdown
  useEffect(() => {
    if (!pairing) return;
    const id = window.setInterval(() => setNowTick(Date.now()), 500);
    return () => window.clearInterval(id);
  }, [pairing]);

  const startPairing = useCallback(async () => {
    setPairingBusy(true);
    setPairingError(null);
    try {
      const res = await api<{ code: string; expires_at: string; expires_in_seconds: number }>('/api/devices/pairing/start', { method: 'POST' });
      setPairing(res);
      setNowTick(Date.now());
      pushToast('Pairing code created', 'success', 'The code is valid for a short time and works once.');
      await refreshDevices();
    } catch (err) {
      setPairingError(errorMessage(err));
      pushToast('Could not start pairing', 'error', errorMessage(err));
    } finally {
      setPairingBusy(false);
    }
  }, [pushToast, refreshDevices]);

  const copyCode = async () => {
    if (!pairing) return;
    try {
      await navigator.clipboard.writeText(pairing.code);
      pushToast('Code copied', 'info');
    } catch {
      pushToast('Copy failed', 'warning', 'Select the code and copy it manually.');
    }
  };

  const confirmRevoke = async () => {
    if (!revokeTarget) return;
    setRevokeBusy(true);
    try {
      await api(`/api/devices/${revokeTarget.id}`, { method: 'DELETE' });
      pushToast('Device revoked', 'info', `${revokeTarget.name} can no longer connect.`);
      setRevokeTarget(null);
      await refreshDevices();
    } catch (err) {
      pushToast('Could not revoke device', 'error', errorMessage(err));
    } finally {
      setRevokeBusy(false);
    }
  };

  const pairingSecondsLeft = pairing ? Math.max(0, Math.ceil((new Date(pairing.expires_at).getTime() - nowTick) / 1000)) : 0;
  const pairingExpired = !!pairing && pairingSecondsLeft <= 0;
  const formatCountdown = (sec: number) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;

  if (!draft) {
    return (
      <div className="page">
        <SectionHeading eyebrow="System Preferences" title="Settings" />
        <div className="skeleton-block"><Spinner size={18} /> Loading settings…</div>
      </div>
    );
  }

  const lang = draft.voice.language || 'en-US';
  const matchingVoices = voices.filter((v) => v.lang.toLowerCase().startsWith(lang.split('-')[0].toLowerCase()));
  const otherVoices = voices.filter((v) => !matchingVoices.includes(v));

  return (
    <div className="page">
      <SectionHeading
        eyebrow="System Preferences"
        title="Settings"
        action={(
          <div className="inline-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={resetDraft} disabled={!dirty || saving}>
              <RotateCcw size={14} /> Reset
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => { void saveAll(); }} disabled={!dirty || saving}>
              {saving ? <Spinner size={14} /> : <Save size={14} />} Save changes
            </button>
          </div>
        )}
      >
        Control voice, notifications, privacy, startup and companion access. API keys are managed on the AI Core page. Every value here changes the real backend behavior.
      </SectionHeading>

      {dirty && (
        <div className="unsaved-bar" role="status">
          <span><StatusDot tone="amber" pulse /> You have unsaved settings changes.</span>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => { void saveAll(); }} disabled={saving}>
            {saving ? <Spinner size={14} /> : <Save size={14} />} Save changes
          </button>
        </div>
      )}

      <div className="settings-grid">
        <Panel eyebrow="Identity" title="General" icon={<User size={18} />}>
          <div className="form-grid form-grid-2">
            <Field label="Assistant name" hint="Shown across the interface and used in replies.">
              <input className="input" value={draft.general.assistant_name} maxLength={32} onChange={(e) => updateSection('general', { assistant_name: e.target.value })} />
            </Field>
            <Field label="Your name / title" hint="How JARVIS addresses you.">
              <input className="input" value={draft.general.user_name} maxLength={32} onChange={(e) => updateSection('general', { user_name: e.target.value })} />
            </Field>
          </div>
          <div className="info-kv">
            <div><span>PLATFORM</span><strong>{platform ? `${platform.system} ${platform.release} · ${platform.machine}` : '—'}</strong></div>
            <div><span>HOST</span><strong>{platform?.hostname || '—'}</strong></div>
            <div><span>JARVIS VERSION</span><strong>v{version} · Python {platform?.python || '—'}</strong></div>
          </div>
        </Panel>

        <Panel eyebrow="Display" title="Appearance" icon={<Eye size={18} />}>
          <div className="setting-row toggle-row">
            <div>
              <strong>Open in full screen by default</strong>
              <p className="micro-note">Try to enter full screen when the dashboard loads. Your browser may ask for permission. Use the top-bar button any time.</p>
            </div>
            <Toggle checked={draft.appearance.fullscreen_default} onChange={(v) => updateSection('appearance', { fullscreen_default: v })} label="Open in full screen by default" />
          </div>
          <div className="setting-row toggle-row">
            <div>
              <strong>Reduce interface motion</strong>
              <p className="micro-note">Stops rotating rings, pulsing glows and waveform animation. The HUD stays readable and calm.</p>
            </div>
            <Toggle checked={draft.appearance.reduced_motion} onChange={(v) => updateSection('appearance', { reduced_motion: v })} label="Reduce interface motion" />
          </div>
          <div className="notice notice-info">
            <Sparkles size={15} /> The interface uses a dark charcoal, cyan and silver holographic theme. Text scales by window size and supports 390px mobile screens.
          </div>
        </Panel>

        <Panel
          eyebrow="Voice Channel"
          title="Voice & Audio"
          icon={<Mic size={18} />}
          className="settings-span-2"
          action={(
            <div className="inline-actions">
              <Badge tone={voiceStatus?.stt.browser ? 'green' : 'red'}>Browser STT {voiceStatus?.stt.browser ? 'ready' : 'unsupported'}</Badge>
              <Badge tone={voiceStatus?.tts.browser ? 'green' : 'red'}>Browser TTS {voiceStatus?.tts.browser ? 'ready' : 'unsupported'}</Badge>
              <Badge tone={voiceStatus?.stt.whisper ? 'green' : 'neutral'}>Whisper {voiceStatus?.stt.whisper ? 'installed' : 'optional'}</Badge>
              <Badge tone={voiceStatus?.tts.system ? 'green' : 'neutral'}>System TTS {voiceStatus?.tts.system ? 'ready' : 'unavailable'}</Badge>
            </div>
          )}
        >
          <div className="form-grid form-grid-3">
            <Field label="Speech recognition engine" hint={voiceStatus?.stt.whisper ? `Local Whisper is available (${draft.voice.whisper_model}). Browser recognition is the default and works in Chrome or Edge.` : `Whisper is not installed: ${voiceStatus?.stt.whisper_reason || 'optional dependency missing'}. Browser speech recognition is used.`}>
              <select className="input" value={draft.voice.stt_provider} onChange={(e) => updateSection('voice', { stt_provider: e.target.value as 'browser' | 'whisper' })}>
                <option value="browser">Browser speech recognition</option>
                <option value="whisper" disabled={!voiceStatus?.stt.whisper}>Local Whisper (faster-whisper)</option>
              </select>
            </Field>
            <Field label="Whisper model" hint="Only used by the local Whisper backend when installed.">
              <select className="input" value={draft.voice.whisper_model} onChange={(e) => updateSection('voice', { whisper_model: e.target.value })} disabled={draft.voice.stt_provider !== 'whisper'}>
                {['tiny', 'base', 'small', 'medium'].map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            </Field>
            <Field label="Speech language">
              <select className="input" value={draft.voice.language} onChange={(e) => updateSection('voice', { language: e.target.value })}>
                {['en-US', 'en-GB', 'en-IN', 'es-ES', 'fr-FR', 'de-DE', 'it-IT', 'pt-BR', 'hi-IN', 'ja-JP'].map((l) => <option key={l} value={l}>{l}</option>)}
              </select>
            </Field>
            <Field label="Text-to-speech engine" hint={voiceStatus?.tts.system ? 'System TTS uses Windows SAPI and plays local WAV files.' : (voiceStatus?.tts.system_reason || 'System TTS is unavailable on this platform; the browser voice is used.')}>
              <select className="input" value={draft.voice.tts_provider} onChange={(e) => updateSection('voice', { tts_provider: e.target.value as 'browser' | 'system' })}>
                <option value="browser">Browser voice (speechSynthesis)</option>
                <option value="system" disabled={!voiceStatus?.tts.system}>System voice {voiceStatus?.tts.system ? '(Windows SAPI)' : '(unavailable)'}</option>
              </select>
            </Field>
            <Field label="Speaking rate" hint={`${draft.voice.rate.toFixed(2)}× speed`}>
              <div className="range-row">
                <input type="range" min={0.5} max={2} step={0.05} value={draft.voice.rate} onChange={(e) => updateSection('voice', { rate: Number(e.target.value) })} aria-label="Speaking rate" />
                <span className="mono range-val">{draft.voice.rate.toFixed(2)}×</span>
              </div>
            </Field>
            <Field label="Volume" hint={`${Math.round(draft.voice.volume * 100)}% output level`}>
              <div className="range-row">
                <input type="range" min={0} max={1} step={0.05} value={draft.voice.volume} onChange={(e) => updateSection('voice', { volume: Number(e.target.value) })} aria-label="Voice volume" />
                <span className="mono range-val">{Math.round(draft.voice.volume * 100)}%</span>
              </div>
            </Field>
            <Field label="Browser voice" hint={draft.voice.tts_provider === 'browser' ? (matchingVoices.length ? `${matchingVoices.length} voice(s) match ${lang}.` : `No installed voice matches ${lang}; pick one below or install a system voice.`) : 'Used only when the browser voice engine is selected.'}>
              <select className="input" value={selectedVoiceURI} onChange={(e) => setSelectedVoiceURI(e.target.value)} disabled={draft.voice.tts_provider !== 'browser'}>
                <option value="">Automatic — best match for {lang}</option>
                {matchingVoices.length > 0 && (
                  <optgroup label={`Matches ${lang}`}>
                    {matchingVoices.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name} ({v.lang})</option>)}
                  </optgroup>
                )}
                {otherVoices.length > 0 && (
                  <optgroup label="Other voices">
                    {otherVoices.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name} ({v.lang})</option>)}
                  </optgroup>
                )}
              </select>
            </Field>
            <Field label="Activation mode">
              <div className="toggle-stack">
                <div className="toggle-row compact">
                  <span>Push to talk</span>
                  <Toggle checked={draft.voice.push_to_talk} onChange={(v) => updateSection('voice', { push_to_talk: v })} label="Push to talk" />
                </div>
                <div className="toggle-row compact">
                  <span>Wake word listening</span>
                  <Toggle checked={draft.voice.wake_word_enabled} onChange={(v) => updateSection('voice', { wake_word_enabled: v })} label="Wake word listening" />
                </div>
              </div>
            </Field>
            <Field label="Wake word phrase" hint="Background listening runs continuously only when wake word mode is enabled. Say the phrase followed by your command, e.g. “Jarvis, what time is it?”.">
              <input className="input" value={draft.voice.wake_word} maxLength={24} onChange={(e) => updateSection('voice', { wake_word: e.target.value })} disabled={!draft.voice.wake_word_enabled} placeholder="jarvis" />
            </Field>
          </div>

          <div className="audio-device-row">
            <div>
              <div className="eyebrow">AUDIO DEVICES</div>
              <p className="micro-note">Microphone and speakers are chosen by the browser/system default. Detection below lists real devices exposed by this browser.</p>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void scanAudioDevices(); }}><RefreshCw size={13} /> Scan audio devices</button>
          </div>
          {audioScanError && <div className="inline-error subtle"><TriangleAlert size={14} /> {audioScanError}</div>}
          {audioDevices && (
            audioDevices.length === 0 ? <div className="zones-empty">No audio devices were reported. Connect a microphone or speaker, then scan again.</div> : (
              <div className="chip-row">
                {audioDevices.map((d, i) => <Badge key={`${d.kind}-${i}`} tone={d.kind === 'audioinput' ? 'cyan' : 'violet'}>{d.kind === 'audioinput' ? <Mic size={11} /> : <Volume2 size={11} />} {d.label}</Badge>)}
              </div>
            )
          )}
          <div className="notice notice-info">
            <ShieldCheck size={15} /> Browser speech recognition may use the browser vendor’s online service. Install <code>faster-whisper</code> with <code>requirements-voice.txt</code> for fully offline recognition. The microphone is never opened unless you start it or enable wake word mode.
          </div>
        </Panel>

        <Panel eyebrow="Alert Relay" title="Notifications" icon={<BellRing size={18} />}>
          <div className="setting-row toggle-row">
            <div><strong>Spoken notifications</strong><p className="micro-note">Speak important alerts aloud using the selected voice. Off by default.</p></div>
            <Toggle checked={draft.voice.spoken_notifications} onChange={(v) => updateSection('voice', { spoken_notifications: v })} label="Spoken notifications" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>Motion notifications</strong><p className="micro-note">Notify when movement is detected. Off by default so ordinary movement never spams you.</p></div>
            <Toggle checked={draft.notifications.motion} onChange={(v) => updateSection('notifications', { motion: v })} label="Motion notifications" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>Task notifications</strong><p className="micro-note">Alert when an important task completes or fails.</p></div>
            <Toggle checked={draft.notifications.tasks} onChange={(v) => updateSection('notifications', { tasks: v })} label="Task notifications" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>System notifications</strong><p className="micro-note">Camera errors, resume from sleep, low-resource conditions.</p></div>
            <Toggle checked={draft.notifications.system} onChange={(v) => updateSection('notifications', { system: v })} label="System notifications" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>Quiet hours</strong><p className="micro-note">Hold non-critical notifications during the window below. Critical errors still appear in the notification drawer.</p></div>
            <Toggle checked={draft.notifications.quiet_hours_enabled} onChange={(v) => updateSection('notifications', { quiet_hours_enabled: v })} label="Quiet hours" />
          </div>
          {draft.notifications.quiet_hours_enabled && (
            <div className="form-grid form-grid-2">
              <Field label="Quiet from"><input className="input" type="time" value={draft.notifications.quiet_start} onChange={(e) => updateSection('notifications', { quiet_start: e.target.value })} /></Field>
              <Field label="Quiet until"><input className="input" type="time" value={draft.notifications.quiet_end} onChange={(e) => updateSection('notifications', { quiet_end: e.target.value })} /></Field>
            </div>
          )}
        </Panel>

        <Panel eyebrow="Local-First Privacy" title="Privacy & Data" icon={<Lock size={18} />}>
          <div className="setting-row toggle-row">
            <div><strong>Enable personal memory</strong><p className="micro-note">When off, JARVIS stops saving new memories and does not use saved memories in replies. Existing memories stay until you delete them.</p></div>
            <Toggle checked={draft.privacy.memory_enabled} onChange={(v) => updateSection('privacy', { memory_enabled: v })} label="Enable personal memory" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>Automatic memory extraction</strong><p className="micro-note">After conversations, optionally extract durable facts. Off by default. Extraction may use a configured AI provider when local heuristics are not enough.</p></div>
            <Toggle checked={draft.privacy.auto_extract_memory} onChange={(v) => updateSection('privacy', { auto_extract_memory: v })} label="Automatic memory extraction" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>Allow manual snapshots</strong><p className="micro-note">Lets you save a single camera frame to your local data folder. Nothing is saved automatically and camera footage is never uploaded.</p></div>
            <Toggle checked={draft.privacy.save_snapshots} onChange={(v) => updateSection('privacy', { save_snapshots: v })} label="Allow manual snapshots" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>Allow cloud scene analysis</strong><p className="micro-note">Permit sending a camera frame to a configured vision-capable AI provider when you explicitly ask to analyze a scene. Off by default.</p></div>
            <Toggle checked={draft.privacy.cloud_scene_analysis} onChange={(v) => updateSection('privacy', { cloud_scene_analysis: v })} label="Allow cloud scene analysis" />
          </div>
          <Field label="Data retention (days)" hint="Events, notifications and action history older than this are pruned. Use 0 to keep data indefinitely.">
            <input className="input" type="number" min={0} max={3650} value={draft.privacy.retain_days} onChange={(e) => updateSection('privacy', { retain_days: Math.max(0, Number(e.target.value) || 0) })} />
          </Field>
          <div className="notice notice-info">
            <Shield size={15} /> API keys are encrypted with a local key file (mode 600). Camera frames and microphone audio are processed locally; nothing leaves the computer unless you call a configured cloud provider or enable cloud scene analysis.
          </div>
        </Panel>

        <Panel eyebrow="Runtime Behavior" title="Startup & Resources" icon={<Power size={18} />}>
          <div className="setting-row toggle-row">
            <div><strong>Launch JARVIS when I sign in</strong><p className="micro-note">{capabilities?.automation.platform === 'Windows' ? 'Adds a per-user Windows startup entry. No administrator rights needed.' : 'Applied on Windows. On this platform the preference is saved for the Windows build.'}</p></div>
            <Toggle checked={draft.startup.launch_on_startup} onChange={(v) => updateSection('startup', { launch_on_startup: v })} label="Launch JARVIS at sign in" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>Start minimized to the tray/dashboard</strong><p className="micro-note">Keep the background service quiet when the desktop shell opens.</p></div>
            <Toggle checked={draft.startup.start_minimized} onChange={(v) => updateSection('startup', { start_minimized: v })} label="Start minimized" />
          </div>
          <div className="setting-row toggle-row">
            <div><strong>Low-power mode</strong><p className="micro-note">Reduce vision frame rate and pause expensive recognition when on battery or idle. JARVIS never prevents Windows from sleeping.</p></div>
            <Toggle checked={draft.resources.low_power_mode} onChange={(v) => updateSection('resources', { low_power_mode: v })} label="Low-power mode" />
          </div>
          <Field label="CPU usage soft limit" hint="When recent system CPU load is above this value, vision analysis is skipped so JARVIS does not overheat the computer.">
            <div className="range-row">
              <input type="range" min={20} max={95} step={5} value={draft.resources.cpu_limit_percent} onChange={(e) => updateSection('resources', { cpu_limit_percent: Number(e.target.value) })} aria-label="CPU usage soft limit" />
              <span className="mono range-val">{draft.resources.cpu_limit_percent}%</span>
            </div>
          </Field>
          <div className="info-kv">
            <div><span>CAMERA SOURCES</span><strong>{capabilities?.camera.cv2 ? 'OpenCV ready' : 'OpenCV unavailable'} · {capabilities?.camera.devices?.length ?? 0} backend camera(s)</strong></div>
            <div><span>VISION ENGINE</span><strong>{capabilities?.vision.detector.available ? `YOLO ready (${capabilities.vision.detector.model})` : 'Detector unavailable'}</strong></div>
            <div><span>HAND TRACKING</span><strong>{capabilities?.vision.hands.available ? 'MediaPipe ready' : 'Optional module unavailable'}</strong></div>
          </div>
          <Link to="/environment" className="btn btn-ghost btn-sm"><Camera size={14} /> Camera devices & zones <ChevronRight size={14} /></Link>
        </Panel>

        <Panel
          eyebrow="Future Android Companion"
          title="Remote Access & Devices"
          icon={<MonitorSmartphone size={18} />}
          className="settings-span-2"
        >
          <div className="remote-grid">
            <div>
              <div className="setting-row toggle-row">
                <div>
                  <strong>Enable remote / LAN access</strong>
                  <p className="micro-note">Off by default: the service only answers local loopback requests. When enabled, non-local clients still need a paired device bearer token. Restart the backend with <code>--host 0.0.0.0</code> to accept LAN connections.</p>
                </div>
                <Toggle checked={draft.remote.enabled} onChange={(v) => updateSection('remote', { enabled: v })} label="Enable remote access" />
              </div>
              <div className="notice notice-info">
                <Wifi size={15} /> The companion API is ready for a future Android app: pairing, commands, notifications, approvals and status use the same authenticated REST and WebSocket endpoints. Remote access is never exposed without device pairing.
              </div>
              <div className="remote-status-row">
                <Badge tone={devices.remote_access_enabled ? 'green' : 'neutral'}><Wifi size={12} /> Remote access {devices.remote_access_enabled ? 'enabled' : 'disabled'}</Badge>
                <Badge tone={devices.pairing_active ? 'amber' : 'neutral'}>Pairing {devices.pairing_active ? 'window open' : 'idle'}</Badge>
                <Badge tone="neutral">{devices.items.length} paired device{devices.items.length === 1 ? '' : 's'}</Badge>
              </div>
            </div>

            <div className="pairing-box">
              <div className="eyebrow">PAIR A DEVICE</div>
              <p className="micro-note">Generate a one-time code, then send <code>POST /api/devices/pair</code> with the code and device name. The device receives a bearer token once; only its hash is stored.</p>
              {!pairing || pairingExpired ? (
                <button type="button" className="btn btn-primary btn-sm" onClick={() => { void startPairing(); }} disabled={pairingBusy}>
                  {pairingBusy ? <Spinner size={14} /> : <KeyRound size={14} />} {pairingExpired ? 'Generate new pairing code' : 'Start pairing'}
                </button>
              ) : (
                <div className="pairing-active">
                  <div className="pairing-code" aria-label={`Pairing code ${pairing.code.split('').join(' ')}`}>{pairing.code}</div>
                  <div className="pairing-countdown"><Clock3 size={14} /> Expires in <strong className="mono">{formatCountdown(pairingSecondsLeft)}</strong></div>
                  <div className="inline-actions">
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void copyCode(); }}><KeyRound size={13} /> Copy code</button>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setPairing(null); }}><X size={13} /> Hide</button>
                  </div>
                </div>
              )}
              {pairingExpired && <div className="inline-error subtle"><TriangleAlert size={14} /> This code expired. Generate a new one.</div>}
              {pairingError && <div className="inline-error subtle"><TriangleAlert size={14} /> {pairingError}</div>}
            </div>
          </div>

          <div className="devices-section">
            <div className="zones-head">
              <div><div className="eyebrow">PAIRED DEVICES</div><p className="micro-note">Revoking a device invalidates its token immediately.</p></div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void refreshDevices(); }}><RefreshCw size={13} /> Refresh</button>
            </div>
            {devices.items.length === 0 ? (
              <div className="zones-empty"><Smartphone size={15} /> No companion devices paired yet.</div>
            ) : (
              <div className="device-list">
                {devices.items.map((d) => (
                  <div key={d.id} className="device-row">
                    <span className="device-icon"><Smartphone size={17} /></span>
                    <div className="device-body">
                      <strong>{d.name}</strong>
                      <span className="micro-note">Paired {formatDateTime(d.created_at)}{d.last_seen_at ? ` · last seen ${formatDateTime(d.last_seen_at)}` : ' · never connected'}</span>
                    </div>
                    <button type="button" className="btn btn-danger-ghost btn-sm" onClick={() => setRevokeTarget(d)}><Trash2 size={13} /> Revoke</button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Panel>
      </div>

      {dirty && (
        <div className="settings-footbar">
          <span><StatusDot tone="amber" /> Unsaved changes</span>
          <div className="inline-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={resetDraft} disabled={saving}>Discard</button>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => { void saveAll(); }} disabled={saving}>
              {saving ? <Spinner size={14} /> : <Save size={14} />} Save changes
            </button>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={!!revokeTarget} onClose={() => setRevokeTarget(null)} onConfirm={() => { void confirmRevoke(); }}
        title="Revoke this device?" confirmLabel="Revoke access" tone="danger" busy={revokeBusy}
      >
        <p><strong>{revokeTarget?.name}</strong> will be disconnected immediately and its bearer token will stop working. You can pair it again later with a new code.</p>
      </ConfirmDialog>
    </div>
  );
}
