'use client'

import React from 'react'
import { C } from '@/components/telemetry/telemetry-ui'

interface SectorCardProps {
  label: string
  time: string | number
  delta?: number | string | null
  color: string
}


export default function SectorCard({ label, time, delta, color }: SectorCardProps) {
  const isNegative = typeof delta === 'number' ? delta < 0 : String(delta).startsWith('-')
  const deltaValue = typeof delta === 'number' ? (delta / 1000).toFixed(3) : delta

  return (
    <div style={{
      background: C.surface,
      border: `1px solid ${C.border}`,
      borderRadius: '20px',
      padding: '20px',
      position: 'relative',
      overflow: 'hidden',
      boxShadow: '0 8px 30px rgba(0,0,0,0.03)',
      flex: 1,
      minWidth: '200px'
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '12px' }}>
        <span style={{ 
          fontSize: '10px', 
          fontFamily: 'inherit', 
          fontWeight: 700, 
          letterSpacing: '0.12em', 
          textTransform: 'uppercase', 
          color: C.textDim 
        }}>
          {label}
        </span>
        {delta != null && (
          <div style={{
            background: isNegative ? `${C.timingGain}15` : C.surfaceAlt,
            color: isNegative ? C.timingGain : C.textMid,
            padding: '2px 8px',
            borderRadius: '6px',
            fontSize: '10px',
            fontFamily: 'var(--font-geist-mono), ui-monospace, monospace',
            fontWeight: 700
          }}>
            {isNegative ? '' : '+'}{deltaValue}s
          </div>
        )}
      </div>

      <div style={{ 
        fontSize: '24px', 
        fontFamily: 'inherit', 
        fontWeight: 700, 
        color: C.textBright, 
        letterSpacing: '-0.03em', 
        lineHeight: 1 
      }}>
        {typeof time === 'number' ? (time / 1000).toFixed(3) : time}
      </div>

      <div style={{ 
        marginTop: '20px', 
        height: '4px', 
        background: `${color}20`, 
        borderRadius: '2px',
        overflow: 'hidden'
      }}>
        <div style={{ 
          width: '40%', // Decorative progress
          height: '100%', 
          background: color,
          borderRadius: '2px'
        }} />
      </div>
    </div>
  )
}
