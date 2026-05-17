import { useEffect, useRef } from 'react'
import { useAppStore } from '../store/app'
import type { WsMessage } from '../types'

const WS_RECONNECT_MS = 3_000

function wsUrl(siteId: string): string {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${window.location.host}/ws/readings/${siteId}`
}

function closeSocket(ws: WebSocket) {
  ws.onopen = null
  ws.onmessage = null
  ws.onerror = null
  ws.onclose = null
  if (ws.readyState === WebSocket.CONNECTING) {
    ws.addEventListener('open', () => ws.close(), { once: true })
  } else if (ws.readyState === WebSocket.OPEN) {
    ws.close()
  }
}

/**
 * Connects to /ws/readings/{siteId} and fans live readings into the global store.
 * One connection per site — chart components should read from the store, not open another socket.
 */
export function useSiteWebSocket(siteId: string | null) {
  const ingestLiveReadings = useAppStore((s) => s.ingestLiveReadings)
  const setWsConnected = useAppStore((s) => s.setWsConnected)
  const handlersRef = useRef({ ingestLiveReadings, setWsConnected })
  handlersRef.current = { ingestLiveReadings, setWsConnected }

  useEffect(() => {
    if (!siteId) {
      setWsConnected(false)
      return
    }

    let active = true
    let ws: WebSocket | null = null
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null

    const connect = () => {
      if (!active) return
      ws = new WebSocket(wsUrl(siteId))

      ws.onopen = () => {
        if (!active) return
        handlersRef.current.setWsConnected(true)
      }

      ws.onmessage = (evt) => {
        try {
          const msg: WsMessage = JSON.parse(evt.data)
          if (msg.type === 'ping') return
          if (msg.readings?.length) {
            handlersRef.current.ingestLiveReadings(msg.readings)
          }
        } catch {
          // ignore parse errors
        }
      }

      ws.onerror = () => {
        handlersRef.current.setWsConnected(false)
      }

      ws.onclose = () => {
        ws = null
        handlersRef.current.setWsConnected(false)
        if (!active) return
        reconnectTimer = setTimeout(connect, WS_RECONNECT_MS)
      }
    }

    connect()

    return () => {
      active = false
      if (reconnectTimer) clearTimeout(reconnectTimer)
      if (ws) closeSocket(ws)
      handlersRef.current.setWsConnected(false)
    }
  }, [siteId, setWsConnected])
}
