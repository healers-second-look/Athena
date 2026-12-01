import { render, screen } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import {
  LegacyCaseRedirect,
  LegacyFindingRedirect,
  LegacyQueueRedirect,
  LegacyTimelineRedirect,
} from './legacyRedirects.jsx'

describe('legacy route redirects', () => {
  it('maps /cases/:id to workspace overview', () => {
    render(
      <MemoryRouter initialEntries={['/cases/breast-demo']}>
        <Routes>
          <Route path="/cases/:id" element={<LegacyCaseRedirect />} />
          <Route path="/w/cases/:id/*" element={<div>workspace</div>} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('workspace')).toBeInTheDocument()
  })

  it('maps queue and timeline paths', () => {
    const { unmount } = render(
      <MemoryRouter initialEntries={['/cases/x/queue']}>
        <Routes>
          <Route path="/cases/:id/queue" element={<LegacyQueueRedirect />} />
          <Route path="/w/cases/:id/review" element={<div>review</div>} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('review')).toBeInTheDocument()
    unmount()
    render(
      <MemoryRouter initialEntries={['/cases/x/timeline']}>
        <Routes>
          <Route path="/cases/:id/timeline" element={<LegacyTimelineRedirect />} />
          <Route path="/w/cases/:id/timeline" element={<div>timeline</div>} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('timeline')).toBeInTheDocument()
  })

  it('maps findings to patients list', () => {
    render(
      <MemoryRouter initialEntries={['/findings/f1']}>
        <Routes>
          <Route path="/findings/:id" element={<LegacyFindingRedirect />} />
          <Route path="/w/" element={<div>patients</div>} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('patients')).toBeInTheDocument()
  })
})