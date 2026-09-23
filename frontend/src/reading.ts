/**
 * Reading scale for the paper reader.
 *
 * Two independent sizes are exposed, because reading a PDF page and reading a
 * generated translation are different tasks:
 *   - `reading` drives the reflowed PDF text (原文 / 文本模式)
 *   - `result` drives translations, answers, evidence and notes in the right panel
 *
 * Both use the discrete "号" steps translation tools put in their size menu,
 * so the numbers a user sees here match what they already expect.
 */
export type ReadingSize = number

export const READING_SIZE_OPTIONS: ReadingSize[] = [12, 14, 16, 18, 20, 22, 24, 26]

export const MIN_READING_SIZE = READING_SIZE_OPTIONS[0]
export const MAX_READING_SIZE = READING_SIZE_OPTIONS[READING_SIZE_OPTIONS.length - 1]

export const DEFAULT_READING_SIZE: ReadingSize = 16
export const DEFAULT_RESULT_SIZE: ReadingSize = 18

export type ReadingSizeTarget = 'reading' | 'result'

const STORAGE_KEYS: Record<ReadingSizeTarget, string> = {
  reading: 'ai-paper-reader.reading-size',
  result: 'ai-paper-reader.result-size',
}

const FALLBACKS: Record<ReadingSizeTarget, ReadingSize> = {
  reading: DEFAULT_READING_SIZE,
  result: DEFAULT_RESULT_SIZE,
}

export function readingSizeLabel(size: ReadingSize): string {
  return `${size}号`
}

/** Only the published steps are valid; anything else (including older keys) is rejected. */
export function isReadingSize(value: unknown): value is ReadingSize {
  return typeof value === 'number' && READING_SIZE_OPTIONS.includes(value)
}

export function loadReadingSize(target: ReadingSizeTarget): ReadingSize {
  try {
    const stored = Number(window.localStorage.getItem(STORAGE_KEYS[target]))
    if (isReadingSize(stored)) return stored
  } catch {
    // Private mode or a blocked storage API: fall back to the default.
  }
  return FALLBACKS[target]
}

export function saveReadingSize(target: ReadingSizeTarget, size: ReadingSize): void {
  try {
    window.localStorage.setItem(STORAGE_KEYS[target], String(size))
  } catch {
    // Persisting the preference is optional; never block the UI on it.
  }
}

export function stepReadingSize(current: ReadingSize, delta: number): ReadingSize {
  const index = READING_SIZE_OPTIONS.indexOf(current)
  const from = index === -1 ? READING_SIZE_OPTIONS.indexOf(FALLBACKS.reading) : index
  const next = Math.min(Math.max(from + delta, 0), READING_SIZE_OPTIONS.length - 1)
  return READING_SIZE_OPTIONS[next]
}

export type ReadingMetrics = {
  fontSize: string
  lineHeight: string
  smallSize: string
}

/** Line height loosens for small text and tightens for large text. */
export function readingMetrics(size: ReadingSize): ReadingMetrics {
  return {
    fontSize: `${size}px`,
    lineHeight: size >= 22 ? '1.8' : size >= 18 ? '1.85' : '1.9',
    smallSize: `${Math.max(12, Math.round(size * 0.85))}px`,
  }
}
