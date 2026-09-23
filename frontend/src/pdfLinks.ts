/**
 * Helpers behind clicking a link inside the PDF.
 *
 * pdf.js renders every `/Link` annotation as an anchor inside `.annotationLayer`
 * and routes internal ones — a citation `[12]`, a `see Section 3` — through
 * `LinkService.goToDestination`. react-pdf's link service ends that call in
 * `Document.viewer.scrollPageIntoView`, which can only scroll a page it has
 * mounted (this reader mounts one page at a time) or hand the destination to an
 * `onItemClick` callback. So the callback is the only route that works here, and
 * these helpers turn its payload into a page number plus a scroll offset.
 *
 * Destinations carry their position in PDF user space, whose origin sits at the
 * bottom-left of the page; the DOM counts from the top, hence the flip.
 */

export interface ItemClickArgs {
  dest?: unknown
  pageIndex: number
  pageNumber: number
}

export interface PendingDestination {
  pageNumber: number
  /** Destination y in PDF user space, or `null` when it carries no position. */
  top: number | null
}

/** Annotation keys that make pdf.js turn a `/Link` into a clickable anchor. */
const LINK_KEYS = ['url', 'dest', 'action'] as const

/**
 * Reads the vertical anchor out of a resolved destination, e.g.
 * `[pageRef, { name: 'XYZ' }, left, top, zoom]`. Only the variants that pin a
 * top edge say anything useful about where on the page to land.
 */
export function destinationTop(dest: unknown): number | null {
  if (!Array.isArray(dest) || dest.length < 3) return null
  const kind = dest[1]
  const name = typeof kind === 'string'
    ? kind
    : (kind && typeof kind === 'object' && 'name' in kind ? String((kind as { name: unknown }).name) : '')
  const argument = name === 'FitH' || name === 'FitBH' ? dest[2] : name === 'XYZ' ? dest[3] : null
  return typeof argument === 'number' && Number.isFinite(argument) ? argument : null
}

/**
 * How far down the rendered page a destination sits, as a share of its height.
 * Returns `null` only when the view box is unusable; a coordinate outside the
 * page is clamped, which just means "top" or "bottom" of that page.
 */
export function destinationShare(view: number[] | null | undefined, top: number): number | null {
  if (!view || view.length < 4) return null
  const height = view[3] - view[1]
  if (!(height > 0)) return null
  const share = (view[3] - top) / height
  if (!Number.isFinite(share)) return null
  return Math.min(Math.max(share, 0), 1)
}

/**
 * The scroll offset that brings a destination into view. Without coordinates
 * only the page itself can be targeted; with them the spot lands a third of the
 * way down, so the cited sentence is readable instead of glued to the top edge.
 */
export function destinationScrollTop(
  pageTop: number,
  pageHeight: number,
  viewportHeight: number,
  share: number | null,
): number {
  const offset = share === null
    ? pageTop - 10
    : pageTop + share * pageHeight - viewportHeight * 0.33
  return Math.max(0, offset)
}

/** How many links on this page the reader can actually click. */
export function countClickableLinks(annotations: ReadonlyArray<{ subtype?: string }>): number {
  return annotations.filter((annotation) => (
    annotation.subtype === 'Link' &&
    LINK_KEYS.some((key) => Boolean((annotation as Record<string, unknown>)[key]))
  )).length
}
