import client from './client'
import type { Site, SiteCreatePayload } from '../types'

export const sitesApi = {
  list: () =>
    client.get<Site[]>('/sites').then((r) => r.data),

  get: (id: string) =>
    client.get<Site>(`/sites/${id}`).then((r) => r.data),

  create: (payload: SiteCreatePayload) =>
    client.post<Site>('/sites', payload).then((r) => r.data),

  delete: (id: string) =>
    client.delete(`/sites/${id}`).then((r) => r.data),
}
