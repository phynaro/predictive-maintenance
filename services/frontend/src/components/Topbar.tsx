import React from 'react'
import { Link } from 'react-router-dom'
import { formatDistanceToNow } from 'date-fns'
import { useAppStore } from '../store/app'

export interface BreadcrumbItem {
  label: string
  to?: string
}

interface TopbarProps {
  title: string
  breadcrumb?: string | BreadcrumbItem[]
}

function Breadcrumbs({ breadcrumb }: { breadcrumb: string | BreadcrumbItem[] }) {
  const items = typeof breadcrumb === 'string' ? [{ label: breadcrumb }] : breadcrumb

  return (
    <>
      {items.map((item, index) => (
        <React.Fragment key={`${item.label}-${index}`}>
          {item.to ? (
            <Link
              to={item.to}
              style={{
                fontSize: 13,
                color: 'var(--text-muted)',
                transition: 'color 0.15s',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--primary)' }}
              onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--text-muted)' }}
            >
              {item.label}
            </Link>
          ) : (
            <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>{item.label}</span>
          )}
          <span style={{ color: 'var(--border)' }}>/</span>
        </React.Fragment>
      ))}
    </>
  )
}

export const Topbar: React.FC<TopbarProps> = ({ title, breadcrumb }) => {
  const { wsConnected, lastWsTs } = useAppStore()

  return (
    <div
      style={{
        height: 60,
        position: 'sticky',
        top: 0,
        zIndex: 50,
        background: 'var(--surface)',
        borderBottom: '1px solid var(--border)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 32px',
      }}
    >
      {/* Left: title */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        {breadcrumb && <Breadcrumbs breadcrumb={breadcrumb} />}
        <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--text)' }}>{title}</span>
      </div>

      {/* Right: live status */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        {lastWsTs && (
          <span
            style={{
              fontSize: 11,
              color: 'var(--text-muted)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {formatDistanceToNow(lastWsTs, { addSuffix: true })}
          </span>
        )}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <div
            style={{
              position: 'relative',
              width: 10,
              height: 10,
            }}
          >
            {wsConnected && (
              <span
                style={{
                  position: 'absolute',
                  inset: 0,
                  borderRadius: '50%',
                  background: 'var(--primary)',
                  animation: 'pulse-ring 1.5s ease-out infinite',
                }}
              />
            )}
            <span
              style={{
                position: 'absolute',
                inset: wsConnected ? 2 : 0,
                borderRadius: '50%',
                background: wsConnected ? 'var(--primary)' : 'var(--text-light)',
              }}
            />
          </div>
          <span
            style={{
              fontSize: 12,
              color: wsConnected ? '#0fa87a' : 'var(--text-muted)',
              fontWeight: 500,
            }}
          >
            {wsConnected ? 'LIVE' : 'Disconnected'}
          </span>
        </div>
      </div>
    </div>
  )
}
