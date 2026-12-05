import { afterEach, describe, expect, it, vi } from 'vitest'
import { authedFetch, setAuthToken } from './auth-token'

afterEach(() => {
  setAuthToken(null)
  vi.unstubAllGlobals()
})

describe('authedFetch', () => {
  it('waits for the Clerk token before sending the request', async () => {
    const fetchMock = vi.fn(async () => new Response('[]'))
    vi.stubGlobal('fetch', fetchMock)

    const pending = authedFetch('http://api/sessions')
    expect(fetchMock).not.toHaveBeenCalled()

    setAuthToken('jwt-1')
    await pending

    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer jwt-1')
  })

  it('keeps the caller options such as the abort signal', async () => {
    const fetchMock = vi.fn(async () => new Response('[]'))
    vi.stubGlobal('fetch', fetchMock)
    setAuthToken('jwt-2')
    const signal = new AbortController().signal

    await authedFetch('http://api/x', { signal })

    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(init.signal).toBe(signal)
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer jwt-2')
  })
})
