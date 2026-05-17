import React from 'react'

interface HealthRingProps {
  score: number   // 0–100
  size?: number   // default 52
}

function scoreColor(score: number): string {
  if (score >= 80) return '#3ce8bd'
  if (score >= 50) return '#f59e0b'
  return '#ef4444'
}

function scoreLabel(score: number): string {
  if (score >= 80) return 'Good'
  if (score >= 50) return 'Watch'
  return 'Act Now'
}

function scoreLabelColor(score: number): string {
  if (score >= 80) return '#0fa87a'
  if (score >= 50) return '#b45309'
  return '#b91c1c'
}

export const HealthRing: React.FC<HealthRingProps> = ({ score, size = 52 }) => {
  const r = (size / 2) - 4
  const circumference = 2 * Math.PI * r
  const offset = circumference * (1 - score / 100)
  const color = scoreColor(score)
  const label = scoreLabel(score)
  const labelColor = scoreLabelColor(score)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
      <div style={{ position: 'relative', width: size, height: size }}>
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          style={{ transform: 'rotate(-90deg)' }}
        >
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke="var(--border)"
            strokeWidth={4}
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke={color}
            strokeWidth={4}
            strokeDasharray={circumference}
            strokeDashoffset={offset}
            strokeLinecap="round"
            style={{ transition: 'stroke-dashoffset 0.6s ease' }}
          />
        </svg>
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontFamily: 'var(--font-mono)',
            fontSize: size >= 64 ? 14 : 11,
            fontWeight: 700,
            color: color,
          }}
        >
          {Math.round(score)}
        </div>
      </div>
      <span
        style={{
          fontFamily: 'var(--font-mono)',
          fontSize: 9,
          fontWeight: 700,
          color: labelColor,
          textTransform: 'uppercase',
          letterSpacing: '0.5px',
        }}
      >
        {label}
      </span>
    </div>
  )
}
