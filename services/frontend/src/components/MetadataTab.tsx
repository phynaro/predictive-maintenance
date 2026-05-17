import React, { useState, useEffect } from 'react'
import { useMutation } from '@tanstack/react-query'
import { devicesApi } from '../api/devices'
import type { DeviceDetail, AppliedTemplateField, MetadataFieldType } from '../types'

const inputStyle: React.CSSProperties = {
  width: '100%',
  padding: '7px 10px',
  background: 'var(--surface2)',
  border: '1px solid var(--border)',
  borderRadius: 'var(--radius-sm)',
  fontSize: 12,
  color: 'var(--text)',
  fontFamily: 'var(--font-body)',
  outline: 'none',
  boxSizing: 'border-box',
}

const labelStyle: React.CSSProperties = {
  fontSize: 11,
  color: 'var(--text-muted)',
  marginBottom: 4,
  display: 'flex',
  alignItems: 'center',
  gap: 4,
}

/** Convert an API value (any) to a string for a controlled input. */
function valueToString(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  return String(value)
}

/** Convert a string from a controlled input back to the right JS type. */
function coerceValue(raw: string, dataType: MetadataFieldType): unknown {
  if (raw.trim() === '') return null
  switch (dataType) {
    case 'number': {
      const n = parseFloat(raw)
      return Number.isNaN(n) ? null : n
    }
    case 'boolean':
      return raw === 'true'
    default:
      return raw
  }
}

function FieldInput({
  field,
  value,
  onChange,
}: {
  field: AppliedTemplateField
  value: string
  onChange: (v: string) => void
}) {
  const base: React.CSSProperties = { ...inputStyle }

  switch (field.data_type) {
    case 'boolean':
      return (
        <select style={base} value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">—</option>
          <option value="true">Yes</option>
          <option value="false">No</option>
        </select>
      )
    case 'date':
      return (
        <input
          type="date"
          style={base}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )
    case 'number':
      return (
        <input
          type="number"
          step="any"
          style={base}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="—"
        />
      )
    case 'text':
      return (
        <textarea
          style={{ ...base, minHeight: 72, resize: 'vertical' }}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="—"
        />
      )
    default:
      return (
        <input
          type="text"
          style={base}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="—"
        />
      )
  }
}

interface CustomRow {
  key: string
  value: string
}

interface MetadataTabProps {
  device: DeviceDetail
  onSaved: () => void
}

export const MetadataTab: React.FC<MetadataTabProps> = ({ device, onSaved }) => {
  // Flat map of template field key → string value for all applied templates
  const [fieldEdits, setFieldEdits] = useState<Record<string, string>>({})
  // Custom metadata as editable rows
  const [customRows, setCustomRows] = useState<CustomRow[]>([])

  // Re-initialise when device loads or changes
  useEffect(() => {
    const edits: Record<string, string> = {}
    for (const tmpl of device.applied_templates) {
      for (const f of tmpl.fields) {
        edits[f.key] = valueToString(f.value)
      }
    }
    setFieldEdits(edits)

    const rows = Object.entries(device.custom_metadata ?? {}).map(([k, v]) => ({
      key: k,
      value: String(v),
    }))
    setCustomRows(rows)
  }, [device.id])

  const saveMutation = useMutation({
    mutationFn: () => {
      // Build flat metadata from all template field edits
      const metadata: Record<string, unknown> = {}
      for (const tmpl of device.applied_templates) {
        for (const f of tmpl.fields) {
          const raw = fieldEdits[f.key] ?? ''
          metadata[f.key] = coerceValue(raw, f.data_type)
        }
      }

      // Build custom_metadata from rows (skip blank keys)
      const custom_metadata: Record<string, unknown> = {}
      for (const row of customRows) {
        if (row.key.trim()) {
          custom_metadata[row.key.trim()] = row.value
        }
      }

      return devicesApi.update(device.id, { metadata, custom_metadata })
    },
    onSuccess: () => onSaved(),
  })

  const setField = (key: string, val: string) =>
    setFieldEdits((prev) => ({ ...prev, [key]: val }))

  const addCustomRow = () => setCustomRows((prev) => [...prev, { key: '', value: '' }])

  const setCustomRow = (index: number, patch: Partial<CustomRow>) =>
    setCustomRows((prev) => prev.map((r, i) => (i === index ? { ...r, ...patch } : r)))

  const removeCustomRow = (index: number) =>
    setCustomRows((prev) => prev.filter((_, i) => i !== index))

  const hasMandatoryEmpty = device.applied_templates.some((tmpl) =>
    tmpl.fields.some((f) => f.is_mandatory_hint && !(fieldEdits[f.key] ?? '').trim()),
  )

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 28 }}>

      {/* ── Applied templates ─── */}
      {device.applied_templates.length === 0 && (
        <div style={{ color: 'var(--text-muted)', fontSize: 13, textAlign: 'center', padding: 32 }}>
          No metadata templates applied to this device yet.
        </div>
      )}

      {device.applied_templates.map((tmpl) => (
        <div key={tmpl.id}>
          {/* Template header */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              marginBottom: 14,
              paddingBottom: 8,
              borderBottom: '1px solid var(--border)',
            }}
          >
            <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)' }}>
              {tmpl.name === '__global__' ? 'General' : tmpl.name}
            </span>
            {tmpl.is_global && (
              <span
                style={{
                  fontSize: 10,
                  fontFamily: 'var(--font-mono)',
                  color: 'var(--text-muted)',
                  background: 'var(--surface2)',
                  padding: '1px 7px',
                  borderRadius: 10,
                  border: '1px solid var(--border)',
                }}
              >
                global
              </span>
            )}
          </div>

          {/* Fields grid */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))',
              gap: '14px 20px',
            }}
          >
            {[...tmpl.fields]
              .sort((a, b) => a.display_order - b.display_order)
              .map((field) => {
                const val = fieldEdits[field.key] ?? ''
                const isEmpty = !val.trim()
                return (
                  <div key={field.key}>
                    <div style={labelStyle}>
                      <span>{field.label}</span>
                      {field.unit && (
                        <span style={{ color: 'var(--text-light)', fontFamily: 'var(--font-mono)', fontSize: 10 }}>
                          ({field.unit})
                        </span>
                      )}
                      {field.is_mandatory_hint && (
                        <span
                          style={{
                            color: isEmpty ? 'var(--danger)' : 'var(--primary)',
                            fontSize: 13,
                            lineHeight: 1,
                          }}
                          title="Recommended"
                        >
                          *
                        </span>
                      )}
                    </div>
                    <FieldInput field={field} value={val} onChange={(v) => setField(field.key, v)} />
                  </div>
                )
              })}
          </div>
        </div>
      ))}

      {/* ── Custom metadata ─── */}
      <div>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            marginBottom: 14,
            paddingBottom: 8,
            borderBottom: '1px solid var(--border)',
          }}
        >
          <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)' }}>
            Custom Metadata
          </span>
          <button
            onClick={addCustomRow}
            style={{
              fontSize: 11,
              padding: '4px 10px',
              background: 'var(--surface2)',
              border: '1px solid var(--border)',
              borderRadius: 'var(--radius-sm)',
              cursor: 'pointer',
              color: 'var(--text-muted)',
              fontFamily: 'var(--font-body)',
            }}
          >
            + Add field
          </button>
        </div>

        {customRows.length === 0 && (
          <div
            style={{
              fontSize: 12,
              color: 'var(--text-light)',
              fontStyle: 'italic',
              padding: '8px 0',
            }}
          >
            No custom fields yet. Click "+ Add field" to add one.
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {customRows.map((row, i) => (
            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <input
                style={{ ...inputStyle, flex: '0 0 160px' }}
                placeholder="Key"
                value={row.key}
                onChange={(e) => setCustomRow(i, { key: e.target.value })}
              />
              <input
                style={{ ...inputStyle, flex: 1 }}
                placeholder="Value"
                value={row.value}
                onChange={(e) => setCustomRow(i, { value: e.target.value })}
              />
              <button
                onClick={() => removeCustomRow(i)}
                style={{
                  flexShrink: 0,
                  padding: '6px 10px',
                  background: 'transparent',
                  border: '1px solid rgba(239,68,68,0.3)',
                  borderRadius: 'var(--radius-sm)',
                  cursor: 'pointer',
                  color: 'var(--danger)',
                  fontSize: 12,
                  fontFamily: 'var(--font-body)',
                }}
              >
                ×
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* ── Save bar ─── */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, paddingTop: 4 }}>
        <button
          disabled={saveMutation.isPending}
          onClick={() => saveMutation.mutate()}
          style={{
            padding: '9px 22px',
            background: 'var(--primary)',
            color: '#0a1a14',
            fontWeight: 600,
            fontSize: 13,
            border: 'none',
            borderRadius: 'var(--radius-sm)',
            cursor: 'pointer',
            fontFamily: 'var(--font-body)',
            opacity: saveMutation.isPending ? 0.6 : 1,
          }}
        >
          {saveMutation.isPending ? 'Saving…' : 'Save metadata'}
        </button>
        {hasMandatoryEmpty && (
          <span style={{ fontSize: 12, color: 'var(--warn)' }}>
            Fields marked * are recommended but not required.
          </span>
        )}
        {saveMutation.isSuccess && (
          <span style={{ fontSize: 12, color: 'var(--primary)' }}>Saved.</span>
        )}
        {saveMutation.isError && (
          <span style={{ fontSize: 12, color: 'var(--danger)' }}>Save failed — try again.</span>
        )}
      </div>
    </div>
  )
}
