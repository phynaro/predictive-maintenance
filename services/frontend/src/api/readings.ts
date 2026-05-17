import client from './client'
import type { ParameterReadings } from '../types'

export const readingsApi = {
  get: (deviceId: string, minutes = 60, parameterId?: string) => {
    const params: Record<string, string | number> = { minutes }
    if (parameterId) params.parameter_id = parameterId
    return client
      .get<ParameterReadings[]>(`/readings/${deviceId}`, { params })
      .then((r) => r.data)
  },

  getRange: (deviceId: string, start: Date, end: Date, parameterId?: string) => {
    const params: Record<string, string> = {
      start: start.toISOString(),
      end: end.toISOString(),
    }
    if (parameterId) params.parameter_id = parameterId
    return client
      .get<ParameterReadings[]>(`/readings/${deviceId}`, { params })
      .then((r) => r.data)
  },

  latest: (deviceId: string) =>
    client
      .get<ParameterReadings[]>(`/readings/${deviceId}/latest`)
      .then((r) => r.data),
}
