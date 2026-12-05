import { describe, expect, it } from 'vitest'
import { isNavActive } from './nav-active'

describe('isNavActive', () => {
  it('highlights Telemetry, not Sessions, on a session telemetry page', () => {
    expect(isNavActive('/sessions/11234/telemetry', '/telemetry')).toBe(true)
    expect(isNavActive('/sessions/11234/telemetry', '/sessions')).toBe(false)
  })

  it('keeps Sessions active on the session overview', () => {
    expect(isNavActive('/sessions/11234', '/sessions')).toBe(true)
    expect(isNavActive('/sessions', '/sessions')).toBe(true)
  })

  it('never marks in-page anchors as active', () => {
    expect(isNavActive('/', '/#features')).toBe(false)
  })
})
