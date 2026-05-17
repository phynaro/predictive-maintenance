import React, { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Layout } from '../components/Layout'
import { DeviceCard } from '../components/DeviceCard'
import { SummaryCard } from '../components/SummaryCard'
import { sitesApi } from '../api/sites'
import { devicesApi } from '../api/devices'
import { deviceTypesApi } from '../api/deviceTypes'
import { plcConnectionsApi } from '../api/plcConnections'
import { useAppStore } from '../store/app'
import { useSiteWebSocket } from '../hooks/useWebSocket'
import type { PlcConnection, PlcProtocol, PlcConnectionCreatePayload, EdgeStatus } from '../types'

// ── Shared styles ─────────────────────────────────────────────────────────────

const inputStyle: React.CSSProperties = {
  width: '100%',
  padding: '8px 10px',
  background: 'var(--surface2)',
  border: '1px solid var(--border)',
  borderRadius: 'var(--radius-sm)',
  fontSize: 12,
  color: 'var(--text)',
  fontFamily: 'var(--font-body)',
  outline: 'none',
  boxSizing: 'border-box',
}

const monoInput: React.CSSProperties = { ...inputStyle, fontFamily: 'var(--font-mono)' }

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

// ── PLC row component ─────────────────────────────────────────────────────────

interface PlcRowProps {
  conn: PlcConnection
  isConnected?: boolean
  onUpdated: () => void
  onDeleted: () => void
}

function PlcRow({ conn, isConnected, onUpdated, onDeleted }: PlcRowProps) {
  const [editing, setEditing] = useState(false)
  const [name, setName]       = useState(conn.name)
  const [host, setHost]       = useState(conn.host)
  const [port, setPort]       = useState(String(conn.port))
  const [unitId, setUnitId]   = useState(String(conn.unit_id))

  const updateMutation = useMutation({
    mutationFn: () =>
      plcConnectionsApi.update(conn.id, {
        name: name.trim(),
        host: host.trim(),
        port: parseInt(port) || conn.port,
        ...(conn.protocol === 'modbus_tcp'
          ? { unit_id: parseInt(unitId) || conn.unit_id }
          : {}),
      }),
    onSuccess: () => { setEditing(false); onUpdated() },
  })

  const deleteMutation = useMutation({
    mutationFn: () => plcConnectionsApi.delete(conn.id),
    onSuccess: onDeleted,
  })

  const confirmDelete = () => {
    if (window.confirm(`Delete "${conn.name}"? Devices will be unassigned.`))
      deleteMutation.mutate()
  }

  if (editing) {
    return (
      <div
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--primary)',
          borderRadius: 'var(--radius-sm)',
          padding: '14px 16px',
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
        }}
      >
        <div
          style={{
            display: 'grid',
            gridTemplateColumns:
              conn.protocol === 'modbus_tcp' ? '2fr 2fr 1fr 1fr' : '2fr 2fr 1fr',
            gap: 10,
          }}
        >
          <div>
            <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Name</div>
            <input style={inputStyle} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Host</div>
            <input style={monoInput} value={host} onChange={(e) => setHost(e.target.value)} />
          </div>
          <div>
            <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Port</div>
            <input style={monoInput} value={port} onChange={(e) => setPort(e.target.value)} />
          </div>
          {conn.protocol === 'modbus_tcp' && (
            <div>
              <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Unit ID</div>
              <input style={monoInput} value={unitId} onChange={(e) => setUnitId(e.target.value)} />
            </div>
          )}
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            disabled={updateMutation.isPending}
            onClick={() => updateMutation.mutate()}
            style={{
              padding: '6px 16px',
              background: 'var(--primary)',
              color: '#0a1a14',
              fontSize: 12,
              fontWeight: 600,
              border: 'none',
              borderRadius: 'var(--radius-sm)',
              cursor: 'pointer',
              fontFamily: 'var(--font-body)',
            }}
          >
            {updateMutation.isPending ? 'Saving…' : 'Save'}
          </button>
          <button
            onClick={() => { setEditing(false); setName(conn.name); setHost(conn.host); setPort(String(conn.port)); setUnitId(String(conn.unit_id)) }}
            style={{
              padding: '6px 14px',
              background: 'var(--surface2)',
              color: 'var(--text-muted)',
              fontSize: 12,
              border: '1px solid var(--border)',
              borderRadius: 'var(--radius-sm)',
              cursor: 'pointer',
              fontFamily: 'var(--font-body)',
            }}
          >
            Cancel
          </button>
          {updateMutation.isError && (
            <span style={{ fontSize: 11, color: 'var(--danger)', alignSelf: 'center' }}>Save failed</span>
          )}
        </div>
      </div>
    )
  }

  return (
    <div
      style={{
        background: 'var(--surface)',
        border: '1px solid var(--border)',
        borderRadius: 'var(--radius-sm)',
        padding: '12px 16px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
      }}
    >
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 2 }}>
          {isConnected !== undefined && (
            <span
              title={isConnected ? 'Connected' : 'Disconnected'}
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                flexShrink: 0,
                background: isConnected ? 'var(--primary)' : 'var(--danger)',
                boxShadow: isConnected ? '0 0 4px var(--primary)' : undefined,
              }}
            />
          )}
          <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)' }}>{conn.name}</span>
          <span
            style={{
              fontSize: 10,
              fontWeight: 700,
              fontFamily: 'var(--font-mono)',
              padding: '1px 7px',
              borderRadius: 10,
              border: `1px solid ${PROTOCOL_COLORS[conn.protocol]}`,
              color: PROTOCOL_COLORS[conn.protocol],
            }}
          >
            {PROTOCOL_LABELS[conn.protocol]}
          </span>
        </div>
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text-muted)' }}>
          {conn.host}:{conn.port}
          {conn.protocol === 'modbus_tcp' && (
            <span style={{ marginLeft: 10, color: 'var(--text-light)' }}>Unit {conn.unit_id}</span>
          )}
        </div>
      </div>
      <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
        <button
          onClick={() => setEditing(true)}
          style={{
            padding: '5px 12px',
            background: 'var(--surface2)',
            border: '1px solid var(--border)',
            borderRadius: 'var(--radius-sm)',
            cursor: 'pointer',
            fontSize: 11,
            color: 'var(--text-muted)',
            fontFamily: 'var(--font-body)',
          }}
        >
          Edit
        </button>
        <button
          disabled={deleteMutation.isPending}
          onClick={confirmDelete}
          style={{
            padding: '5px 12px',
            background: 'transparent',
            border: '1px solid rgba(239,68,68,0.3)',
            borderRadius: 'var(--radius-sm)',
            cursor: 'pointer',
            fontSize: 11,
            color: 'var(--danger)',
            fontFamily: 'var(--font-body)',
          }}
        >
          {deleteMutation.isPending ? '…' : 'Delete'}
        </button>
      </div>
    </div>
  )
}

// ── Inline create form ────────────────────────────────────────────────────────

function AddPlcForm({ siteId, onCreated, onCancel }: { siteId: string; onCreated: () => void; onCancel: () => void }) {
  const [form, setForm] = useState({
    name: '', protocol: 'modbus_tcp' as PlcProtocol, host: '', port: '502', unit_id: '1',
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
      } as PlcConnectionCreatePayload),
    onSuccess: onCreated,
  })

  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }))
  const canSubmit = form.name.trim() && form.host.trim()

  return (
    <div
      style={{
        background: 'var(--surface)',
        border: '1px solid var(--primary)',
        borderRadius: 'var(--radius-sm)',
        padding: '16px',
        display: 'flex',
        flexDirection: 'column',
        gap: 12,
      }}
    >
      <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--primary)' }}>New PLC Connection</div>
      <div
        style={{
          display: 'grid',
          gridTemplateColumns:
            form.protocol === 'modbus_tcp' ? '2fr 1.5fr 1fr 1fr' : '2fr 1.5fr 1fr',
          gap: 10,
        }}
      >
        <div>
          <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Name *</div>
          <input style={inputStyle} value={form.name} onChange={(e) => set('name', e.target.value)} placeholder="Main Panel PLC-01" autoFocus />
        </div>
        <div>
          <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Host / IP *</div>
          <input style={monoInput} value={form.host} onChange={(e) => set('host', e.target.value)} placeholder="192.168.1.100" />
        </div>
        <div>
          <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Port</div>
          <input style={monoInput} value={form.port} onChange={(e) => set('port', e.target.value)} />
        </div>
        {form.protocol === 'modbus_tcp' && (
          <div>
            <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Unit ID</div>
            <input style={monoInput} value={form.unit_id} onChange={(e) => set('unit_id', e.target.value)} />
          </div>
        )}
      </div>
      <div>
        <div style={{ fontSize: 10, color: 'var(--text-light)', marginBottom: 3 }}>Protocol</div>
        <select
          style={{ ...inputStyle, cursor: 'pointer', width: 200 }}
          value={form.protocol}
          onChange={(e) => {
            const p = e.target.value as PlcProtocol
            set('protocol', p)
            set('port', String(DEFAULT_PORT[p]))
          }}
        >
          <option value="modbus_tcp">Modbus TCP</option>
          <option value="ethernet_ip">EtherNet/IP</option>
          <option value="opc_ua">OPC-UA</option>
        </select>
      </div>
      {mutation.isError && <div style={{ fontSize: 11, color: 'var(--danger)' }}>Failed — check details and try again.</div>}
      <div style={{ display: 'flex', gap: 8 }}>
        <button
          disabled={!canSubmit || mutation.isPending}
          onClick={() => mutation.mutate()}
          style={{
            padding: '7px 18px',
            background: canSubmit ? 'var(--primary)' : 'var(--surface2)',
            color: canSubmit ? '#0a1a14' : 'var(--text-muted)',
            fontSize: 12,
            fontWeight: 600,
            border: 'none',
            borderRadius: 'var(--radius-sm)',
            cursor: canSubmit ? 'pointer' : 'not-allowed',
            fontFamily: 'var(--font-body)',
          }}
        >
          {mutation.isPending ? 'Creating…' : 'Add Connection'}
        </button>
        <button onClick={onCancel} style={{ padding: '7px 14px', background: 'var(--surface2)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', cursor: 'pointer', fontSize: 12, color: 'var(--text-muted)', fontFamily: 'var(--font-body)' }}>
          Cancel
        </button>
      </div>
    </div>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────

export const SitePage: React.FC = () => {
  const { siteId } = useParams<{ siteId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const setActiveSiteId = useAppStore((s) => s.setActiveSiteId)

  const [showAddPlc, setShowAddPlc] = useState(false)
  const [plcExpanded, setPlcExpanded] = useState(true)

  useSiteWebSocket(siteId ?? null)
  React.useEffect(() => {
    if (siteId) setActiveSiteId(siteId)
  }, [siteId, setActiveSiteId])

  const { data: site, isLoading: siteLoading } = useQuery({
    queryKey: ['sites', siteId],
    queryFn: () => sitesApi.get(siteId!),
    enabled: !!siteId,
  })

  const { data: devices = [], isLoading: devicesLoading } = useQuery({
    queryKey: ['devices', siteId],
    queryFn: () => devicesApi.list(siteId!),
    enabled: !!siteId,
    refetchInterval: 30_000,
  })

  const { data: deviceTypes = [] } = useQuery({
    queryKey: ['device-types'],
    queryFn: deviceTypesApi.list,
  })

  const { data: plcConnections = [] } = useQuery<PlcConnection[]>({
    queryKey: ['plc-connections', siteId],
    queryFn: () => plcConnectionsApi.list(siteId!),
    enabled: !!siteId,
  })

  const { data: edgeStatus } = useQuery<EdgeStatus>({
    queryKey: ['edge-status', siteId],
    queryFn: () => sitesApi.getEdgeStatus(siteId!),
    enabled: !!siteId,
    refetchInterval: 30_000,
  })

  const invalidateConns = () => {
    queryClient.invalidateQueries({ queryKey: ['plc-connections', siteId] })
  }

  const typeMap = Object.fromEntries(deviceTypes.map((dt) => [dt.id, dt]))
  const activeCount = devices.filter((d) => d.is_active).length

  if (siteLoading || devicesLoading) {
    return (
      <Layout title="Loading…">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: 200, color: 'var(--text-muted)' }}>
          Loading site…
        </div>
      </Layout>
    )
  }

  if (!site) {
    return (
      <Layout title="Site not found">
        <div style={{ color: 'var(--danger)', padding: 32 }}>Site not found.</div>
      </Layout>
    )
  }

  return (
    <Layout title={site.name} breadcrumb="Sites">

      {/* ── Site meta header ─────────────────────────────────────────────── */}
      <div
        style={{
          background: 'var(--surface)',
          borderRadius: 'var(--radius)',
          border: '1px solid var(--border)',
          padding: '16px 20px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
        className="fade-up-1"
      >
        <div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            {site.address ?? 'No location set'}
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-light)', fontFamily: 'var(--font-mono)', marginTop: 4 }}>
            Edge ID: {site.edges?.[0]?.edge_id ?? '—'} · TZ: {site.timezone}
          </div>
        </div>
        <button
          onClick={() => navigate(`/sites/${siteId}/devices/new`)}
          style={{
            padding: '8px 16px',
            background: 'var(--primary)',
            color: '#0a1a14',
            fontWeight: 600,
            fontSize: 13,
            borderRadius: 'var(--radius-sm)',
            cursor: 'pointer',
            border: 'none',
            fontFamily: 'var(--font-body)',
          }}
        >
          + Add Device
        </button>
      </div>

      {/* ── Summary row ──────────────────────────────────────────────────── */}
      <div
        style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 14 }}
        className="fade-up-2"
      >
        <SummaryCard label="Devices" value={devices.length} />
        <SummaryCard label="Active" value={activeCount} accent />
        <SummaryCard label="PLCs" value={plcConnections.length} />
        <SummaryCard label="Alerts" value={0} color="var(--warn)" />
      </div>

      {/* ── PLC Connections panel ─────────────────────────────────────────── */}
      <div
        className="fade-up-2"
        style={{
          background: 'var(--surface)',
          borderRadius: 'var(--radius)',
          border: '1px solid var(--border)',
          overflow: 'hidden',
        }}
      >
        {/* Panel header */}
        <div
          onClick={() => setPlcExpanded((v) => !v)}
          style={{
            padding: '14px 20px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            cursor: 'pointer',
            userSelect: 'none',
            borderBottom: plcExpanded ? '1px solid var(--border)' : 'none',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 13, fontWeight: 600 }}>PLC Connections</span>
            <span
              style={{
                fontSize: 11,
                fontFamily: 'var(--font-mono)',
                background: 'var(--surface2)',
                padding: '2px 8px',
                borderRadius: 10,
                color: 'var(--text-muted)',
              }}
            >
              {plcConnections.length}
            </span>
          </div>
          <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{plcExpanded ? '▲' : '▼'}</span>
        </div>

        {plcExpanded && (
          <div style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: 10 }}>
            {plcConnections.length === 0 && !showAddPlc && (
              <div style={{ fontSize: 13, color: 'var(--text-muted)', textAlign: 'center', padding: '16px 0' }}>
                No PLC connections configured yet.
              </div>
            )}

            {plcConnections.map((conn) => {
              const plcStatus = edgeStatus?.plc_statuses?.find((s) => s.connection_id === conn.id)
              return (
                <PlcRow
                  key={conn.id}
                  conn={conn}
                  isConnected={plcStatus ? plcStatus.is_connected : undefined}
                  onUpdated={invalidateConns}
                  onDeleted={invalidateConns}
                />
              )
            })}

            {showAddPlc ? (
              <AddPlcForm
                siteId={siteId!}
                onCreated={() => { setShowAddPlc(false); invalidateConns() }}
                onCancel={() => setShowAddPlc(false)}
              />
            ) : (
              <button
                onClick={() => setShowAddPlc(true)}
                style={{
                  padding: '10px',
                  background: 'transparent',
                  border: '1px dashed var(--border)',
                  borderRadius: 'var(--radius-sm)',
                  cursor: 'pointer',
                  fontSize: 12,
                  color: 'var(--text-muted)',
                  fontFamily: 'var(--font-body)',
                  transition: 'border-color 0.15s, color 0.15s',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--primary)'; e.currentTarget.style.color = 'var(--primary)' }}
                onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.color = 'var(--text-muted)' }}
              >
                + Add PLC Connection
              </button>
            )}
          </div>
        )}
      </div>

      {/* ── Device grid ──────────────────────────────────────────────────── */}
      {devices.length === 0 ? (
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            height: 240,
            gap: 12,
            border: '2px dashed var(--border)',
            borderRadius: 'var(--radius)',
          }}
        >
          <div style={{ fontSize: 36 }}>⚙️</div>
          <div style={{ fontSize: 16, fontWeight: 600, color: 'var(--text)' }}>No devices yet</div>
          <button
            onClick={() => navigate(`/sites/${siteId}/devices/new`)}
            style={{
              padding: '8px 20px',
              background: 'var(--primary)',
              color: '#0a1a14',
              fontWeight: 600,
              fontSize: 13,
              borderRadius: 'var(--radius-sm)',
              cursor: 'pointer',
              border: 'none',
              fontFamily: 'var(--font-body)',
            }}
          >
            + Add First Device
          </button>
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 18 }}>
          {devices.map((device, i) => (
            <DeviceCard
              key={device.id}
              device={device}
              deviceType={typeMap[device.device_type_id]}
              style={{ animation: `fadeUp 0.3s ease ${0.05 + i * 0.05}s both` }}
            />
          ))}
          {/* Add device tile */}
          <button
            onClick={() => navigate(`/sites/${siteId}/devices/new`)}
            style={{
              background: 'transparent',
              borderRadius: 'var(--radius)',
              border: '2px dashed var(--border)',
              padding: '24px',
              cursor: 'pointer',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 8,
              color: 'var(--text-muted)',
              transition: 'border-color 0.2s, color 0.2s',
              minHeight: 160,
            }}
            onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--primary)'; e.currentTarget.style.color = 'var(--primary)' }}
            onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.color = 'var(--text-muted)' }}
          >
            <span style={{ fontSize: 28 }}>+</span>
            <span style={{ fontSize: 12, fontWeight: 500 }}>Add Device</span>
          </button>
        </div>
      )}
    </Layout>
  )
}
