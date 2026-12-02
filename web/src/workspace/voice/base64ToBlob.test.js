import { describe, expect, it } from 'vitest'
import { base64ToBlob } from './base64ToBlob.js'

describe('base64ToBlob', () => {
  it('decodes base64 to a typed blob', () => {
    const blob = base64ToBlob('YWE=', 'audio/aac')
    expect(blob.type).toBe('audio/aac')
    expect(blob.size).toBe(2)
  })
})