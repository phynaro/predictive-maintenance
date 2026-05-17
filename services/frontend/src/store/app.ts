import { create } from 'zustand'
import type { Site, WsReading } from '../types'

interface LiveReadingValue {
  value: number
  ts: number
  unit: string | null
  logical_name: string
}

interface LiveReadings {
  [deviceId: string]: {
    [parameterId: string]: LiveReadingValue
  }
}

interface AppState {
  // Site selection
  activeSiteId: string | null
  sites: Site[]
  setActiveSiteId: (id: string | null) => void
  setSites: (sites: Site[]) => void

  // WebSocket live readings (all devices in active site)
  liveReadings: LiveReadings
  wsConnected: boolean
  lastWsTs: number | null
  ingestLiveReadings: (readings: WsReading[]) => void
  setWsConnected: (connected: boolean) => void

  // Sidebar
  sidebarOpen: boolean
  toggleSidebar: () => void
}

export const useAppStore = create<AppState>((set) => ({
  activeSiteId: null,
  sites: [],
  setActiveSiteId: (id) => set({ activeSiteId: id }),
  setSites: (sites) => set({ sites }),

  liveReadings: {},
  wsConnected: false,
  lastWsTs: null,
  ingestLiveReadings: (readings) =>
    set((state) => {
      const next = { ...state.liveReadings }
      for (const r of readings) {
        if (!next[r.device_id]) next[r.device_id] = {}
        next[r.device_id] = {
          ...next[r.device_id],
          [r.parameter_id]: {
            value: r.value,
            ts: r.ts_ms,
            unit: r.unit,
            logical_name: r.logical_name,
          },
        }
      }
      return { liveReadings: next, lastWsTs: Date.now() }
    }),
  setWsConnected: (connected) => set({ wsConnected: connected }),

  sidebarOpen: true,
  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
}))
