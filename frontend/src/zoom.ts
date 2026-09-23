/**
 * PDF zoom model.
 *
 * `width` / `page` are fit modes that keep the page inside the viewport, so the
 * reader never needs a horizontal scrollbar. A number is an explicit percentage
 * where 100% renders the page at its natural size; anything wider than the
 * viewport scrolls sideways on purpose.
 */
export type ZoomValue = 'width' | 'page' | number

export const ZOOM_PRESETS = [50, 75, 100, 125, 150, 200, 300, 400, 800]

export const FIT_ZOOM_OPTIONS: { value: 'width' | 'page'; label: string }[] = [
  { value: 'width', label: '自身尺寸' },
  { value: 'page', label: '页面尺寸' },
]

const ZOOM_STORAGE_KEY = 'ai-paper-reader.pdf-zoom'

export function zoomLabel(value: ZoomValue): string {
  return typeof value === 'number' ? `${value}%` : value === 'width' ? '自身尺寸' : '页面尺寸'
}

function isZoomValue(value: unknown): value is ZoomValue {
  return value === 'width' || value === 'page' ||
    (typeof value === 'number' && ZOOM_PRESETS.includes(value))
}

export function loadZoom(): ZoomValue {
  try {
    const stored = window.localStorage.getItem(ZOOM_STORAGE_KEY)
    if (stored === null) return 'width'
    if (stored === 'width' || stored === 'page') return stored
    const numeric = Number(stored)
    if (isZoomValue(numeric)) return numeric
  } catch {
    // Private mode or a blocked storage API: fall back to the default.
  }
  return 'width'
}

export function saveZoom(value: ZoomValue): void {
  try {
    window.localStorage.setItem(ZOOM_STORAGE_KEY, String(value))
  } catch {
    // Persisting the preference is optional; never block the UI on it.
  }
}

/**
 * Steps to the next preset relative to the percentage currently on screen.
 * Fit modes have no preset of their own, so their effective percentage is
 * passed in and the first step lands on the neighbouring preset instead of
 * jumping to an extreme.
 */
export function stepZoom(currentPercent: number, delta: number): ZoomValue {
  if (delta > 0) {
    return ZOOM_PRESETS.find((preset) => preset > currentPercent + 0.5)
      ?? ZOOM_PRESETS[ZOOM_PRESETS.length - 1]
  }
  const smaller = [...ZOOM_PRESETS].reverse().find((preset) => preset < currentPercent - 0.5)
  return smaller ?? ZOOM_PRESETS[0]
}

/* ------------------------------------------------------------------ *
 * Thumbnail scale (side panel)
 * ------------------------------------------------------------------ */

export const MIN_THUMB_WIDTH = 76
export const MAX_THUMB_WIDTH = 420
export const DEFAULT_THUMB_WIDTH = 120

/**
 * Gap between the panel's inner width and the page thumbnail it holds: the
 * list's horizontal padding plus the active-page marker on the left.
 */
export const PANEL_TO_THUMB_INSET = 26

/** Horizontal gap between thumbnail columns, must match `.pdf-thumb-document`. */
export const THUMB_COLUMN_GAP = 12

/**
 * A column narrower than this stops being readable, so a wider panel buys
 * another column instead of one ever-larger column.
 */
export const THUMB_COLUMN_WIDTH = 150

export const MAX_THUMB_COLUMNS = 3

export function clampThumbWidth(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_THUMB_WIDTH
  return Math.min(Math.max(Math.round(value), MIN_THUMB_WIDTH), MAX_THUMB_WIDTH)
}

export interface ThumbLayout {
  columns: number
  /** Width of one thumbnail; the grid divides the panel into `columns` of it. */
  width: number
}

/**
 * How the panel's width turns into thumbnail columns: one column while it is
 * narrow, two or three once it is wide enough to keep every thumbnail legible.
 */
export function thumbLayout(panelWidth: number): ThumbLayout {
  const available = Math.max(MIN_THUMB_WIDTH, clampPanelWidth(panelWidth) - PANEL_TO_THUMB_INSET)
  const wanted = Math.round(available / THUMB_COLUMN_WIDTH)
  const columns = Math.min(Math.max(wanted, 1), MAX_THUMB_COLUMNS)
  const width = Math.floor((available - (columns - 1) * THUMB_COLUMN_GAP) / columns)
  return { columns, width: clampThumbWidth(width) }
}

/* ------------------------------------------------------------------ *
 * Side panel width (draggable)
 * ------------------------------------------------------------------ */

export const MIN_PANEL_WIDTH = 148
/**
 * Wide enough for three comfortable thumbnail columns (`THUMB_COLUMN_WIDTH`
 * each); the page area keeps its own `min-width: 0` and simply takes the rest.
 */
export const MAX_PANEL_WIDTH = 760
export const DEFAULT_PANEL_WIDTH = 182
export const PANEL_WIDTH_KEY_STEP = 16
export const PANEL_WIDTH_SLIDER_STEP = 4

const PANEL_WIDTH_KEY = 'ai-paper-reader.panel-width'

export function clampPanelWidth(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_PANEL_WIDTH
  return Math.min(Math.max(Math.round(value), MIN_PANEL_WIDTH), MAX_PANEL_WIDTH)
}

export function loadPanelWidth(): number {
  try {
    const stored = Number(window.localStorage.getItem(PANEL_WIDTH_KEY))
    if (Number.isFinite(stored) && stored > 0) return clampPanelWidth(stored)
  } catch {
    // Private mode or a blocked storage API: fall back to the default.
  }
  return DEFAULT_PANEL_WIDTH
}

export function savePanelWidth(width: number): void {
  try {
    window.localStorage.setItem(PANEL_WIDTH_KEY, String(width))
  } catch {
    // Persisting the preference is optional; never block the UI on it.
  }
}
