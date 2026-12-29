// Shared types mirroring docs/API_CONTRACT.md

export type ProviderId = 'gemini' | 'groq' | 'ollama';
export type PermissionLevel = 'automatic' | 'confirm' | 'blocked';
export type AssistantState = 'idle' | 'listening' | 'thinking' | 'speaking';

export interface GeneralSettings { assistant_name: string; user_name: string }
export interface CameraZone { name: string; x: number; y: number; w: number; h: number }
export interface CameraSettings {
  device_index: number; width: number; height: number; fps: number;
  mode: 'on_demand' | 'continuous'; motion_sensitivity: number; min_motion_area: number;
  zones: CameraZone[]; pause_when_idle: boolean; idle_seconds: number;
  detect_objects: boolean; detect_hands: boolean;
  gesture_commands: Record<string, string>;
}
export interface VoiceSettings {
  push_to_talk: boolean; wake_word_enabled: boolean; wake_word: string;
  language: string; rate: number; volume: number;
  tts_provider: 'browser' | 'system'; stt_provider: 'browser' | 'whisper';
  whisper_model: string; spoken_notifications: boolean;
}
export interface ProviderSettings {
  enabled: boolean; model: string; has_api_key: boolean; api_key_hint: string;
  base_url?: string;
}
export interface AISettings {
  routing_mode: 'auto' | 'local_only' | 'prefer_provider';
  preferred_provider: ProviderId; allow_fallback: boolean;
  gemini: ProviderSettings & { model: string };
  groq: ProviderSettings & { model: string };
  ollama: ProviderSettings & { model: string; base_url: string };
}
export interface AutomationSettings {
  allowed_roots: string[];
  custom_apps: { name: string; command: string; aliases: string[] }[];
}
export interface PrivacySettings {
  memory_enabled: boolean; auto_extract_memory: boolean; save_snapshots: boolean;
  retain_days: number; cloud_scene_analysis: boolean;
}
export interface NotificationSettings {
  quiet_hours_enabled: boolean; quiet_start: string; quiet_end: string;
  motion: boolean; tasks: boolean; system: boolean;
}
export interface StartupSettings { launch_on_startup: boolean; start_minimized: boolean }
export interface AppearanceSettings { fullscreen_default: boolean; reduced_motion: boolean }
export interface ResourceSettings { cpu_limit_percent: number; low_power_mode: boolean }

export interface PublicSettings {
  general: GeneralSettings;
  camera: CameraSettings;
  voice: VoiceSettings;
  ai: AISettings;
  permissions: Record<string, PermissionLevel>;
  automation: AutomationSettings;
  privacy: PrivacySettings;
  notifications: NotificationSettings;
  startup: StartupSettings;
  appearance: AppearanceSettings;
  resources: ResourceSettings;
  remote: { enabled: boolean };
}

export interface Box { x: number; y: number; w: number; h: number; area?: number }
export interface MotionTrack extends Box { id: number; dx: number; dy: number; speed: number; direction: string; age: number }
export interface MotionState {
  detected: boolean; score: number; boxes: Box[];
  direction: string | null; speed: number | null; tracks: MotionTrack[]; zones_triggered: number[];
}
export interface DetectedObject { label: string; confidence: number; box: Box }
export interface GestureDetection { gesture: string; label: string; score: number; hand: string }
export interface HandsState {
  available: boolean; reason?: string; count: number; gestures: GestureDetection[];
  pose: { available: boolean; reason?: string; landmarks_count: number; head_moved: boolean };
}
export interface VisionStatus {
  running: boolean; source: 'none' | 'backend' | 'browser';
  mode: string; device_index: number; fps: number; width: number; height: number;
  paused: boolean; pause_reason: string | null;
  cameras: { index: number; name: string }[]; last_error: string | null;
  motion: MotionState; objects: DetectedObject[]; hands: HandsState;
  person_present: boolean; inactivity_seconds: number;
  frame_size: [number, number]; updated_at: string | null;
}

export interface Message {
  id: number | string; conversation_id: string;
  role: 'user' | 'assistant' | 'system'; content: string;
  route?: string | null; provider?: string | null; model?: string | null;
  meta?: Record<string, unknown> | null; created_at: string;
}
export interface Conversation {
  id: string; title: string; created_at: string; updated_at: string; messages?: Message[];
}
export interface JarvisEvent {
  id: number; type: string; level: 'info' | 'warning' | 'error'; message: string;
  data?: Record<string, unknown> | null; created_at: string;
}
export interface Notification {
  id: number; category: string; title: string; message: string;
  level: 'info' | 'success' | 'warning' | 'error'; read: boolean; created_at: string;
}
export type TaskStatus = 'queued' | 'running' | 'waiting_approval' | 'completed' | 'failed' | 'cancelled';
export interface Task {
  id: string; title: string; kind: string; status: TaskStatus; progress: number;
  detail?: string | null; result?: Record<string, unknown> | null;
  created_at: string; updated_at: string;
}
export interface Approval {
  id: string; action: string; params: Record<string, unknown>; risk: string; reason: string;
  status: 'pending' | 'approved' | 'rejected' | 'expired';
  task_id?: string | null; workflow_run_id?: string | null;
  created_at: string; decided_at?: string | null; result?: unknown;
}
export interface WorkflowStep { tool: string; params: Record<string, unknown>; label?: string }
export interface Workflow {
  id: string; name: string; description: string; steps: WorkflowStep[];
  enabled: boolean; created_at: string; updated_at: string;
}
export interface ActionRecord {
  id: number; action: string; params: Record<string, unknown>;
  status: string; requires_approval: boolean; result?: unknown;
  workflow_run_id?: string | null; task_id?: string | null;
  created_at: string; completed_at?: string | null;
}
export interface Memory {
  id: number; kind: string; content: string; tags: string[]; source?: string | null;
  created_at: string; updated_at: string;
}
export interface Note { id: number; title: string; content: string; created_at: string; updated_at: string }
export interface Reminder { id: number; title: string; due_at: string; completed: boolean; notified: boolean; created_at: string }
export interface Device { id: string; name: string; created_at: string; last_seen_at?: string | null }
export interface DevicesState {
  items: Device[]; remote_access_enabled: boolean; pairing_active: boolean; pairing_expires_at?: string | null;
}
export interface ResourceSample {
  cpu_percent: number; memory_percent: number; memory_used_mb: number; memory_total_mb: number;
  cpu_count: number; process_cpu_percent: number; process_memory_mb: number;
  idle_seconds: number; idle: boolean; low_power: boolean; sampled_at: string;
}
export interface ProviderInfo {
  id: ProviderId; name: string; enabled: boolean; configured: boolean; has_api_key: boolean;
  api_key_hint: string; model: string; base_url?: string;
  available: boolean | null; last_error?: string | null; models: string[]; setup_url: string;
}
export interface ProviderSummary {
  routing_mode: string; preferred_provider: ProviderId; allow_fallback: boolean;
  providers: Record<ProviderId, ProviderInfo>;
}
export interface UsageBucket { requests: number; tokens: number; errors: number }
export interface UsageRecord {
  id: number; provider: string; model: string; prompt_tokens: number; completion_tokens: number;
  total_tokens: number; latency_ms: number; ok: boolean; error?: string | null; created_at: string;
}
export interface UsageSummary {
  today: UsageBucket; total: UsageBucket;
  by_provider: { provider: string; requests: number; tokens: number; avg_latency_ms: number; errors: number }[];
  by_day: { date: string; requests: number; tokens: number }[];
  recent: UsageRecord[];
}
export interface Capabilities {
  camera: { cv2: boolean; devices: { index: number; name: string }[] };
  voice: {
    browser_stt: boolean; browser_tts: boolean; whisper_available: boolean;
    system_tts_available: boolean; system_tts_reason: string;
  };
  vision: {
    detector: { available: boolean; model: string; reason: string | null };
    hands: { available: boolean; reason: string | null };
  };
  automation: { platform: string; pyautogui: boolean; pywinauto: boolean };
}
export interface PlatformInfo { system: string; release: string; machine: string; hostname: string; python: string }
export interface Bootstrap {
  now: string; version: string; platform: PlatformInfo;
  settings: PublicSettings; providers: ProviderSummary; resources: ResourceSample; vision: VisionStatus;
  conversations: Conversation[]; active_conversation: Conversation | null;
  tasks: Task[]; events: JarvisEvent[]; notifications: Notification[]; unread_notifications: number;
  approvals: Approval[]; workflows: Workflow[]; action_history: ActionRecord[]; reminders: Reminder[];
  usage: UsageSummary; devices: DevicesState; emergency_stop: boolean; capabilities: Capabilities;
}
export interface ChatResponse {
  conversation_id: string; reply: string; user_message: Message; assistant_message: Message;
  intent: string; route: string; provider: string | null; model: string | null;
  meta: { notice?: string; task_id?: string; approval_id?: string; [key: string]: unknown };
  tasks: Task[];
}
export interface AutomationToolParam {
  name: string; label: string; type: 'text' | 'number' | 'textarea';
  required: boolean; default?: string | number; placeholder?: string;
}
export interface AutomationTool {
  tool: string; label: string; description: string; category: string; params: AutomationToolParam[];
}
export interface ComputerInfo {
  platform: { system: string; release: string; version: string; machine: string; hostname: string; user: string };
  cpu: { count: number; percent: number; model: string };
  memory: { total_mb: number; used_mb: number; percent: number };
  disk: { total_gb: number; used_gb: number; percent: number };
  boot_time: string; battery: { percent: number; power_plugged: boolean } | null;
  process: { pid: number; cpu_percent: number; memory_mb: number; uptime_seconds: number };
}
export interface ComputerApps {
  running: { pid: number; name: string; cpu_percent?: number; memory_mb?: number }[];
  available: { id: string; name: string; aliases: string[]; command: string; available: boolean; category: string }[];
}
export interface VoiceStatus {
  stt: { browser: boolean; whisper: boolean; whisper_reason?: string };
  tts: { browser: boolean; system: boolean; system_reason?: string };
  wake_word_available: boolean;
}
export interface RoutingInfo {
  local_intents: { intent: string; examples: string[]; description: string }[];
  modes: { id: string; label?: string; description?: string }[];
}
export interface Toast { id: number; title: string; message?: string; level: 'info' | 'success' | 'warning' | 'error' }
