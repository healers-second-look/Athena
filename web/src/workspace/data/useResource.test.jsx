import { act, render, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/http.js', () => ({
  http: { get: vi.fn() },
  request: vi.fn(),
}))

import { http } from '../api/http.js'
import { useCase, useChanges, useProposalCounts, useProposals } from './useResource.js'

function CaseProbe({ id }) {
  const { data } = useCase(id)
  return <div data-testid="label">{data?.label ?? ''}</div>
}

function ChangesProbe({ id }) {
  useChanges(id)
  return null
}

afterEach(() => vi.clearAllMocks())

describe('useFetch', () => {
  it('fetches once per path and does not refetch after data arrives', async () => {
    http.get.mockImplementation(async () => ({ label: `L${http.get.mock.calls.length}` }))
    const { getByTestId } = render(
      <StrictMode>
        <CaseProbe id="c1" />
      </StrictMode>,
    )
    await waitFor(() => expect(getByTestId('label').textContent).not.toBe(''))
    await new Promise((r) => setTimeout(r, 50))
    // StrictMode mounts twice; the shared in-flight request is reused.
    expect(http.get.mock.calls.length).toBeLessThanOrEqual(2)
  })

  it('asks for changes since the doctor last looked', async () => {
    http.get.mockResolvedValue({ changes: [] })
    render(<ChangesProbe id="c9" />)
    await waitFor(() => expect(http.get).toHaveBeenCalled())
    expect(http.get.mock.calls[0][0]).toBe('/api/cases/c9/changes?since=seen')
  })
})

describe('shared proposal refresh', () => {
  it('updates the strip counts when the review queue reloads its proposals', async () => {
    let pending = 3
    http.get.mockImplementation(async () =>
      Array.from({ length: pending }, (_, i) => ({ id: `p${i}`, status: 'pending' })),
    )
    let reviewRefresh
    function Strip() {
      const { data } = useProposalCounts('c9')
      return <div data-testid="count">{data.pending}</div>
    }
    function Queue() {
      reviewRefresh = useProposals('c9').revalidate
      return null
    }
    const { getByTestId } = render(
      <>
        <Strip />
        <Queue />
      </>,
    )
    await waitFor(() => expect(getByTestId('count').textContent).toBe('3'))
    pending = 1
    await act(async () => {
      await reviewRefresh({ force: true })
    })
    await waitFor(() => expect(getByTestId('count').textContent).toBe('1'))
  })
})
