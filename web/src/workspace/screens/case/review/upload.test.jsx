import { describe, expect, it, vi } from 'vitest'
import { uploadCaseDocument } from '../../../data/useResource.js'

vi.mock('../../../api/http.js', () => ({
  request: vi.fn(() => Promise.resolve({ status: 'processed' })),
}))

import { request } from '../../../api/http.js'

describe('uploadCaseDocument', () => {
  it('sends known_identifiers only in multipart body', async () => {
    const file = new File(['x'], 'lab.txt', { type: 'text/plain' })
    await uploadCaseDocument('case-1', file, { known_identifiers: 'Name One\n999' })
    const opts = request.mock.calls[0][2]
    expect(opts.form.get('known_identifiers')).toBe('Name One\n999')
    expect(opts.form.get('file')).toBeTruthy()
  })
})