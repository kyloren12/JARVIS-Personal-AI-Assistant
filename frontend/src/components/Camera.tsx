import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Camera, CameraOff, CircleSlash2, Eye, Hand, Play, ScanEye, Square, TriangleAlert } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { Badge, Panel, Spinner, StatusDot } from './ui';
import { formatRelative } from '../api';

export function CameraViewport({ tall = false }: { tall?: boolean }) {
  const { vision, browserStream, settings, cameraBusy, cameraError } = useApp();
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [imgError, setImgError] = useState(false);
  const [session, setSession] = useState(() => Date.now());
  const running = !!vision?.running;
  const source = vision?.source || 'none';
  const backendActive = running && source === 'backend';
  const browserActive = running && source === 'browser';

  useEffect(() => {
    if (backendActive) {
      setImgError(false);
      setSession(Date.now());
    }
  }, [backendActive, vision?.device_index, vision?.width, vision?.height]);

  useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    if (browserActive && browserStream) {
      v.srcObject = browserStream;
      const p = v.play();
      if (p && typeof p.catch === 'function') p.catch(() => undefined);
    } else {
      v.srcObject = null;
    }
    return () => { if (v.srcObject === browserStream) v.srcObject = null; };
  }, [browserActive, browserStream]);

  const fw = vision?.frame_size?.[0] || 640;
  const fh = vision?.frame_size?.[1] || 480;
  const zones = settings?.camera?.zones || [];
  const objects = vision?.objects || [];
  const motionBoxes = vision?.motion?.boxes || [];
  const paused = !!vision?.paused || vision?.pause_reason;

  const liveLabel = backendActive
    ? `BACKEND CAMERA ${vision?.device_index ?? 0}`
    : browserActive ? 'BROWSER WEBCAM' : 'OFFLINE';

  return (
    <div
      className={`camera-viewport ${tall ? 'camera-viewport-tall' : ''} ${running ? 'is-live' : 'is-off'}`}
      style={{ aspectRatio: running ? `${fw} / ${fh}` : '16 / 10' }}
    >
      {!running && (
        <div className="camera-off-state">
          <div className="camera-off-icon">
            <CameraOff size={34} strokeWidth={1.4} />
            <span className="camera-off-slash" />
          </div>
          <div className="camera-off-title">Camera inactive</div>
          <p>The camera is off. Vision starts only when you start a camera. Nothing is recorded or uploaded.</p>
          {cameraError && <div className="inline-error"><TriangleAlert size={14} /> {cameraError}</div>}
        </div>
      )}

      {backendActive && !imgError && (
        <img
          key={session}
          className="camera-feed"
          src={`/api/vision/stream?session=${session}`}
          alt="Live backend camera feed"
          onError={() => setImgError(true)}
        />
      )}
      {backendActive && imgError && (
        <div className="camera-off-state">
          <TriangleAlert size={28} />
          <div className="camera-off-title">Stream unavailable</div>
          <p>The backend camera is marked active, but the live stream did not open. Stop and restart the camera, or check the server log.</p>
        </div>
      )}

      {browserActive && (
        <>
          <video ref={videoRef} className="camera-feed" muted playsInline autoPlay aria-label="Live browser camera feed" />
          {!browserStream && (
            <div className="camera-starting"><Spinner size={20} /> Opening browser camera…</div>
          )}
          <svg className="detection-overlay" viewBox={`0 0 ${fw} ${fh}`} preserveAspectRatio="none" aria-hidden="true">
            {zones.map((z, i) => (
              <g key={`${z.name}-${i}`} className="zone-box">
                <rect x={z.x} y={z.y} width={z.w} height={z.h} rx="2" />
                <text x={z.x + 8} y={z.y + 22} className="zone-label">{z.name || `Zone ${i + 1}`}</text>
              </g>
            ))}
            {motionBoxes.map((b, i) => (
              <rect key={`m-${i}`} x={b.x} y={b.y} width={b.w} height={b.h} rx="2" className="detect-box detect-motion" />
            ))}
            {objects.map((o, i) => (
              <g key={`o-${i}-${o.label}`} className="detect-object">
                <rect x={o.box.x} y={o.box.y} width={o.box.w} height={o.box.h} rx="2" className="detect-box detect-obj" />
                <rect x={o.box.x} y={Math.max(0, o.box.y - 28)} width={Math.min(fw - o.box.x, Math.max(84, o.label.length * 11 + 48))} height="28" className="detect-tag-bg" />
                <text x={o.box.x + 7} y={Math.max(19, o.box.y - 8)} className="detect-tag">
                  {o.label} {Math.round((o.confidence || 0) * 100)}%
                </text>
              </g>
            ))}
          </svg>
        </>
      )}

      {running && (
        <div className="camera-hud-top">
          <span className="live-pill"><span className="live-dot" /> LIVE</span>
          <span className="hud-chip">{liveLabel}</span>
        </div>
      )}
      {running && (
        <div className="camera-hud-bottom">
          <span className="hud-chip">{fw}×{fh}</span>
          {vision?.fps ? <span className="hud-chip">{vision.fps.toFixed(1)} fps</span> : null}
          <span className="hud-chip">{formatRelative(vision?.updated_at)}</span>
        </div>
      )}
      {browserActive && browserStream && !paused && (
        <div className="camera-frame-corners" aria-hidden="true"><i /><i /><i /><i /></div>
      )}
      {running && paused && (
        <div className="camera-paused">
          <CircleSlash2 size={20} />
          <span>Vision paused{vision?.pause_reason ? ` — ${vision.pause_reason}` : ''}</span>
        </div>
      )}
      {running && cameraBusy && <div className="camera-starting"><Spinner size={18} /> Applying camera change…</div>}
    </div>
  );
}

export function CameraPanel() {
  const {
    vision, settings, cameraBusy, cameraError, startBackendCamera, startBrowserCamera, stopCamera,
  } = useApp();
  const running = !!vision?.running;
  const source = vision?.source || 'none';
  const motion = vision?.motion;
  const gestures = vision?.hands?.gestures || [];
  const objects = vision?.objects || [];

  const summary = useMemo(() => {
    if (!running) return 'No camera stream is active.';
    if (motion?.detected) {
      const dir = motion.direction ? ` moving ${motion.direction}` : '';
      return `Motion detected${dir}${motion.speed ? ` · ${Math.round(motion.speed)} px/s` : ''}`;
    }
    if (objects.length) return `${objects.length} object${objects.length > 1 ? 's' : ''} recognized · no movement`;
    return 'Scene is still · no motion detected';
  }, [motion, objects.length, running]);

  const onStartBackend = () => { void startBackendCamera(settings?.camera.device_index ?? 0); };
  const onStartBrowser = () => { void startBrowserCamera(); };

  return (
    <Panel
      eyebrow="Optical Sensor"
      title="Camera Monitor"
      icon={<ScanEye size={18} />}
      className="camera-panel"
      action={(
        <Badge tone={running ? (source === 'backend' ? 'green' : 'cyan') : 'neutral'}>
          <StatusDot tone={running ? 'green' : 'dim'} pulse={running} /> {running ? 'LIVE' : 'OFF'}
        </Badge>
      )}
    >
      <CameraViewport />
      <div className="camera-panel-status">
        <span className={`motion-line ${motion?.detected && running ? 'is-moving' : ''}`}>
          <Eye size={14} /> {summary}
        </span>
        {running && (
          <div className="chip-row">
            {vision?.person_present && <Badge tone="amber">Person present</Badge>}
            {objects.slice(0, 4).map((o, i) => (
              <Badge key={`${o.label}-${i}`} tone="cyan">{o.label} {Math.round(o.confidence * 100)}%</Badge>
            ))}
            {gestures.slice(0, 2).map((g, i) => (
              <Badge key={`${g.gesture}-${i}`} tone="violet"><Hand size={11} /> {g.label}</Badge>
            ))}
          </div>
        )}
        {gestures.length === 0 && running && vision?.hands && !vision.hands.available && (
          <span className="micro-note">Hand tracking: {vision.hands.reason || 'unavailable'}</span>
        )}
      </div>
      {cameraError && running && <div className="inline-error"><TriangleAlert size={14} /> {cameraError}</div>}
      <div className="camera-actions">
        {running ? (
          <button type="button" className="btn btn-danger-ghost btn-sm" onClick={() => { void stopCamera(); }} disabled={cameraBusy}>
            {cameraBusy ? <Spinner size={14} /> : <Square size={13} />} Stop camera
          </button>
        ) : (
          <>
            <button type="button" className="btn btn-primary btn-sm" onClick={onStartBackend} disabled={cameraBusy}>
              {cameraBusy ? <Spinner size={14} /> : <Play size={13} />} Start camera
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={onStartBrowser} disabled={cameraBusy}>
              <Camera size={13} /> Browser cam
            </button>
          </>
        )}
        <Link to="/environment" className="btn btn-ghost btn-sm push-right">
          Vision console
        </Link>
      </div>
    </Panel>
  );
}
