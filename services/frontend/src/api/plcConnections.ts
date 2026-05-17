import client from './client'
import type {
  PlcConnection,
  PlcConnectionCreatePayload,
  PlcConnectionUpdatePayload,
  ConfigPushResponse,
  ConnectionTestResult,
} from '../types'

export const plcConnectionsApi = {
  /** List all PLC connections for a site */
  list: (siteId: string) =>
    client
      .get<PlcConnection[]>('/plc-connections', { params: { site_id: siteId } })
      .then((r) => r.data),

  /** Get a single PLC connection */
  get: (id: string) =>
    client.get<PlcConnection>(`/plc-connections/${id}`).then((r) => r.data),

  /** Create a new PLC connection (triggers config push) */
  create: (payload: PlcConnectionCreatePayload) =>
    client.post<PlcConnection>('/plc-connections', payload).then((r) => r.data),

  /** Update host, port, protocol, etc. (triggers config push) */
  update: (id: string, payload: PlcConnectionUpdatePayload) =>
    client.patch<PlcConnection>(`/plc-connections/${id}`, payload).then((r) => r.data),

  /** Delete a PLC connection.  Pass force=true to detach devices instead of 409. */
  delete: (id: string, force = false) =>
    client
      .delete(`/plc-connections/${id}`, { params: force ? { force: true } : undefined })
      .then((r) => r.data),

  /** Manually push the site config to edge so DriverManager re-evaluates this connection */
  pushConfig: (id: string) =>
    client
      .post<ConfigPushResponse>(`/plc-connections/${id}/push-config`)
      .then((r) => r.data),

  /** Trigger a connection test (ICMP + TCP) at the edge. Returns test_id. */
  triggerTest: (id: string) =>
    client
      .post<{ test_id: string; status: string }>(`/plc-connections/${id}/test`)
      .then((r) => r.data),

  /** Poll for the result of a previously triggered test. */
  pollTestResult: (connectionId: string, testId: string) =>
    client
      .get<ConnectionTestResult>(`/plc-connections/${connectionId}/test/${testId}`)
      .then((r) => r.data),
}
