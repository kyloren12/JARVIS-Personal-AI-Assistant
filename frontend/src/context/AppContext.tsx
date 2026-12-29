/* eslint-disable @typescript-eslint/no-explicit-any */
import {
  createContext, useCallback, useContext, useEffect, useMemo, useRef, useState,
  type ReactNode,
} from 'react';
import { api, errorMessage } from '../api';
import type {
  ActionRecord, Approval, AssistantState, Bootstrap, Capabilities, ChatResponse, Conversation,
  DevicesState, JarvisEvent, Message, Notification, PlatformInfo, ProviderId, ProviderSummary,
  PublicSettings, ResourceSample, Task, Toast, UsageSummary, VisionStatus, Workflow, WorkflowStep,
} from '../types';

type BrowserCameraDevice = { deviceId: string; label: string };
type SpeakResponse = { mode: 'browser' } | { mode: 'audio'; url: string; file?: string };
type AnalyzeResponse = {
  motion: VisionStatus['motion']; objects: VisionStatus['objects']; hands: VisionStatus['hands'];
  person_present: boolean; frame_size: [number, number]; updated_at: string;
  inactivity_seconds?: number;
};

interface AppContextValue {
  booted: boolean;
  bootError: string | null;
  wsConnected: boolean;
  platform: PlatformInfo | null;
  version: string;
  settings: PublicSettings | null;
  providers: ProviderSummary | null;
  resources: ResourceSample | null;
  resourceHistory: { t: number; cpu: number; mem: number }[];
  vision: VisionStatus | null;
  capabilities: Capabilities | null;
  conversations: Conversation[];
  activeConversation: Conversation | null;
  tasks: Task[];
  events: JarvisEvent[];
  notifications: Notification[];
  unreadCount: number;
  approvals: Approval[];
  approvalPrompt: Approval | null;
  workflows: Workflow[];
  actionHistory: ActionRecord[];
  reminders: Bootstrap['reminders'];
  usage: UsageSummary | null;
  devices: DevicesState;
  emergencyStop: boolean;
  toasts: Toast[];
  chatError: string | null;
  // voice
  assistantState: AssistantState;
  isListening: boolean;
  interimTranscript: string;
  micError: string | null;
  speechError: string | null;
  voices: SpeechSynthesisVoice[];
  selectedVoiceURI: string;
  voiceEnabled: boolean;
  // camera
  cameraBusy: boolean;
  cameraError: string | null;
  browserStream: MediaStream | null;
  browserCameras: BrowserCameraDevice[];
  // actions
  pushToast: (title: string, level?: Toast['level'], message?: string) => void;
  dismissToast: (id: number) => void;
  refreshBootstrap: () => Promise<void>;
  updateSettings: (patch: Record<string, unknown>) => Promise<PublicSettings>;
  saveApiKey: (provider: ProviderId, key: string) => Promise<ProviderSummary>;
  testProvider: (provider: ProviderId) => Promise<{ ok: boolean; message: string; model?: string; latency_ms?: number }>;
  refreshModels: (provider?: ProviderId) => Promise<ProviderSummary>;
  refreshProviders: () => Promise<ProviderSummary>;
  refreshUsage: () => Promise<UsageSummary>;
  sendChat: (message: string) => Promise<ChatResponse | null>;
  refreshConversations: () => Promise<Conversation[]>;
  openConversation: (id: string) => Promise<Conversation | null>;
  newConversation: () => void;
  deleteConversation: (id: string) => Promise<void>;
  refreshNotifications: () => Promise<void>;
  markNotificationRead: (id: number) => Promise<void>;
  markAllNotificationsRead: () => Promise<void>;
  deleteNotification: (id: number) => Promise<void>;
  refreshTasks: () => Promise<Task[]>;
  cancelTask: (id: string) => Promise<void>;
  refreshApprovals: (promptNew?: boolean) => Promise<Approval[]>;
  approveApproval: (id: string) => Promise<void>;
  rejectApproval: (id: string) => Promise<void>;
  dismissApprovalPrompt: () => void;
  refreshWorkflows: () => Promise<Workflow[]>;
  createWorkflow: (payload: { name: string; description?: string; steps: WorkflowStep[]; enabled?: boolean }) => Promise<Workflow>;
  updateWorkflow: (id: string, patch: Partial<Pick<Workflow, 'name' | 'description' | 'steps' | 'enabled'>>) => Promise<Workflow>;
  deleteWorkflow: (id: string) => Promise<void>;
  runWorkflow: (id: string) => Promise<void>;
  refreshActionHistory: () => Promise<ActionRecord[]>;
  refreshEvents: () => Promise<void>;
  refreshDevices: () => Promise<DevicesState>;
  emergencyStopNow: () => Promise<void>;
  clearEmergencyStop: () => Promise<void>;
  // voice controls
  toggleListening: () => void;
  stopListening: () => void;
  speak: (text: string) => void;
  stopSpeaking: () => void;
  setVoiceEnabled: (enabled: boolean) => void;
  setSelectedVoiceURI: (uri: string) => void;
  // camera controls
  refreshBrowserCameras: () => Promise<BrowserCameraDevice[]>;
  startBackendCamera: (deviceIndex?: number) => Promise<VisionStatus | null>;
  stopBackendCamera: () => Promise<void>;
  startBrowserCamera: (deviceId?: string) => Promise<void>;
  stopBrowserCamera: () => Promise<void>;
  stopCamera: () => Promise<void>;
}

const AppContext = createContext<AppContextValue | null>(null);

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}

function mergeTasks(incoming: Task[], prev: Task[]): Task[] {
  const map = new Map<string, Task>();
  prev.forEach((t) => map.set(t.id, t));
  incoming.forEach((t) => map.set(t.id, t));
  return Array.from(map.values()).sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || '')).slice(0, 60);
}

function upsertApproval(list: Approval[], item: Approval): Approval[] {
  const rest = list.filter((a) => a.id !== item.id);
  return [item, ...rest];
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [booted, setBooted] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [platform, setPlatform] = useState<PlatformInfo | null>(null);
  const [version, setVersion] = useState('1.0.0');
  const [settings, setSettings] = useState<PublicSettings | null>(null);
  const [providers, setProviders] = useState<ProviderSummary | null>(null);
  const [resources, setResources] = useState<ResourceSample | null>(null);
  const [resourceHistory, setResourceHistory] = useState<{ t: number; cpu: number; mem: number }[]>([]);
  const [vision, setVision] = useState<VisionStatus | null>(null);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversation, setActiveConversation] = useState<Conversation | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [events, setEvents] = useState<JarvisEvent[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [approvalPrompt, setApprovalPrompt] = useState<Approval | null>(null);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [actionHistory, setActionHistory] = useState<ActionRecord[]>([]);
  const [reminders, setReminders] = useState<Bootstrap['reminders']>([]);
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [devices, setDevices] = useState<DevicesState>({ items: [], remote_access_enabled: false, pairing_active: false });
  const [emergencyStop, setEmergencyStop] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [chatError, setChatError] = useState<string | null>(null);

  const [assistantState, setAssistantState] = useState<AssistantState>('idle');
  const [isListening, setIsListening] = useState(false);
  const [interimTranscript, setInterimTranscript] = useState('');
  const [micError, setMicError] = useState<string | null>(null);
  const [speechError, setSpeechError] = useState<string | null>(null);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [selectedVoiceURI, setSelectedVoiceURIState] = useState<string>(() => {
    try { return localStorage.getItem('jarvis.voiceURI') || ''; } catch { return ''; }
  });
  const [voiceEnabled, setVoiceEnabledState] = useState<boolean>(() => {
    try { return localStorage.getItem('jarvis.voiceEnabled') !== '0'; } catch { return true; }
  });

  const [cameraBusy, setCameraBusy] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [browserStream, setBrowserStream] = useState<MediaStream | null>(null);
  const [browserCameras, setBrowserCameras] = useState<BrowserCameraDevice[]>([]);

  // Refs for callbacks used by long-lived listeners/engines
  const settingsRef = useRef<PublicSettings | null>(settings);
  settingsRef.current = settings;
  const voiceEnabledRef = useRef(voiceEnabled);
  voiceEnabledRef.current = voiceEnabled;
  const activeConversationRef = useRef<Conversation | null>(activeConversation);
  activeConversationRef.current = activeConversation;
  const visionRef = useRef<VisionStatus | null>(vision);
  visionRef.current = vision;
  const selectedVoiceRef = useRef(selectedVoiceURI);
  selectedVoiceRef.current = selectedVoiceURI;
  const wsConnectedRef = useRef(false);
  wsConnectedRef.current = wsConnected;
  const notificationsRef = useRef<Notification[]>(notifications);
  notificationsRef.current = notifications;

  const toastSeq = useRef(0);
  const promptedApprovalIds = useRef<Set<string>>(new Set());

  const pushToast = useCallback((title: string, level: Toast['level'] = 'info', message?: string) => {
    const id = Date.now() + (toastSeq.current++ % 1000);
    setToasts((prev) => [...prev.slice(-4), { id, title, level, message }]);
    window.setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 6000);
  }, []);
  const dismissToast = useCallback((id: number) => setToasts((prev) => prev.filter((t) => t.id !== id)), []);

  // ---------- Bootstrap / WS frame handling ----------
  const pushResourceSample = useCallback((sample: ResourceSample) => {
    setResources(sample);
    setResourceHistory((prev) => [...prev.slice(-59), { t: Date.now(), cpu: sample.cpu_percent, mem: sample.memory_percent }]);
  }, []);

  const applyBootstrap = useCallback((data: Bootstrap) => {
    setPlatform(data.platform);
    setVersion(data.version);
    setSettings(data.settings);
    setProviders(data.providers);
    setResources(data.resources);
    setResourceHistory((prev) => [...prev.slice(-58), { t: Date.now(), cpu: data.resources.cpu_percent, mem: data.resources.memory_percent }]);
    setVision(data.vision);
    setCapabilities(data.capabilities);
    setConversations(data.conversations || []);
    setActiveConversation(data.active_conversation || null);
    setTasks(data.tasks || []);
    setEvents(data.events || []);
    setNotifications(data.notifications || []);
    setUnreadCount(data.unread_notifications || 0);
    setApprovals(data.approvals || []);
    setWorkflows(data.workflows || []);
    setActionHistory(data.action_history || []);
    setReminders(data.reminders || []);
    setUsage(data.usage);
    setDevices(data.devices || { items: [], remote_access_enabled: false, pairing_active: false, pairing_expires_at: null });
    setEmergencyStop(!!data.emergency_stop);
    setBootError(null);
    setBooted(true);
  }, []);

  const refreshBootstrap = useCallback(async () => {
    try {
      const data = await api<Bootstrap>('/api/bootstrap');
      applyBootstrap(data);
    } catch (err) {
      pushToast('Refresh failed', 'error', errorMessage(err));
    }
  }, [applyBootstrap, pushToast]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api<Bootstrap>('/api/bootstrap');
        if (!cancelled) applyBootstrap(data);
      } catch (err) {
        if (!cancelled) {
          setBootError(errorMessage(err));
          setBooted(true);
        }
      }
    })();
    return () => { cancelled = true; };
  }, [applyBootstrap]);

  // ---------- speech engine refs and helpers ----------
  const recognitionRef = useRef<any>(null);
  const listenModeRef = useRef<'off' | 'command' | 'wake'>('off');
  const speechActiveRef = useRef(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const wakeRestartTimer = useRef<number | null>(null);
  const sendChatRef = useRef<(message: string) => Promise<ChatResponse | null>>(async () => null);
  const maybeResumeWakeRef = useRef<() => void>(() => {});
  const beginRecognitionRef = useRef<(mode: 'command' | 'wake') => void>(() => {});
  const gestureStateRef = useRef('');
  const gestureCooldownRef = useRef<Record<string, number>>({});

  const pauseWakeRecognition = useCallback(() => {
    if (wakeRestartTimer.current) {
      window.clearTimeout(wakeRestartTimer.current);
      wakeRestartTimer.current = null;
    }
    if (listenModeRef.current === 'wake') {
      listenModeRef.current = 'off';
      const rec = recognitionRef.current;
      recognitionRef.current = null;
      if (rec) {
        rec.onend = null;
        rec.onresult = null;
        rec.onerror = null;
        try { rec.abort(); } catch { /* ignore */ }
      }
      setIsListening(false);
    }
  }, []);

  const speakBrowser = useCallback((clean: string) => {
    const synth = window.speechSynthesis;
    const s = settingsRef.current;
    if (!s) return;
    if (!synth) {
      setSpeechError('Text-to-speech is not supported in this browser.');
      setAssistantState((prev) => (prev === 'speaking' ? 'idle' : prev));
      maybeResumeWakeRef.current();
      return;
    }
    try { synth.cancel(); } catch { /* ignore */ }
    const u = new SpeechSynthesisUtterance(clean);
    u.lang = s.voice.language || 'en-US';
    u.rate = s.voice.rate || 1;
    u.volume = Math.max(0, Math.min(1, s.voice.volume ?? 0.9));
    const list = synth.getVoices();
    let voice = selectedVoiceRef.current ? list.find((v) => v.voiceURI === selectedVoiceRef.current) : undefined;
    if (!voice) {
      voice = list.find((v) => v.lang.toLowerCase() === u.lang.toLowerCase())
        || list.find((v) => v.lang.toLowerCase().startsWith(u.lang.split('-')[0].toLowerCase()));
    }
    if (voice) u.voice = voice;
    u.onstart = () => { speechActiveRef.current = true; setAssistantState('speaking'); };
    u.onend = () => {
      speechActiveRef.current = false;
      setAssistantState((prev) => (prev === 'speaking' ? 'idle' : prev));
      maybeResumeWakeRef.current();
    };
    u.onerror = (ev) => {
      if (ev.error === 'interrupted' || ev.error === 'canceled') return;
      speechActiveRef.current = false;
      setAssistantState((prev) => (prev === 'speaking' ? 'idle' : prev));
      setSpeechError(`Browser speech failed: ${ev.error}`);
      maybeResumeWakeRef.current();
    };
    speechActiveRef.current = true;
    setAssistantState('speaking');
    synth.speak(u);
  }, []);

  const stopSpeaking = useCallback(() => {
    try { window.speechSynthesis?.cancel(); } catch { /* ignore */ }
    if (audioRef.current) {
      try { audioRef.current.pause(); } catch { /* ignore */ }
      audioRef.current = null;
    }
    speechActiveRef.current = false;
    setAssistantState((prev) => (prev === 'speaking' ? 'idle' : prev));
  }, []);

  const maybeResumeWake = useCallback(() => {
    const s = settingsRef.current;
    if (!s?.voice.wake_word_enabled || !voiceEnabledRef.current || speechActiveRef.current) return;
    if (listenModeRef.current !== 'off' || recognitionRef.current) return;
    if (wakeRestartTimer.current) window.clearTimeout(wakeRestartTimer.current);
    wakeRestartTimer.current = window.setTimeout(() => {
      wakeRestartTimer.current = null;
      if (settingsRef.current?.voice.wake_word_enabled && voiceEnabledRef.current && !speechActiveRef.current && !recognitionRef.current) {
        beginRecognitionRef.current('wake');
      }
    }, 600);
  }, []);
  maybeResumeWakeRef.current = maybeResumeWake;

  const speak = useCallback((text: string) => {
    const s = settingsRef.current;
    if (!s || !text.trim() || !voiceEnabledRef.current) return;
    pauseWakeRecognition();
    const clean = text
      .replace(/```[\s\S]*?```/g, ' code block omitted. ')
      .replace(/[*_`#>|]/g, '')
      .replace(/\s+/g, ' ')
      .trim();
    if (!clean) return;
    if (s.voice.tts_provider === 'system') {
      (async () => {
        try {
          const res = await api<SpeakResponse>('/api/voice/speak', { method: 'POST', body: { text: clean } });
          if (res.mode === 'audio' && res.url) {
            const audio = new Audio(res.url);
            audio.volume = Math.max(0, Math.min(1, s.voice.volume ?? 0.9));
            audioRef.current = audio;
            speechActiveRef.current = true;
            setAssistantState('speaking');
            audio.onended = () => {
              audioRef.current = null;
              speechActiveRef.current = false;
              setAssistantState((prev) => (prev === 'speaking' ? 'idle' : prev));
              maybeResumeWakeRef.current();
            };
            audio.onerror = () => {
              audioRef.current = null;
              speechActiveRef.current = false;
              setAssistantState((prev) => (prev === 'speaking' ? 'idle' : prev));
              setSpeechError('Could not play the system voice audio.');
              maybeResumeWakeRef.current();
            };
            await audio.play();
          } else {
            speakBrowser(clean);
          }
        } catch (err) {
          const msg = errorMessage(err);
          setSpeechError(msg);
          pushToast('System voice unavailable', 'warning', `${msg} Using browser voice instead.`);
          pauseWakeRecognition();
          speakBrowser(clean);
        }
      })();
    } else {
      speakBrowser(clean);
    }
  }, [pauseWakeRecognition, pushToast, speakBrowser]);

  const setVoiceEnabled = useCallback((enabled: boolean) => {
    setVoiceEnabledState(enabled);
    voiceEnabledRef.current = enabled;
    try { localStorage.setItem('jarvis.voiceEnabled', enabled ? '1' : '0'); } catch { /* ignore */ }
    if (!enabled) {
      stopSpeaking();
      pauseWakeRecognition();
      if (listenModeRef.current === 'command') {
        listenModeRef.current = 'off';
        const rec = recognitionRef.current;
        recognitionRef.current = null;
        if (rec) { rec.onend = null; try { rec.abort(); } catch { /* ignore */ } }
        setIsListening(false);
        setAssistantState('idle');
      }
    } else if (settingsRef.current?.voice.wake_word_enabled) {
      maybeResumeWake();
    }
  }, [maybeResumeWake, pauseWakeRecognition, stopSpeaking]);

  const stopListening = useCallback(() => {
    if (wakeRestartTimer.current) { window.clearTimeout(wakeRestartTimer.current); wakeRestartTimer.current = null; }
    listenModeRef.current = 'off';
    const rec = recognitionRef.current;
    recognitionRef.current = null;
    if (rec) {
      rec.onend = null;
      rec.onresult = null;
      rec.onerror = null;
      try { rec.abort(); } catch { /* ignore */ }
    }
    setIsListening(false);
    setInterimTranscript('');
    setAssistantState((prev) => (prev === 'listening' ? 'idle' : prev));
  }, []);

  const finishCommand = useCallback((text: string) => {
    const wasWake = listenModeRef.current === 'wake';
    listenModeRef.current = 'off';
    const rec = recognitionRef.current;
    if (rec) {
      rec.onend = null;
      try { rec.stop(); } catch { /* ignore */ }
    }
    recognitionRef.current = null;
    setIsListening(false);
    setInterimTranscript('');
    if (text.trim()) {
      void sendChatRef.current(text.trim());
    } else if (wasWake) {
      maybeResumeWakeRef.current();
    } else {
      setAssistantState('idle');
    }
  }, []);

  const beginRecognition = useCallback((mode: 'command' | 'wake') => {
    const w = window as any;
    const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!SR) {
      setMicError('Speech recognition is not supported in this browser. Use Chrome or Edge, or type your command.');
      setAssistantState('idle');
      return;
    }
    const s = settingsRef.current;
    if (!s) return;
    const previous = recognitionRef.current;
    if (previous) {
      previous.onend = null; previous.onresult = null; previous.onerror = null;
      try { previous.abort(); } catch { /* ignore */ }
    }
    const rec = new SR();
    rec.continuous = mode === 'wake';
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.lang = s.voice.language || 'en-US';
    listenModeRef.current = mode;
    recognitionRef.current = rec;
    const wakeWord = (s.voice.wake_word || 'jarvis').trim().toLowerCase();
    let sent = false;

    rec.onstart = () => {
      setMicError(null);
      setIsListening(true);
      setAssistantState('listening');
    };
    rec.onresult = (event: any) => {
      let interim = '';
      let final = '';
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const txt = result[0]?.transcript || '';
        if (result.isFinal) final += txt; else interim += txt;
      }
      const combined = (final || interim).trim();
      if (mode === 'wake') {
        const lower = combined.toLowerCase();
        const idx = lower.indexOf(wakeWord);
        if (idx >= 0) {
          const cmd = combined.slice(idx + wakeWord.length).replace(/^[\s,.:;!?-]+/, '').trim();
          setInterimTranscript(cmd);
          if (cmd.length > 1 && !sent) {
            sent = true;
            finishCommand(cmd);
          }
        } else {
          setInterimTranscript('');
        }
      } else {
        setInterimTranscript(combined);
      }
    };
    rec.onerror = (event: any) => {
      const err = event?.error || 'unknown';
      if (err === 'not-allowed' || err === 'service-not-allowed') {
        setMicError('Microphone permission was denied. Allow microphone access in your browser, then try again.');
        listenModeRef.current = 'off';
        setIsListening(false);
        setAssistantState('idle');
      } else if (err === 'no-speech') {
        if (mode === 'command') setMicError('I did not hear anything. Try again.');
      } else if (err === 'network') {
        setMicError('Speech recognition needs a network connection in this browser.');
      } else if (err !== 'aborted') {
        setMicError(`Speech recognition error: ${err}`);
      }
    };
    rec.onend = () => {
      if (recognitionRef.current === rec) recognitionRef.current = null;
      if (listenModeRef.current === 'off') {
        return;
      }
      if (listenModeRef.current === 'command' && !sent) {
        listenModeRef.current = 'off';
        setIsListening(false);
        setAssistantState('idle');
        setInterimTranscript('');
      } else if (listenModeRef.current === 'wake') {
        setIsListening(false);
        if (!speechActiveRef.current) {
          setAssistantState('idle');
          wakeRestartTimer.current = window.setTimeout(() => {
            if (settingsRef.current?.voice.wake_word_enabled && voiceEnabledRef.current && listenModeRef.current === 'wake' && !speechActiveRef.current && !recognitionRef.current) {
              beginRecognitionRef.current('wake');
            }
          }, 500);
        }
      }
    };
    try {
      rec.start();
    } catch (err) {
      setMicError(`Could not start the microphone: ${errorMessage(err)}`);
      listenModeRef.current = 'off';
      recognitionRef.current = null;
      setAssistantState('idle');
    }
  }, [finishCommand]);
  beginRecognitionRef.current = beginRecognition;

  const toggleListening = useCallback(() => {
    if (listenModeRef.current === 'wake') {
      stopListening();
      if (settingsRef.current?.voice.wake_word_enabled) {
        void api<{ settings: PublicSettings; providers: ProviderSummary }>('/api/settings', {
          method: 'PUT', body: { voice: { wake_word_enabled: false } },
        }).then((res) => {
          setSettings(res.settings);
          if (res.providers) setProviders(res.providers);
        }).catch(() => undefined);
      }
      return;
    }
    if (listenModeRef.current === 'command' || isListening) {
      stopListening();
      return;
    }
    setMicError(null);
    if (speechActiveRef.current) stopSpeaking();
    beginRecognition('command');
  }, [beginRecognition, isListening, stopListening, stopSpeaking]);

  useEffect(() => {
    if (settings?.voice.wake_word_enabled && voiceEnabled) {
      if (listenModeRef.current === 'off' && !recognitionRef.current && !speechActiveRef.current) maybeResumeWake();
    } else if (listenModeRef.current === 'wake') {
      pauseWakeRecognition();
    }
  }, [maybeResumeWake, pauseWakeRecognition, settings?.voice.wake_word_enabled, settings?.voice.wake_word, settings?.voice.language, voiceEnabled]);

  useEffect(() => {
    if (!('speechSynthesis' in window)) return;
    const load = () => setVoices(window.speechSynthesis.getVoices());
    load();
    window.speechSynthesis.addEventListener?.('voiceschanged', load);
    return () => window.speechSynthesis.removeEventListener?.('voiceschanged', load);
  }, []);

  const setSelectedVoiceURI = useCallback((uri: string) => {
    setSelectedVoiceURIState(uri);
    selectedVoiceRef.current = uri;
    try { localStorage.setItem('jarvis.voiceURI', uri); } catch { /* ignore */ }
  }, []);

  // ---------- conversations ----------
  const refreshConversations = useCallback(async (): Promise<Conversation[]> => {
    try {
      const res = await api<{ items: Conversation[] }>('/api/conversations');
      setConversations(res.items);
      return res.items;
    } catch { return []; }
  }, []);

  const openConversation = useCallback(async (id: string): Promise<Conversation | null> => {
    stopSpeaking();
    try {
      const conv = await api<Conversation>(`/api/conversations/${id}`);
      setActiveConversation(conv);
      return conv;
    } catch (err) {
      pushToast('Could not open conversation', 'error', errorMessage(err));
      return null;
    }
  }, [pushToast, stopSpeaking]);

  const newConversation = useCallback(() => {
    stopSpeaking();
    setChatError(null);
    setActiveConversation(null);
  }, [stopSpeaking]);

  const deleteConversation = useCallback(async (id: string) => {
    try {
      await api(`/api/conversations/${id}`, { method: 'DELETE' });
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (activeConversationRef.current?.id === id) setActiveConversation(null);
    } catch (err) {
      pushToast('Could not delete conversation', 'error', errorMessage(err));
      throw err;
    }
  }, [pushToast]);

  // ---------- settings / providers ----------
  const updateSettings = useCallback(async (patch: Record<string, unknown>): Promise<PublicSettings> => {
    const res = await api<{ settings: PublicSettings; providers: ProviderSummary }>('/api/settings', { method: 'PUT', body: patch });
    setSettings(res.settings);
    if (res.providers) setProviders(res.providers);
    return res.settings;
  }, []);

  const saveApiKey = useCallback(async (provider: ProviderId, key: string): Promise<ProviderSummary> => {
    const res = await api<{ providers: ProviderSummary }>('/api/settings/api-key', {
      method: 'PUT', body: { provider, api_key: key },
    });
    setProviders(res.providers);
    return res.providers;
  }, []);

  const testProvider = useCallback(async (provider: ProviderId) => {
    return api<{ ok: boolean; message: string; model?: string; latency_ms?: number }>('/api/ai/test', {
      method: 'POST', body: { provider },
    });
  }, []);

  const refreshModels = useCallback(async (provider?: ProviderId): Promise<ProviderSummary> => {
    const res = await api<{ providers: ProviderSummary }>('/api/ai/models', {
      method: 'POST', body: provider ? { provider } : {},
    });
    setProviders(res.providers);
    return res.providers;
  }, []);

  const refreshProviders = useCallback(async (): Promise<ProviderSummary> => {
    const res = await api<ProviderSummary>('/api/ai/providers');
    setProviders(res);
    return res;
  }, []);

  const refreshUsage = useCallback(async (): Promise<UsageSummary> => {
    const res = await api<UsageSummary>('/api/ai/usage?days=7');
    setUsage(res);
    return res;
  }, []);

  // ---------- chat ----------
  const sendChat = useCallback(async (raw: string): Promise<ChatResponse | null> => {
    const message = raw.trim();
    if (!message) return null;
    if (speechActiveRef.current) stopSpeaking();
    if (listenModeRef.current === 'command') stopListening();
    if (wakeRestartTimer.current) { window.clearTimeout(wakeRestartTimer.current); wakeRestartTimer.current = null; }
    if (listenModeRef.current === 'wake') pauseWakeRecognition();

    setAssistantState('thinking');
    setChatError(null);
    const conv = activeConversationRef.current;
    const conversationId = conv && conv.id !== 'pending' ? conv.id : undefined;
    const tempId = `temp-${Date.now()}`;
    const tempMsg: Message = {
      id: tempId, conversation_id: conv?.id || '', role: 'user', content: message, created_at: new Date().toISOString(),
    };
    setActiveConversation((prev) => {
      const base: Conversation = prev ?? {
        id: 'pending', title: message.slice(0, 48), created_at: new Date().toISOString(), updated_at: new Date().toISOString(), messages: [],
      };
      return { ...base, messages: [...(base.messages || []), tempMsg] };
    });

    try {
      const res = await api<ChatResponse>('/api/chat', {
        method: 'POST', body: { message, conversation_id: conversationId },
      });
      setActiveConversation((prev) => {
        const baseMsgs = (prev?.messages || []).filter((m) => m.id !== tempId && m.id !== res.user_message.id && m.id !== res.assistant_message.id);
        const base: Conversation = prev && prev.id === res.conversation_id
          ? prev
          : {
              id: res.conversation_id,
              title: prev?.title || message.slice(0, 48),
              created_at: prev?.created_at || new Date().toISOString(),
              updated_at: new Date().toISOString(),
              messages: [],
            };
        return { ...base, updated_at: new Date().toISOString(), messages: [...baseMsgs, res.user_message, res.assistant_message] };
      });
      void refreshConversations();
      if (res.tasks?.length) setTasks((prev) => mergeTasks(res.tasks, prev));
      if (res.meta?.notice) pushToast('JARVIS', 'info', String(res.meta.notice));
      if (res.meta?.approval_id) {
        window.setTimeout(() => { void api<{ items: Approval[] }>('/api/approvals?status=pending').then((r) => {
          setApprovals(r.items);
          const fresh = r.items.find((a) => !promptedApprovalIds.current.has(a.id));
          if (fresh) {
            promptedApprovalIds.current.add(fresh.id);
            setApprovalPrompt((cur) => cur ?? fresh);
            pushToast('Approval required', 'warning', fresh.reason || fresh.action);
          }
        }).catch(() => undefined); }, 400);
      }
      if (voiceEnabledRef.current) {
        speak(res.reply);
      } else {
        setAssistantState('idle');
      }
      return res;
    } catch (err) {
      const msg = errorMessage(err);
      setChatError(msg);
      pushToast('Message failed', 'error', msg);
      setActiveConversation((prev) => (prev ? { ...prev, messages: (prev.messages || []).filter((m) => m.id !== tempId) } : prev));
      setAssistantState('idle');
      maybeResumeWakeRef.current();
      return null;
    }
  }, [pauseWakeRecognition, pushToast, refreshConversations, speak, stopListening, stopSpeaking]);
  sendChatRef.current = sendChat;

  // ---------- configurable gesture commands (camera gestures never approve sensitive actions) ----------
  const runGestureCommands = useCallback((gestures: VisionStatus['hands']['gestures'] | undefined) => {
    if (!gestures || gestures.length === 0) {
      gestureStateRef.current = '';
      return;
    }
    const key = gestures.map((g) => g.gesture).sort().join('|');
    if (key === gestureStateRef.current) return;
    gestureStateRef.current = key;
    const mapping = settingsRef.current?.camera.gesture_commands || {};
    const now = Date.now();
    for (const gesture of gestures) {
      const command = (mapping[gesture.gesture] || '').trim();
      if (!command) continue;
      if (now - (gestureCooldownRef.current[gesture.gesture] || 0) < 3000) continue;
      gestureCooldownRef.current[gesture.gesture] = now;
      const normalized = command.toLowerCase().replace(/[\s-]+/g, '_');
      if (normalized === 'pause_listening') {
        if (listenModeRef.current === 'wake') pauseWakeRecognition(); else stopListening();
        pushToast(`Gesture: ${gesture.label}`, 'info', listenModeRef.current === 'off' ? 'Listening paused.' : 'Voice listening paused.');
      } else if (normalized === 'stop_interaction') {
        if (listenModeRef.current === 'wake') pauseWakeRecognition(); else stopListening();
        stopSpeaking();
        pushToast(`Gesture: ${gesture.label}`, 'info', 'Listening and speech stopped.');
      } else if (normalized === 'identify_object') {
        pushToast(`Gesture: ${gesture.label}`, 'info', 'Identifying objects in view.');
        void sendChatRef.current('What objects can you see?');
      } else if (normalized === 'confirm_action') {
        pushToast(`Gesture: ${gesture.label}`, 'info', 'Confirm pending actions in the approval prompt. Gestures never approve sensitive actions.');
      } else {
        pushToast(`Gesture: ${gesture.label}`, 'info', `Running: ${command}`);
        void sendChatRef.current(command);
      }
    }
  }, [pauseWakeRecognition, pushToast, stopListening, stopSpeaking]);
  const runGestureCommandsRef = useRef(runGestureCommands);
  runGestureCommandsRef.current = runGestureCommands;

  // ---------- notifications / tasks / approvals / workflows ----------
  const refreshNotifications = useCallback(async () => {
    try {
      const res = await api<{ items: Notification[]; unread_count: number }>('/api/notifications?limit=50');
      setNotifications(res.items);
      setUnreadCount(res.unread_count);
    } catch { /* silent background refresh */ }
  }, []);

  const markNotificationRead = useCallback(async (id: number) => {
    try {
      const updated = await api<Notification>(`/api/notifications/${id}/read`, { method: 'POST' });
      const next = notificationsRef.current.map((n) => (n.id === id ? updated : n));
      notificationsRef.current = next;
      setNotifications(next);
      setUnreadCount(next.filter((n) => !n.read).length);
    } catch (err) {
      pushToast('Could not update notification', 'error', errorMessage(err));
    }
  }, [pushToast]);

  const markAllNotificationsRead = useCallback(async () => {
    try {
      await api('/api/notifications/read-all', { method: 'POST' });
      const next = notificationsRef.current.map((n) => ({ ...n, read: true }));
      notificationsRef.current = next;
      setNotifications(next);
      setUnreadCount(0);
    } catch (err) {
      pushToast('Could not mark notifications read', 'error', errorMessage(err));
    }
  }, [pushToast]);

  const deleteNotification = useCallback(async (id: number) => {
    try {
      await api(`/api/notifications/${id}`, { method: 'DELETE' });
      const next = notificationsRef.current.filter((n) => n.id !== id);
      notificationsRef.current = next;
      setNotifications(next);
      setUnreadCount(next.filter((n) => !n.read).length);
    } catch (err) {
      pushToast('Could not delete notification', 'error', errorMessage(err));
    }
  }, [pushToast]);

  const refreshTasks = useCallback(async (): Promise<Task[]> => {
    try {
      const res = await api<{ items: Task[] }>('/api/tasks?limit=50');
      setTasks(res.items);
      return res.items;
    } catch { return []; }
  }, []);

  const cancelTask = useCallback(async (id: string) => {
    try {
      const updated = await api<Task>(`/api/tasks/${id}/cancel`, { method: 'POST' });
      setTasks((prev) => mergeTasks([updated], prev));
      pushToast('Task cancelled', 'info', updated.title);
    } catch (err) {
      pushToast('Could not cancel task', 'error', errorMessage(err));
    }
  }, [pushToast]);

  const refreshApprovals = useCallback(async (promptNew = false): Promise<Approval[]> => {
    try {
      const res = await api<{ items: Approval[] }>('/api/approvals?status=pending');
      setApprovals(res.items);
      if (promptNew) {
        const fresh = res.items.find((a) => !promptedApprovalIds.current.has(a.id));
        if (fresh) {
          promptedApprovalIds.current.add(fresh.id);
          setApprovalPrompt((cur) => cur ?? fresh);
        }
      }
      return res.items;
    } catch { return []; }
  }, []);

  const approveApproval = useCallback(async (id: string) => {
    try {
      const res = await api<Approval>(`/api/approvals/${id}/approve`, { method: 'POST' });
      setApprovals((prev) => prev.filter((a) => a.id !== id));
      setApprovalPrompt((cur) => (cur?.id === id ? null : cur));
      pushToast('Action approved', 'success', 'JARVIS is continuing the task.');
      setTasks((prev) => prev.map((t) => (t.id === res.task_id && t.status === 'waiting_approval' ? { ...t, status: 'running' as const, detail: 'Approved. Executing…' } : t)));
      window.setTimeout(() => { void refreshTasks(); }, 800);
    } catch (err) {
      pushToast('Approval failed', 'error', errorMessage(err));
    }
  }, [pushToast, refreshTasks]);

  const rejectApproval = useCallback(async (id: string) => {
    try {
      await api<Approval>(`/api/approvals/${id}/reject`, { method: 'POST' });
      setApprovals((prev) => prev.filter((a) => a.id !== id));
      setApprovalPrompt((cur) => (cur?.id === id ? null : cur));
      pushToast('Action rejected', 'info', 'The task was stopped.');
      window.setTimeout(() => { void refreshTasks(); }, 500);
    } catch (err) {
      pushToast('Could not reject approval', 'error', errorMessage(err));
    }
  }, [pushToast, refreshTasks]);

  const dismissApprovalPrompt = useCallback(() => setApprovalPrompt(null), []);

  const refreshWorkflows = useCallback(async (): Promise<Workflow[]> => {
    try {
      const res = await api<{ items: Workflow[] }>('/api/workflows');
      setWorkflows(res.items);
      return res.items;
    } catch { return []; }
  }, []);

  const createWorkflow = useCallback(async (payload: { name: string; description?: string; steps: WorkflowStep[]; enabled?: boolean }): Promise<Workflow> => {
    const created = await api<Workflow>('/api/workflows', { method: 'POST', body: payload });
    await refreshWorkflows();
    return created;
  }, [refreshWorkflows]);

  const updateWorkflow = useCallback(async (id: string, patch: Partial<Pick<Workflow, 'name' | 'description' | 'steps' | 'enabled'>>): Promise<Workflow> => {
    const updated = await api<Workflow>(`/api/workflows/${id}`, { method: 'PUT', body: patch });
    await refreshWorkflows();
    return updated;
  }, [refreshWorkflows]);

  const deleteWorkflow = useCallback(async (id: string) => {
    await api(`/api/workflows/${id}`, { method: 'DELETE' });
    await refreshWorkflows();
  }, [refreshWorkflows]);

  const runWorkflow = useCallback(async (id: string) => {
    try {
      const res = await api<{ task_id: string; reply: string; approval_id?: string | null }>(`/api/workflows/${id}/run`, { method: 'POST' });
      pushToast('Workflow started', 'info', res.reply);
      await refreshTasks();
      if (res.approval_id) await refreshApprovals(true);
      void refreshActionHistory();
    } catch (err) {
      pushToast('Workflow could not start', 'error', errorMessage(err));
    }
  }, [pushToast, refreshApprovals, refreshTasks]);

  const refreshActionHistory = useCallback(async (): Promise<ActionRecord[]> => {
    try {
      const res = await api<{ items: ActionRecord[] }>('/api/automation/history?limit=100');
      setActionHistory(res.items);
      return res.items;
    } catch { return []; }
  }, []);

  const refreshEvents = useCallback(async () => {
    try {
      const res = await api<{ items: JarvisEvent[] }>('/api/events?limit=50');
      setEvents(res.items);
    } catch { /* ignore */ }
  }, []);

  const refreshDevices = useCallback(async (): Promise<DevicesState> => {
    const res = await api<DevicesState>('/api/devices');
    setDevices(res);
    return res;
  }, []);

  const emergencyStopNow = useCallback(async () => {
    try {
      await api('/api/automation/stop', { method: 'POST' });
      setEmergencyStop(true);
      setApprovals([]);
      setApprovalPrompt(null);
      pushToast('Emergency stop active', 'warning', 'Pending approvals were rejected and tasks were cancelled.');
      void refreshTasks();
      void refreshActionHistory();
    } catch (err) {
      pushToast('Emergency stop failed', 'error', errorMessage(err));
    }
  }, [pushToast, refreshActionHistory, refreshTasks]);

  const clearEmergencyStop = useCallback(async () => {
    try {
      await api('/api/automation/clear-stop', { method: 'POST' });
      setEmergencyStop(false);
      pushToast('JARVIS resumed', 'success', 'Automation is enabled again.');
    } catch (err) {
      pushToast('Could not clear emergency stop', 'error', errorMessage(err));
    }
  }, [pushToast]);

  // ---------- camera engine ----------
  type Engine = {
    stream: MediaStream; video: HTMLVideoElement; canvas: HTMLCanvasElement;
    timer: number; busy: boolean; stopped: boolean; errors: number;
  };
  const browserEngineRef = useRef<Engine | null>(null);

  const stopBrowserEngine = useCallback(() => {
    const engine = browserEngineRef.current;
    browserEngineRef.current = null;
    if (engine) {
      engine.stopped = true;
      if (engine.timer) window.clearInterval(engine.timer);
      try { engine.stream.getTracks().forEach((t) => t.stop()); } catch { /* ignore */ }
      try { engine.video.pause(); engine.video.srcObject = null; } catch { /* ignore */ }
    }
    setBrowserStream(null);
  }, []);

  const refreshBrowserCameras = useCallback(async (): Promise<BrowserCameraDevice[]> => {
    if (!navigator.mediaDevices?.enumerateDevices) return [];
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      const cams = all.filter((d) => d.kind === 'videoinput').map((d, i) => ({
        deviceId: d.deviceId, label: d.label || `Camera ${i + 1}`,
      }));
      setBrowserCameras(cams);
      return cams;
    } catch {
      return [];
    }
  }, []);

  const startBackendCamera = useCallback(async (deviceIndex?: number): Promise<VisionStatus | null> => {
    setCameraError(null);
    setCameraBusy(true);
    try {
      if (browserEngineRef.current) {
        stopBrowserEngine();
        try { await api('/vision/stop', { method: 'POST' }); } catch { /* ignore */ }
      }
      const body: Record<string, unknown> = {};
      if (deviceIndex !== undefined && !Number.isNaN(deviceIndex)) body.device_index = deviceIndex;
      const status = await api<VisionStatus>('/api/vision/start', { method: 'POST', body });
      setVision(status);
      return status;
    } catch (err) {
      const msg = errorMessage(err);
      setCameraError(msg);
      pushToast('Camera unavailable', 'error', msg);
      return null;
    } finally {
      setCameraBusy(false);
    }
  }, [pushToast, stopBrowserEngine]);

  const stopBackendCamera = useCallback(async () => {
    setCameraBusy(true);
    try {
      const status = await api<VisionStatus>('/api/vision/stop', { method: 'POST' });
      setVision(status);
      setCameraError(null);
    } catch (err) {
      setCameraError(errorMessage(err));
    } finally {
      setCameraBusy(false);
    }
  }, []);

  const startBrowserCamera = useCallback(async (deviceId?: string) => {
    setCameraError(null);
    setCameraBusy(true);
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Browser camera access is not supported here. Use a modern browser on localhost or HTTPS.');
      }
      if (visionRef.current?.running && visionRef.current.source === 'backend') {
        try { await api('/vision/stop', { method: 'POST' }); } catch { /* ignore */ }
      }
      if (browserEngineRef.current) {
        const old = browserEngineRef.current;
        old.stopped = true;
        if (old.timer) window.clearInterval(old.timer);
        try { old.stream.getTracks().forEach((t) => t.stop()); } catch { /* ignore */ }
        try { old.video.pause(); old.video.srcObject = null; } catch { /* ignore */ }
        browserEngineRef.current = null;
      }
      const s = settingsRef.current;
      const videoConstraints: MediaTrackConstraints = {
        width: { ideal: s?.camera.width ?? 640 },
        height: { ideal: s?.camera.height ?? 480 },
      };
      if (deviceId) videoConstraints.deviceId = { exact: deviceId };
      const stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: videoConstraints });
      const video = document.createElement('video');
      video.muted = true;
      video.playsInline = true;
      video.autoplay = true;
      video.srcObject = stream;
      try { await video.play(); } catch { /* frames still arrive in most browsers */ }
      const canvas = document.createElement('canvas');
      const engine: Engine = { stream, video, canvas, timer: 0, busy: false, stopped: false, errors: 0 };
      browserEngineRef.current = engine;
      setBrowserStream(stream);
      try { await api('/vision/start', { method: 'POST', body: { browser_mode: true } }); } catch { /* status updated by frames */ }
      void refreshBrowserCameras();

      const tick = async () => {
        if (engine.stopped || engine.busy) return;
        if (video.readyState < 2 || !video.videoWidth) return;
        engine.busy = true;
        try {
          const maxW = 640;
          const scale = Math.min(1, maxW / video.videoWidth);
          const w = Math.max(1, Math.round(video.videoWidth * scale));
          const h = Math.max(1, Math.round(video.videoHeight * scale));
          if (canvas.width !== w) canvas.width = w;
          if (canvas.height !== h) canvas.height = h;
          const ctx = canvas.getContext('2d');
          if (!ctx) return;
          ctx.drawImage(video, 0, 0, w, h);
          const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.72));
          if (!blob || engine.stopped) return;
          const fd = new FormData();
          fd.append('file', blob, 'frame.jpg');
          fd.append('browser_mode', 'true');
          const res = await api<AnalyzeResponse>('/vision/analyze-frame', { method: 'POST', formData: fd });
          if (engine.stopped) return;
          engine.errors = 0;
          setCameraError(null);
          setVision((prev) => ({
            running: true,
            source: 'browser',
            mode: prev?.mode || settingsRef.current?.camera.mode || 'on_demand',
            device_index: prev?.device_index ?? 0,
            fps: prev?.fps ?? 0,
            width: res.frame_size[0],
            height: res.frame_size[1],
            paused: false,
            pause_reason: null,
            cameras: prev?.cameras || [],
            last_error: null,
            motion: res.motion,
            objects: res.objects,
            hands: res.hands,
            person_present: res.person_present,
            inactivity_seconds: res.inactivity_seconds ?? prev?.inactivity_seconds ?? 0,
            frame_size: res.frame_size,
            updated_at: res.updated_at,
          }));
          runGestureCommandsRef.current(res.hands.gestures);
        } catch (err) {
          if (engine.stopped) return;
          engine.errors += 1;
          if (engine.errors === 1 || engine.errors % 15 === 0) setCameraError(errorMessage(err));
        } finally {
          engine.busy = false;
        }
      };

      const fps = Math.min(Math.max(s?.camera.fps ?? 5, 1), 5);
      engine.timer = window.setInterval(() => { void tick(); }, Math.max(200, Math.round(1000 / fps)));
      void tick();
    } catch (err) {
      stopBrowserEngine();
      const raw = err as { name?: string; message?: string };
      let msg = errorMessage(err);
      if (raw?.name === 'NotAllowedError' || raw?.name === 'SecurityError') {
        msg = 'Camera permission was denied. Allow camera access in your browser, then try again.';
      } else if (raw?.name === 'NotFoundError' || raw?.name === 'DevicesNotFoundError') {
        msg = 'No camera was found on this device.';
      } else if (raw?.name === 'NotReadableError') {
        msg = 'The camera is busy in another application. Close it there and try again.';
      }
      setCameraError(msg);
      pushToast('Browser camera unavailable', 'error', msg);
    } finally {
      setCameraBusy(false);
    }
  }, [pushToast, refreshBrowserCameras, stopBrowserEngine]);

  const stopBrowserCamera = useCallback(async () => {
    setCameraBusy(true);
    stopBrowserEngine();
    try {
      const status = await api<VisionStatus>('/api/vision/stop', { method: 'POST' });
      setVision(status);
    } catch {
      setVision((prev) => (prev ? { ...prev, running: false, source: 'none', paused: false } : prev));
    } finally {
      setCameraBusy(false);
    }
  }, [stopBrowserEngine]);

  const stopCamera = useCallback(async () => {
    if (browserEngineRef.current) {
      await stopBrowserCamera();
    } else {
      await stopBackendCamera();
    }
  }, [stopBackendCamera, stopBrowserCamera]);

  // ---------- WS frame handler ----------
  const handleFrame = useCallback((frame: { type: string; data: any }) => {
    if (!frame || typeof frame.type !== 'string') return;
    const { type, data } = frame;
    switch (type) {
      case 'hello':
        applyBootstrap(data as Bootstrap);
        break;
      case 'pong':
        break;
      case 'event': {
        const ev = data as JarvisEvent;
        setEvents((prev) => [ev, ...prev.filter((e) => e.id !== ev.id)].slice(0, 100));
        break;
      }
      case 'notification': {
        const n = data as Notification;
        const exists = notificationsRef.current.some((x) => x.id === n.id);
        setNotifications((prev) => [n, ...prev.filter((x) => x.id !== n.id)].slice(0, 60));
        if (!exists && !n.read) setUnreadCount((c) => c + 1);
        pushToast(n.title, n.level, n.message);
        break;
      }
      case 'resources':
        pushResourceSample(data as ResourceSample);
        break;
      case 'vision': {
        const nextVision = data as VisionStatus;
        setVision(nextVision);
        runGestureCommandsRef.current(nextVision.hands?.gestures);
        break;
      }
      case 'task': {
        const t = data as Task;
        setTasks((prev) => mergeTasks([t], prev));
        break;
      }
      case 'approval': {
        const a = data as Approval;
        if (a.status === 'pending') {
          setApprovals((prev) => upsertApproval(prev, a));
          if (!promptedApprovalIds.current.has(a.id)) {
            promptedApprovalIds.current.add(a.id);
            setApprovalPrompt((cur) => cur ?? a);
            pushToast('Approval required', 'warning', a.reason || a.action);
          }
        } else {
          setApprovals((prev) => prev.filter((x) => x.id !== a.id));
          setApprovalPrompt((cur) => (cur?.id === a.id ? null : cur));
        }
        break;
      }
      case 'settings': {
        const payload = data as { settings?: PublicSettings; providers?: ProviderSummary };
        if (payload.settings) setSettings(payload.settings);
        if (payload.providers) setProviders(payload.providers);
        break;
      }
      case 'speak': {
        if (voiceEnabledRef.current && typeof data?.text === 'string') speak(data.text);
        break;
      }
      case 'stop': {
        const active = !!(data as { active?: boolean })?.active;
        setEmergencyStop(active);
        if (active) { setApprovals([]); setApprovalPrompt(null); }
        break;
      }
      default:
        break;
    }
  }, [applyBootstrap, pushResourceSample, pushToast, speak]);
  const handleFrameRef = useRef(handleFrame);
  handleFrameRef.current = handleFrame;

  useEffect(() => {
    let stopped = false;
    let ws: WebSocket | null = null;
    let reconnectTimer = 0;
    let attempts = 0;
    const connect = () => {
      if (stopped) return;
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
      try {
        ws = new WebSocket(`${proto}://${window.location.host}/ws`);
      } catch {
        reconnectTimer = window.setTimeout(connect, 2000);
        return;
      }
      ws.onopen = () => { attempts = 0; setWsConnected(true); };
      ws.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data as string) as { type: string; data: any };
          handleFrameRef.current(parsed);
        } catch { /* ignore malformed frame */ }
      };
      ws.onclose = () => {
        if (stopped) return;
        setWsConnected(false);
        attempts += 1;
        reconnectTimer = window.setTimeout(connect, Math.min(6000, 1000 * attempts));
      };
      ws.onerror = () => { try { ws?.close(); } catch { /* ignore */ } };
    };
    connect();
    const ping = window.setInterval(() => {
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'ping' }));
    }, 20000);
    return () => {
      stopped = true;
      window.clearInterval(ping);
      window.clearTimeout(reconnectTimer);
      try { ws?.close(); } catch { /* ignore */ }
    };
  }, []);

  // Fallback polling when WebSocket is not connected
  useEffect(() => {
    if (!booted || wsConnected || bootError) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const [n, t, a, p] = await Promise.all([
          api<{ items: Notification[]; unread_count: number }>('/api/notifications?limit=50'),
          api<{ items: Task[] }>('/api/tasks?limit=50'),
          api<{ items: Approval[] }>('/api/approvals?status=pending'),
          api<ResourceSample>('/api/system/resources'),
        ]);
        if (cancelled) return;
        setNotifications(n.items); setUnreadCount(n.unread_count);
        setTasks(t.items); setApprovals(a.items); pushResourceSample(p);
        if (visionRef.current?.source !== 'browser' || !browserEngineRef.current) {
          const v = await api<VisionStatus>('/api/vision/status');
          if (!cancelled && !browserEngineRef.current) setVision(v);
        }
      } catch { /* backend may be restarting */ }
    };
    void poll();
    const id = window.setInterval(() => { void poll(); }, 7000);
    return () => { cancelled = true; window.clearInterval(id); };
  }, [booted, bootError, pushResourceSample, wsConnected]);

  // cleanup on unmount
  useEffect(() => () => {
    stopBrowserEngine();
    if (wakeRestartTimer.current) window.clearTimeout(wakeRestartTimer.current);
    listenModeRef.current = 'off';
    const rec = recognitionRef.current;
    if (rec) { rec.onend = null; try { rec.abort(); } catch { /* ignore */ } }
    try { window.speechSynthesis?.cancel(); } catch { /* ignore */ }
    if (audioRef.current) { try { audioRef.current.pause(); } catch { /* ignore */ } }
  }, [stopBrowserEngine]);

  // reflect reduced motion preference
  useEffect(() => {
    if (!settings) return;
    document.documentElement.dataset.reducedMotion = settings.appearance.reduced_motion ? 'true' : 'false';
  }, [settings?.appearance.reduced_motion, settings]);

  useEffect(() => {
    const name = settings?.general.assistant_name?.trim() || 'JARVIS';
    document.title = `${name} // Personal AI Assistant`;
  }, [settings?.general.assistant_name]);

  const value = useMemo<AppContextValue>(() => ({
    booted, bootError, wsConnected, platform, version, settings, providers, resources, resourceHistory,
    vision, capabilities, conversations, activeConversation, tasks, events, notifications, unreadCount,
    approvals, approvalPrompt, workflows, actionHistory, reminders, usage, devices, emergencyStop, toasts,
    chatError, assistantState, isListening, interimTranscript, micError, speechError, voices,
    selectedVoiceURI, voiceEnabled, cameraBusy, cameraError, browserStream, browserCameras,
    pushToast, dismissToast, refreshBootstrap, updateSettings, saveApiKey, testProvider, refreshModels,
    refreshProviders, refreshUsage, sendChat, refreshConversations, openConversation, newConversation,
    deleteConversation, refreshNotifications, markNotificationRead, markAllNotificationsRead,
    deleteNotification, refreshTasks, cancelTask, refreshApprovals, approveApproval, rejectApproval,
    dismissApprovalPrompt, refreshWorkflows, createWorkflow, updateWorkflow, deleteWorkflow, runWorkflow,
    refreshActionHistory, refreshEvents, refreshDevices, emergencyStopNow, clearEmergencyStop,
    toggleListening, stopListening, speak, stopSpeaking, setVoiceEnabled, setSelectedVoiceURI,
    refreshBrowserCameras, startBackendCamera, stopBackendCamera, startBrowserCamera, stopBrowserCamera,
    stopCamera,
  }), [
    booted, bootError, wsConnected, platform, version, settings, providers, resources, resourceHistory, vision,
    capabilities, conversations, activeConversation, tasks, events, notifications, unreadCount, approvals,
    approvalPrompt, workflows, actionHistory, reminders, usage, devices, emergencyStop, toasts, chatError,
    assistantState, isListening, interimTranscript, micError, speechError, voices, selectedVoiceURI,
    voiceEnabled, cameraBusy, cameraError, browserStream, browserCameras, pushToast, dismissToast,
    refreshBootstrap, updateSettings, saveApiKey, testProvider, refreshModels, refreshProviders, refreshUsage,
    sendChat, refreshConversations, openConversation, newConversation, deleteConversation,
    refreshNotifications, markNotificationRead, markAllNotificationsRead, deleteNotification, refreshTasks,
    cancelTask, refreshApprovals, approveApproval, rejectApproval, dismissApprovalPrompt, refreshWorkflows,
    createWorkflow, updateWorkflow, deleteWorkflow, runWorkflow, refreshActionHistory, refreshEvents,
    refreshDevices, emergencyStopNow, clearEmergencyStop, toggleListening, stopListening, speak, stopSpeaking,
    setVoiceEnabled, setSelectedVoiceURI, refreshBrowserCameras, startBackendCamera, stopBackendCamera,
    startBrowserCamera, stopBrowserCamera, stopCamera,
  ]);

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}
