import React from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { sitesApi } from '../api/sites'
import { useAppStore } from '../store/app'

interface NavItemProps {
  to: string
  icon: string
  label: string
  end?: boolean
}

const NavItem: React.FC<NavItemProps> = ({ to, icon, label, end }) => (
  <NavLink
    to={to}
    end={end}
    style={({ isActive }) => ({
      display: 'flex',
      alignItems: 'center',
      gap: 10,
      padding: '9px 12px',
      borderRadius: 'var(--radius-sm)',
      fontSize: 13.5,
      fontWeight: isActive ? 500 : 400,
      color: isActive ? 'var(--text)' : 'var(--text-muted)',
      background: isActive ? 'var(--primary-dim)' : 'transparent',
      transition: 'all 0.15s',
      textDecoration: 'none',
    })}
    onMouseEnter={(e) => {
      const el = e.currentTarget
      if (!el.classList.contains('active')) {
        el.style.background = 'var(--surface2)'
        el.style.color = 'var(--text)'
      }
    }}
    onMouseLeave={(e) => {
      const el = e.currentTarget
      if (!el.classList.contains('active')) {
        el.style.background = 'transparent'
        el.style.color = 'var(--text-muted)'
      }
    }}
  >
    <span style={{ fontSize: 16 }}>{icon}</span>
    <span>{label}</span>
  </NavLink>
)

export const Sidebar: React.FC = () => {
  const navigate = useNavigate()
  const activeSiteId = useAppStore((s) => s.activeSiteId)
  const setActiveSiteId = useAppStore((s) => s.setActiveSiteId)

  const { data: sites = [] } = useQuery({
    queryKey: ['sites'],
    queryFn: sitesApi.list,
  })

  return (
    <aside
      style={{
        width: 240,
        height: '100vh',
        position: 'fixed',
        left: 0,
        top: 0,
        background: 'var(--surface)',
        borderRight: '1px solid var(--border)',
        display: 'flex',
        flexDirection: 'column',
        zIndex: 100,
        overflow: 'hidden',
      }}
    >
      {/* Logo */}
      <div style={{ padding: '28px 20px 20px' }}>
        <div
          style={{
            fontFamily: 'var(--font-mono)',
            fontSize: 20,
            fontWeight: 700,
            color: 'var(--text)',
            letterSpacing: '-0.5px',
          }}
        >
          PUL<span style={{ color: 'var(--primary)' }}>SE</span>
        </div>
        <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
          Predictive Maintenance
        </div>
      </div>

      {/* Nav */}
      <nav style={{ flex: 1, overflowY: 'auto', padding: '0 12px' }}>
        {/* Main */}
        <div style={{ marginBottom: 20 }}>
          <div
            style={{
              fontSize: 10,
              fontWeight: 600,
              textTransform: 'uppercase',
              letterSpacing: '1.5px',
              color: 'var(--text-light)',
              padding: '4px 12px',
              marginBottom: 4,
            }}
          >
            Main
          </div>
          <NavItem to="/" icon="⬡" label="Dashboard" end />
          <NavItem to="/sites" icon="🏭" label="Sites" />
        </div>

        {/* Sites quick-nav */}
        {sites.length > 0 && (
          <div style={{ marginBottom: 20 }}>
            <div
              style={{
                fontSize: 10,
                fontWeight: 600,
                textTransform: 'uppercase',
                letterSpacing: '1.5px',
                color: 'var(--text-light)',
                padding: '4px 12px',
                marginBottom: 4,
              }}
            >
              Sites
            </div>
            {sites.map((site) => (
              <button
                key={site.id}
                onClick={() => {
                  setActiveSiteId(site.id)
                  navigate(`/sites/${site.id}`)
                }}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  width: '100%',
                  padding: '8px 12px',
                  borderRadius: 'var(--radius-sm)',
                  fontSize: 13,
                  fontWeight: activeSiteId === site.id ? 500 : 400,
                  color: activeSiteId === site.id ? 'var(--text)' : 'var(--text-muted)',
                  background: activeSiteId === site.id ? 'var(--primary-dim)' : 'transparent',
                  cursor: 'pointer',
                  transition: 'all 0.15s',
                  textAlign: 'left',
                }}
              >
                <span
                  style={{
                    width: 7,
                    height: 7,
                    borderRadius: '50%',
                    background: activeSiteId === site.id ? 'var(--primary)' : 'var(--border)',
                    flexShrink: 0,
                  }}
                />
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {site.name}
                </span>
              </button>
            ))}
          </div>
        )}

        {/* Config */}
        <div>
          <div
            style={{
              fontSize: 10,
              fontWeight: 600,
              textTransform: 'uppercase',
              letterSpacing: '1.5px',
              color: 'var(--text-light)',
              padding: '4px 12px',
              marginBottom: 4,
            }}
          >
            Config
          </div>
          <NavItem to="/sites/new" icon="+" label="Add Site" />
        </div>
      </nav>

      {/* Footer */}
      <div
        style={{
          padding: '16px 20px',
          borderTop: '1px solid var(--border)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div
            style={{
              width: 30,
              height: 30,
              borderRadius: '50%',
              background: 'var(--primary-dim)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 13,
            }}
          >
            👤
          </div>
          <div>
            <div style={{ fontSize: 12, fontWeight: 500, color: 'var(--text)' }}>Admin</div>
            <div style={{ fontSize: 10, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
              v1.0.0
            </div>
          </div>
        </div>
      </div>
    </aside>
  )
}
