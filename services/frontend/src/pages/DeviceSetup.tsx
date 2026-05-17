import React, { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Layout } from '../components/Layout'
import { devicesApi } from '../api/devices'
import { deviceTypesApi } from '../api/deviceTypes'
import { plcConnectionsApi } from '../api/plcConnections'
import { sitesApi } from '../api/sites'
import {
  ParameterEditorModal,
  emptyParameterForm,
  formValuesToCreatePayload,
  type ParameterFormValues,
} from '../components/ParameterEditorModal'
import type {
  DeviceType,
  EdgeStatus,
  ConnectionTestResult,
  ParameterTemplate,
  DeviceDetail,
  DeviceParameter,
  PlcConnection,
  PlcProtocol,
  CustomParameterPayload,
} from '../types'

// ── Step definitions ──────────────────────────────────────────────────────────

type Step = 'type' | 'info' | 'plc' | 'tags' | 'done'

const STEPS: { key: Step; label: string }[] = [
  { key: 'type', label: 'Device Type' },
  { key: 'info', label: 'Basic Info' },
  { key: 'plc',  label: 'PLC Connection' },
  { key: 'tags', label: 'Tag Mapping' },
  { key: 'done', label: 'Done' },
]

// ── Shared styles ─────────────────────────────────────────────────────────────

const inputStyle: React.CSSProperties = {
  width: '100%',
  padding: '10px 12px',
  background: 'var(--surface2)',
  border: '1px solid var(--border)',
  borderRadius: 'var(--radius-sm)',
  fontSize: 13,
  color: 'var(--text)',
  fontFamily: 'var(--font-body)',
  outline: 'none',
  boxSizing: 'border-box',
}

const monoInputStyle: React.CSSProperties = {
  ...inputStyle,
  fontFamily: 'var(--font-mono)',
  fontSize: 12,
}

const btnPrimary: React.CSSProperties = {
  padding: '10px 28px',
  background: 'var(--primary)',
  color: '#0a1a14',
  fontWeight: 600,
  fontSize: 13,
  borderRadius: 'var(--radius-sm)',
  cursor: 'pointer',
  border: 'none',
  fontFamily: 'var(--font-body)',
  transition: 'opacity 0.15s',
}

const btnSecondary: React.CSSProperties = {
  padding: '10px 20px',
  background: 'var(--surface2)',
  color: 'var(--text-muted)',
  fontWeight: 500,
  fontSize: 13,
  borderRadius: 'var(--radius-sm)',
  cursor: 'pointer',
  border: '1px solid var(--border)',
  fontFamily: 'var(--font-body)',
}

// ── Edge status badge helpers ─────────────────────────────────────────────────

function edgeStatusColor(status: EdgeStatus | undefined): string {
  if (!status || status.is_stale) return 'var(--warn, #d97706)'
  if (status.status === 'online') return 'var(--primary)'
  return 'var(--danger, #ef4444)'
}

function edgeStatusLabel(status: EdgeStatus | undefined): string {
  if (!status) return 'Checking edge…'
  if (status.is_stale) return 'Edge status unknown (stale)'
  if (status.status === 'online') return 'Edge online'
  return 'Edge offline'
}

function isEdgeOnline(status: EdgeStatus | undefined): boolean {
  return !!status && status.status === 'online' && !status.is_stale
}

// ── Test result badge ─────────────────────────────────────────────────────────

function TestResultBadge({ result }: { result: ConnectionTestResult | undefined }) {
  if (!result) return null

  const colorMap: Record<string, string> = {
    pending: 'var(--text-muted)',
    ok:      'var(--primary)',
    failed:  'var(--danger, #ef4444)',
    timeout: 'var(--warn, #d97706)',
  }
  const labelMap: Record<string, string> = {
    pending: 'Testing…',
    ok:      `OK — ${result.latency_ms != null ? `${result.latency_ms} ms` : 'reachable'}`,
    failed:  result.error ?? 'Unreachable',
    timeout: 'No response from edge (30 s)',
  }

  const color = colorMap[result.status] ?? 'var(--text-muted)'

  return (
    <div style={{ marginTop: 8, fontSize: 11, color, display: 'flex', gap: 6, alignItems: 'center' }}>
      {result.status === 'pending' && (
        <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%',
                       background: color, animation: 'pulse 1s infinite' }} />
      )}
      {result.status === 'ok' && <span>✓</span>}
      {(result.status === 'failed' || result.status === 'timeout') && <span>✗</span>}
      <span>{labelMap[result.status]}</span>
      {result.status === 'ok' && result.icmp_ok && result.tcp_ok && (
        <span style={{ color: 'var(--text-light)', fontFamily: 'var(--font-mono)' }}>
          ping ✓ · port ✓
        </span>
      )}
      {result.status === 'ok' && result.icmp_ok && !result.tcp_ok && (
        <span style={{ color: 'var(--warn, #d97706)', fontFamily: 'var(--font-mono)' }}>
          ping ✓ · port ✗
        </span>
      )}
    </div>
  )
}

// ── Step indicator ────────────────────────────────────────────────────────────

function StepIndicator({ current }: { current: Step }) {
  const currentIdx = STEPS.findIndex((s) => s.key === current)
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 0, marginBottom: 32 }}>
      {STEPS.map((step, i) => {
        const done   = i < currentIdx
        const active = i === currentIdx
        return (
          <React.Fragment key={step.key}>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
              <div
                style={{
                  width: 32,
                  height: 32,
                  borderRadius: '50%',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  background: done ? 'var(--primary)' : active ? 'var(--primary-dim)' : 'var(--surface2)',
                  border: active ? '2px solid var(--primary)' : done ? 'none' : '2px solid var(--border)',
                  fontFamily: 'var(--font-mono)',
                  fontSize: 12,
                  fontWeight: 700,
                  color: done ? '#0a1a14' : active ? 'var(--primary)' : 'var(--text-muted)',
                  transition: 'all 0.2s',
                }}
              >
                {done ? '✓' : i + 1}
              </div>
              <div style={{ fontSize: 10, fontWeight: 600, color: active ? 'var(--text)' : 'var(--text-muted)', textAlign: 'center' }}>
                {step.label}
              </div>
            </div>
            {i < STEPS.length - 1 && (
              <div
                style={{
                  flex: 1,
                  height: 2,
                  background: done ? 'var(--primary)' : 'var(--border)',
                  marginBottom: 18,
                  transition: 'background 0.3s',
                }}
              />
            )}
          </React.Fragment>
        )
      })}
    </div>
  )
}

// ── Protocol badge ────────────────────────────────────────────────────────────

const PROTOCOL_COLORS: Record<PlcProtocol, string> = {
  modbus_tcp:  'var(--primary)',
  ethernet_ip: '#60a5fa',
  opc_ua:      '#a78bfa',
}

const PROTOCOL_LABELS: Record<PlcProtocol, string> = {
  modbus_tcp:  'Modbus TCP',
  ethernet_ip: 'EtherNet/IP',
  opc_ua:      'OPC-UA',
}

const DEFAULT_PORT: Record<PlcProtocol, number> = {
  modbus_tcp:  502,
  ethernet_ip: 44818,
  opc_ua:      4840,
}

function ProtocolBadge({ protocol }: { protocol: PlcProtocol }) {
  return (
    <span
      style={{
        fontSize: 10,
        fontWeight: 700,
        fontFamily: 'var(--font-mono)',
        padding: '2px 8px',
        borderRadius: 10,
        border: `1px solid ${PROTOCOL_COLORS[protocol]}`,
        color: PROTOCOL_COLORS[protocol],
      }}
    >
      {PROTOCOL_LABELS[protocol]}
    </span>
  )
}

// ── Inline "create connection" form ───────────────────────────────────────────

interface NewConnForm {
  name: string
  protocol: PlcProtocol
  host: string
  port: string
  unit_id: string
}

function CreateConnectionForm({
  siteId,
  onCreated,
  onCancel,
}: {
  siteId: string
  onCreated: (conn: PlcConnection) => void
  onCancel: () => void
}) {
  const [form, setForm] = useState<NewConnForm>({
    name: '',
    protocol: 'modbus_tcp',
    host: '',
    port: '502',
    unit_id: '1',
  })

  const mutation = useMutation({
    mutationFn: () =>
      plcConnectionsApi.create({
        site_id:  siteId,
        name:     form.name.trim(),
        protocol: form.protocol,
        host:     form.host.trim(),
        port:     parseInt(form.port) || DEFAULT_PORT[form.protocol],
        unit_id:
          form.protocol === 'modbus_tcp' ? parseInt(form.unit_id) || 1 : 1,
      }),
    onSuccess: onCreated,
  })

  const setField = (k: keyof NewConnForm, v: string) => setForm((f) => ({ ...f, [k]: v }))
  const canSubmit = form.name.trim() && form.host.trim()

  return (
    <div
      style={{
        background: 'var(--surface)',
        border: '1px solid var(--primary)',
        borderRadius: 'var(--radius)',
        padding: '18px 20px',
        display: 'flex',
        flexDirection: 'column',
        gap: 14,
      }}
    >
      <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--primary)' }}>
        New PLC Connection
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div>
          <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
            Connection Name *
          </label>
          <input
            style={inputStyle}
            value={form.name}
            onChange={(e) => setField('name', e.target.value)}
            placeholder="e.g. Main Panel PLC-01"
            autoFocus
          />
        </div>
        <div>
          <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
            Protocol
          </label>
          <select
            style={{ ...inputStyle, cursor: 'pointer' }}
            value={form.protocol}
            onChange={(e) => {
              const p = e.target.value as PlcProtocol
              setField('protocol', p)
              setField('port', String(DEFAULT_PORT[p]))
            }}
          >
            <option value="modbus_tcp">Modbus TCP</option>
            <option value="ethernet_ip">EtherNet/IP</option>
            <option value="opc_ua">OPC-UA</option>
          </select>
        </div>
        <div>
          <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
            PLC Host / IP *
          </label>
          <input
            style={monoInputStyle}
            value={form.host}
            onChange={(e) => setField('host', e.target.value)}
            placeholder="192.168.1.100"
          />
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: form.protocol === 'modbus_tcp' ? '1fr 1fr' : '1fr', gap: 8 }}>
          <div>
            <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
              Port
            </label>
            <input
              style={monoInputStyle}
              value={form.port}
              onChange={(e) => setField('port', e.target.value)}
            />
          </div>
          {form.protocol === 'modbus_tcp' && (
            <div>
              <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
                Unit ID
              </label>
              <input
                style={monoInputStyle}
                value={form.unit_id}
                onChange={(e) => setField('unit_id', e.target.value)}
              />
            </div>
          )}
        </div>
      </div>

      {mutation.isError && (
        <div style={{ fontSize: 12, color: 'var(--danger)' }}>
          Failed to create connection — check the details and try again.
        </div>
      )}

      <div style={{ display: 'flex', gap: 10 }}>
        <button
          disabled={!canSubmit || mutation.isPending}
          onClick={() => mutation.mutate()}
          style={{ ...btnPrimary, opacity: canSubmit ? 1 : 0.5, cursor: canSubmit ? 'pointer' : 'not-allowed' }}
        >
          {mutation.isPending ? 'Creating…' : 'Create Connection'}
        </button>
        <button onClick={onCancel} style={btnSecondary}>
          Cancel
        </button>
      </div>
    </div>
  )
}

// ── Main wizard component ─────────────────────────────────────────────────────

export const DeviceSetup: React.FC = () => {
  const { siteId } = useParams<{ siteId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  // Wizard state
  const [step, setStep] = useState<Step>('type')
  const [selectedType, setSelectedType] = useState<DeviceType | null>(null)
  const [deviceName, setDeviceName] = useState('')
  const [deviceDesc, setDeviceDesc] = useState('')
  const [pollIntervalSeconds, setPollIntervalSeconds] = useState(10)
  const [createdDevice, setCreatedDevice] = useState<DeviceDetail | null>(null)
  const [selectedConnectionId, setSelectedConnectionId] = useState<string | null>(null)
  const [showCreateConn, setShowCreateConn] = useState(false)
  const [tagMap, setTagMap] = useState<Record<string, string>>({})
  const [savingTags, setSavingTags] = useState(false)
  const [pendingParams, setPendingParams] = useState<CustomParameterPayload[]>([])
  const [showAddParam, setShowAddParam] = useState(false)

  // ── Connection test state ─────────────────────────────────────────────────

  // test_id keyed by connection.id
  const [testIds, setTestIds] = useState<Record<string, string>>({})
  // latest polled result keyed by connection.id
  const [testResults, setTestResults] = useState<Record<string, ConnectionTestResult>>({})
  // polling interval ref keyed by connection.id
  const pollRefs = React.useRef<Record<string, ReturnType<typeof setInterval>>>({})

  // ── Queries ───────────────────────────────────────────────────────────────

  const { data: deviceTypes = [] } = useQuery({
    queryKey: ['device-types'],
    queryFn: deviceTypesApi.list,
  })

  const { data: typeParams = [] } = useQuery<ParameterTemplate[]>({
    queryKey: ['device-type-params', selectedType?.id],
    queryFn: () => deviceTypesApi.listParameters(selectedType!.id),
    enabled: !!selectedType,
  })

  const { data: plcConnections = [], refetch: refetchConns } = useQuery<PlcConnection[]>({
    queryKey: ['plc-connections', siteId],
    queryFn: () => plcConnectionsApi.list(siteId!),
    enabled: !!siteId,
  })

  const { data: edgeStatus } = useQuery<EdgeStatus>({
    queryKey: ['edge-status', siteId],
    queryFn: () => sitesApi.getEdgeStatus(siteId!),
    enabled: !!siteId && step === 'plc',
    refetchInterval: 30_000,
  })

  const isCustomType = selectedType?.name === 'custom'
  const templateTypes = deviceTypes.filter((dt) => dt.name !== 'custom')
  const customType = deviceTypes.find((dt) => dt.name === 'custom')

  // ── Mutations ─────────────────────────────────────────────────────────────

  const createDeviceMutation = useMutation({
    mutationFn: () =>
      devicesApi.create({
        site_id:           siteId!,
        device_type_id:    selectedType!.id,
        plc_connection_id: selectedConnectionId,
        name:                    deviceName.trim(),
        description:             deviceDesc.trim() || undefined,
        poll_interval_seconds:   pollIntervalSeconds,
      }),
    onSuccess: (device) =>
      devicesApi.get(device.id).then((full) => {
        setCreatedDevice(full)
        const map: Record<string, string> = {}
        full.parameters.forEach((p) => { if (p.plc_tag_path) map[p.id] = p.plc_tag_path })
        setTagMap(map)
        setStep('tags')
      }),
  })

  // ── Helpers ───────────────────────────────────────────────────────────────

  const handleSaveTags = async () => {
    if (!createdDevice) return
    setSavingTags(true)
    try {
      let device = createdDevice
      for (const payload of pendingParams) {
        await devicesApi.addCustomParameter(device.id, payload)
      }
      if (pendingParams.length > 0) {
        device = await devicesApi.get(device.id)
        setCreatedDevice(device)
        const map: Record<string, string> = {}
        device.parameters.forEach((p) => {
          if (p.plc_tag_path) map[p.id] = p.plc_tag_path
        })
        setTagMap((prev) => ({ ...map, ...prev }))
        setPendingParams([])
      }

      await Promise.all(
        device.parameters
          .filter((p) => !p.is_derived && !p.is_static)
          .map((p) => {
            const tag = tagMap[p.id] ?? ''
            if (tag !== (p.plc_tag_path ?? ''))
              return devicesApi.patchParameter(device.id, p.id, { plc_tag_path: tag || null })
            return Promise.resolve(p)
          })
      )
      await devicesApi.pushConfig(device.id)
      queryClient.invalidateQueries({ queryKey: ['devices', siteId] })
      setStep('done')
    } finally {
      setSavingTags(false)
    }
  }

  const handleAddPendingParam = (values: ParameterFormValues) => {
    setPendingParams((prev) => [...prev, formValuesToCreatePayload(values)])
    setShowAddParam(false)
  }

  const handleConnectionCreated = (conn: PlcConnection) => {
    setSelectedConnectionId(conn.id)
    setShowCreateConn(false)
    refetchConns()
    queryClient.invalidateQueries({ queryKey: ['plc-connections', siteId] })
  }

  const handleTriggerTest = async (conn: PlcConnection) => {
    try {
      const { test_id } = await plcConnectionsApi.triggerTest(conn.id)
      setTestIds((prev) => ({ ...prev, [conn.id]: test_id }))
      setTestResults((prev) => ({ ...prev, [conn.id]: { test_id, status: 'pending' } }))

      // Poll every 1 s, stop on result or after 32 s
      const startedAt = Date.now()
      const interval = setInterval(async () => {
        try {
          const result = await plcConnectionsApi.pollTestResult(conn.id, test_id)
          setTestResults((prev) => ({ ...prev, [conn.id]: result }))
          if (result.status !== 'pending' || Date.now() - startedAt > 32_000) {
            if (result.status === 'pending') {
              setTestResults((prev) => ({
                ...prev,
                [conn.id]: { test_id, status: 'timeout' },
              }))
            }
            clearInterval(interval)
            delete pollRefs.current[conn.id]
          }
        } catch {
          clearInterval(interval)
          delete pollRefs.current[conn.id]
        }
      }, 1000)
      pollRefs.current[conn.id] = interval
    } catch (err: any) {
      const msg = err?.response?.data?.detail ?? 'Failed to start test'
      setTestResults((prev) => ({
        ...prev,
        [conn.id]: { test_id: '', status: 'failed', error: msg },
      }))
    }
  }

  // Clean up polling intervals on unmount
  React.useEffect(() => {
    return () => {
      Object.values(pollRefs.current).forEach(clearInterval)
    }
  }, [])

  const tierColor = (tier: string) => {
    if (tier === 'fixed') return 'var(--primary)'
    if (tier === 'recommended') return 'var(--warn)'
    return 'var(--text-light)'
  }

  const mappedCount = Object.values(tagMap).filter(Boolean).length

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <Layout title="Add Device" breadcrumb="Setup">
      <div style={{ maxWidth: 720, width: '100%' }}>
        <StepIndicator current={step} />

        {/* ── STEP 1: Device Type ─────────────────────────────────────────── */}
        {step === 'type' && (
          <div className="fade-up-1">
            <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 6 }}>What type of device?</div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 20 }}>
              Pick a template to seed standard parameters, or start blank and define your own.
            </div>
            {customType && (
              <button
                type="button"
                onClick={() => setSelectedType(customType)}
                style={{
                  width: '100%',
                  marginBottom: 16,
                  background: selectedType?.id === customType.id ? 'var(--primary-dim)' : 'var(--surface)',
                  border: selectedType?.id === customType.id ? '2px solid var(--primary)' : '1px dashed var(--border)',
                  borderRadius: 'var(--radius)',
                  padding: '14px 18px',
                  cursor: 'pointer',
                  textAlign: 'left',
                  fontFamily: 'var(--font-body)',
                }}
              >
                <div style={{ fontSize: 14, fontWeight: 600 }}>Custom device</div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>
                  No preset parameters — add time-series and static values yourself.
                </div>
              </button>
            )}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 12 }}>
              {templateTypes.map((dt) => (
                <button
                  key={dt.id}
                  onClick={() => setSelectedType(dt)}
                  style={{
                    background: 'var(--surface)',
                    border: selectedType?.id === dt.id ? '2px solid var(--primary)' : '1px solid var(--border)',
                    borderRadius: 'var(--radius)',
                    padding: '16px 18px',
                    cursor: 'pointer',
                    textAlign: 'left',
                    boxShadow: selectedType?.id === dt.id ? '0 0 0 3px var(--primary-dim)' : 'var(--shadow)',
                    transition: 'all 0.15s',
                    fontFamily: 'var(--font-body)',
                  }}
                >
                  <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--text)' }}>
                    {dt.name.replace(/_/g, ' ')}
                  </div>
                  {dt.description && (
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>
                      {dt.description}
                    </div>
                  )}
                </button>
              ))}
            </div>

            {selectedType && !isCustomType && typeParams.length > 0 && (
              <div
                style={{
                  marginTop: 20,
                  background: 'var(--surface)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius)',
                  padding: '14px 18px',
                  animation: 'fadeUp 0.2s ease',
                }}
              >
                <div style={{ fontSize: 11, fontWeight: 600, textTransform: 'uppercase', letterSpacing: '1.5px', color: 'var(--text-light)', marginBottom: 10 }}>
                  Parameters to be seeded ({typeParams.length})
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {typeParams.map((p) => (
                    <span key={p.id} style={{ fontSize: 11, padding: '3px 10px', borderRadius: 12, border: `1px solid ${tierColor(p.tier)}`, color: tierColor(p.tier), fontFamily: 'var(--font-mono)', background: 'transparent' }}>
                      {p.logical_name}
                    </span>
                  ))}
                </div>
                <div style={{ marginTop: 8, display: 'flex', gap: 16, fontSize: 11, color: 'var(--text-muted)' }}>
                  <span style={{ color: 'var(--primary)' }}>● Fixed</span>
                  <span style={{ color: 'var(--warn)' }}>● Recommended</span>
                  <span style={{ color: 'var(--text-light)' }}>● Derived</span>
                </div>
              </div>
            )}

            <div style={{ marginTop: 24 }}>
              <button
                disabled={!selectedType}
                onClick={() => setStep('info')}
                style={{ ...btnPrimary, opacity: selectedType ? 1 : 0.5, cursor: selectedType ? 'pointer' : 'not-allowed' }}
              >
                Next →
              </button>
            </div>
          </div>
        )}

        {/* ── STEP 2: Basic Info ──────────────────────────────────────────── */}
        {step === 'info' && (
          <div className="fade-up-1">
            <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 6 }}>Device Info</div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 24 }}>
              Give this {isCustomType ? 'custom device' : selectedType?.name.replace(/_/g, ' ')} a name.
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              <div>
                <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>Device Name *</label>
                <input style={inputStyle} value={deviceName} onChange={(e) => setDeviceName(e.target.value)} placeholder="e.g. Pump Motor #1" autoFocus />
              </div>
              <div>
                <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>Description</label>
                <input style={inputStyle} value={deviceDesc} onChange={(e) => setDeviceDesc(e.target.value)} placeholder="e.g. Cooling water pump — Line A" />
              </div>
              <div>
                <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
                  Poll interval (seconds)
                </label>
                <input
                  type="number"
                  min={1}
                  max={3600}
                  style={{ ...inputStyle, maxWidth: 140 }}
                  value={pollIntervalSeconds}
                  onChange={(e) => {
                    const n = parseInt(e.target.value, 10)
                    if (!Number.isNaN(n)) setPollIntervalSeconds(Math.min(3600, Math.max(1, n)))
                  }}
                />
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>
                  How often the edge reads PLC tags for this device (1–3600 s). Default is 10.
                </div>
              </div>
            </div>
            <div style={{ marginTop: 24, display: 'flex', gap: 10 }}>
              <button onClick={() => setStep('type')} style={btnSecondary}>← Back</button>
              <button
                disabled={!deviceName.trim()}
                onClick={() => setStep('plc')}
                style={{ ...btnPrimary, opacity: deviceName.trim() ? 1 : 0.5, cursor: deviceName.trim() ? 'pointer' : 'not-allowed' }}
              >
                Next →
              </button>
            </div>
          </div>
        )}

        {/* ── STEP 3: PLC Connection ──────────────────────────────────────── */}
        {step === 'plc' && (
          <div className="fade-up-1">
            {/* Edge status badge */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                marginBottom: 16,
                padding: '8px 14px',
                background: 'var(--surface)',
                border: `1px solid ${edgeStatusColor(edgeStatus)}`,
                borderRadius: 'var(--radius-sm)',
                fontSize: 12,
              }}
            >
              <div
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: '50%',
                  background: edgeStatusColor(edgeStatus),
                  flexShrink: 0,
                }}
              />
              <span style={{ color: edgeStatusColor(edgeStatus), fontWeight: 500 }}>
                {edgeStatusLabel(edgeStatus)}
              </span>
              {edgeStatus?.applied_config_version && (
                <span style={{ color: 'var(--text-light)', marginLeft: 'auto', fontFamily: 'var(--font-mono)', fontSize: 11 }}>
                  config v{edgeStatus.applied_config_version}
                </span>
              )}
            </div>

            <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 6 }}>PLC Connection</div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 20 }}>
              Select the PLC that this device communicates with.
            </div>

            {/* Existing connection cards */}
            {plcConnections.length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 16 }}>
                {plcConnections.map((conn) => {
                  const selected = selectedConnectionId === conn.id
                  return (
                    <div
                      key={conn.id}
                      onClick={() => setSelectedConnectionId(selected ? null : conn.id)}
                      style={{
                        background: 'var(--surface)',
                        border: selected ? '2px solid var(--primary)' : '1px solid var(--border)',
                        borderRadius: 'var(--radius)',
                        padding: '14px 18px',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        boxShadow: selected ? '0 0 0 3px var(--primary-dim)' : 'var(--shadow)',
                        transition: 'all 0.15s',
                      }}
                    >
                      <div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 4 }}>
                          <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--text)' }}>{conn.name}</span>
                          <ProtocolBadge protocol={conn.protocol} />
                        </div>
                        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 12, color: 'var(--text-muted)' }}>
                          {conn.host}:{conn.port}
                          {conn.protocol === 'modbus_tcp' && (
                            <span style={{ marginLeft: 12, color: 'var(--text-light)' }}>Unit {conn.unit_id}</span>
                          )}
                        </div>
                        <div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 10 }}>
                          <button
                            disabled={!isEdgeOnline(edgeStatus) || testResults[conn.id]?.status === 'pending'}
                            onClick={(e) => { e.stopPropagation(); handleTriggerTest(conn) }}
                            style={{
                              padding: '4px 12px',
                              fontSize: 11,
                              background: 'var(--surface2)',
                              border: '1px solid var(--border)',
                              borderRadius: 'var(--radius-sm)',
                              cursor: (!isEdgeOnline(edgeStatus) || testResults[conn.id]?.status === 'pending')
                                ? 'not-allowed'
                                : 'pointer',
                              opacity: isEdgeOnline(edgeStatus) ? 1 : 0.4,
                              fontFamily: 'var(--font-body)',
                              color: 'var(--text-muted)',
                            }}
                          >
                            {testResults[conn.id]?.status === 'pending' ? 'Testing…' : 'Test Connection'}
                          </button>
                          <TestResultBadge result={testResults[conn.id]} />
                        </div>
                      </div>
                      {selected && (
                        <div
                          style={{
                            width: 22,
                            height: 22,
                            borderRadius: '50%',
                            background: 'var(--primary)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontSize: 13,
                            color: '#0a1a14',
                            fontWeight: 700,
                            flexShrink: 0,
                          }}
                        >
                          ✓
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}

            {/* Create new form */}
            {showCreateConn ? (
              <CreateConnectionForm
                siteId={siteId!}
                onCreated={handleConnectionCreated}
                onCancel={() => setShowCreateConn(false)}
              />
            ) : (
              <button
                onClick={() => setShowCreateConn(true)}
                style={{
                  width: '100%',
                  padding: '14px',
                  background: 'transparent',
                  border: '2px dashed var(--border)',
                  borderRadius: 'var(--radius)',
                  cursor: 'pointer',
                  fontSize: 13,
                  color: 'var(--text-muted)',
                  fontFamily: 'var(--font-body)',
                  transition: 'border-color 0.15s, color 0.15s',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--primary)'; e.currentTarget.style.color = 'var(--primary)' }}
                onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.color = 'var(--text-muted)' }}
              >
                + Create New PLC Connection
              </button>
            )}

            {createDeviceMutation.isError && (
              <div style={{ marginTop: 12, fontSize: 12, color: 'var(--danger)' }}>
                Failed to create device — please try again.
              </div>
            )}

            <div style={{ marginTop: 24, display: 'flex', gap: 10 }}>
              <button onClick={() => setStep('info')} style={btnSecondary}>← Back</button>
              <button
                disabled={createDeviceMutation.isPending}
                onClick={() => createDeviceMutation.mutate()}
                style={{ ...btnPrimary, opacity: createDeviceMutation.isPending ? 0.7 : 1 }}
              >
                {createDeviceMutation.isPending
                  ? 'Creating…'
                  : selectedConnectionId
                  ? 'Create Device & Continue →'
                  : 'Skip & Create Device →'}
              </button>
            </div>

            {!selectedConnectionId && (
              <div style={{ marginTop: 10, fontSize: 11, color: 'var(--text-light)' }}>
                You can assign a PLC connection later from the device settings.
              </div>
            )}
          </div>
        )}

        {/* ── STEP 4: Tag Mapping ─────────────────────────────────────────── */}
        {step === 'tags' && createdDevice && (() => {
          // Resolve the PLC connection that was linked to this device
          const linkedConn = plcConnections.find((c) => c.id === selectedConnectionId) ?? null

          // Protocol-specific tag format hints and per-row placeholder generators
          const tagFormatHint: Record<PlcProtocol, { label: string; example: string; placeholder: (i: number, name: string) => string }> = {
            modbus_tcp: {
              label:       'TYPE:ADDRESS:DATATYPE',
              example:     'HR:1000:FLOAT32',
              placeholder: (i) => `HR:${1000 + i * 2}:FLOAT32`,
            },
            ethernet_ip: {
              label:       'Tag Name (CIP path)',
              example:     'Motor.Speed',
              placeholder: (_i, name) => name.replace(/\s+/g, '_'),
            },
            opc_ua: {
              label:       'Node ID',
              example:     'ns=2;s=PLC/Motor/Speed',
              placeholder: (_i, name) => `ns=2;s=Device/${name.replace(/\s+/g, '_')}`,
            },
          }

          const fmt = linkedConn ? tagFormatHint[linkedConn.protocol as PlcProtocol] : tagFormatHint.modbus_tcp

          return (
          <div className="fade-up-1">
            <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 6 }}>Map PLC Tags</div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 16 }}>
              Enter the tag address for each parameter on the PLC.{' '}
              Format:{' '}
              <code style={{ fontFamily: 'var(--font-mono)', background: 'var(--surface2)', padding: '1px 6px', borderRadius: 4 }}>
                {fmt.label}
              </code>
              {' '}e.g.{' '}
              <code style={{ fontFamily: 'var(--font-mono)', background: 'var(--surface2)', padding: '1px 6px', borderRadius: 4 }}>
                {fmt.example}
              </code>
            </div>

            {/* PLC context banner */}
            {linkedConn ? (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 12,
                  background: 'var(--surface)',
                  border: '1px solid var(--primary)',
                  borderRadius: 'var(--radius-sm)',
                  padding: '10px 16px',
                  marginBottom: 20,
                }}
              >
                <div
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: '50%',
                    background: 'var(--primary)',
                    flexShrink: 0,
                  }}
                />
                <div style={{ flex: 1 }}>
                  <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text)' }}>
                    {linkedConn.name}
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 2 }}>
                    <ProtocolBadge protocol={linkedConn.protocol as PlcProtocol} />
                    <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text-muted)' }}>
                      {linkedConn.host}:{linkedConn.port}
                    </span>
                    {linkedConn.protocol === 'modbus_tcp' && (
                      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text-light)' }}>
                        Unit {linkedConn.unit_id}
                      </span>
                    )}
                  </div>
                </div>
                <div style={{ fontSize: 11, color: 'var(--text-light)' }}>
                  Tags below address this PLC
                </div>
              </div>
            ) : (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  background: 'rgba(245,158,11,0.06)',
                  border: '1px solid rgba(245,158,11,0.3)',
                  borderRadius: 'var(--radius-sm)',
                  padding: '10px 16px',
                  marginBottom: 20,
                  fontSize: 12,
                  color: 'var(--warn, #d97706)',
                }}
              >
                <span>⚠</span>
                <span>No PLC connection linked — tag paths will be saved but the edge won't poll until a PLC is assigned.</span>
              </div>
            )}

            {(isCustomType || createdDevice.parameters.filter((p) => !p.is_derived && !p.is_static).length === 0) && (
              <div style={{ marginBottom: 16, padding: '12px 14px', background: 'var(--surface2)', borderRadius: 'var(--radius-sm)', fontSize: 12, color: 'var(--text-muted)' }}>
                {isCustomType
                  ? 'Add parameters below, then map PLC tags for time-series readings.'
                  : 'No template parameters to map — add custom parameters first.'}
              </div>
            )}

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)' }}>Parameters</span>
              <button
                type="button"
                onClick={() => setShowAddParam(true)}
                style={{ ...btnSecondary, padding: '6px 12px', fontSize: 11 }}
              >
                + Add parameter
              </button>
            </div>

            {pendingParams.length > 0 && (
              <div style={{ marginBottom: 12, fontSize: 12, color: 'var(--text-muted)' }}>
                {pendingParams.length} parameter(s) will be created on save:{' '}
                {pendingParams.map((p) => p.logical_name).join(', ')}
              </div>
            )}

            <div style={{ display: 'flex', flexDirection: 'column', gap: 0 }}>
              {createdDevice.parameters
                .filter((p) => p.is_active && !p.is_derived && !p.is_static)
                .map((param: DeviceParameter, i: number) => (
                  <div
                    key={param.id}
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '1fr 1.4fr',
                      gap: 12,
                      padding: '10px 0',
                      borderBottom: '1px solid var(--border)',
                      alignItems: 'center',
                      animation: `fadeUp 0.2s ease ${i * 0.03}s both`,
                    }}
                  >
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 500 }}>{param.display_name}</div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 2 }}>
                        <span
                          style={{
                            fontSize: 9,
                            fontWeight: 700,
                            textTransform: 'uppercase',
                            letterSpacing: '0.5px',
                            padding: '2px 6px',
                            borderRadius: 10,
                            background:
                              param.tier === 'fixed' ? 'rgba(60,232,189,0.12)' :
                              param.tier === 'recommended' ? 'rgba(245,158,11,0.10)' :
                              'rgba(176,181,195,0.2)',
                            color:
                              param.tier === 'fixed' ? '#0fa87a' :
                              param.tier === 'recommended' ? '#b45309' :
                              'var(--text-muted)',
                            fontFamily: 'var(--font-mono)',
                          }}
                        >
                          {param.tier}
                        </span>
                        {param.unit && (
                          <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>({param.unit})</span>
                        )}
                      </div>
                    </div>
                    <input
                      style={{
                        ...monoInputStyle,
                        borderColor: param.tier === 'fixed' && !tagMap[param.id] ? 'rgba(239,68,68,0.4)' : 'var(--border)',
                      }}
                      value={tagMap[param.id] ?? ''}
                      onChange={(e) => setTagMap((prev) => ({ ...prev, [param.id]: e.target.value }))}
                      placeholder={fmt.placeholder(i, param.display_name)}
                    />
                  </div>
                ))}
            </div>

            <div style={{ marginTop: 16, padding: '10px 14px', background: 'var(--surface2)', borderRadius: 'var(--radius-sm)', fontSize: 12, color: 'var(--text-muted)' }}>
              {mappedCount} / {createdDevice.parameters.filter((p) => !p.is_derived).length} parameters mapped.
              Fixed parameters should be mapped for the device to report data.
            </div>

            <div style={{ marginTop: 20, display: 'flex', gap: 10 }}>
              <button
                disabled={savingTags}
                onClick={handleSaveTags}
                style={{ ...btnPrimary, opacity: savingTags ? 0.7 : 1 }}
              >
                {savingTags ? 'Saving & Pushing Config…' : 'Save & Push Config →'}
              </button>
              <button onClick={() => setStep('done')} style={btnSecondary}>
                Skip for now
              </button>
            </div>
          </div>
          )
        })()}

        {/* ── STEP 5: Done ────────────────────────────────────────────────── */}
        {step === 'done' && createdDevice && (
          <div className="fade-up-1" style={{ textAlign: 'center', padding: '32px 0' }}>
            <div
              style={{
                width: 64,
                height: 64,
                borderRadius: '50%',
                background: 'var(--primary-dim)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                margin: '0 auto 20px',
                fontSize: 28,
              }}
            >
              ✓
            </div>
            <div style={{ fontSize: 22, fontWeight: 600, marginBottom: 8 }}>
              {createdDevice.name} is ready
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 28 }}>
              Config has been pushed to the edge. The device will appear live once the edge connects.
            </div>
            <div style={{ display: 'flex', gap: 12, justifyContent: 'center' }}>
              <button onClick={() => navigate(`/devices/${createdDevice.id}`)} style={btnPrimary}>
                View Device →
              </button>
              <button
                onClick={() => {
                  // Clear any active polling intervals
                  Object.values(pollRefs.current).forEach(clearInterval)
                  pollRefs.current = {}
                  setTestResults({})
                  setTestIds({})
                  setStep('type')
                  setSelectedType(null)
                  setDeviceName('')
                  setDeviceDesc('')
                  setCreatedDevice(null)
                  setSelectedConnectionId(null)
                  setTagMap({})
                  setPendingParams([])
                  setShowCreateConn(false)
                }}
                style={btnSecondary}
              >
                Add Another
              </button>
            </div>
          </div>
        )}
      </div>

        {showAddParam && (
          <ParameterEditorModal
            title="Add parameter"
            initial={emptyParameterForm()}
            onClose={() => setShowAddParam(false)}
            onSubmit={handleAddPendingParam}
          />
        )}
    </Layout>
  )
}
