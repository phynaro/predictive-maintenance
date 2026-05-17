import client from './client'
import type { EdgeStatus, Site, SiteCreatePayload } from '../types'

export const sitesApi = {
  list: () =>
    client.get<Site[]>('/sites').then((r) => r.data),

  get: (id: string) =>
    client.get<Site>(`/sites/${id}`).then((r) => r.data),

  create: (payload: SiteCreatePayload) =>
    client.post<Site>('/sites', payload).then((r) => r.data),

  delete: (id: string) =>
    client.delete(`/sites/${id}`).then((r) => r.data),

  getEdgeStatus: (siteId: string) =>
    client
      .get<EdgeStatus>(`/sites/${siteId}/edge-status`)
      .then((r) => r.data),
}
