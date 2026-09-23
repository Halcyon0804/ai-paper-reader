/**
 * Per-document reading position.
 *
 * Kept in localStorage instead of the backend: it is a per-device convenience,
 * not part of the paper's data, and it should survive a reload without a round
 * trip. The map is capped so it cannot grow without bound.
 */
const STORAGE_KEY = 'ai-paper-reader.read-positions'
const MAX_ENTRIES = 80

type PositionMap = Record<string, number>

function readAll(): PositionMap {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return {}
    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
    const positions: PositionMap = {}
    for (const [key, value] of Object.entries(parsed as Record<string, unknown>)) {
      if (typeof value === 'number' && Number.isInteger(value) && value > 0) positions[key] = value
    }
    return positions
  } catch {
    return {}
  }
}

export function loadReadPosition(documentId: string): number | null {
  const positions = readAll()
  return positions[documentId] ?? null
}

export function saveReadPosition(documentId: string, pageNumber: number): void {
  if (!Number.isInteger(pageNumber) || pageNumber < 1) return
  try {
    const positions = readAll()
    if (positions[documentId] === pageNumber) return
    positions[documentId] = pageNumber
    const keys = Object.keys(positions)
    if (keys.length > MAX_ENTRIES) {
      for (const key of keys.slice(0, keys.length - MAX_ENTRIES)) delete positions[key]
    }
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(positions))
  } catch {
    // Private mode or a blocked storage API: remembering the page is optional.
  }
}
