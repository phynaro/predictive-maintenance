import React from 'react'

interface SummaryCardProps {
  label: string
  value: string | number
  unit?: string
  accent?: boolean
  color?: string
}

export const SummaryCard: React.FC<SummaryCardProps> = ({
  label,
  value,
  unit,
  accent,
  color,
}) => (
  <div
    style={{
      background: 'var(--surface)',
      borderRadius: 'var(--radius)',
      border: accent ? '1px solid var(--primary-mid)' : '1px solid var(--border)',
      boxShadow: 'var(--shadow)',
      padding: '16px 18px',
    }}
  >
    <div
      style={{
        fontSize: 10,
        fontWeight: 600,
        textTransform: 'uppercase',
        letterSpacing: '1.5px',
        color: 'var(--text-light)',
        marginBottom: 8,
      }}
    >
      {label}
    </div>
    <div style={{ display: 'flex', alignItems: 'baseline', gap: 6 }}>
      <span
        style={{
          fontFamily: 'var(--font-mono)',
          fontSize: 28,
          fontWeight: 700,
          color: color ?? (accent ? 'var(--primary)' : 'var(--text)'),
        }}
      >
        {value}
      </span>
      {unit && (
        <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{unit}</span>
      )}
    </div>
  </div>
)
