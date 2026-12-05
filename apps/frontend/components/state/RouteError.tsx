'use client'
import { C } from '@/components/telemetry/telemetry-ui'

interface RouteErrorProps {
  error: Error & { digest?: string }
  reset: () => void
}

export default function RouteError({ reset }: RouteErrorProps) {
  return (
    <div style={{ minHeight: '60vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 48 }}>
      <div style={{ textAlign: 'center', maxWidth: 420 }}>
        <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: '0.14em', color: '#E8002D', textTransform: 'uppercase', marginBottom: 12 }}>
          Something went wrong
        </div>
        <h1 style={{ fontFamily: 'inherit', fontSize: 24, fontWeight: 400, color: C.textBright, margin: '0 0 12px' }}>
          We couldn&apos;t load this page
        </h1>
        <p style={{ fontSize: 12, color: C.textMid, lineHeight: 1.6, marginBottom: 24 }}>
          Pitwall hit an unexpected error. Try again, or head back to the dashboard.
        </p>
        <div style={{ display: 'flex', gap: 12, justifyContent: 'center' }}>
          <button
            onClick={reset}
            style={{ background: C.textBright, color: '#FFFFFF', border: 'none', borderRadius: 10, padding: '10px 20px', fontSize: 12, fontWeight: 700, cursor: 'pointer' }}
          >
            Retry
          </button>
          <a
            href="/dashboard"
            style={{ display: 'inline-flex', alignItems: 'center', padding: '10px 20px', fontSize: 12, fontWeight: 700, color: C.textBright, borderRadius: 10, textDecoration: 'none', border: `1px solid ${C.borderMid}` }}
          >
            Dashboard
          </a>
        </div>
      </div>
    </div>
  )
}