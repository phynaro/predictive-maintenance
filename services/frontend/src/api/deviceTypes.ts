import client from './client'
import type { DeviceType, ParameterTemplate } from '../types'

export const deviceTypesApi = {
  list: () =>
    client.get<DeviceType[]>('/device-types').then((r) => r.data),

  listParameters: (deviceTypeId: string) =>
    client
      .get<ParameterTemplate[]>(`/device-types/${deviceTypeId}/parameters`)
      .then((r) => r.data),

  listAllTemplates: () =>
    client.get<ParameterTemplate[]>('/parameter-templates').then((r) => r.data),
}
