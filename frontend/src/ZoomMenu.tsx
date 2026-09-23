import { useEffect, useRef, useState } from 'react'
import { FIT_ZOOM_OPTIONS, ZOOM_PRESETS, zoomLabel } from './zoom'
import type { ZoomValue } from './zoom'

type ZoomMenuProps = {
  value: ZoomValue
  /** Percentage currently on screen, including what a fit mode resolved to. */
  effectivePercent: number
  onChange: (value: ZoomValue) => void
  onStep: (delta: number) => void
}

/**
 * Zoom control for the PDF page: a preset menu plus the −/+ nudge buttons, so
 * a reader can either pick an exact percentage or walk the presets.
 */
export default function ZoomMenu({ value, effectivePercent, onChange, onStep }: ZoomMenuProps) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const isFit = typeof value !== 'number'
  const smallest = ZOOM_PRESETS[0]
  const largest = ZOOM_PRESETS[ZOOM_PRESETS.length - 1]

  useEffect(() => {
    if (!open) return
    const handlePointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open])

  const select = (next: ZoomValue) => {
    onChange(next)
    setOpen(false)
  }

  return (
    <div className={`zoom-menu ${open ? 'is-open' : ''}`} ref={rootRef}>
      <button
        type="button"
        className="zoom-trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        title={`当前显示比例约 ${effectivePercent}%`}
        onClick={() => setOpen((current) => !current)}
      >
        <strong>{zoomLabel(value)}</strong>
        {isFit && <small>{effectivePercent}%</small>}
        <span aria-hidden="true">▾</span>
      </button>
      <button
        type="button"
        className="zoom-step"
        aria-label="缩小页面"
        disabled={isFit ? effectivePercent <= smallest : value <= smallest}
        onClick={() => onStep(-1)}
      >
        −
      </button>
      <button
        type="button"
        className="zoom-step"
        aria-label="放大页面"
        disabled={isFit ? effectivePercent >= largest : value >= largest}
        onClick={() => onStep(1)}
      >
        ＋
      </button>

      {open && (
        <div className="zoom-popup" role="menu" aria-label="页面缩放">
          {FIT_ZOOM_OPTIONS.map((option) => (
            <button
              type="button"
              role="menuitemradio"
              aria-checked={value === option.value}
              className={value === option.value ? 'is-active' : ''}
              key={option.value}
              onClick={() => select(option.value)}
            >
              {option.label}
            </button>
          ))}
          <span className="zoom-popup-divider" role="separator" />
          {ZOOM_PRESETS.map((preset) => (
            <button
              type="button"
              role="menuitemradio"
              aria-checked={value === preset}
              className={value === preset ? 'is-active' : ''}
              key={preset}
              onClick={() => select(preset)}
            >
              {preset}%
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
