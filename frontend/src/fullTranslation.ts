/**
 * State and helpers for the whole-paper translation window.
 *
 * Translating a paper takes minutes, and a reader will close the window, keep
 * reading, or refresh. Finished pages are therefore written to localStorage as
 * they arrive, keyed by document, so reopening the window resumes rather than
 * starting over.
 */

export interface TranslatedPage {
  pageNumber: number
  text: string
}

const STORAGE_PREFIX = 'ai-paper-reader.full-translation.'

function storageKey(documentId: string): string {
  return `${STORAGE_PREFIX}${documentId}`
}

export function loadTranslatedPages(documentId: string): TranslatedPage[] {
  try {
    const raw = window.localStorage.getItem(storageKey(documentId))
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter((item): item is TranslatedPage => (
        typeof item === 'object'
        && item !== null
        && typeof (item as TranslatedPage).pageNumber === 'number'
        && typeof (item as TranslatedPage).text === 'string'
      ))
      .sort((left, right) => left.pageNumber - right.pageNumber)
  } catch {
    return []
  }
}

export function saveTranslatedPages(documentId: string, pages: TranslatedPage[]): void {
  try {
    window.localStorage.setItem(storageKey(documentId), JSON.stringify(pages))
  } catch {
    // A full or disabled localStorage must not break the translation itself.
  }
}

export function clearTranslatedPages(documentId: string): void {
  try {
    window.localStorage.removeItem(storageKey(documentId))
  } catch {
    // Ignore: nothing depends on the removal succeeding.
  }
}

/** The page shown in the address bar, so a reload resumes the same paper. */
export function documentIdFromLocation(search: string): string | null {
  const value = new URLSearchParams(search).get('doc')
  return value && value.trim() ? value.trim() : null
}

export function translationToMarkdown(title: string, pages: TranslatedPage[]): string {
  const sections = pages
    .map((page) => `## 第 ${page.pageNumber} 页\n\n${page.text.trim()}`)
    .join('\n\n')
  return `# ${title} · 全文翻译\n\n${sections}\n`
}

export function downloadText(filename: string, text: string): void {
  const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** A filesystem-safe file name derived from the paper title. */
export function markdownFilename(title: string): string {
  const cleaned = title.replace(/[\\/:*?"<>|]+/g, '_').replace(/\s+/g, ' ').trim()
  return `${cleaned || 'paper'}-translation.md`
}
