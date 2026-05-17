import React, { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Layout } from '../components/Layout'
import { StatusPill, deviceStatus } from '../components/StatusPill'
import { HealthRing } from '../components/HealthRing'
import { LiveChart } from '../components/LiveChart'
import { DateTimeField } from '../components/DateTimeField'
import { defaultHistoryRange, fromDatetimeLocalValue, toDatetimeLocalValue } from '../utils/datetimeLocal'
import { devicesApi, type DeviceUpdatePayload } from '../api/devices'
import { readingsApi } from '../api/readings'
import { sitesApi } from '../api/sites'
import { plcConnectionsApi } from '../api/plcConnections'
import { useSiteWebSocket } from '../hooks/useWebSocket'
import { useAppStore } from '../store/app'
import { DeviceParametersTab } from '../components/DeviceParametersTab'
import { MetadataTab } from '../components/MetadataTab'
import { isTimeSeriesParam } from '../utils/deviceParameters'
import type { DeviceDetail as DeviceDetailType, DeviceParameter, ParameterReadings, PlcConnection, PlcProtocol } from '../types'

const EMPTY_DEVICE_LIVE: Record<
  string,
  { value: number; ts: number; unit: string | null; logical_name: string }
> = {}

/** Prefer the newest value between REST history and WebSocket live. */
function pickDisplayValue(
  historicalPoint: { ts: string; value: number } | undefined,
  live: { value: number; ts: number } | undefined,
): number | undefined {
  if (live == null && historicalPoint == null) return undefined
  if (live == null) return historicalPoint!.value
  if (historicalPoint == null) return live.value
  const histTs = new Date(historicalPoint.ts).getTime()
  return live.ts >= histTs ? live.value : historicalPoint.value
}

function mergeParameterReadings(
  deviceId: string,
  param: DeviceParameter,
  historical: ParameterReadings | undefined,
): ParameterReadings {
  if (historical?.points.length) {
    return historical
  }
  return {
    device_id: deviceId,
    parameter_id: param.id,
    logical_name: param.logical_name,
    unit: param.unit ?? historical?.unit ?? null,
    points: [],
  }
}

type Tab = 'live' | 'parameters' | 'history' | 'metadata'

const LIVE_TIME_WINDOW_OPTIONS: { minutes: number; label: string }[] = [
  { minutes: 1, label: 'Last 1 min' },
  { minutes: 5, label: 'Last 5 min' },
  { minutes: 30, label: '30 min' },
  { minutes: 60, label: '1 hour' },
]

const PROTOCOL_LABELS: Record<PlcProtocol, string> = {
  modbus_tcp: 'Modbus TCP',
  ethernet_ip: 'EtherNet/IP',
  opc_ua: 'OPC-UA',
}

const settingsInputStyle: React.CSSProperties = {
  width: '100%',
  padding: '8px 10px',
  background: 'var(--surface2)',
  border: '1px solid var(--border)',
  borderRadius: 'var(--radius-sm)',
  fontSize: 12,
  color: 'var(--text)',
  fontFamily: 'var(--font-body)',
  outline: 'none',
}

const settingsMonoInputStyle: React.CSSProperties = {
  ...settingsInputStyle,
  fontFamily: 'var(--font-mono)',
}

const btnPrimary: React.CSSProperties = {
  padding: '8px 18px',
  background: 'var(--primary)',
  color: '#0a1a14',
  fontWeight: 600,
  fontSize: 12,
  borderRadius: 'var(--radius-sm)',
  border: 'none',
  cursor: 'pointer',
  fontFamily: 'var(--font-body)',
}

const btnSecondary: React.CSSProperties = {
  padding: '8px 18px',
  background: 'var(--surface2)',
  color: 'var(--text-muted)',
  fontWeight: 500,
  fontSize: 12,
  borderRadius: 'var(--radius-sm)',
  border: '1px solid var(--border)',
  cursor: 'pointer',
  fontFamily: 'var(--font-body)',
}

function SettingsField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label style={{ display: 'block' }}>
      <span style={{ display: 'block', fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>
        {label}
      </span>
      {children}
    </label>
  )
}

interface DeviceSettingsModalProps {
  device: DeviceDetailType
  plcConnections: PlcConnection[]
  saving: boolean
  deleting: boolean
  onClose: () => void
  onSave: (payload: DeviceUpdatePayload) => void
  onDelete: () => void
}

function DeviceSettingsModal({
  device,
  plcConnections,
  saving,
  deleting,
  onClose,
  onSave,
  onDelete,
}: DeviceSettingsModalProps) {
  const [name, setName] = useState(device.name)
  const [description, setDescription] = useState(device.description ?? '')
  const [location, setLocation] = useState(device.location ?? '')
  const [ratedCurrent, setRatedCurrent] = useState(
    device.rated_current != null ? String(device.rated_current) : '',
  )
  const [pollInterval, setPollInterval] = useState(String(device.poll_interval_seconds))
  const [plcConnectionId, setPlcConnectionId] = useState(device.plc_connection_id ?? '')
  const [isActive, setIsActive] = useState(device.is_active)

  useEffect(() => {
    setName(device.name)
    setDescription(device.description ?? '')
    setLocation(device.location ?? '')
    setRatedCurrent(device.rated_current != null ? String(device.rated_current) : '')
    setPollInterval(String(device.poll_interval_seconds))
    setPlcConnectionId(device.plc_connection_id ?? '')
    setIsActive(device.is_active)
  }, [device])

  const parsedPollInterval = Math.min(3600, Math.max(1, parseInt(pollInterval, 10) || 10))
  const parsedRatedCurrent = ratedCurrent.trim() ? parseFloat(ratedCurrent) : null
  const canSave = name.trim() && !saving && !deleting && !Number.isNaN(parsedRatedCurrent ?? 0)

  return createPortal(
    <div
      role="presentation"
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(0,0,0,0.45)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1000,
        padding: 24,
        overflowY: 'auto',
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '100%',
          maxWidth: 560,
          maxHeight: 'calc(100vh - 48px)',
          overflowY: 'auto',
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius)',
          boxShadow: 'var(--shadow-md)',
        }}
      >
        <div style={{ padding: '20px 22px', borderBottom: '1px solid var(--border)' }}>
          <div style={{ fontSize: 16, fontWeight: 600 }}>Device settings</div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
            Rename the device, assign collection settings, and manage lifecycle state.
          </div>
        </div>

        <div style={{ padding: '18px 22px', display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <SettingsField label="Device name *">
              <input style={settingsInputStyle} value={name} onChange={(e) => setName(e.target.value)} autoFocus />
            </SettingsField>
            <SettingsField label="Location">
              <input
                style={settingsInputStyle}
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="Pump room A"
              />
            </SettingsField>
          </div>

          <SettingsField label="Description">
            <textarea
              style={{ ...settingsInputStyle, minHeight: 72, resize: 'vertical' }}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Operational context, asset notes, or maintenance owner"
            />
          </SettingsField>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <SettingsField label="Poll interval (seconds)">
              <input
                type="number"
                min={1}
                max={3600}
                style={settingsMonoInputStyle}
                value={pollInterval}
                onChange={(e) => setPollInterval(e.target.value)}
              />
            </SettingsField>
            <SettingsField label="Rated current (A)">
              <input
                type="number"
                step="any"
                min={0}
                style={settingsMonoInputStyle}
                value={ratedCurrent}
                onChange={(e) => setRatedCurrent(e.target.value)}
                placeholder="Optional"
              />
            </SettingsField>
          </div>

          <SettingsField label="PLC connection">
            <select
              style={settingsInputStyle}
              value={plcConnectionId}
              onChange={(e) => setPlcConnectionId(e.target.value)}
            >
              <option value="">No PLC connection</option>
              {plcConnections.map((conn) => (
                <option key={conn.id} value={conn.id}>
                  {conn.name} - {PROTOCOL_LABELS[conn.protocol]} - {conn.host}:{conn.port}
                </option>
              ))}
            </select>
          </SettingsField>

          <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
            Active device
          </label>

          <div
            style={{
              border: '1px solid rgba(239,68,68,0.25)',
              borderRadius: 'var(--radius-sm)',
              padding: 14,
              background: 'rgba(239,68,68,0.04)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 16,
            }}
          >
            <div>
              <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--danger)' }}>Delete device</div>
              <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                Removes this device and returns to the site page.
              </div>
            </div>
            <button
              type="button"
              disabled={saving || deleting}
              onClick={() => {
                if (window.confirm(`Delete ${device.name}?`)) onDelete()
              }}
              style={{
                padding: '7px 12px',
                fontSize: 12,
                fontWeight: 600,
                color: 'var(--danger)',
                background: '#fff',
                border: '1px solid rgba(239,68,68,0.35)',
                borderRadius: 'var(--radius-sm)',
                cursor: 'pointer',
                opacity: saving || deleting ? 0.5 : 1,
              }}
            >
              {deleting ? 'Deleting…' : 'Delete'}
            </button>
          </div>
        </div>

        <div
          style={{
            padding: '14px 22px 18px',
            borderTop: '1px solid var(--border)',
            display: 'flex',
            justifyContent: 'flex-end',
            gap: 10,
          }}
        >
          <button type="button" onClick={onClose} disabled={saving || deleting} style={btnSecondary}>
            Cancel
          </button>
          <button
            type="button"
            disabled={!canSave}
            onClick={() =>
              onSave({
                name: name.trim(),
                description: description.trim() || null,
                location: location.trim() || null,
                rated_current: parsedRatedCurrent,
                poll_interval_seconds: parsedPollInterval,
                plc_connection_id: plcConnectionId || null,
                is_active: isActive,
              })
            }
            style={{ ...btnPrimary, opacity: canSave ? 1 : 0.5 }}
          >
            {saving ? 'Saving…' : 'Save changes'}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}

export const DeviceDetail: React.FC = () => {
  const { deviceId } = useParams<{ deviceId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<Tab>('live')
  const [selectedParam, setSelectedParam] = useState<string | null>(null)
  const [liveTimeWindow, setLiveTimeWindow] = useState(5)
  const defaultRange = useMemo(() => defaultHistoryRange(), [])
  const [historyFrom, setHistoryFrom] = useState(defaultRange.from)
  const [historyTo, setHistoryTo] = useState(defaultRange.to)
  const [showSettingsModal, setShowSettingsModal] = useState(false)

  const historyRange = useMemo(() => {
    const start = fromDatetimeLocalValue(historyFrom)
    const end = fromDatetimeLocalValue(historyTo)
    return {
      start,
      end,
      startMs: start.getTime(),
      endMs: end.getTime(),
      valid: !Number.isNaN(start.getTime()) && !Number.isNaN(end.getTime()) && start < end,
    }
  }, [historyFrom, historyTo])

  const { data: device, isLoading } = useQuery({
    queryKey: ['device', deviceId],
    queryFn: () => devicesApi.get(deviceId!),
    enabled: !!deviceId,
  })

  const { data: site } = useQuery({
    queryKey: ['site', device?.site_id],
    queryFn: () => sitesApi.get(device!.site_id),
    enabled: !!device?.site_id,
  })

  const { data: liveReadings = [], isFetching: liveReadingsFetching } = useQuery({
    queryKey: ['readings', deviceId, liveTimeWindow],
    queryFn: () => readingsApi.get(deviceId!, liveTimeWindow),
    enabled: !!deviceId && tab === 'live',
    refetchInterval: 30_000,
  })

  const { data: historyReadings = [], isFetching: historyReadingsFetching } = useQuery({
    queryKey: ['readings', deviceId, 'range', historyFrom, historyTo],
    queryFn: () => readingsApi.getRange(deviceId!, historyRange.start, historyRange.end),
    enabled: !!deviceId && tab === 'history' && historyRange.valid,
  })

  const readings = tab === 'live' ? liveReadings : historyReadings
  const readingsFetching = tab === 'live' ? liveReadingsFetching : historyReadingsFetching

  const siteIdForWs = device?.site_id ?? null
  useSiteWebSocket(siteIdForWs)

  const deviceLive = useAppStore(
    (s) => (deviceId ? s.liveReadings[deviceId] : undefined) ?? EMPTY_DEVICE_LIVE,
  )

  const pushConfigMutation = useMutation({
    mutationFn: () => devicesApi.pushConfig(deviceId!),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['device', deviceId] }),
  })

  const updateDeviceMutation = useMutation({
    mutationFn: (payload: DeviceUpdatePayload) => devicesApi.update(deviceId!, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['device', deviceId] })
      queryClient.invalidateQueries({ queryKey: ['devices', device?.site_id] })
      setShowSettingsModal(false)
    },
  })

  const deleteDeviceMutation = useMutation({
    mutationFn: () => devicesApi.delete(deviceId!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['devices', device?.site_id] })
      navigate(`/sites/${device?.site_id}`)
    },
  })

  const readingMap = useMemo(
    () => Object.fromEntries(readings.map((r) => [r.parameter_id, r])),
    [readings],
  )

  const timeSeriesParams = useMemo(
    () =>
      (device?.parameters ?? []).filter(isTimeSeriesParam),
    [device?.parameters],
  )

  const timeSeriesParamIds = useMemo(
    () => new Set(timeSeriesParams.map((p) => p.id)),
    [timeSeriesParams],
  )

  const historySeries = useMemo(
    () => historyReadings.filter((r) => timeSeriesParamIds.has(r.parameter_id)),
    [historyReadings, timeSeriesParamIds],
  )

  const liveTabParams = useMemo(
    () => timeSeriesParams.filter((p) => readingMap[p.id]?.points.length || deviceLive[p.id]),
    [timeSeriesParams, readingMap, deviceLive],
  )

  const effectiveSelectedParam = useMemo(
    () =>
      selectedParam ??
      liveTabParams[0]?.id ??
      readings[0]?.parameter_id ??
      null,
    [selectedParam, liveTabParams, readings],
  )

  const paramForChart = useMemo(
    () =>
      effectiveSelectedParam && device
        ? device.parameters.find((p) => p.id === effectiveSelectedParam)
        : undefined,
    [device, effectiveSelectedParam],
  )

  const historicalForChart = effectiveSelectedParam
    ? readingMap[effectiveSelectedParam]
    : undefined

  const chartReadings = useMemo((): ParameterReadings | undefined => {
    if (!device || !paramForChart || !effectiveSelectedParam) return undefined
    return mergeParameterReadings(
      device.id,
      paramForChart,
      historicalForChart,
    )
  }, [device, paramForChart, effectiveSelectedParam, historicalForChart])

  const { data: plcConnections = [], isFetching: plcConnectionsFetching } = useQuery({
    queryKey: ['plc-connections', device?.site_id],
    queryFn: () => plcConnectionsApi.list(device!.site_id),
    enabled: !!device?.site_id,
  })

  const boundPlcConnection = useMemo(
    () =>
      device?.plc_connection_id
        ? plcConnections.find((conn) => conn.id === device.plc_connection_id) ?? null
        : null,
    [device?.plc_connection_id, plcConnections],
  )

  if (isLoading || !device) {
    return (
      <Layout title="Device">
        <div style={{ textAlign: 'center', padding: 64, color: 'var(--text-muted)' }}>
          Loading…
        </div>
      </Layout>
    )
  }

  const siteId = device.site_id
  const activeParams = device.parameters.filter((p) => p.is_active && !p.is_derived && !p.is_static)

  const tabStyle = (t: Tab): React.CSSProperties => ({
    padding: '8px 16px',
    fontSize: 13,
    fontWeight: tab === t ? 600 : 400,
    color: tab === t ? 'var(--text)' : 'var(--text-muted)',
    borderBottom: tab === t ? '2px solid var(--primary)' : '2px solid transparent',
    cursor: 'pointer',
    background: 'none',
    fontFamily: 'var(--font-body)',
    transition: 'color 0.15s',
  })

  return (
    <Layout
      title={device.name}
      breadcrumb={[
        { label: 'Sites', to: '/sites' },
        ...(site ? [{ label: site.name, to: `/sites/${site.id}` }] : []),
      ]}
    >
      {/* Device header card */}
      <div
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius)',
          padding: '20px 24px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 24,
        }}
        className="fade-up-1"
      >
        <div style={{ flex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 6 }}>
            <h1 style={{ fontSize: 20, fontWeight: 600 }}>{device.name}</h1>
            <StatusPill status={deviceStatus(device.is_active)} />
          </div>
          {device.description && (
            <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 8 }}>
              {device.description}
            </div>
          )}
          <div
            style={{
              display: 'flex',
              gap: 20,
              fontSize: 11,
              color: 'var(--text-light)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            <span>ID: {device.id.slice(0, 8)}…</span>
            <span>Config v{device.config_version}</span>
            <span>Poll every {device.poll_interval_seconds}s</span>
            <span>
              PLC:{' '}
              {boundPlcConnection
                ? `${boundPlcConnection.name} (${PROTOCOL_LABELS[boundPlcConnection.protocol]})`
                : plcConnectionsFetching && device.plc_connection_id
                ? 'Loading…'
                : 'Not assigned'}
            </span>
            <span>{timeSeriesParams.length}/{activeParams.length} params mapped</span>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <HealthRing score={85} size={64} />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <button
              onClick={() => pushConfigMutation.mutate()}
              disabled={pushConfigMutation.isPending}
              style={{
                padding: '7px 14px',
                fontSize: 12,
                fontWeight: 500,
                background: 'var(--primary-dim)',
                color: 'var(--primary)',
                border: '1px solid var(--primary-mid)',
                borderRadius: 'var(--radius-sm)',
                cursor: 'pointer',
                fontFamily: 'var(--font-body)',
              }}
            >
              {pushConfigMutation.isPending ? 'Pushing…' : '↑ Push Config'}
            </button>
            <button
              onClick={() => setShowSettingsModal(true)}
              style={{
                padding: '7px 14px',
                fontSize: 12,
                fontWeight: 500,
                background: 'var(--surface2)',
                color: 'var(--text-muted)',
                border: '1px solid var(--border)',
                borderRadius: 'var(--radius-sm)',
                cursor: 'pointer',
                fontFamily: 'var(--font-body)',
              }}
            >
              Settings
            </button>
          </div>
        </div>
      </div>

      {showSettingsModal && (
        <DeviceSettingsModal
          device={device}
          plcConnections={plcConnections}
          saving={updateDeviceMutation.isPending}
          deleting={deleteDeviceMutation.isPending}
          onClose={() => setShowSettingsModal(false)}
          onSave={(payload) => updateDeviceMutation.mutate(payload)}
          onDelete={() => deleteDeviceMutation.mutate()}
        />
      )}

      {/* Tabs */}
      <div
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius)',
          overflow: 'hidden',
        }}
        className="fade-up-2"
      >
        {/* Tab bar */}
        <div
          style={{
            display: 'flex',
            borderBottom: '1px solid var(--border)',
            padding: '0 20px',
          }}
        >
          <button style={tabStyle('live')} onClick={() => setTab('live')}>Live Data</button>
          <button style={tabStyle('parameters')} onClick={() => setTab('parameters')}>Parameters</button>
          <button style={tabStyle('history')} onClick={() => setTab('history')}>History</button>
          <button style={tabStyle('metadata')} onClick={() => setTab('metadata')}>Metadata</button>
        </div>

        {/* Tab content */}
        <div style={{ padding: 24 }}>

          {/* ── LIVE TAB ── */}
          {tab === 'live' && (
            <div style={{ display: 'grid', gridTemplateColumns: '220px 1fr', gap: 20 }}>
              {/* Parameter selector list */}
              <div>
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
                  Parameters
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                  {liveTabParams.map((param) => {
                    const r = readingMap[param.id]
                    const live = deviceLive[param.id]
                    const latestHistorical = r?.points[r.points.length - 1]
                    const displayValue = pickDisplayValue(latestHistorical, live)
                    const isSelected = effectiveSelectedParam === param.id
                    return (
                      <button
                        key={param.id}
                        onClick={() => setSelectedParam(param.id)}
                        style={{
                          padding: '10px 12px',
                          borderRadius: 'var(--radius-sm)',
                          background: isSelected ? 'var(--primary-dim)' : 'var(--surface2)',
                          border: isSelected ? '1px solid var(--primary-mid)' : '1px solid transparent',
                          cursor: 'pointer',
                          textAlign: 'left',
                          fontFamily: 'var(--font-body)',
                          transition: 'all 0.15s',
                        }}
                      >
                        <div
                          style={{
                            fontSize: 10,
                            fontWeight: 600,
                            textTransform: 'uppercase',
                            letterSpacing: '1px',
                            color: 'var(--text-light)',
                          }}
                        >
                          {param.display_name || param.logical_name}
                        </div>
                        {displayValue != null && (
                          <div
                            style={{
                              fontFamily: 'var(--font-mono)',
                              fontSize: 14,
                              fontWeight: 700,
                              color: 'var(--text)',
                              marginTop: 2,
                            }}
                          >
                            {displayValue.toFixed(2)}
                            <span style={{ fontSize: 10, color: 'var(--text-muted)', fontWeight: 400, marginLeft: 3 }}>
                              {param.unit ?? r?.unit ?? live?.unit ?? ''}
                            </span>
                          </div>
                        )}
                      </button>
                    )
                  })}
                  {liveTabParams.length === 0 && (
                    <div style={{ fontSize: 12, color: 'var(--text-muted)', padding: '8px 0' }}>
                      No readings yet. Make sure the edge is connected and parameters are mapped.
                    </div>
                  )}
                </div>
              </div>

              {/* Chart area */}
              <div>
                {chartReadings?.points.length ? (
                  <>
                    <div style={{ marginBottom: 12, display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                      <div style={{ fontSize: 14, fontWeight: 600 }}>
                        {paramForChart?.display_name ?? chartReadings.logical_name}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        {LIVE_TIME_WINDOW_OPTIONS.map((o) => (
                          <button
                            key={o.minutes}
                            type="button"
                            onClick={() => setLiveTimeWindow(o.minutes)}
                            style={{
                              padding: '5px 10px',
                              fontSize: 11,
                              fontWeight: liveTimeWindow === o.minutes ? 600 : 400,
                              background: liveTimeWindow === o.minutes ? 'var(--primary-dim)' : 'var(--surface2)',
                              color: liveTimeWindow === o.minutes ? 'var(--primary)' : 'var(--text-muted)',
                              border:
                                liveTimeWindow === o.minutes
                                  ? '1px solid var(--primary-mid)'
                                  : '1px solid var(--border)',
                              borderRadius: 'var(--radius-sm)',
                              cursor: 'pointer',
                              fontFamily: 'var(--font-body)',
                            }}
                          >
                            {o.label}
                          </button>
                        ))}
                        {readingsFetching && (
                          <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>Loading…</span>
                        )}
                      </div>
                    </div>
                    <LiveChart
                      key={`${effectiveSelectedParam}-${liveTimeWindow}`}
                      deviceId={device.id}
                      siteId={siteId}
                      parameterReadings={chartReadings}
                      timeWindowMinutes={liveTimeWindow}
                      warnHigh={paramForChart?.alert_max}
                      warnLow={paramForChart?.alert_min}
                      height={240}
                      enableLiveUpdates
                    />
                  </>
                ) : (
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      height: 200,
                      color: 'var(--text-muted)',
                      fontSize: 13,
                    }}
                  >
                    Select a parameter to view its chart
                  </div>
                )}
              </div>
            </div>
          )}

          {/* ── PARAMETERS TAB ── */}
          {tab === 'parameters' && (
            <DeviceParametersTab
              device={device}
            />
          )}

          {/* ── HISTORY TAB ── */}
          {tab === 'history' && (
            <div>
              <div style={{ marginBottom: 16, display: 'flex', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap' }}>
                <DateTimeField label="From" value={historyFrom} onChange={setHistoryFrom} max={historyTo} />
                <DateTimeField label="To" value={historyTo} onChange={setHistoryTo} min={historyFrom} max={toDatetimeLocalValue(new Date())} />
                <button
                  type="button"
                  onClick={() => {
                    const range = defaultHistoryRange()
                    setHistoryFrom(range.from)
                    setHistoryTo(range.to)
                  }}
                  style={{
                    padding: '6px 12px',
                    fontSize: 12,
                    background: 'var(--surface2)',
                    border: '1px solid var(--border)',
                    borderRadius: 'var(--radius-sm)',
                    color: 'var(--text-muted)',
                    cursor: 'pointer',
                    fontFamily: 'var(--font-body)',
                  }}
                >
                  Last 24h
                </button>
                {!historyRange.valid && (
                  <span style={{ fontSize: 12, color: 'var(--danger)' }}>From must be before To</span>
                )}
                {readingsFetching && historyRange.valid && (
                  <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>Loading…</span>
                )}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 28 }}>
                {historySeries.map((r) => {
                  const param = device.parameters.find((p) => p.id === r.parameter_id)
                  return (
                    <div key={r.parameter_id}>
                      <div
                        style={{
                          fontSize: 12,
                          fontWeight: 600,
                          color: 'var(--text-muted)',
                          textTransform: 'uppercase',
                          letterSpacing: '1px',
                          marginBottom: 8,
                        }}
                      >
                        {param?.display_name ?? r.logical_name}
                        {r.unit && (
                          <span style={{ fontWeight: 400, textTransform: 'none', marginLeft: 6 }}>
                            ({r.unit})
                          </span>
                        )}
                      </div>
                      <LiveChart
                        key={`${r.parameter_id}-${historyFrom}-${historyTo}`}
                        deviceId={device.id}
                        siteId={siteId}
                        parameterReadings={r}
                        rangeStartMs={historyRange.startMs}
                        rangeEndMs={historyRange.endMs}
                        warnHigh={param?.alert_max}
                        warnLow={param?.alert_min}
                        height={160}
                        enableLiveUpdates={false}
                      />
                    </div>
                  )
                })}
                {historyRange.valid && readings.length === 0 && !readingsFetching && (
                  <div style={{ textAlign: 'center', padding: 48, color: 'var(--text-muted)', fontSize: 13 }}>
                    No historical data for the selected range.
                  </div>
                )}
              </div>
            </div>
          )}

          {/* ── METADATA TAB ── */}
          {tab === 'metadata' && (
            <MetadataTab
              device={device}
              onSaved={() => queryClient.invalidateQueries({ queryKey: ['device', deviceId] })}
            />
          )}
        </div>
      </div>
    </Layout>
  )
}
