import type { DeviceParameter } from '../types'

/** PLC-polled parameters shown on Live / History tabs. */
export function isTimeSeriesParam(p: DeviceParameter): boolean {
  return Boolean(
    p.is_active &&
      !p.is_derived &&
      !(p.is_static ?? false) &&
      p.plc_tag_path,
  )
}

export function paramKindLabel(p: DeviceParameter): string {
  if (p.is_derived) return 'Derived'
  if (p.is_static) return 'Static'
  return 'Time series'
}
