import React, { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import type { CustomParameterPayload, DeviceParameter } from '../types'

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

const monoInputStyle: React.CSSProperties = {
  ...inputStyle,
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

export type ParameterFormValues = {
  logical_name: string
  display_name: string
  unit: string
  plc_tag_path: string
  is_static: boolean
  static_value: string
  log_to_influx: boolean
  is_active: boolean
}

export const emptyParameterForm = (): ParameterFormValues => ({
  logical_name: '',
  display_name: '',
  unit: '',
  plc_tag_path: '',
  is_static: false,
  static_value: '',
  log_to_influx: true,
  is_active: true,
})

export function parameterToFormValues(p: DeviceParameter): ParameterFormValues {
  return {
    logical_name: p.logical_name,
    display_name: p.display_name,
    unit: p.unit ?? '',
    plc_tag_path: p.plc_tag_path ?? '',
    is_static: p.is_static,
    static_value: p.static_value != null ? String(p.static_value) : '',
    log_to_influx: p.log_to_influx,
    is_active: p.is_active,
  }
}

export function formValuesToCreatePayload(v: ParameterFormValues): CustomParameterPayload {
  const isStatic = v.is_static
  const staticVal = v.static_value.trim() ? parseFloat(v.static_value) : undefined
  return {
    logical_name: v.logical_name.trim(),
    display_name: v.display_name.trim() || v.logical_name.trim(),
    unit: v.unit.trim() || undefined,
    plc_tag_path: isStatic ? undefined : v.plc_tag_path.trim() || undefined,
    is_static: isStatic,
    static_value: isStatic ? staticVal : undefined,
    log_to_influx: isStatic ? false : v.log_to_influx,
  }
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div style={{ marginBottom: 12 }}>
      <label
        style={{
          fontSize: 11,
          color: 'var(--text-muted)',
          display: 'block',
          marginBottom: 4,
        }}
      >
        {label}
      </label>
      {children}
    </div>
  )
}

interface ParameterEditorModalProps {
  title: string
  initial: ParameterFormValues
  resetKey?: string
  lockLogicalName?: boolean
  isTemplateBacked?: boolean
  canEditActive?: boolean
  saving?: boolean
  onClose: () => void
  onSubmit: (values: ParameterFormValues) => void
}

export const ParameterEditorModal: React.FC<ParameterEditorModalProps> = ({
  title,
  initial,
  resetKey,
  lockLogicalName = false,
  isTemplateBacked = false,
  canEditActive = false,
  saving = false,
  onClose,
  onSubmit,
}) => {
  const [form, setForm] = useState<ParameterFormValues>(initial)

  useEffect(() => {
    setForm(initial)
  }, [resetKey])

  const set = (k: keyof ParameterFormValues, v: string | boolean) =>
    setForm((f) => ({ ...f, [k]: v }))

  const canSubmit =
    (lockLogicalName || form.logical_name.trim()) &&
    form.display_name.trim() &&
    (form.is_static && !isTemplateBacked ? form.static_value.trim() !== '' : true)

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
        onClick={(e) => e.stopPropagation()}
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius)',
          padding: '20px 22px',
          width: '100%',
          maxWidth: 440,
          maxHeight: 'calc(100vh - 48px)',
          overflowY: 'auto',
          boxShadow: 'var(--shadow-md)',
        }}
      >
        <div style={{ fontSize: 16, fontWeight: 600, marginBottom: 16 }}>{title}</div>

        {!lockLogicalName && (
          <Field label="Logical name *">
            <input
              style={monoInputStyle}
              value={form.logical_name}
              onChange={(e) => set('logical_name', e.target.value)}
              placeholder="motor_current"
              autoFocus
            />
          </Field>
        )}
        <Field label="Display name *">
          <input
            style={inputStyle}
            value={form.display_name}
            onChange={(e) => set('display_name', e.target.value)}
            placeholder="Motor Current"
          />
        </Field>
        <Field label="Unit">
          <input
            style={inputStyle}
            value={form.unit}
            onChange={(e) => set('unit', e.target.value)}
            placeholder="A, °C, rpm…"
          />
        </Field>

        {!isTemplateBacked && (
          <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              fontSize: 12,
              cursor: 'pointer',
              marginBottom: 12,
            }}
          >
            <input
              type="checkbox"
              checked={form.is_static}
              onChange={(e) => {
                const checked = e.target.checked
                setForm((f) => ({
                  ...f,
                  is_static: checked,
                  log_to_influx: checked ? false : f.log_to_influx,
                  plc_tag_path: checked ? '' : f.plc_tag_path,
                }))
              }}
            />
            Static parameter (fixed value, not polled)
          </label>
        )}

        {form.is_static ? (
          <Field label="Static value *">
            <input
              style={monoInputStyle}
              type="number"
              step="any"
              value={form.static_value}
              onChange={(e) => set('static_value', e.target.value)}
              disabled={isTemplateBacked}
            />
          </Field>
        ) : (
          <>
            <Field label="PLC tag path">
              <input
                style={monoInputStyle}
                value={form.plc_tag_path}
                onChange={(e) => set('plc_tag_path', e.target.value)}
                placeholder="HR:1000:FLOAT32"
              />
            </Field>
            <label
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                fontSize: 12,
                cursor: 'pointer',
                marginBottom: 8,
              }}
            >
              <input
                type="checkbox"
                checked={form.log_to_influx}
                onChange={(e) => set('log_to_influx', e.target.checked)}
              />
              Log to Influx (historical charts)
            </label>
          </>
        )}

        {canEditActive && (
          <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              fontSize: 12,
              cursor: 'pointer',
              marginTop: 12,
            }}
          >
            <input
              type="checkbox"
              checked={form.is_active}
              onChange={(e) => set('is_active', e.target.checked)}
            />
            Active
          </label>
        )}

        <div style={{ display: 'flex', gap: 10, marginTop: 20, justifyContent: 'flex-end' }}>
          <button type="button" onClick={onClose} style={btnSecondary}>
            Cancel
          </button>
          <button
            type="button"
            disabled={!canSubmit || saving}
            onClick={() => onSubmit(form)}
            style={{ ...btnPrimary, opacity: canSubmit && !saving ? 1 : 0.5 }}
          >
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
