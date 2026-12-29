import { useEffect, useMemo, useState } from 'react';
import {
  Camera, CameraOff, CircleSlash2, Crosshair, Eye, Hand, Play, Plus, RefreshCw, RotateCcw, Save,
  ScanEye, Settings2, ShieldCheck, Square, Trash2, TriangleAlert, Waves,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { errorMessage, formatDateTime, formatRelative, titleCase } from '../api';
import type { CameraSettings, CameraZone } from '../types';
import { CameraViewport } from '../components/Camera';
import { Badge, EmptyState, Field, Panel, SectionHeading, Spinner, StatusDot, Toggle } from '../components/ui';

const VISION_EVENT_TYPES = ['motion', 'motion_stopped', 'person_entered', 'person_left', 'object', 'gesture', 'inactivity', 'camera_error', 'camera_started', 'camera_stopped'];
const RESOLUTIONS = [
  { label: '640 × 480 · VGA', w: 640, h: 480 },
  { label: '960 × 540 · qHD', w: 960, h: 540 },
  { label: '1280 × 720 · HD', w: 1280, h: 720 },
  { label: '320 × 240 · Low power', w: 320, h: 240 },
];

function cloneCamera(cam: CameraSettings): CameraSettings {
  return { ...cam, zones: cam.zones.map((z) => ({ ...z })), gesture_commands: { ...cam.gesture_commands } };
}

export default function Environment() {
  const {
    vision, settings, capabilities, events, updateSettings, pushToast, refreshEvents, cameraBusy, cameraError,
    browserCameras, browserStream, refreshBrowserCameras, startBackendCamera, startBrowserCamera, stopCamera,
    stopBackendCamera, stopBrowserCamera,
  } = useApp();
  const [cam, setCam] = useState<CameraSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [sourceMode, setSourceMode] = useState<'backend' | 'browser'>('backend');
  const [browserDeviceId, setBrowserDeviceId] = useState('');
  const [snapshotBusy, setSnapshotBusy] = useState(false);
  const [snapshotPath, setSnapshotPath] = useState<string | null>(null);

  useEffect(() => {
    if (settings?.camera) setCam(cloneCamera(settings.camera));
  }, [settings?.camera]);

  const dirty = useMemo(() => {
    if (!cam || !settings?.camera) return false;
    return JSON.stringify(cam) !== JSON.stringify(settings.camera);
  }, [cam, settings?.camera]);

  const running = !!vision?.running;
  const source = vision?.source || 'none';
  const motion = vision?.motion;
  const objects = vision?.objects || [];
  const hands = vision?.hands;
  const gestures = hands?.gestures || [];
  const visionEvents = useMemo(() => events.filter((e) => VISION_EVENT_TYPES.includes(e.type)).slice(0, 40), [events]);

  const patchCam = (patch: Partial<CameraSettings>) => setCam((prev) => (prev ? { ...prev, ...patch } : prev));
  const patchZone = (index: number, patch: Partial<CameraZone>) => setCam((prev) => {
    if (!prev) return prev;
    const zones = prev.zones.map((z, i) => (i === index ? { ...z, ...patch } : z));
    return { ...prev, zones };
  });
  const addZone = () => setCam((prev) => {
    if (!prev) return prev;
    const fw = vision?.frame_size?.[0] || prev.width;
    const fh = vision?.frame_size?.[1] || prev.height;
    return {
      ...prev,
      zones: [...prev.zones, { name: `Zone ${prev.zones.length + 1}`, x: Math.round(fw * 0.15), y: Math.round(fh * 0.15), w: Math.round(fw * 0.5), h: Math.round(fh * 0.55) }],
    };
  });
  const removeZone = (index: number) => setCam((prev) => (prev ? { ...prev, zones: prev.zones.filter((_, i) => i !== index) } : prev));

  const handleStart = async () => {
    if (!cam) return;
    setSnapshotPath(null);
    if (sourceMode === 'backend') {
      await startBackendCamera(cam.device_index);
    } else {
      if (browserCameras.length === 0) await refreshBrowserCameras();
      await startBrowserCamera(browserDeviceId || undefined);
    }
  };

  const handleSave = async () => {
    if (!cam) return;
    setSaving(true);
    try {
      const wasSource = running ? source : null;
      if (wasSource === 'backend') await stopBackendCamera();
      else if (wasSource === 'browser') await stopBrowserCamera();
      await updateSettings({ camera: cam });
      pushToast('Camera configuration saved', 'success', wasSource ? 'Restarting the active camera with the new settings.' : undefined);
      if (wasSource === 'backend') {
        await new Promise((r) => window.setTimeout(r, 80));
        await startBackendCamera(cam.device_index);
      } else if (wasSource === 'browser') {
        await new Promise((r) => window.setTimeout(r, 80));
        await startBrowserCamera(browserDeviceId || undefined);
      }
    } catch (err) {
      pushToast('Could not save camera settings', 'error', errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const saveSnapshot = async () => {
    setSnapshotBusy(true);
    setSnapshotPath(null);
    try {
      const res = await fetch('/api/vision/save-snapshot', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data?.detail || `Snapshot failed (${res.status})`);
      setSnapshotPath(data.path || 'Saved');
      pushToast('Snapshot saved', 'success', data.path);
    } catch (err) {
      pushToast('Snapshot not saved', 'error', errorMessage(err));
    } finally {
      setSnapshotBusy(false);
    }
  };

  const detector = capabilities?.vision?.detector;
  const backendCameras = vision?.cameras || [];

  return (
    <div className="page">
      <SectionHeading
        eyebrow="Environmental Awareness"
        title="Vision & Environment"
        action={(
          <div className="inline-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void refreshEvents(); }}>
              <RefreshCw size={14} /> Refresh events
            </button>
          </div>
        )}
      >
        Live camera monitoring, real motion tracking, YOLO object recognition, hand gestures and detection zones. The camera activates only from your explicit action and a visible LIVE indicator stays on screen while it runs.
      </SectionHeading>

      <div className="env-top-grid">
        <Panel
          eyebrow="Optical Feed"
          title="Camera Viewport"
          icon={<ScanEye size={18} />}
          className="env-viewport-panel"
          action={(
            <div className="inline-actions wrap">
              <Badge tone={running ? (source === 'backend' ? 'green' : 'cyan') : 'neutral'}>
                <StatusDot tone={running ? 'green' : 'dim'} pulse={running} /> {running ? 'LIVE' : 'CAMERA OFF'}
              </Badge>
              <Badge tone={detector?.available ? 'green' : 'amber'}>
                {detector?.available ? 'YOLO READY' : 'DETECTOR OFF'}
              </Badge>
            </div>
          )}
          bodyClass="tight"
        >
          <CameraViewport tall />
          {cameraError && <div className="inline-error env-error"><TriangleAlert size={14} /> {cameraError}</div>}

          <div className="camera-toolbar">
            <div className="source-switch" role="group" aria-label="Camera source">
              <button
                type="button" className={`seg-btn ${sourceMode === 'backend' ? 'active' : ''}`}
                onClick={() => setSourceMode('backend')} disabled={running || cameraBusy}
              >
                Backend camera
              </button>
              <button
                type="button" className={`seg-btn ${sourceMode === 'browser' ? 'active' : ''}`}
                onClick={() => setSourceMode('browser')} disabled={running || cameraBusy}
              >
                Browser webcam
              </button>
            </div>

            {sourceMode === 'backend' ? (
              <select
                className="select select-sm" aria-label="Backend camera device"
                value={cam?.device_index ?? 0}
                onChange={(e) => patchCam({ device_index: Number(e.target.value) })}
                disabled={running}
              >
                {backendCameras.length === 0 && <option value={cam?.device_index ?? 0}>Camera {cam?.device_index ?? 0} · no camera detected yet</option>}
                {backendCameras.map((c) => <option key={c.index} value={c.index}>{c.name}</option>)}
              </select>
            ) : (
              <>
                <select
                  className="select select-sm" aria-label="Browser camera device"
                  value={browserDeviceId}
                  onChange={(e) => setBrowserDeviceId(e.target.value)}
                  disabled={running}
                >
                  <option value="">Default browser camera</option>
                  {browserCameras.map((c, i) => <option key={c.deviceId || i} value={c.deviceId}>{c.label}</option>)}
                </select>
                <button type="button" className="icon-btn" onClick={() => { void refreshBrowserCameras(); }} aria-label="Scan browser cameras" title="Scan browser cameras" disabled={running}>
                  <RefreshCw size={15} />
                </button>
              </>
            )}

            {running ? (
              <>
                <button type="button" className="btn btn-danger-ghost btn-sm" onClick={() => { void stopCamera(); }} disabled={cameraBusy}>
                  {cameraBusy ? <Spinner size={14} /> : <Square size={13} />} Stop camera
                </button>
                {source === 'browser' && browserStream && (
                  <span className="micro-note"><ShieldCheck size={13} /> Browser frames go only to your local JARVIS server.</span>
                )}
              </>
            ) : (
              <button type="button" className="btn btn-primary btn-sm" onClick={() => { void handleStart(); }} disabled={cameraBusy || !cam}>
                {cameraBusy ? <Spinner size={14} /> : sourceMode === 'backend' ? <Play size={14} /> : <Camera size={14} />}
                {sourceMode === 'backend' ? 'Start backend camera' : 'Start browser camera'}
              </button>
            )}
            <button
              type="button" className="btn btn-ghost btn-sm push-right"
              onClick={() => { void saveSnapshot(); }}
              disabled={!running || snapshotBusy || !settings?.privacy.save_snapshots}
              title={!settings?.privacy.save_snapshots ? 'Enable snapshot saving in Settings → Privacy first' : 'Save the current frame locally'}
            >
              {snapshotBusy ? <Spinner size={14} /> : <Crosshair size={14} />} Save snapshot
            </button>
          </div>
          {snapshotPath && <div className="success-line"><ShieldCheck size={14} /> Snapshot stored at <code>{snapshotPath}</code></div>}
          {!settings?.privacy.save_snapshots && (
            <p className="micro-note">Snapshot saving is off in Settings → Privacy. No images are written to disk until you enable it.</p>
          )}
        </Panel>

        <div className="env-side-stack">
          <Panel
            eyebrow="Motion Array"
            title="Movement Detection"
            icon={<Waves size={18} />}
            action={<Badge tone={running && motion?.detected ? 'amber' : 'neutral'}>{running && motion?.detected ? 'MOTION' : 'STILL'}</Badge>}
          >
            <div className="motion-hero">
              <div className={`motion-orb ${running && motion?.detected ? 'is-moving' : ''}`}>
                <Waves size={24} />
              </div>
              <div>
                <strong>{!running ? 'Monitoring off' : motion?.detected ? `Movement ${motion.direction || 'detected'}` : 'No movement in frame'}</strong>
                <span>{!running ? 'Start a camera to measure movement.' : motion?.detected ? `Score ${Math.round(motion.score)}%${motion.speed != null ? ` · ${Math.round(motion.speed)} px/s` : ''}` : 'Scene is stable.'}</span>
              </div>
            </div>
            <div className="metric-grid">
              <div className="metric"><span className="metric-label">PERSON PRESENT</span><strong>{running ? (vision?.person_present ? 'YES' : 'NO') : '—'}</strong></div>
              <div className="metric"><span className="metric-label">INACTIVITY</span><strong>{running ? <>{Math.round(vision?.inactivity_seconds ?? 0)}<small>s</small></> : '—'}</strong></div>
              <div className="metric"><span className="metric-label">TRACKS</span><strong>{running ? motion?.tracks?.length ?? 0 : '—'}</strong></div>
              <div className="metric"><span className="metric-label">ZONES HIT</span><strong>{running && motion?.zones_triggered?.length ? motion.zones_triggered.join(', ') : '—'}</strong></div>
            </div>
            {vision?.paused && (
              <div className="inline-error subtle"><CircleSlash2 size={14} /> Vision paused{vision.pause_reason ? ` — ${vision.pause_reason}` : ''}</div>
            )}
            {running && (motion?.tracks?.length ?? 0) > 0 && (
              <div className="table-wrap mini-table-wrap">
                <table className="data-table compact">
                  <thead><tr><th>Track</th><th>Position</th><th>Direction</th><th>Speed</th></tr></thead>
                  <tbody>
                    {motion?.tracks.slice(0, 5).map((t) => (
                      <tr key={t.id}>
                        <td className="mono">#{t.id}</td>
                        <td className="mono">x {Math.round(t.x)} · y {Math.round(t.y)}</td>
                        <td>{titleCase(t.direction || '—')}</td>
                        <td className="mono">{Math.round(t.speed)} px/s</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel eyebrow="Recognition" title="Objects & Gestures" icon={<Eye size={18} />} action={<Badge tone={running ? 'cyan' : 'neutral'}>{running ? `${objects.length} object${objects.length === 1 ? '' : 's'}` : 'NO DATA'}</Badge>}>
            {!running ? (
              <EmptyState icon={<CameraOff size={22} />} title="No live detections">
                Object recognition and hand gestures appear here only while a camera is live. Nothing is simulated.
              </EmptyState>
            ) : (
              <>
                <div className="recog-group">
                  <div className="eyebrow">RECOGNIZED OBJECTS</div>
                  {objects.length === 0 ? (
                    <p className="micro-note">{detector?.available ? 'No supported objects above the confidence threshold in the current frame.' : `Object detector unavailable${detector?.reason ? `: ${detector.reason}` : ''}`}</p>
                  ) : (
                    <ul className="object-list">
                      {objects.slice(0, 8).map((o, i) => (
                        <li key={`${o.label}-${i}`}>
                          <span className="object-name">{o.label}</span>
                          <span className="object-conf mono">{Math.round(o.confidence * 100)}%</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <div className="recog-group">
                  <div className="eyebrow">HAND & BODY TRACKING</div>
                  <div className="vision-cap-row">
                    <Hand size={15} />
                    <span>Hands</span>
                    <Badge tone={hands?.available ? 'green' : 'amber'}>{hands?.available ? `${hands?.count ?? 0} detected` : 'Unavailable'}</Badge>
                  </div>
                  {!hands?.available && <p className="micro-note">{hands?.reason || 'Install optional MediaPipe support (requirements-vision.txt) to enable hand tracking.'}</p>}
                  {gestures.length > 0 && (
                    <div className="chip-row">
                      {gestures.map((g, i) => <Badge key={`${g.gesture}-${i}`} tone="violet">{g.label} · {g.hand} · {Math.round(g.score * 100)}%</Badge>)}
                    </div>
                  )}
                  {hands?.available && gestures.length === 0 && <p className="micro-note">No configured gesture recognized.</p>}
                  <div className="vision-cap-row">
                    <ScanEye size={15} />
                    <span>Body pose / head movement</span>
                    <Badge tone={hands?.pose?.available ? 'green' : 'amber'}>{hands?.pose?.available ? (hands.pose.head_moved ? 'Head moved' : 'Steady') : 'Unavailable'}</Badge>
                  </div>
                  {!hands?.pose?.available && <p className="micro-note">{hands?.pose?.reason || 'Pose landmarks are optional and only run when supported.'}</p>}
                </div>
              </>
            )}
          </Panel>
        </div>
      </div>

      <div className="env-bottom-grid">
        <Panel
          eyebrow="Sensor Configuration"
          title="Camera & Detection Settings"
          icon={<Settings2 size={18} />}
          action={(
            <div className="inline-actions">
              {dirty && <Badge tone="amber">Unsaved changes</Badge>}
              <button type="button" className="btn btn-ghost btn-sm" disabled={!dirty || saving || !settings} onClick={() => settings && setCam(cloneCamera(settings.camera))}>
                <RotateCcw size={13} /> Reset
              </button>
              <button type="button" className="btn btn-primary btn-sm" disabled={!dirty || saving || !cam} onClick={() => { void handleSave(); }}>
                {saving ? <Spinner size={14} /> : <Save size={14} />} Save camera
              </button>
            </div>
          )}
        >
          {!cam ? (
            <div className="skeleton-block"><Spinner size={16} /> Loading camera settings…</div>
          ) : (
            <>
              <div className="form-grid form-grid-3">
                <Field label="Resolution">
                  <select
                    className="input" value={`${cam.width}x${cam.height}`}
                    onChange={(e) => { const r = RESOLUTIONS.find((x) => `${x.w}x${x.h}` === e.target.value); if (r) patchCam({ width: r.w, height: r.h }); }}
                  >
                    {RESOLUTIONS.map((r) => <option key={r.label} value={`${r.w}x${r.h}`}>{r.label}</option>)}
                  </select>
                </Field>
                <Field label="Frame rate" hint="Lower FPS saves CPU and battery.">
                  <div className="range-row">
                    <input type="range" min={1} max={30} step={1} value={cam.fps} onChange={(e) => patchCam({ fps: Number(e.target.value) })} aria-label="Camera frames per second" />
                    <span className="mono range-val">{cam.fps} fps</span>
                  </div>
                </Field>
                <Field label="Monitoring mode" hint="On-demand: camera runs only while a stream or analysis is active.">
                  <select className="input" value={cam.mode} onChange={(e) => patchCam({ mode: e.target.value as CameraSettings['mode'] })}>
                    <option value="on_demand">On demand</option>
                    <option value="continuous">Continuous</option>
                  </select>
                </Field>
                <Field label="Motion sensitivity" hint="Higher values detect smaller scene changes.">
                  <div className="range-row">
                    <input type="range" min={1} max={100} step={1} value={cam.motion_sensitivity} onChange={(e) => patchCam({ motion_sensitivity: Number(e.target.value) })} aria-label="Motion sensitivity" />
                    <span className="mono range-val">{cam.motion_sensitivity}</span>
                  </div>
                </Field>
                <Field label="Minimum motion area (px)">
                  <input className="input" type="number" min={20} max={500000} step={10} value={cam.min_motion_area} onChange={(e) => patchCam({ min_motion_area: Math.max(1, Number(e.target.value) || 0) })} />
                </Field>
                <Field label="Pause vision when idle">
                  <div className="toggle-row">
                    <Toggle checked={cam.pause_when_idle} onChange={(v) => patchCam({ pause_when_idle: v })} label="Pause vision when computer is idle" />
                    <span className="micro-note">After {cam.idle_seconds}s idle</span>
                  </div>
                </Field>
                <Field label="Idle threshold (seconds)">
                  <input className="input" type="number" min={15} max={3600} step={5} value={cam.idle_seconds} onChange={(e) => patchCam({ idle_seconds: Math.max(15, Number(e.target.value) || 120) })} />
                </Field>
                <Field label="Object recognition (YOLO)">
                  <div className="toggle-row">
                    <Toggle checked={cam.detect_objects} onChange={(v) => patchCam({ detect_objects: v })} label="Enable object recognition" />
                    <span className="micro-note">{detector?.available ? detector.model : detector?.reason || 'Model unavailable'}</span>
                  </div>
                </Field>
                <Field label="Hand tracking (MediaPipe)">
                  <div className="toggle-row">
                    <Toggle checked={cam.detect_hands} onChange={(v) => patchCam({ detect_hands: v })} label="Enable hand tracking and gestures" />
                    <span className="micro-note">{capabilities?.vision?.hands?.available ? 'Available' : capabilities?.vision?.hands?.reason || 'Optional module unavailable'}</span>
                  </div>
                </Field>
              </div>

              <div className="zones-editor">
                <div className="zones-head">
                  <div>
                    <div className="eyebrow">DETECTION ZONES</div>
                    <p className="micro-note">Zones are rectangles in frame pixels. Motion inside a zone is tagged with its name. Leave empty to monitor the whole frame.</p>
                  </div>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={addZone}><Plus size={14} /> Add zone</button>
                </div>
                {cam.zones.length === 0 && <div className="zones-empty">No zones configured — the full camera frame is monitored.</div>}
                {cam.zones.map((z, i) => (
                  <div key={i} className="zone-row">
                    <input className="input" aria-label={`Zone ${i + 1} name`} placeholder="Name" value={z.name} onChange={(e) => patchZone(i, { name: e.target.value })} />
                    {(['x', 'y', 'w', 'h'] as const).map((key) => (
                      <label key={key} className="zone-num">
                        <span>{key.toUpperCase()}</span>
                        <input className="input" type="number" min={0} aria-label={`Zone ${i + 1} ${key}`} value={z[key]} onChange={(e) => patchZone(i, { [key]: Math.max(0, Number(e.target.value) || 0) })} />
                      </label>
                    ))}
                    <button type="button" className="icon-btn icon-btn-danger" onClick={() => removeZone(i)} aria-label={`Remove zone ${z.name || i + 1}`}><Trash2 size={15} /></button>
                  </div>
                ))}
              </div>

              <div className="gesture-config">
                <div className="eyebrow">GESTURE COMMANDS</div>
                <div className="gesture-grid">
                  {Object.entries(cam.gesture_commands).map(([gesture, action]) => (
                    <div key={gesture} className="gesture-line">
                      <span>{titleCase(gesture)}</span>
                      <input
                        className="input input-sm" aria-label={`${titleCase(gesture)} command`} value={action}
                        onChange={(e) => patchCam({ gesture_commands: { ...cam.gesture_commands, [gesture]: e.target.value } })}
                      />
                    </div>
                  ))}
                </div>
                <p className="micro-note">Gestures never trigger sensitive actions directly. Actions such as confirm or stop keep their configured permission rules.</p>
              </div>

              {running && (
                <div className="notice notice-info">
                  <Settings2 size={15} /> Saving restarts the active camera so resolution, frame rate, device and detection settings take effect.
                </div>
              )}
            </>
          )}
        </Panel>

        <Panel
          eyebrow="Detection History"
          title="Vision Event Log"
          icon={<ScanEye size={18} />}
          action={<Badge tone="neutral">{visionEvents.length} recent</Badge>}
        >
          {visionEvents.length === 0 ? (
            <EmptyState icon={<Waves size={22} />} title="No vision events recorded">
              Motion, person entry/exit, gesture and camera events appear here once a camera is monitoring.
            </EmptyState>
          ) : (
            <ul className="vision-event-list">
              {visionEvents.map((ev) => (
                <li key={ev.id} className={`vision-event event-${ev.level}`}>
                  <span className={`event-glyph glyph-${ev.type}`}>
                    {ev.type === 'gesture' ? <Hand size={15} /> : ev.type === 'camera_error' ? <TriangleAlert size={15} /> : <Waves size={15} />}
                  </span>
                  <div>
                    <div className="event-top">
                      <span className="event-type">{titleCase(ev.type)}</span>
                      <span className="event-time" title={formatDateTime(ev.created_at)}>{formatRelative(ev.created_at)}</span>
                    </div>
                    <p>{ev.message}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
