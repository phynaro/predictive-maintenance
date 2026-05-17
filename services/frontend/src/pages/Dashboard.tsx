import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Layout } from '../components/Layout'
import { SummaryCard } from '../components/SummaryCard'
import { DeviceCard } from '../components/DeviceCard'
import { sitesApi } from '../api/sites'
import { devicesApi } from '../api/devices'
import { deviceTypesApi } from '../api/deviceTypes'
import { useAppStore } from '../store/app'
import { useSiteWebSocket } from '../hooks/useWebSocket'
import type { Device, Site, DeviceType } from '../types'

// Aggregate all devices across all sites for the overview dashboard
const AllDevicesFetcher: React.FC<{
  sites: Site[]
  deviceTypes: DeviceType[]
}> = ({ sites, deviceTypes }) => {
  // Fetch devices for each site in parallel using individual queries
  const queries = sites.map((site) => ({
    site,
    // We'll use a simple state approach
  }))

  return <AllDevicesGrid sites={sites} deviceTypes={deviceTypes} />
}

const SiteDevices: React.FC<{
  site: Site
  deviceTypes: DeviceType[]
  index: number
}> = ({ site, deviceTypes }) => {
  const navigate = useNavigate()
  const { data: devices = [] } = useQuery({
    queryKey: ['devices', site.id],
    queryFn: () => devicesApi.list(site.id),
  })

  if (devices.length === 0) return null

  const typeMap = Object.fromEntries(deviceTypes.map((dt) => [dt.id, dt]))

  return (
    <div>
      {/* Site heading */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 14,
        }}
      >
        <div>
          <div style={{ fontSize: 18, fontWeight: 600, color: 'var(--text)' }}>
            {site.name}
          </div>
          {site.address && (
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
              {site.address}
            </div>
          )}
        </div>
        <button
          onClick={() => navigate(`/sites/${site.id}`)}
          style={{
            fontSize: 12,
            color: 'var(--primary)',
            fontWeight: 500,
            padding: '5px 12px',
            border: '1px solid var(--primary-mid)',
            borderRadius: 'var(--radius-sm)',
            cursor: 'pointer',
            background: 'var(--primary-dim)',
          }}
        >
          View Site →
        </button>
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))',
          gap: 18,
        }}
      >
        {devices.map((device: Device, i: number) => (
          <DeviceCard
            key={device.id}
            device={device}
            deviceType={typeMap[device.device_type_id]}
            className={`fade-up-${Math.min(i + 1, 6)}`}
            style={{ animation: `fadeUp 0.3s ease ${0.05 + i * 0.05}s both` }}
          />
        ))}
        <button
          onClick={() => navigate(`/sites/${site.id}/devices/new`)}
          style={{
            background: 'transparent',
            borderRadius: 'var(--radius)',
            border: '2px dashed var(--border)',
            padding: '24px',
            cursor: 'pointer',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 8,
            color: 'var(--text-muted)',
            transition: 'border-color 0.2s, color 0.2s',
            minHeight: 140,
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.borderColor = 'var(--primary)'
            e.currentTarget.style.color = 'var(--primary)'
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.borderColor = 'var(--border)'
            e.currentTarget.style.color = 'var(--text-muted)'
          }}
        >
          <span style={{ fontSize: 24 }}>+</span>
          <span style={{ fontSize: 12, fontWeight: 500 }}>Add Device</span>
        </button>
      </div>
    </div>
  )
}

const AllDevicesGrid: React.FC<{ sites: Site[]; deviceTypes: DeviceType[] }> = ({
  sites,
  deviceTypes,
}) => {
  if (sites.length === 0) return null
  return (
    <>
      {sites.map((site) => (
        <SiteDevices key={site.id} site={site} deviceTypes={deviceTypes} index={0} />
      ))}
    </>
  )
}

export const Dashboard: React.FC = () => {
  const navigate = useNavigate()
  const activeSiteId = useAppStore((s) => s.activeSiteId)

  // Connect WS for active site
  useSiteWebSocket(activeSiteId)

  const { data: sites = [], isLoading: sitesLoading } = useQuery({
    queryKey: ['sites'],
    queryFn: sitesApi.list,
  })

  const { data: deviceTypes = [] } = useQuery({
    queryKey: ['device-types'],
    queryFn: deviceTypesApi.list,
  })

  // Summary counts — aggregate across all sites
  const totalSites = sites.length

  if (sitesLoading) {
    return (
      <Layout title="Dashboard">
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            height: 200,
            color: 'var(--text-muted)',
            fontFamily: 'var(--font-mono)',
            fontSize: 13,
          }}
        >
          Loading…
        </div>
      </Layout>
    )
  }

  if (sites.length === 0) {
    return (
      <Layout title="Dashboard">
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            height: 320,
            gap: 16,
          }}
        >
          <div style={{ fontSize: 48 }}>🏭</div>
          <div style={{ fontSize: 18, fontWeight: 600, color: 'var(--text)' }}>
            No sites yet
          </div>
          <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
            Create your first site to get started
          </div>
          <button
            onClick={() => navigate('/sites/new')}
            style={{
              marginTop: 8,
              padding: '10px 24px',
              background: 'var(--primary)',
              color: '#0a1a14',
              fontWeight: 600,
              fontSize: 13,
              borderRadius: 'var(--radius-sm)',
              cursor: 'pointer',
              border: 'none',
              fontFamily: 'var(--font-body)',
            }}
          >
            + Add Site
          </button>
        </div>
      </Layout>
    )
  }

  return (
    <Layout title="Dashboard">
      {/* Summary row */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(4, 1fr)',
          gap: 14,
        }}
        className="fade-up-1"
      >
        <SummaryCard label="Sites" value={totalSites} />
        <SummaryCard label="Avg Health" value={85} unit="/ 100" accent />
        <SummaryCard label="Active Alerts" value={0} color="var(--warn)" />
        <SummaryCard label="Data Points Today" value="—" />
      </div>

      {/* Per-site device grids */}
      <AllDevicesGrid sites={sites} deviceTypes={deviceTypes} />
    </Layout>
  )
}
