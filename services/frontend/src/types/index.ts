// ── PLC Connections ────────────────────────────────────────────────────────────

export type PlcProtocol = 'modbus_tcp' | 'ethernet_ip' | 'opc_ua'

export interface PlcConnection {
  id: string
  site_id: string
  name: string
  protocol: PlcProtocol
  host: string
  port: number
  unit_id: number
  timeout_ms: number
  retry_count: number
  is_active: boolean
  created_at: string
}

export interface PlcConnectionCreatePayload {
  site_id: string
  name: string
  protocol: PlcProtocol
  host: string
  port?: number
  unit_id?: number
  timeout_ms?: number
  retry_count?: number
}

export interface PlcConnectionUpdatePayload {
  name?: string
  host?: string
  port?: number
  unit_id?: number
  timeout_ms?: number
  retry_count?: number
  is_active?: boolean
}

// ── Sites ──────────────────────────────────────────────────────────────────────

export interface Edge {
  id: string
  site_id: string
  edge_id: string
  is_active: boolean
}

export interface Site {
  id: string
  name: string
  address: string | null
  timezone: string
  created_at: string
  edges?: Edge[]
}

export interface PlcConnectionStatus {
  connection_id: string
  is_connected: boolean
}

export interface EdgeStatus {
  edge_id: string
  status: 'online' | 'offline' | 'unknown'
  last_seen_at: string | null
  is_stale: boolean
  applied_config_version: number | null
  active_devices: number | null
  connected_plcs: number | null
  plc_statuses: PlcConnectionStatus[]
}

export interface ConnectionTestResult {
  test_id: string
  status: 'pending' | 'ok' | 'failed' | 'timeout'
  icmp_ok?: boolean
  tcp_ok?: boolean
  latency_ms?: number | null
  error?: string | null
}

// ── Device Types ───────────────────────────────────────────────────────────────

export interface DeviceType {
  id: string
  name: string
  description: string | null
}

export interface ParameterTemplate {
  id: string
  logical_name: string
  display_name: string
  category: string | null
  default_unit: string | null
  tier: 'fixed' | 'recommended' | 'derived'
  is_ml_feature: boolean
  is_derived: boolean
  description: string | null
}

// ── Devices ────────────────────────────────────────────────────────────────────

export interface Device {
  id: string
  site_id: string
  device_type_id: string
  plc_connection_id: string | null
  name: string
  description: string | null
  location: string | null
  rated_current: number | null
  config_version: number
  poll_interval_seconds: number
  is_active: boolean
  plc_protocol: string | null   // convenience echo from joined connection
  created_at: string
}

/** Returned by GET /devices/{id} */
export interface DeviceDetail extends Device {
  parameters: DeviceParameter[]
  applied_templates: AppliedTemplate[]
  custom_metadata: Record<string, unknown>
}

/**
 * DeviceParameter covers both:
 *   - DeviceParameterSummary (embedded in DeviceDetailResponse — no alert_min/max, no device_id)
 *   - DeviceParameterResponse (returned by PATCH/POST/DELETE — full fields)
 * Optional fields are present in the full response but absent in the summary.
 */
export interface DeviceParameter {
  id: string
  device_id?: string          // present in full response only
  logical_name: string
  display_name: string
  category: string | null
  plc_tag_path: string | null
  unit: string | null
  scaling_factor: number
  offset_value: number
  alert_min?: number | null   // present in full response only
  alert_max?: number | null   // present in full response only
  tier: 'fixed' | 'recommended' | 'custom' | 'derived'
  is_ml_feature: boolean
  is_derived: boolean
  is_active: boolean
  is_static: boolean
  static_value: number | null
  log_to_influx: boolean
  updated_at?: string         // present in full response only
}

// ── Readings ───────────────────────────────────────────────────────────────────

export interface ReadingPoint {
  ts: string   // ISO datetime
  value: number
}

export interface ParameterReadings {
  device_id: string
  parameter_id: string
  logical_name: string
  unit: string | null
  points: ReadingPoint[]
}

// ── WebSocket ──────────────────────────────────────────────────────────────────

export interface WsReading {
  device_id: string
  parameter_id: string
  logical_name: string
  site_id: string
  value: number
  unit: string | null
  ts_ms: number
}

export interface WsMessage {
  edge_id: string
  ts: number
  readings: WsReading[]
  type?: 'ping'
}

// ── Health Score (Phase 2 scaffold) ───────────────────────────────────────────

export interface HealthSnapshot {
  device_id: string
  score: number          // 0–100
  anomaly_score: number
  trend_slope: number
  label: 'Good' | 'Watch' | 'Act Now'
  snapped_at: string
}

// ── Alerts ────────────────────────────────────────────────────────────────────

export interface AlertRule {
  id: string
  device_id: string
  parameter_id: string | null
  name: string
  rule_type: string
  threshold_value: number | null
  is_active: boolean
  cooldown_minutes: number
  created_at: string
}

// ── API Request Payloads ───────────────────────────────────────────────────────

export interface SiteCreatePayload {
  name: string
  edge_id: string        // MQTT client ID — required
  timezone?: string
  address?: string
}

export interface DeviceCreatePayload {
  site_id: string
  device_type_id?: string | null
  plc_connection_id?: string | null
  name: string
  description?: string
  location?: string
  rated_current?: number
  poll_interval_seconds?: number
  metadata?: Record<string, unknown>
}

export interface ParameterPatchPayload {
  display_name?: string
  plc_tag_path?: string | null
  unit?: string | null
  scaling_factor?: number
  offset_value?: number
  alert_min?: number | null
  alert_max?: number | null
  is_active?: boolean
  is_ml_feature?: boolean
  is_static?: boolean
  static_value?: number | null
  log_to_influx?: boolean
}

/** @deprecated Use ParameterPatchPayload */
export type TagPatchPayload = ParameterPatchPayload

export interface CustomParameterPayload {
  logical_name: string
  display_name: string
  category?: string
  plc_tag_path?: string
  unit?: string
  scaling_factor?: number
  offset_value?: number
  alert_min?: number
  alert_max?: number
  is_ml_feature?: boolean
  is_static?: boolean
  static_value?: number | null
  log_to_influx?: boolean
}

export interface ConfigPushResponse {
  site_id: string
  edge_id: string
  device_count: number
  parameter_count: number
}

// ── Metadata Templates ─────────────────────────────────────────────────────────

export type MetadataFieldType = 'string' | 'number' | 'date' | 'boolean' | 'text'

/** A field definition inside a metadata template (from GET /metadata-templates). */
export interface MetadataTemplateField {
  id: string
  key: string
  label: string
  data_type: MetadataFieldType
  unit: string | null
  is_mandatory_hint: boolean
  display_order: number
  group_label: string | null
}

/** A metadata template with its field definitions (from GET /metadata-templates). */
export interface MetadataTemplate {
  id: string
  name: string
  is_global: boolean
  is_system: boolean
  description: string | null
  deleted_at: string | null
  fields: MetadataTemplateField[]
}

/** A field definition merged with its current value (from GET /devices/{id} applied_templates). */
export interface AppliedTemplateField {
  key: string
  label: string
  data_type: MetadataFieldType
  unit: string | null
  is_mandatory_hint: boolean
  display_order: number
  group_label: string | null
  value: string | number | boolean | null
}

/** An applied template with field values (embedded in DeviceDetailResponse). */
export interface AppliedTemplate {
  id: string
  name: string
  is_global: boolean
  is_system: boolean
  fields: AppliedTemplateField[]
}

// ── Metadata Template API Payloads ─────────────────────────────────────────────

export interface MetadataTemplateCreatePayload {
  name: string
  description?: string
}

export interface MetadataTemplateUpdatePayload {
  name?: string
  description?: string | null
}

export interface MetadataTemplateFieldCreatePayload {
  key: string
  label: string
  data_type: MetadataFieldType
  unit?: string
  is_mandatory_hint?: boolean
  display_order?: number
  group_label?: string
}

export interface MetadataTemplateFieldUpdatePayload {
  label?: string
  unit?: string | null
  is_mandatory_hint?: boolean
  display_order?: number
  group_label?: string | null
}
