import React, { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { devicesApi } from '../api/devices'
import type { DeviceDetail, DeviceParameter, ParameterPatchPayload } from '../types'
import { paramKindLabel } from '../utils/deviceParameters'
import {
  ParameterEditorModal,
  emptyParameterForm,
  formValuesToCreatePayload,
  parameterToFormValues,
  type ParameterFormValues,
} from './ParameterEditorModal'

function tierBadge(tier: string): React.ReactNode {
  const colors: Record<string, { bg: string; color: string }> = {
    fixed: { bg: 'rgba(60,232,189,0.12)', color: '#0fa87a' },
    recommended: { bg: 'rgba(245,158,11,0.10)', color: '#b45309' },
    custom: { bg: 'rgba(99,102,241,0.10)', color: '#4f46e5' },
    derived: { bg: 'rgba(176,181,195,0.2)', color: '#7a7f8e' },
  }
  const s = colors[tier] ?? colors.derived
  return (
    <span
      style={{
        fontSize: 9,
        fontWeight: 700,
        textTransform: 'uppercase',
        letterSpacing: '0.5px',
        padding: '2px 8px',
        borderRadius: 12,
        background: s.bg,
        color: s.color,
        fontFamily: 'var(--font-mono)',
      }}
    >
      {tier}
    </span>
  )
}

interface DeviceParametersTabProps {
  device: DeviceDetail
}

export const DeviceParametersTab: React.FC<DeviceParametersTabProps> = ({
  device,
}) => {
  const queryClient = useQueryClient()
  const [showAddModal, setShowAddModal] = useState(false)
  const [editParam, setEditParam] = useState<DeviceParameter | null>(null)

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['device', device.id] })

  const patchMutation = useMutation({
    mutationFn: ({
      paramId,
      payload,
    }: {
      paramId: string
      payload: ParameterPatchPayload
    }) => devicesApi.patchParameter(device.id, paramId, payload),
    onSuccess: invalidate,
  })

  const addMutation = useMutation({
    mutationFn: (payload: ReturnType<typeof formValuesToCreatePayload>) =>
      devicesApi.addCustomParameter(device.id, payload),
    onSuccess: () => {
      invalidate()
      setShowAddModal(false)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (paramId: string) => devicesApi.deleteParameter(device.id, paramId),
    onSuccess: invalidate,
  })

  const activeParams = device.parameters.filter((p) => p.is_active && !p.is_derived)
  const unmappedParams = activeParams.filter((p) => !p.is_static && !p.plc_tag_path)

  const handleEditSubmit = (values: ParameterFormValues) => {
    if (!editParam) return
    const payload: ParameterPatchPayload = {
      display_name: values.display_name.trim(),
      unit: values.unit.trim() || null,
    }
    if (!editParam.is_derived && editParam.tier === 'custom') {
      payload.is_static = values.is_static
      payload.static_value = values.is_static
        ? parseFloat(values.static_value)
        : null
      payload.log_to_influx = values.is_static ? false : values.log_to_influx
      payload.plc_tag_path = values.is_static ? null : values.plc_tag_path.trim() || null
    } else if (!editParam.is_derived) {
      payload.unit = values.unit.trim() || null
      payload.log_to_influx = values.log_to_influx
      if (!editParam.is_static) {
        payload.plc_tag_path = values.plc_tag_path.trim() || null
      }
    }
    if (!editParam.is_derived && editParam.tier !== 'fixed') {
      payload.is_active = values.is_active
    }
    patchMutation.mutate(
      { paramId: editParam.id, payload },
      { onSuccess: () => setEditParam(null) },
    )
  }

  return (
    <div>
      <div
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius-sm)',
          padding: '14px 16px',
          marginBottom: 16,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
          flexWrap: 'wrap',
        }}
      >
        <div>
          <div
            style={{
              fontSize: 10,
              fontWeight: 600,
              textTransform: 'uppercase',
              letterSpacing: '1px',
              color: 'var(--text-light)',
              marginBottom: 6,
            }}
          >
            Parameter mapping
          </div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            Manage PLC tag paths, units, logging, and active parameters.
          </div>
        </div>
        <button
          type="button"
          onClick={() => setShowAddModal(true)}
          style={{
            marginLeft: 'auto',
            padding: '8px 14px',
            fontSize: 12,
            fontWeight: 600,
            background: 'var(--primary-dim)',
            color: 'var(--primary)',
            border: '1px solid var(--primary-mid)',
            borderRadius: 'var(--radius-sm)',
            cursor: 'pointer',
          }}
        >
          + Add parameter
        </button>
      </div>

      {unmappedParams.length > 0 && (
        <div
          style={{
            background: 'rgba(245,158,11,0.08)',
            border: '1px solid rgba(245,158,11,0.25)',
            borderRadius: 'var(--radius-sm)',
            padding: '10px 14px',
            fontSize: 12,
            color: '#b45309',
            marginBottom: 16,
          }}
        >
          {unmappedParams.length} time-series parameter{unmappedParams.length > 1 ? 's' : ''} without
          a PLC tag — the edge cannot collect them until mapped.
        </div>
      )}

      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
        <thead>
          <tr>
            {['Name', 'Kind', 'Tier', 'Unit', 'PLC tag / value', 'Influx', 'Active', ''].map((h) => (
              <th
                key={h}
                style={{
                  textAlign: 'left',
                  padding: '6px 10px',
                  fontSize: 10,
                  fontWeight: 600,
                  textTransform: 'uppercase',
                  color: 'var(--text-light)',
                  borderBottom: '1px solid var(--border)',
                }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {device.parameters
            .filter((p) => p.is_active || p.tier === 'custom')
            .map((param) => (
              <tr key={param.id} style={{ borderBottom: '1px solid var(--surface2)' }}>
                <td style={{ padding: '10px' }}>
                  <div style={{ fontWeight: 500 }}>{param.display_name}</div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-muted)' }}>
                    {param.logical_name}
                  </div>
                </td>
                <td style={{ padding: '10px', fontSize: 11 }}>{paramKindLabel(param)}</td>
                <td style={{ padding: '10px' }}>{tierBadge(param.tier)}</td>
                <td style={{ padding: '10px' }}>
                  <span style={{ fontFamily: 'var(--font-mono)', color: param.unit ? 'var(--text)' : 'var(--text-muted)' }}>
                    {param.unit || '-'}
                  </span>
                </td>
                <td style={{ padding: '10px' }}>
                  {param.is_static ? (
                    <span style={{ fontFamily: 'var(--font-mono)' }}>
                      {param.static_value ?? '-'}
                      {param.unit ? ` ${param.unit}` : ''}
                    </span>
                  ) : param.is_derived ? (
                    <span style={{ color: 'var(--text-muted)' }}>-</span>
                  ) : (
                    <span
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: 11,
                        color: param.plc_tag_path ? 'var(--text)' : 'var(--danger)',
                      }}
                    >
                      {param.plc_tag_path ?? 'Not mapped'}
                    </span>
                  )}
                </td>
                <td style={{ padding: '10px' }}>
                  <span style={{ color: param.log_to_influx && !param.is_static && !param.is_derived ? 'var(--text)' : 'var(--text-muted)' }}>
                    {param.is_static || param.is_derived ? '-' : param.log_to_influx ? 'On' : 'Off'}
                  </span>
                </td>
                <td style={{ padding: '10px' }}>
                  <span style={{ color: param.is_active ? 'var(--text)' : 'var(--text-muted)' }}>
                    {param.is_active ? 'Active' : 'Inactive'}
                  </span>
                </td>
                <td style={{ padding: '10px' }}>
                  {!param.is_derived && (
                    <button
                      type="button"
                      onClick={() => setEditParam(param)}
                      style={{ fontSize: 11, marginRight: 8, cursor: 'pointer', background: 'none', border: 'none', color: 'var(--primary)' }}
                    >
                      Edit
                    </button>
                  )}
                  {(param.tier === 'custom' || param.tier === 'recommended') && (
                    <button
                      type="button"
                      onClick={() => {
                        if (confirm(`Remove ${param.display_name}?`)) {
                          deleteMutation.mutate(param.id)
                        }
                      }}
                      style={{ fontSize: 11, color: 'var(--danger)', background: 'none', border: 'none', cursor: 'pointer' }}
                    >
                      {param.tier === 'custom' ? 'Delete' : 'Disable'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
        </tbody>
      </table>

      {showAddModal && (
        <ParameterEditorModal
          title="Add parameter"
          initial={emptyParameterForm()}
          resetKey="add-parameter"
          saving={addMutation.isPending}
          onClose={() => setShowAddModal(false)}
          onSubmit={(v) => addMutation.mutate(formValuesToCreatePayload(v))}
        />
      )}

      {editParam && (
        <ParameterEditorModal
          title={`Edit ${editParam.display_name}`}
          initial={parameterToFormValues(editParam)}
          resetKey={editParam.id}
          lockLogicalName
          isTemplateBacked={editParam.tier !== 'custom'}
          canEditActive={editParam.tier !== 'fixed'}
          saving={patchMutation.isPending}
          onClose={() => setEditParam(null)}
          onSubmit={handleEditSubmit}
        />
      )}
    </div>
  )
}
