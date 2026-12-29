import { useId, type CSSProperties } from 'react';
import type { AssistantState } from '../types';

const STATE_COPY: Record<AssistantState, { label: string; sub: string }> = {
  idle: { label: 'Standing by', sub: 'CORE ONLINE' },
  listening: { label: 'Listening', sub: 'VOICE CHANNEL OPEN' },
  thinking: { label: 'Processing', sub: 'ROUTING INTENT' },
  speaking: { label: 'Speaking', sub: 'RESPONSE CHANNEL' },
};

export function Waveform({ state, bars = 36 }: { state: AssistantState; bars?: number }) {
  return (
    <div className={`waveform waveform-${state}`} aria-hidden="true">
      {Array.from({ length: bars }, (_, i) => (
        <span
          key={i}
          className="wave-bar"
          style={{ '--i': i, '--center': Math.abs(i - (bars - 1) / 2) / ((bars - 1) / 2) } as CSSProperties}
        />
      ))}
    </div>
  );
}

export function AssistantCore({ state, name = 'JARVIS', compact = false }: { state: AssistantState; name?: string; compact?: boolean }) {
  const uid = useId().replace(/:/g, '');
  const copy = STATE_COPY[state];
  const initial = (name || 'J').trim().charAt(0).toUpperCase() || 'J';
  const ticks = Array.from({ length: 72 }, (_, i) => i);
  return (
    <div className={`assistant-core core-${state} ${compact ? 'core-compact' : ''}`}>
      <div className="core-stage">
        <div className="core-aura" aria-hidden="true" />
        <svg viewBox="0 0 320 320" className="core-svg" role="img" aria-label={`${name} assistant visual — ${copy.label}`}>
          <defs>
            <radialGradient id={`coreGrad-${uid}`} cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#e0fbff" stopOpacity="0.98" />
              <stop offset="28%" stopColor="#22d3ee" stopOpacity="0.72" />
              <stop offset="62%" stopColor="#0e7490" stopOpacity="0.25" />
              <stop offset="100%" stopColor="#020617" stopOpacity="0" />
            </radialGradient>
            <linearGradient id={`arcGrad-${uid}`} x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#67e8f9" />
              <stop offset="50%" stopColor="#38bdf8" />
              <stop offset="100%" stopColor="#818cf8" />
            </linearGradient>
            <filter id={`glow-${uid}`} x="-40%" y="-40%" width="180%" height="180%">
              <feGaussianBlur stdDeviation="4" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>

          {/* outer tick ring */}
          <g className="core-ticks" aria-hidden="true">
            {ticks.map((i) => {
              const major = i % 6 === 0;
              const angle = (i / ticks.length) * Math.PI * 2;
              const r1 = major ? 143 : 147;
              const r2 = 155;
              return (
                <line
                  key={i}
                  x1={160 + Math.cos(angle) * r1} y1={160 + Math.sin(angle) * r1}
                  x2={160 + Math.cos(angle) * r2} y2={160 + Math.sin(angle) * r2}
                  className={major ? 'tick tick-major' : 'tick'}
                />
              );
            })}
          </g>

          <g className="core-rotor rotor-outer" aria-hidden="true">
            <circle cx="160" cy="160" r="132" className="core-ring ring-faint" />
            <circle
              cx="160" cy="160" r="132" className="core-ring ring-accent"
              strokeDasharray="120 36 42 36" strokeLinecap="round"
            />
            <circle cx="160" cy="28" r="3.4" className="core-node node-a" filter={`url(#glow-${uid})`} />
            <circle cx="292" cy="160" r="2.6" className="core-node node-b" />
            <circle cx="42" cy="228" r="3" className="core-node node-c" filter={`url(#glow-${uid})`} />
          </g>

          <g className="core-rotor rotor-mid" aria-hidden="true">
            <circle cx="160" cy="160" r="108" className="core-ring ring-faint" strokeDasharray="3 9" />
            <circle
              cx="160" cy="160" r="92" className="core-ring ring-accent-2"
              strokeDasharray="170 46 68 46 30 46" strokeLinecap="round"
            />
            <circle cx="160" cy="68" r="4.2" className="core-node node-b" />
            <path d="M 160 62 L 164.5 68 L 160 74 L 155.5 68 Z" className="core-node node-a" />
          </g>

          <g className="core-rotor rotor-inner" aria-hidden="true">
            <circle cx="160" cy="160" r="74" className="core-ring ring-strong" strokeDasharray="44 14 10 14" />
            <circle cx="160" cy="86" r="2.4" className="core-node node-c" />
          </g>

          <circle cx="160" cy="160" r="58" className="core-orb-back" />
          <circle cx="160" cy="160" r="58" fill={`url(#coreGrad-${uid})`} className="core-orb" />
          <circle cx="160" cy="160" r="58" className="core-orb-outline" />
          <circle cx="160" cy="160" r="46" className="core-orb-inner" strokeDasharray="34 18 100 12" />

          {/* state equalizer arcs */}
          {(state === 'speaking' || state === 'listening') && (
            <g className="core-bars" aria-hidden="true">
              {Array.from({ length: 5 }, (_, i) => (
                <line
                  key={i}
                  x1={132 + i * 14} x2={132 + i * 14} y1={188} y2={174}
                  className="core-bar" style={{ animationDelay: `${i * 90}ms` }}
                />
              ))}
            </g>
          )}

          <text x="160" y="172" textAnchor="middle" className="core-letter" aria-hidden="true">{initial}</text>
        </svg>
        <span className="core-scan" aria-hidden="true" />
      </div>
      <div className="core-meta">
        <div className="core-state">{copy.label}</div>
        <div className="eyebrow core-sub">{copy.sub}</div>
      </div>
    </div>
  );
}
