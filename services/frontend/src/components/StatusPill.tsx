import React from 'react'

type Status = 'running' | 'warning' | 'fault' | 'offline'

interface StatusPillProps {
  status: Status
}

const pillStyles: Record<Status, React.CSSProperties> = {
  running: { background: 'rgba(60,232,189,0.15)', color: '#0fa87a' },
  warning: { background: 'rgba(245,158,11,0.12)', color: '#b45309' },
  fault:   { background: 'rgba(239,68,68,0.12)',  color: '#b91c1c' },
  offline: { background: 'rgba(176,181,195,0.2)', color: '#7a7f8e' },
}

const pillLabels: Record<Status, string> = {
  running: 'RUNNING',
  warning: 'WARNING',
  fault:   'FAULT',
  offline: 'OFFLINE',
}

export const StatusPill: React.FC<StatusPillProps> = ({ status }) => (
  <span
    style={{
      fontFamily: 'var(--font-mono)',
      fontSize: 10,
      fontWeight: 700,
      letterSpacing: '0.5px',
      padding: '3px 10px',
      borderRadius: 20,
      ...pillStyles[status],
    }}
  >
    {pillLabels[status]}
  </span>
)

export function deviceStatus(isActive: boolean): Status {
  return isActive ? 'running' : 'offline'
}
