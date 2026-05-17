import React from 'react'
import { useNavigate } from 'react-router-dom'
import { HealthRing } from './HealthRing'
import { StatusPill, deviceStatus } from './StatusPill'
import { useAppStore } from '../store/app'
import type { Device, DeviceType } from '../types'

/** Stable fallback — never use inline `{}` in a Zustand selector (new ref every run → infinite re-render). */
const EMPTY_LIVE_READINGS: Record<
  string,
  { value: number; ts: number; unit: string | null; logical_name: string }
> = {}

interface DeviceCardProps {
  device: Device
  deviceType?: DeviceType
  className?: string
  style?: React.CSSProperties
}

function valueColor(value: number, warnHigh?: number | null, max?: number | null): string {
  if (warnHigh != null && value > warnHigh) return 'var(--danger)'
  if (max != null && value > max * 0.8) return 'var(--warn)'
  return 'var(--text)'
}

export const DeviceCard: React.FC<DeviceCardProps> = ({ device, deviceType, style }) => {
  const navigate = useNavigate()
  const [hovered, setHovered] = React.useState(false)
  const liveReadings = useAppStore(
    (s) => s.liveReadings[device.id] ?? EMPTY_LIVE_READINGS,
  )

  // Placeholder health score — Phase 2 will pull from /health-snapshots
  const healthScore = 85

  const liveParams = Object.entries(liveReadings).slice(0, 4)

  return (
    <div
      onClick={() => navigate(`/devices/${device.id}`)}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      style={{
        background: 'var(--surface)',
        borderRadius: 'var(--radius)',
        border: hovered ? '1px solid var(--primary)' : '1px solid var(--border)',
        boxShadow: hovered
          ? '0 0 0 3px var(--primary-dim), var(--shadow-md)'
          : 'var(--shadow)',
        overflow: 'hidden',
        cursor: 'pointer',
        transition: 'transform 0.2s, box-shadow 0.2s, border-color 0.2s',
        transform: hovered ? 'translateY(-2px)' : 'none',
        ...style,
      }}
    >
      {/* Card header */}
      <div
        style={{
          padding: '14px 16px',
          display: 'flex',
          alignItems: 'flex-start',
          justifyContent: 'space-between',
          gap: 12,
        }}
      >
        <div style={{ flex: 1, minWidth: 0 }}>
          <div
            style={{
              fontSize: 13,
              fontWeight: 600,
              color: 'var(--text)',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {device.name}
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
            {deviceType?.name ?? 'Unknown type'}
          </div>
          <div style={{ marginTop: 8 }}>
            <StatusPill status={deviceStatus(device.is_active)} />
          </div>
        </div>
        <HealthRing score={healthScore} size={52} />
      </div>

      {/* Separator */}
      <div style={{ height: 1, background: 'var(--border)', margin: '0 16px' }} />

      {/* Live parameter values */}
      <div style={{ padding: '12px 16px', background: 'var(--surface2)' }}>
        {liveParams.length === 0 ? (
          <div
            style={{
              fontSize: 11,
              color: 'var(--text-light)',
              fontFamily: 'var(--font-mono)',
              textAlign: 'center',
              padding: '8px 0',
            }}
          >
            No live data
          </div>
        ) : (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: '1fr 1fr',
              gap: '8px 12px',
            }}
          >
            {liveParams.map(([paramId, reading]) => (
              <div key={paramId}>
                <div
                  style={{
                    fontSize: 9,
                    fontWeight: 600,
                    textTransform: 'uppercase',
                    letterSpacing: '1px',
                    color: 'var(--text-light)',
                    marginBottom: 2,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {reading.logical_name || paramId.slice(0, 12)}
                </div>
                <div>
                  <span
                    style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: 13,
                      fontWeight: 700,
                      color: valueColor(reading.value),
                    }}
                  >
                    {reading.value.toFixed(1)}
                  </span>
                  {reading.unit && (
                    <span
                      style={{
                        fontSize: 9,
                        color: 'var(--text-muted)',
                        marginLeft: 3,
                      }}
                    >
                      {reading.unit}
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
