import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const pending = []
vi.mock('../../../data/useResource.js', () => ({
  uploadCaseDocument: vi.fn(
    () =>
      new Promise((resolve) => {
        pending.push(resolve)
      }),
  ),
}))

import { uploadCaseDocument } from '../../../data/useResource.js'
import { UploadPanel } from './UploadPanel.jsx'

const processed = (n, extra = {}) => ({ status: 'processed', proposal_counts: { pending: n }, ...extra })

describe('UploadPanel queue', () => {
  beforeEach(() => {
    window.matchMedia = vi.fn(() => ({
      matches: false,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
    }))
  })

  it('reads reports one at a time and words the result plainly', async () => {
    const { container } = render(<UploadPanel open caseId="c1" onClose={() => {}} />)
    const input = container.querySelector('input[type=file]')
    const files = [new File(['a'], 'a.vcf'), new File(['b'], 'b.csv')]
    fireEvent.change(input, { target: { files } })

    await act(async () => {})
    expect(uploadCaseDocument).toHaveBeenCalledTimes(1)
    expect(screen.getByText(/read one at a time/i)).toBeInTheDocument()

    await act(async () => {
      pending.shift()(processed(1, { redaction_counts: { NAME: 1, ID: 2 } }))
    })
    expect(uploadCaseDocument).toHaveBeenCalledTimes(2)
    expect(screen.getByText('1 fact to review')).toBeInTheDocument()
    expect(
      screen.getByText('3 identifiers hidden before any model read it (name, ID number)'),
    ).toBeInTheDocument()

    await act(async () => {
      pending.shift()(processed(4, { conflicts: 1, status_detail: 'model_unavailable:extract_vision' }))
    })
    expect(screen.getByText('4 facts to review · 1 in conflict')).toBeInTheDocument()
    expect(screen.getByText(/without the image model/i)).toBeInTheDocument()
  })
})
