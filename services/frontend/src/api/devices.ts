import client from './client'
import type {
  Device,
  DeviceDetail,
  DeviceCreatePayload,
  DeviceParameter,
  ParameterPatchPayload,
  CustomParameterPayload,
  ConfigPushResponse,
} from '../types'

export interface DeviceUpdatePayload {
  name?: string
  description?: string | null
  is_active?: boolean
  location?: string | null
  rated_current?: number | null
  poll_interval_seconds?: number
  plc_connection_id?: string | null
  metadata?: Record<string, unknown>
  custom_metadata?: Record<string, unknown>
}

export const devicesApi = {
  list: (siteId: string) =>
    client.get<Device[]>('/devices', { params: { site_id: siteId } }).then((r) => r.data),

  get: (id: string) =>
    client.get<DeviceDetail>(`/devices/${id}`).then((r) => r.data),

  create: (payload: DeviceCreatePayload) =>
    client.post<Device>('/devices', payload).then((r) => r.data),

  update: (id: string, payload: DeviceUpdatePayload) =>
    client.patch<Device>(`/devices/${id}`, payload).then((r) => r.data),

  delete: (id: string) =>
    client.delete(`/devices/${id}`).then((r) => r.data),

  pushConfig: (id: string) =>
    client.post<ConfigPushResponse>(`/devices/${id}/push-config`).then((r) => r.data),

  // Parameters — routes: /devices/{device_id}/parameters/{param_id}
  patchParameter: (deviceId: string, parameterId: string, payload: ParameterPatchPayload) =>
    client
      .patch<DeviceParameter>(`/devices/${deviceId}/parameters/${parameterId}`, payload)
      .then((r) => r.data),

  /** @deprecated Use patchParameter */
  patchTag: (deviceId: string, parameterId: string, payload: ParameterPatchPayload) =>
    devicesApi.patchParameter(deviceId, parameterId, payload),

  addCustomParameter: (deviceId: string, payload: CustomParameterPayload) =>
    client
      .post<DeviceParameter>(`/devices/${deviceId}/parameters`, payload)
      .then((r) => r.data),

  deleteParameter: (deviceId: string, parameterId: string) =>
    client.delete(`/devices/${deviceId}/parameters/${parameterId}`).then((r) => r.data),

  applyTemplate: (deviceId: string, templateId: string) =>
    client
      .post(`/devices/${deviceId}/applied-templates`, { template_id: templateId })
      .then((r) => r.data),

  removeAppliedTemplate: (deviceId: string, templateId: string) =>
    client
      .delete<void>(`/devices/${deviceId}/applied-templates/${templateId}`)
      .then((r) => r.data),
}
