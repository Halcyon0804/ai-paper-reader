import { READING_SIZE_OPTIONS, readingSizeLabel } from './reading'
import type { ReadingSize } from './reading'

type ReadingSizeSelectProps = {
  value: ReadingSize
  onChange: (size: ReadingSize) => void
  label: string
  ariaLabel: string
  className?: string
}

/**
 * The 号 size menu shared by the reader toolbar (原文) and the results panel (译文).
 * A native select keeps it keyboard accessible and keeps the numbers visible.
 */
export default function ReadingSizeSelect({
  value,
  onChange,
  label,
  ariaLabel,
  className,
}: ReadingSizeSelectProps) {
  return (
    <label className={`size-select ${className ?? ''}`.trim()} title={ariaLabel}>
      <span className="size-select-label">{label}</span>
      <select
        aria-label={ariaLabel}
        value={String(value)}
        onChange={(event) => onChange(Number(event.target.value) as ReadingSize)}
      >
        {READING_SIZE_OPTIONS.map((size) => (
          <option key={size} value={size}>{readingSizeLabel(size)}</option>
        ))}
      </select>
    </label>
  )
}
