import React from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import { Dashboard } from './pages/Dashboard'
import { SitesList } from './pages/SitesList'
import { SitePage } from './pages/SitePage'
import { DeviceDetail } from './pages/DeviceDetail'
import { DeviceSetup } from './pages/DeviceSetup'

export const App: React.FC = () => (
  <Routes>
    <Route path="/" element={<Dashboard />} />
    <Route path="/sites" element={<SitesList />} />
    <Route path="/sites/new" element={<Navigate to="/sites" replace />} />
    <Route path="/sites/:siteId" element={<SitePage />} />
    <Route path="/sites/:siteId/devices/new" element={<DeviceSetup />} />
    <Route path="/devices/:deviceId" element={<DeviceDetail />} />
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes>
)
