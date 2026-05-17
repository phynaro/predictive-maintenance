import React from 'react'
import { Sidebar } from './Sidebar'
import { Topbar, type BreadcrumbItem } from './Topbar'

interface LayoutProps {
  title: string
  breadcrumb?: string | BreadcrumbItem[]
  children: React.ReactNode
}

export const Layout: React.FC<LayoutProps> = ({ title, breadcrumb, children }) => (
  <div style={{ display: 'flex', minHeight: '100vh' }}>
    <Sidebar />
    <main style={{ marginLeft: 240, flex: 1, display: 'flex', flexDirection: 'column', minHeight: '100vh' }}>
      <Topbar title={title} breadcrumb={breadcrumb} />
      <div style={{ padding: '28px 32px', flex: 1, display: 'flex', flexDirection: 'column', gap: 24 }}>
        {children}
      </div>
    </main>
  </div>
)
