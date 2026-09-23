/**
 * Locating the passage a note was created from.
 *
 * A note keeps the exact text the reader selected (`quote`). Re-finding that
 * text is done in two different DOM worlds and both are supported here:
 *
 * - the PDF text layer (original mode): a real DOM `Range` over the rendered
 *   text spans, converted to rectangles drawn over the page;
 * - the reflowed page text (text mode): plain character offsets turned into
 *   `<mark>` elements.
 *
 * Everything is compared after normalising away whitespace and punctuation so
 * line breaks and ligature differences in the PDF do not defeat the match.
 */

export interface NoteAnchor {
  id: number
  pageNumber: number
  quote: string
  color: string
  /** The note itself, shown in the bubble when the highlight is hovered. */
  content: string
}

/** Preview of the note content for the hover bubble. */
export function previewNote(content: string, limit = 280): string {
  const compact = content.replace(/\s+/g, ' ').trim()
  return compact.length > limit ? `${compact.slice(0, limit)}…` : compact
}

export interface NoteHighlightRect {
  left: number
  top: number
  width: number
  height: number
}

export interface NoteHighlightBox {
  id: number
  color: string
  rects: NoteHighlightRect[]
}

/**
 * Union rectangles that sit on the same visual line.
 *
 * A PDF text layer is a stack of absolutely positioned spans — one per text run
 * in the PDF, so a single line of prose is usually 3–5 spans, each a pixel or
 * two off from its neighbours. `Range.getClientRects()` faithfully returns one
 * rectangle per span, and drawing them all produced a pile of small staggered
 * boxes that read as double-vision. Merging touching rectangles per line turns
 * that back into one clean band per line, which is also what a desktop reader
 * shows.
 */
export function mergeRectangles(rects: NoteHighlightRect[], gap = 6): NoteHighlightRect[] {
  if (rects.length < 2) return rects
  const ordered = [...rects].sort((left, right) => left.top - right.top || left.left - right.left)
  const merged: NoteHighlightRect[] = []

  for (const rect of ordered) {
    const last = merged[merged.length - 1]
    // Same line means a near-identical top edge; the tolerance scales with the
    // rect so it still works at 50% and 400% zoom.
    const sameLine = last !== undefined && Math.abs(last.top - rect.top) <= Math.max(2, rect.height * 0.45)
    // A justified line leaves wide word gaps, so the horizontal tolerance has
    // to grow with the glyph size too, otherwise one line becomes two bands.
    const allowedGap = Math.max(gap, rect.height * 0.3)
    if (last !== undefined && sameLine && rect.left <= last.left + last.width + allowedGap) {
      const right = Math.max(last.left + last.width, rect.left + rect.width)
      const bottom = Math.max(last.top + last.height, rect.top + rect.height)
      last.width = right - last.left
      last.height = bottom - last.top
      continue
    }
    merged.push({ ...rect })
  }
  return merged
}

export interface TextMark {
  start: number
  end: number
  className: string
  /** Note id, or null for the temporary evidence highlight. */
  noteId: number | null
}

const searchableCharacter = /[\p{L}\p{N}]/u

export function normalizeForSearch(value: string): string {
  return [...value.normalize('NFKC').toLowerCase()]
    .filter((character) => searchableCharacter.test(character))
    .join('')
}

/** One character of the normalised page text, mapped back to its DOM node. */
interface TextPosition {
  node: Text
  start: number
  end: number
}

interface TextIndex {
  pageText: string
  positions: TextPosition[]
}

/**
 * Flatten a PDF text layer into a searchable string.
 *
 * Each significant character is recorded with the text node and offsets it
 * came from, so a match can be turned straight back into a DOM range.
 */
function buildTextIndex(layer: Element): TextIndex {
  const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT)
  const positions: TextPosition[] = []
  let pageText = ''
  while (walker.nextNode()) {
    const node = walker.currentNode as Text
    let offset = 0
    for (const original of node.data) {
      const normalized = original.normalize('NFKC').toLowerCase()
      for (const character of normalized) {
        if (!searchableCharacter.test(character)) continue
        pageText += character
        positions.push({ node, start: offset, end: offset + original.length })
      }
      offset += original.length
    }
  }
  return { pageText, positions }
}

/** A matched span of the normalised page text. */
interface TextSpan {
  start: number
  end: number
}

/**
 * Split a quote into sentence-sized chunks.
 *
 * A whole-paragraph selection often fails to match the text layer in one go:
 * PDF content streams order their text runs by drawing order, so on a
 * two-column page (or around a figure) the stored order differs from the
 * reading order. Matching sentence by sentence still covers the whole passage.
 */
function splitQuoteForSearch(text: string): string[] {
  const pieces = text.match(/[^.!?。！？；;\n]+[.!?。！？；;]*/gu) ?? []
  return pieces
    .map((piece) => normalizeForSearch(piece))
    .filter((piece) => piece.length > 0)
}

/** Minimum share of the quote a partial match must cover to be used. */
const PARTIAL_COVERAGE = 0.6

/**
 * Resolve a quote to normalised spans of the page text, in the order they
 * appear. Returns nothing when the passage is not on this page at all.
 *
 * `rawText` is the quote as the reader selected it, punctuation included: the
 * normalised form has every separator stripped, so sentences can only be split
 * before normalising.
 */
function locateSpans(pageText: string, rawText: string, minLength: number): TextSpan[] {
  const full = normalizeForSearch(rawText)
  if (!full || full.length < minLength) return []

  // 1. The whole passage, which is what the reader actually selected.
  const direct = pageText.indexOf(full)
  if (direct >= 0) return [{ start: direct, end: direct + full.length }]

  // 2. Sentence by sentence. `cursor` keeps the natural reading order, and the
  //    fallback to a fresh search lets a paragraph whose sentences were stored
  //    out of order still be covered completely.
  const segments = splitQuoteForSearch(rawText)
  if (segments.length > 1) {
    const spans: TextSpan[] = []
    let cursor = 0
    for (const segment of segments) {
      if (segment.length < 8) continue
      let found = pageText.indexOf(segment, cursor)
      if (found < 0) found = pageText.indexOf(segment)
      if (found < 0) continue
      spans.push({ start: found, end: found + segment.length })
      cursor = found + segment.length
    }
    const covered = spans.reduce((sum, span) => sum + (span.end - span.start), 0)
    if (spans.length > 0 && covered / full.length >= PARTIAL_COVERAGE) {
      return spans.sort((left, right) => left.start - right.start)
    }
  }

  // 3. Shrinking prefixes, for a passage the PDF renders with small glyph
  //    differences somewhere in the middle.
  for (const ratio of [0.75, 0.5, 0.3]) {
    const candidate = full.slice(0, Math.floor(full.length * ratio))
    if (candidate.length < minLength) break
    const found = pageText.indexOf(candidate)
    if (found >= 0) return [{ start: found, end: found + candidate.length }]
  }

  // 4. A run of words. Crossing span boundaries inserts nothing in the
  //    normalised text, so this recovers matches the sentence split missed.
  const words = full.match(/[\p{L}\p{N}]+/gu) ?? []
  for (let start = 0; start < Math.min(words.length - 5, 60); start += 3) {
    const candidate = words.slice(start, start + 16).join('')
    if (candidate.length < Math.max(minLength, 24)) continue
    const found = pageText.indexOf(candidate)
    if (found >= 0) return [{ start: found, end: found + candidate.length }]
  }
  return []
}

/**
 * Find every part of `text` that exists in a PDF text layer and return one DOM
 * range per part.
 *
 * `minLength` is lower for note quotes than for retrieved evidence: a reader
 * may select as little as a phrase, and a note that fails to highlight is
 * worse than one that highlights a short common phrase.
 */
export function findTextRanges(layer: Element, text: string, minLength = 12): Range[] {
  const { pageText, positions } = buildTextIndex(layer)
  if (!pageText) return []
  const spans = locateSpans(pageText, text, minLength)

  const ranges: Range[] = []
  for (const span of spans) {
    const first = positions[span.start]
    const last = positions[span.end - 1]
    if (!first || !last) continue
    const range = document.createRange()
    range.setStart(first.node, first.start)
    range.setEnd(last.node, last.end)
    ranges.push(range)
  }
  return ranges
}

/** The first part of `text` found in a PDF text layer, if any. */
export function findTextRange(layer: Element, text: string, minLength = 12): Range | null {
  return findTextRanges(layer, text, minLength)[0] ?? null
}

/**
 * A text-layer span covers the glyph box including its ascent and descent, so
 * painting it whole makes the band noticeably taller than the letters and sit
 * slightly above the baseline. Trimming to the middle of the box puts the
 * colour where a highlighter would actually leave it.
 */
const RECT_TOP_TRIM = 0.14
const RECT_HEIGHT_TRIM = 0.74

/**
 * Turn the ranges covering a passage into merged highlight rectangles.
 *
 * `origin` is the scrollable viewport's own position: client rectangles are
 * viewport-relative, while the overlay is positioned inside the scrolled
 * content, so the scroll offset has to be added back.
 */
export function collectHighlightRects(
  ranges: Range[],
  origin: { left: number; top: number },
  limit = 240,
): NoteHighlightRect[] {
  const rects: NoteHighlightRect[] = []
  for (const range of ranges) {
    for (const rect of range.getClientRects()) {
      if (rect.width <= 1 || rect.height <= 1) continue
      rects.push({
        left: rect.left - origin.left,
        top: rect.top - origin.top + rect.height * RECT_TOP_TRIM,
        width: rect.width,
        height: rect.height * RECT_HEIGHT_TRIM,
      })
      if (rects.length >= limit) break
    }
    if (rects.length >= limit) break
  }
  return mergeRectangles(rects)
}

export interface QuoteSpan {
  start: number
  end: number
}

/**
 * Locate a quote in the reflowed page text.
 *
 * The parsed page text and the selected text come from the same source, so the
 * whole passage normally matches outright; the sentence and word-run fallbacks
 * absorb whitespace and line-break differences.
 */
export function findQuoteSpans(pageText: string, quote: string): QuoteSpan[] {
  const compact = quote.replace(/\s+/g, ' ').trim()
  if (!compact) return []

  const direct = pageText.indexOf(compact)
  if (direct >= 0) return [{ start: direct, end: direct + compact.length }]

  const pieces = compact.match(/[^.!?。！？；;]+[.!?。！？；;]*/gu) ?? []
  if (pieces.length > 1) {
    const spans: QuoteSpan[] = []
    let cursor = 0
    for (const piece of pieces) {
      const candidate = piece.trim()
      if (candidate.length < 12) continue
      let found = pageText.indexOf(candidate, cursor)
      if (found < 0) found = pageText.indexOf(candidate)
      if (found < 0) continue
      spans.push({ start: found, end: found + candidate.length })
      cursor = found + candidate.length
    }
    const covered = spans.reduce((sum, span) => sum + (span.end - span.start), 0)
    if (spans.length > 0 && covered / compact.length >= PARTIAL_COVERAGE) {
      return spans.sort((left, right) => left.start - right.start)
    }
  }

  for (const length of [200, 120, 80, 40]) {
    const candidate = compact.slice(0, length).trim()
    if (candidate.length < 12) continue
    const found = pageText.indexOf(candidate)
    if (found >= 0) return [{ start: found, end: found + candidate.length }]
  }

  const words = quote.match(/[\p{L}\p{N}]+/gu) ?? []
  for (let start = 0; start < Math.min(words.length - 8, 12); start += 2) {
    const run = words.slice(start, start + 12)
    if (run.length < 8) continue
    const match = new RegExp(run.join('\\s+'), 'u').exec(pageText)
    if (match) return [{ start: match.index, end: match.index + match[0].length }]
  }
  return []
}

/** The first span of a quote in the reflowed page text, if any. */
export function findQuoteInText(pageText: string, quote: string): QuoteSpan | null {
  return findQuoteSpans(pageText, quote)[0] ?? null
}

/**
 * Merge the note anchors of one page with the temporary evidence highlight
 * into a non-overlapping, ordered list of `<mark>` ranges. Earlier marks win,
 * so the evidence highlight (the thing just clicked) is never swallowed by a
 * note that happens to cover the same sentence.
 */
export function collectTextMarks(
  pageText: string,
  anchors: NoteAnchor[],
  evidence: { start: number; end: number } | null,
  focusedNoteId: number | null,
): TextMark[] {
  const candidates: (TextMark & { priority: number })[] = []
  if (evidence) {
    candidates.push({
      start: evidence.start,
      end: evidence.end,
      className: 'reader-mark',
      noteId: null,
      priority: 0,
    })
  }
  for (const anchor of anchors) {
    const focused = anchor.id === focusedNoteId
    for (const range of findQuoteSpans(pageText, anchor.quote)) {
      candidates.push({
        start: range.start,
        end: range.end,
        className: `reader-note-mark is-${anchor.color}${focused ? ' is-focused' : ''}`,
        noteId: anchor.id,
        priority: 1,
      })
    }
  }

  candidates.sort((left, right) => (
    left.start - right.start || left.priority - right.priority || left.end - right.end
  ))

  const kept: TextMark[] = []
  let cursor = -1
  for (const candidate of candidates) {
    if (candidate.start < cursor) continue
    kept.push({ start: candidate.start, end: candidate.end, className: candidate.className, noteId: candidate.noteId })
    cursor = candidate.end
  }
  return kept
}
