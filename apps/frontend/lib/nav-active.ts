/**
 * Which top nav link a path belongs to. Session telemetry lives under /sessions/<key>/telemetry,
 * but readers reach it from Telemetry, so it highlights Telemetry rather than Sessions.
 */
export function isNavActive(pathname: string, href: string): boolean {
  if (href.startsWith('/#')) return false
  if (/^\/sessions\/[^/]+\/telemetry(\/|$)/.test(pathname)) return href === '/telemetry'
  return pathname === href || pathname.startsWith(`${href}/`)
}
