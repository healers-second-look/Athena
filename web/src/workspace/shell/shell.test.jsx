import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { WorkspaceShell } from './WorkspaceShell.jsx'

vi.mock('../auth/AuthProvider.jsx', () => ({
  useAuth: () => ({
    staff: { display_name: 'Dr Test' },
    signOut: vi.fn(),
  }),
}))

vi.mock('../hooks/useMediaQuery.js', () => ({
  useMediaQuery: vi.fn(),
}))

vi.mock('../theme/ThemeProvider.jsx', () => ({
  useTheme: () => ({
    theme: 'light',
    setTheme: vi.fn(),
    themes: ['light', 'dark', 'high-contrast'],
  }),
}))

import { useMediaQuery } from '../hooks/useMediaQuery.js'

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return { ...actual, Outlet: () => <div>outlet</div> }
})

describe('WorkspaceShell layout', () => {
  beforeEach(() => {
    useMediaQuery.mockReturnValue(false)
  })

  it('renders top bar with doctor name on desktop', () => {
    render(
      <MemoryRouter>
        <WorkspaceShell />
      </MemoryRouter>,
    )
    expect(screen.getByLabelText('Dr Test')).toBeInTheDocument()
    expect(screen.getByText('outlet')).toBeInTheDocument()
  })

  it('uses compact layout below 900px', () => {
    useMediaQuery.mockReturnValue(true)
    const { container } = render(
      <MemoryRouter>
        <WorkspaceShell />
      </MemoryRouter>,
    )
    expect(container.querySelector('.ws-shell--compact')).toBeTruthy()
  })
})