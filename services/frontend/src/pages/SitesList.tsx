import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Layout } from '../components/Layout'
import { sitesApi } from '../api/sites'

export const SitesList: React.FC = () => {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [showForm, setShowForm] = useState(false)
  const [name, setName] = useState('')
  const [edgeId, setEdgeId] = useState('')
  const [address, setAddress] = useState('')

  const { data: sites = [], isLoading } = useQuery({
    queryKey: ['sites'],
    queryFn: sitesApi.list,
  })

  const createMutation = useMutation({
    mutationFn: sitesApi.create,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sites'] })
      setShowForm(false)
      setName('')
      setEdgeId('')
      setAddress('')
    },
  })

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim() || !edgeId.trim()) return
    createMutation.mutate({
      name: name.trim(),
      edge_id: edgeId.trim(),
      address: address.trim() || undefined,
    })
  }

  const inputStyle: React.CSSProperties = {
    width: '100%',
    padding: '10px 12px',
    background: 'var(--surface2)',
    border: '1px solid var(--border)',
    borderRadius: 'var(--radius-sm)',
    fontSize: 13,
    color: 'var(--text)',
    fontFamily: 'var(--font-body)',
    outline: 'none',
  }

  return (
    <Layout title="Sites">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
          {sites.length} {sites.length === 1 ? 'site' : 'sites'} configured
        </div>
        <button
          onClick={() => setShowForm(!showForm)}
          style={{
            padding: '8px 16px',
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

      {/* Create form */}
      {showForm && (
        <div
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--primary-mid)',
            borderRadius: 'var(--radius)',
            padding: 20,
            animation: 'fadeUp 0.2s ease',
          }}
        >
          <div style={{ fontSize: 14, fontWeight: 600, marginBottom: 16 }}>New Site</div>
          <form onSubmit={handleCreate}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
                  Site Name *
                </label>
                <input
                  style={inputStyle}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Plant A — Building 2"
                  required
                  autoFocus
                />
              </div>
              <div>
                <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
                  Edge ID * <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10 }}>(MQTT client ID)</span>
                </label>
                <input
                  style={inputStyle}
                  value={edgeId}
                  onChange={(e) => setEdgeId(e.target.value)}
                  placeholder="edge-site-001"
                  required
                />
              </div>
              <div style={{ gridColumn: '1 / -1' }}>
                <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>
                  Address
                </label>
                <input
                  style={inputStyle}
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="Bangkok, Thailand"
                />
              </div>
            </div>
            <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
              <button
                type="submit"
                disabled={createMutation.isPending}
                style={{
                  padding: '9px 20px',
                  background: 'var(--primary)',
                  color: '#0a1a14',
                  fontWeight: 600,
                  fontSize: 13,
                  borderRadius: 'var(--radius-sm)',
                  cursor: 'pointer',
                  border: 'none',
                  fontFamily: 'var(--font-body)',
                  opacity: createMutation.isPending ? 0.7 : 1,
                }}
              >
                {createMutation.isPending ? 'Creating…' : 'Create Site'}
              </button>
              <button
                type="button"
                onClick={() => setShowForm(false)}
                style={{
                  padding: '9px 16px',
                  background: 'var(--surface2)',
                  color: 'var(--text-muted)',
                  fontWeight: 500,
                  fontSize: 13,
                  borderRadius: 'var(--radius-sm)',
                  cursor: 'pointer',
                  border: '1px solid var(--border)',
                  fontFamily: 'var(--font-body)',
                }}
              >
                Cancel
              </button>
            </div>
            {createMutation.isError && (
              <div style={{ marginTop: 8, fontSize: 12, color: 'var(--danger)' }}>
                {createMutation.error?.message}
              </div>
            )}
          </form>
        </div>
      )}

      {/* Sites list */}
      {isLoading ? (
        <div style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 48 }}>
          Loading…
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {sites.map((site, i) => (
            <div
              key={site.id}
              onClick={() => navigate(`/sites/${site.id}`)}
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border)',
                borderRadius: 'var(--radius)',
                padding: '16px 20px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                cursor: 'pointer',
                transition: 'border-color 0.15s, box-shadow 0.15s',
                animation: `fadeUp 0.3s ease ${0.05 + i * 0.05}s both`,
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.borderColor = 'var(--primary)'
                e.currentTarget.style.boxShadow = 'var(--shadow-md)'
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.borderColor = 'var(--border)'
                e.currentTarget.style.boxShadow = 'none'
              }}
            >
              <div>
                <div style={{ fontSize: 14, fontWeight: 600 }}>{site.name}</div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                  {site.address ?? 'No location'} · TZ: {site.timezone}
                </div>
                <div
                  style={{
                    fontSize: 10,
                    color: 'var(--text-light)',
                    fontFamily: 'var(--font-mono)',
                    marginTop: 4,
                  }}
                >
                  {site.edges?.[0]?.edge_id ?? '—'}
                </div>
              </div>
              <span style={{ color: 'var(--primary)', fontSize: 18 }}>→</span>
            </div>
          ))}
          {sites.length === 0 && !showForm && (
            <div
              style={{
                textAlign: 'center',
                padding: 64,
                color: 'var(--text-muted)',
                fontSize: 13,
              }}
            >
              No sites yet — click Add Site to get started.
            </div>
          )}
        </div>
      )}
    </Layout>
  )
}
