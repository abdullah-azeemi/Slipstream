import { describe, expect, it } from 'vitest'
import { plainPreview } from './utils'

describe('plainPreview', () => {
  it('drops bold, headings and list noise from an agent answer', () => {
    const md = "Hamilton's degradation:\n1. **Stint 1 (Medium Tyres)**:\n   - Fuel-corrected: **+0.045 s/lap**"
    expect(plainPreview(md)).toBe("Hamilton's degradation: 1. Stint 1 (Medium Tyres): - Fuel-corrected: +0.045 s/lap")
  })

  it('flattens a markdown table and keeps link text', () => {
    const md = '### Comparison\n| Driver | Lap |\n|---|---|\n| VER | 98.1 |\nSee [the race](/sessions/1).'
    expect(plainPreview(md)).toBe('Comparison Driver Lap VER 98.1 See the race.')
  })
})
