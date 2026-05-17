import React, { useState, useRef, useEffect, useMemo } from 'react'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts'
import { format } from 'date-fns'
import type { ParameterReadings, ReadingPoint } from '../types'
import { useAppStore } from '../store/app'

/** Max points drawn — keeps Recharts responsive on long windows. */
const MAX_DISPLAY_POINTS = 800

interface LiveChartProps {
  deviceId: string
  /** Kept for API symmetry; live data comes from the site WebSocket via the global store. */
  siteId: string
  parameterReadings: ParameterReadings
  /** Relative sliding window (Live tab). Ignored when rangeStartMs/rangeEndMs are set. */
  timeWindowMinutes?: number
  /** Fixed absolute range (History tab). */
  rangeStartMs?: number
  rangeEndMs?: number
  warnLow?: number | null
  warnHigh?: number | null
  height?: number
  /** When false, chart shows only fetched history (History tab). */
  enableLiveUpdates?: boolean
}

interface ChartPoint {
  ts: number
  value: number
}

function seedPoints(readings: ReadingPoint[]): ChartPoint[] {
  return readings.map((r) => ({
    ts: new Date(r.ts).getTime(),
    value: r.value,
  }))
}

function filterToWindow(points: ChartPoint[], windowStart: number, windowEnd: number): ChartPoint[] {
  return points.filter((p) => p.ts >= windowStart && p.ts <= windowEnd)
}

/** Uniform downsample when over the display cap (preserves first and last). */
function downsample(points: ChartPoint[], maxPoints: number): ChartPoint[] {
  if (points.length <= maxPoints) return points
  const step = (points.length - 1) / (maxPoints - 1)
  const out: ChartPoint[] = []
  for (let i = 0; i < maxPoints; i++) {
    out.push(points[Math.round(i * step)])
  }
  return out
}

function preparePoints(
  raw: ChartPoint[],
  windowStart: number,
  windowEnd: number,
): ChartPoint[] {
  const sorted = [...raw].sort((a, b) => a.ts - b.ts)
  const inWindow = filterToWindow(sorted, windowStart, windowEnd)
  return downsample(inWindow, MAX_DISPLAY_POINTS)
}

function tickFormat(windowMinutes: number): (ts: number) => string {
  if (windowMinutes <= 5) return (ts) => format(ts, 'HH:mm:ss')
  if (windowMinutes <= 180) return (ts) => format(ts, 'HH:mm')
  if (windowMinutes <= 1440) return (ts) => format(ts, 'MMM d HH:mm')
  return (ts) => format(ts, 'MMM d')
}

const CustomTooltip: React.FC<{
  active?: boolean
  payload?: { value: number }[]
  label?: number
  windowMinutes: number
}> = ({ active, payload, label, windowMinutes }) => {
  if (!active || !payload?.length) return null
  const timeFmt =
    windowMinutes <= 5
      ? 'HH:mm:ss'
      : windowMinutes <= 180
        ? 'HH:mm:ss'
        : windowMinutes <= 1440
          ? 'MMM d HH:mm'
          : 'MMM d HH:mm'
  return (
    <div
      style={{
        background: 'var(--surface)',
        border: '1px solid var(--border)',
        borderRadius: 'var(--radius-sm)',
        padding: '8px 12px',
        boxShadow: 'var(--shadow-md)',
      }}
    >
      <div style={{ fontSize: 10, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
        {label != null ? format(label, timeFmt) : ''}
      </div>
      <div
        style={{
          fontSize: 16,
          fontWeight: 700,
          fontFamily: 'var(--font-mono)',
          color: 'var(--text)',
          marginTop: 2,
        }}
      >
        {payload[0].value.toFixed(2)}
      </div>
    </div>
  )
}

export const LiveChart: React.FC<LiveChartProps> = ({
  deviceId,
  siteId: _siteId,
  parameterReadings,
  timeWindowMinutes = 60,
  rangeStartMs,
  rangeEndMs,
  warnHigh,
  warnLow,
  height = 200,
  enableLiveUpdates = true,
}) => {
  const useFixedRange = rangeStartMs != null && rangeEndMs != null
  const spanMinutes = useFixedRange
    ? Math.max(1, (rangeEndMs - rangeStartMs) / 60_000)
    : timeWindowMinutes
  const windowMs = spanMinutes * 60 * 1000
  const [slidingEnd, setSlidingEnd] = useState(() => Date.now())

  // Slide the visible window on the Live tab.
  useEffect(() => {
    if (!enableLiveUpdates || useFixedRange) return
    const id = setInterval(() => setSlidingEnd(Date.now()), 1000)
    return () => clearInterval(id)
  }, [enableLiveUpdates, useFixedRange])

  const windowEnd = useFixedRange ? rangeEndMs : slidingEnd
  const windowStart = useFixedRange ? rangeStartMs : slidingEnd - windowMs
  const formatTick = useMemo(() => tickFormat(spanMinutes), [spanMinutes])

  // Only re-seed when REST/history payload changes — not when the sliding window moves.
  const historicalSeedKey = useMemo(() => {
    const pts = parameterReadings.points
    if (!pts.length) return `empty:${parameterReadings.parameter_id}`
    const last = pts[pts.length - 1]
    return `${parameterReadings.parameter_id}:${pts.length}:${last.ts}:${last.value}`
  }, [parameterReadings.parameter_id, parameterReadings.points])

  const [points, setPoints] = useState<ChartPoint[]>([])

  const liveReading = useAppStore((s) =>
    enableLiveUpdates
      ? s.liveReadings[deviceId]?.[parameterReadings.parameter_id]
      : undefined,
  )
  const lastWsTs = useAppStore((s) => (enableLiveUpdates ? s.lastWsTs : null))

  // Re-seed from API when historical data or parameter changes; merge in current live point.
  useEffect(() => {
    const end = useFixedRange ? rangeEndMs! : Date.now()
    const start = useFixedRange ? rangeStartMs! : end - windowMs
    let chartPoints = seedPoints(parameterReadings.points)
    if (enableLiveUpdates) {
      const live = useAppStore.getState().liveReadings[deviceId]?.[parameterReadings.parameter_id]
      if (live) {
        const lastHist = chartPoints[chartPoints.length - 1]
        if (
          !lastHist ||
          live.ts > lastHist.ts ||
          (live.ts === lastHist.ts && live.value !== lastHist.value)
        ) {
          chartPoints = [...chartPoints, { ts: live.ts, value: live.value }]
        }
      }
    }
    setPoints(preparePoints(chartPoints, start, end))
  }, [historicalSeedKey, windowMs, useFixedRange, rangeStartMs, rangeEndMs, enableLiveUpdates, deviceId, parameterReadings.parameter_id])

  // Slide the visible window without wiping live points.
  useEffect(() => {
    if (!enableLiveUpdates || useFixedRange) return
    setPoints((prev) => {
      const filtered = filterToWindow(prev, windowStart, windowEnd)
      return downsample(filtered, MAX_DISPLAY_POINTS)
    })
  }, [windowStart, windowEnd, enableLiveUpdates, useFixedRange])

  // Append WebSocket readings as they arrive (shared site socket via global store).
  useEffect(() => {
    if (!enableLiveUpdates || useFixedRange || !liveReading) return
    const { ts, value } = liveReading
    setPoints((prev) => {
      const last = prev[prev.length - 1]
      if (last && ts < last.ts) return prev
      if (last && ts === last.ts && last.value === value) return prev
      const end = Date.now()
      const start = end - windowMs
      const base = last?.ts === ts ? prev.slice(0, -1) : prev
      return preparePoints([...base, { ts, value }], start, end)
    })
    setSlidingEnd(Date.now())
  }, [lastWsTs, liveReading, enableLiveUpdates, useFixedRange, windowMs])

  const lastChart = points[points.length - 1]
  const latest =
    liveReading && (!lastChart || liveReading.ts >= lastChart.ts)
      ? { value: liveReading.value, ts: liveReading.ts }
      : lastChart
  const isWarn = warnHigh != null && latest?.value > warnHigh
  const lineColor = isWarn ? 'var(--warn)' : 'var(--primary)'

  const xDomain: [number, number] = [windowStart, windowEnd]

  return (
    <div>
      <div style={{ marginBottom: 8, display: 'flex', alignItems: 'baseline', gap: 6 }}>
        <span
          style={{
            fontFamily: 'var(--font-mono)',
            fontSize: 28,
            fontWeight: 700,
            color: isWarn ? 'var(--warn)' : 'var(--text)',
          }}
        >
          {latest?.value.toFixed(2) ?? '—'}
        </span>
        <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>
          {parameterReadings.unit}
        </span>
        <span style={{ fontSize: 11, color: 'var(--text-light)', fontFamily: 'var(--font-mono)', marginLeft: 4 }}>
          {latest ? format(latest.ts, spanMinutes <= 180 ? 'HH:mm:ss' : 'MMM d HH:mm') : ''}
        </span>
      </div>

      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={points} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id={`grad-${parameterReadings.parameter_id}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={lineColor} stopOpacity={0.2} />
              <stop offset="100%" stopColor={lineColor} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
          <XAxis
            dataKey="ts"
            type="number"
            domain={xDomain}
            scale="time"
            allowDataOverflow
            tickFormatter={formatTick}
            tick={{ fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--text-light)' }}
            tickLine={false}
            axisLine={false}
            minTickGap={40}
          />
          <YAxis
            tick={{ fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--text-light)' }}
            tickLine={false}
            axisLine={false}
            width={40}
          />
          <Tooltip content={<CustomTooltip windowMinutes={spanMinutes} />} />
          {warnHigh != null && (
            <ReferenceLine
              y={warnHigh}
              stroke="var(--warn)"
              strokeDasharray="4 4"
              strokeWidth={1}
            />
          )}
          {warnLow != null && (
            <ReferenceLine
              y={warnLow}
              stroke="var(--warn)"
              strokeDasharray="4 4"
              strokeWidth={1}
            />
          )}
          <Line
            type="monotone"
            dataKey="value"
            stroke={lineColor}
            strokeWidth={2}
            dot={false}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
