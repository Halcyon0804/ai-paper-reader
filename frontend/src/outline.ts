import type { PDFDocumentProxy } from 'pdfjs-dist'
import type { PaperPage } from './api'

/**
 * Outline model for the reader side panel.
 *
 * Two sources are supported because most arXiv PDFs ship without bookmarks:
 *   - `pdf`  the document's own outline (书签), resolved to real page numbers
 *   - `text` a best-effort section list inferred from the parsed page text
 */
export interface OutlineEntry {
  id: string
  title: string
  pageNumber: number | null
  level: number
}

export type OutlineSource = 'pdf' | 'text' | 'none'

interface RawOutlineItem {
  title?: string
  dest?: unknown
  items?: RawOutlineItem[]
}

type DestinationRef = Parameters<PDFDocumentProxy['getPageIndex']>[0]

const MAX_ENTRIES = 400

async function resolveDestination(pdf: PDFDocumentProxy, dest: unknown): Promise<number | null> {
  if (dest === null || dest === undefined) return null
  try {
    const resolved = typeof dest === 'string' ? await pdf.getDestination(dest) : dest
    if (!Array.isArray(resolved) || resolved.length === 0) return null
    const target = resolved[0]
    if (typeof target === 'number') return target + 1
    if (target && typeof target === 'object') {
      const index = await pdf.getPageIndex(target as DestinationRef)
      return index + 1
    }
  } catch {
    return null
  }
  return null
}

/** Reads the document's own outline, if the PDF embeds one. */
export async function buildOutlineFromPdf(pdf: PDFDocumentProxy): Promise<OutlineEntry[]> {
  let raw: unknown
  try {
    raw = await pdf.getOutline()
  } catch {
    return []
  }
  if (!Array.isArray(raw) || raw.length === 0) return []

  const entries: OutlineEntry[] = []
  const walk = async (items: RawOutlineItem[], level: number): Promise<void> => {
    for (const item of items) {
      if (entries.length >= MAX_ENTRIES) return
      const title = String(item.title ?? '').replace(/\s+/g, ' ').trim()
      if (title) {
        entries.push({
          id: `pdf-${entries.length}`,
          title,
          pageNumber: await resolveDestination(pdf, item.dest),
          level: Math.min(level, 4),
        })
      }
      if (Array.isArray(item.items) && item.items.length > 0) {
        await walk(item.items, level + 1)
      }
    }
  }
  await walk(raw as RawOutlineItem[], 0)
  return entries
}

/* ------------------------------------------------------------------ *
 * Text-inferred outline
 * ------------------------------------------------------------------ */

/**
 * Canonical section names. Both the title-case and the ALL-CAPS form are
 * accepted, because CVPR-style papers use "1. Introduction" while ICLR-style
 * papers extract as "1" + "INTRODUCTION". Strict casing also keeps lowercase
 * table headers such as "method" out of the outline.
 */
const SECTION_NAMES = [
  'Abstract', 'Introduction', 'Related Work', 'Related Works', 'Background',
  'Preliminaries', 'Method', 'Methods', 'Methodology', 'Approach', 'Model',
  'Architecture', 'Experiments', 'Experimental Setup', 'Experiment Details',
  'Evaluation', 'Results', 'Results and Analysis', 'Analysis', 'Ablation Study',
  'Discussion', 'Conclusion', 'Conclusions', 'Limitations', 'Future Work',
  'References', 'Bibliography', 'Appendix', 'Acknowledgements', 'Acknowledgments',
]

const SECTION_FORMS = new Set<string>()
for (const name of SECTION_NAMES) {
  SECTION_FORMS.add(name)
  SECTION_FORMS.add(name.toUpperCase())
}

const NUMBERED_HEADING = /^(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+(\S.*)$/

const HEADING_MIN_LENGTH = 3
const HEADING_MAX_WORDS = 12
const TITLE_MAX_LENGTH = 60

interface HeadingCandidate {
  parts: number[]
  title: string
  pageNumber: number
}

function isSectionName(line: string): boolean {
  if (SECTION_FORMS.has(line)) return true
  // "A Appendix" / "B APPENDIX" letter prefixes.
  const stripped = line.replace(/^[A-Z]\s+/, '')
  return stripped !== line && SECTION_FORMS.has(stripped)
}

/** Headings are noun phrases; "1. We propose a method" is a list item. */
const SENTENCE_WORDS = /\b(?:is|are|was|were|be|been|being|we|our|us|you|they|it|its|this|that|these|those|has|have|had|can|could|will|would|should|may|might|must|not|also|however|therefore)\b/i

/** Headings are short, unpunctuated and free of digits; body text is not. */
function looksLikeTitle(text: string): boolean {
  if (text.length < HEADING_MIN_LENGTH || text.length > TITLE_MAX_LENGTH) return false
  if (/[,;:."'()[\]{}]/.test(text)) return false
  if (/\d/.test(text)) return false
  if (SENTENCE_WORDS.test(text)) return false
  if (!/^\p{Lu}/u.test(text)) return false
  return text.split(' ').length <= HEADING_MAX_WORDS
}

function headingCandidate(line: string, pageNumber: number): HeadingCandidate | null {
  if (line.length < HEADING_MIN_LENGTH || line.length > 90) return null
  if (/@|https?:/.test(line)) return null

  const numbered = NUMBERED_HEADING.exec(line)
  if (numbered) {
    const [, number, rest] = numbered
    if (looksLikeTitle(rest)) {
      return { parts: number.split('.').map((part) => Number(part)), title: `${number} ${rest}`, pageNumber }
    }
  }
  if (isSectionName(line)) return { parts: [], title: line, pageNumber }
  return null
}

/**
 * Both numbered headings and body enumerations look like "1 Something", so a
 * single regex cannot tell them apart. Numbered sections are therefore kept
 * only when their numbers form a run of 1, 2, 3 … in page order, which body
 * lists almost never do.
 */
function keepNumberedRun(candidates: HeadingCandidate[]): HeadingCandidate[] {
  const firstSeen = new Map<string, HeadingCandidate>()
  for (const candidate of candidates) {
    if (candidate.parts.length === 0) continue
    const key = candidate.parts.join('.')
    if (!firstSeen.has(key)) firstSeen.set(key, candidate)
  }

  const topLevel = [...firstSeen.entries()]
    .filter(([key]) => !key.includes('.'))
    .map(([, candidate]) => candidate)
    .sort((left, right) => left.pageNumber - right.pageNumber)

  const run = new Set<number>()
  let expected = 1
  for (const candidate of topLevel) {
    if (candidate.parts[0] !== expected) continue
    run.add(candidate.parts[0])
    expected += 1
  }
  if (run.size < 2) return []

  return [...firstSeen.values()].filter((candidate) => run.has(candidate.parts[0]))
}

/**
 * Best-effort section list for PDFs without an embedded outline. Only used as a
 * fallback, and only reported when it finds a plausible number of sections.
 */
export function inferOutlineFromPages(pages: PaperPage[]): OutlineEntry[] {
  const candidates: HeadingCandidate[] = []
  for (const page of [...pages].sort((left, right) => left.pdf_page_number - right.pdf_page_number)) {
    if (!page.has_text) continue
    for (const rawLine of page.text.split('\n')) {
      const candidate = headingCandidate(rawLine.replace(/\s+/g, ' ').trim(), page.pdf_page_number)
      if (candidate) candidates.push(candidate)
    }
  }

  const numbered = keepNumberedRun(candidates)
  const numberedIds = new Set(numbered.map((candidate) => `${candidate.title}@${candidate.pageNumber}`))
  const kept: HeadingCandidate[] = []
  const seen = new Set<string>()
  for (const candidate of candidates) {
    const isNumbered = candidate.parts.length > 0
    if (isNumbered && !numberedIds.has(`${candidate.title}@${candidate.pageNumber}`)) continue
    const key = candidate.title.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    kept.push(candidate)
  }

  if (kept.length < 3) return []
  kept.sort((left, right) => left.pageNumber - right.pageNumber)
  return kept.slice(0, MAX_ENTRIES).map((candidate, index) => ({
    id: `text-${index}`,
    title: candidate.title,
    pageNumber: candidate.pageNumber,
    level: Math.max(0, Math.min(candidate.parts.length - 1, 2)),
  }))
}
