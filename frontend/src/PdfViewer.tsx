import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ChangeEvent, MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent, ReactNode } from 'react'
import { Document, Page, pdfjs } from 'react-pdf'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import type { PaperPage, SelectionAction } from './api'
import PdfSidePanel from './PdfSidePanel'
import type { PanelTab } from './PdfSidePanel'
import ReadingSizeSelect from './ReadingSizeSelect'
import ZoomMenu from './ZoomMenu'
import { buildOutlineFromPdf, inferOutlineFromPages } from './outline'
import type { OutlineEntry, OutlineSource } from './outline'
import {
  collectHighlightRects,
  collectTextMarks,
  findQuoteInText,
  findTextRanges,
  previewNote,
} from './noteHighlight'
import type { NoteAnchor, NoteHighlightBox, TextMark } from './noteHighlight'
import {
  countClickableLinks,
  destinationScrollTop,
  destinationShare,
  destinationTop,
} from './pdfLinks'
import type { ItemClickArgs, PendingDestination } from './pdfLinks'
import { stepReadingSize } from './reading'
import type { ReadingSize } from './reading'
import {
  clampPanelWidth,
  loadPanelWidth,
  loadZoom,
  savePanelWidth,
  saveZoom,
  stepZoom,
} from './zoom'
import type { ZoomValue } from './zoom'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import 'react-pdf/dist/Page/TextLayer.css'

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString()

type ReaderMode = 'pdf' | 'text'

interface PdfViewerProps {
  fileUrl: string
  title: string
  pageCountHint: number
  requestedPage: number
  evidenceFocus: { pageNumber: number; text: string; requestId: number } | null
  pages: PaperPage[]
  /** Pages carrying at least one note, dotted in the thumbnail list. */
  notePages: number[]
  /** Notes anchored to a passage, highlighted on the page in their colour. */
  noteAnchors: NoteAnchor[]
  /** Note the reader just asked to locate; its highlight pulses once. */
  focusedNoteId: number | null
  readingSize: ReadingSize
  onReadingSizeChange: (size: ReadingSize) => void
  onPageChange: (pageNumber: number) => void
  onSelectionAction: (
    action: SelectionAction,
    text: string,
    pageNumber: number,
  ) => void
  onNoteFromSelection: (text: string, pageNumber: number) => void
  /** Opens the standalone whole-paper translation window for this paper. */
  onOpenFullTranslation: () => void
}

interface ActiveSelection {
  text: string
  pageNumber: number
  left: number
  top: number
}

interface HighlightRect {
  left: number
  top: number
  width: number
  height: number
}

interface TextHighlight {
  pageNumber: number
  start: number
  end: number
}

interface NoteHover {
  id: number
  /** Screen coordinates the bubble is anchored to. */
  x: number
  y: number
  /** Set when the highlight sits too close to the top of the screen. */
  below: boolean
}

/** Room needed above a highlight before the bubble flips below it. */
const BUBBLE_TOP_LIMIT = 150

function PdfViewer({
  fileUrl,
  title,
  pageCountHint,
  requestedPage,
  evidenceFocus,
  pages,
  notePages,
  noteAnchors,
  focusedNoteId,
  readingSize,
  onReadingSizeChange,
  onPageChange,
  onSelectionAction,
  onNoteFromSelection,
  onOpenFullTranslation,
}: PdfViewerProps) {
  const viewportRef = useRef<HTMLDivElement>(null)
  const programmaticScrollRef = useRef(false)
  const outlineFileRef = useRef<string | null>(null)
  const lastPageRef = useRef(requestedPage)
  /** Kept so a citation jump can convert its destination into page space. */
  const pdfProxyRef = useRef<PDFDocumentProxy | null>(null)
  const pendingDestinationRef = useRef<PendingDestination | null>(null)
  /** Scroll position a drag started from, or `null` when no drag is running. */
  const panStartRef = useRef<{ x: number; y: number; left: number; top: number } | null>(null)
  const [mode, setMode] = useState<ReaderMode>('pdf')
  const [zoom, setZoom] = useState<ZoomValue>(() => loadZoom())
  const [numPages, setNumPages] = useState(pageCountHint)
  const [viewportSize, setViewportSize] = useState({ width: 560, height: 640 })
  const [pageAspect, setPageAspect] = useState(1.294)
  const [pageNaturalWidth, setPageNaturalWidth] = useState(612)
  const [panelTab, setPanelTab] = useState<PanelTab | null>(null)
  // One value drives both: the panel is dragged by its handle and the
  // thumbnails are sized to fill it.
  const [panelWidth, setPanelWidth] = useState(() => loadPanelWidth())
  const [outlineReady, setOutlineReady] = useState<{ file: string; entries: OutlineEntry[] } | null>(null)
  const [returnTarget, setReturnTarget] = useState<number | null>(null)
  const [loadError, setLoadError] = useState('')
  const [loadedFileUrl, setLoadedFileUrl] = useState<string | null>(null)
  const [activeSelection, setActiveSelection] = useState<ActiveSelection | null>(null)
  const [textLayerVersion, setTextLayerVersion] = useState(0)
  const [highlightRects, setHighlightRects] = useState<HighlightRect[]>([])
  const [noteBoxes, setNoteBoxes] = useState<NoteHighlightBox[]>([])
  const [hoveredNote, setHoveredNote] = useState<NoteHover | null>(null)
  const [pdfHighlightStatus, setPdfHighlightStatus] = useState<'found' | 'missing' | null>(null)
  const [citationNotice, setCitationNotice] = useState('')
  /** Clickable links on the current page, so a dead citation is explainable. */
  const [pageLinkCount, setPageLinkCount] = useState<number | null>(null)
  /** Hand tool: while on, a drag anywhere on the page pans instead of selecting. */
  const [panMode, setPanMode] = useState(false)
  const [panning, setPanning] = useState(false)
  const handleTextLayerRendered = useCallback(() => setTextLayerVersion((version) => version + 1), [])

  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport) return
    const updateSize = () => {
      setViewportSize({ width: viewport.clientWidth, height: viewport.clientHeight })
    }
    updateSize()
    const observer = new ResizeObserver(updateSize)
    observer.observe(viewport)
    return () => observer.disconnect()
  }, [])

  const pageNumber = Math.min(Math.max(requestedPage, 1), Math.max(numPages, 1))
  const textPages = useMemo(
    () => [...pages].sort((left, right) => left.pdf_page_number - right.pdf_page_number),
    [pages],
  )

  /**
   * Outline shown in the side panel. The document's own outline wins; when the
   * PDF embeds none (most arXiv papers), sections are inferred from page text.
   */
  const outlineView = useMemo<{ entries: OutlineEntry[]; source: OutlineSource }>(() => {
    const resolved = outlineReady?.file === fileUrl ? outlineReady.entries : null
    if (resolved && resolved.length > 0) return { entries: resolved, source: 'pdf' }
    if (resolved) {
      const inferred = inferOutlineFromPages(pages)
      return { entries: inferred, source: inferred.length > 0 ? 'text' : 'none' }
    }
    return { entries: [], source: 'none' }
  }, [fileUrl, outlineReady, pages])

  const outlineLoading = outlineReady?.file !== fileUrl

  const focusOnCurrentPage = Boolean(evidenceFocus && evidenceFocus.pageNumber === pageNumber)

  // The reflowed-text highlight is a pure function of the evidence and the page
  // text, so it is derived during render instead of stored in state.
  const textHighlight = useMemo<TextHighlight | null>(() => {
    if (mode !== 'text' || !focusOnCurrentPage || !evidenceFocus) return null
    const page = textPages.find((item) => item.pdf_page_number === pageNumber)
    if (!page || !page.has_text) return null
    const range = findQuoteInText(page.text, evidenceFocus.text)
    return range ? { pageNumber, start: range.start, end: range.end } : null
  }, [evidenceFocus, focusOnCurrentPage, mode, pageNumber, textPages])

  const highlightStatus: 'found' | 'missing' | null = mode === 'pdf'
    ? pdfHighlightStatus
    : focusOnCurrentPage ? (textHighlight ? 'found' : 'missing') : null

  /**
   * Page width stays inside the viewport in both modes, so the reader never
   * needs a horizontal scrollbar. Explicit percentages may exceed the viewport,
   * and then the viewport scrolls sideways on purpose.
   */
  const renderedWidth = useMemo(() => {
    const available = Math.max(240, viewportSize.width - 24)
    if (mode !== 'pdf') return available
    if (zoom === 'width') return available
    if (zoom === 'page') {
      const byHeight = Math.max(240, (viewportSize.height - 24) * pageAspect)
      return Math.min(available, byHeight)
    }
    return Math.max(120, Math.round(pageNaturalWidth * (zoom / 100)))
  }, [mode, pageAspect, pageNaturalWidth, viewportSize.height, viewportSize.width, zoom])

  /** The percentage a fit mode resolved to, shown in the zoom control. */
  const effectiveZoomPercent = useMemo(
    () => Math.round((renderedWidth / Math.max(1, pageNaturalWidth)) * 100),
    [pageNaturalWidth, renderedWidth],
  )

  const scrollsSideways = mode === 'pdf' && renderedWidth + 24 > viewportSize.width

  const selectMode = (next: ReaderMode) => {
    setActiveSelection(null)
    setHighlightRects([])
    setPdfHighlightStatus(null)
    setHoveredNote(null)
    setMode(next)
  }

  const togglePanel = (tab: PanelTab) => {
    setPanelTab((current) => (current === tab ? null : tab))
  }

  const changePanelWidth = (next: number) => {
    const clamped = clampPanelWidth(next)
    setPanelWidth(clamped)
    savePanelWidth(clamped)
  }

  /**
   * The "返回上次阅读页面" button only appears after a jump. Turning pages one by
   * one leaves the target alone, so paging through a section never nags.
   */
  useEffect(() => {
    const previous = lastPageRef.current
    if (previous === pageNumber) return
    lastPageRef.current = pageNumber
    if (Math.abs(pageNumber - previous) > 1) setReturnTarget(previous)
  }, [pageNumber])

  // Stable: the wheel listener below depends on it.
  const changeZoom = useCallback((next: ZoomValue) => {
    setActiveSelection(null)
    setHighlightRects([])
    setPdfHighlightStatus(null)
    setHoveredNote(null)
    setZoom(next)
    saveZoom(next)
  }, [])

  /**
   * Ctrl + wheel over the page zooms the page instead of the whole browser
   * window. Only the page area is wired up, so the gesture keeps its normal
   * meaning everywhere else — the thumbnails, the toolbar, the assistant panel.
   *
   * The listener has to be non-passive to cancel the browser's own pinch-zoom,
   * which React's synthetic `onWheel` (registered as passive) cannot do.
   */
  const zoomAnchorRef = useRef<{
    contentX: number
    contentY: number
    viewX: number
    viewY: number
    width: number
  } | null>(null)

  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport) return
    const onWheel = (event: WheelEvent) => {
      if (!event.ctrlKey) return
      event.preventDefault()
      if (mode !== 'pdf') {
        onReadingSizeChange(stepReadingSize(readingSize, event.deltaY < 0 ? 1 : -1))
        return
      }
      const next = stepZoom(effectiveZoomPercent, event.deltaY < 0 ? 1 : -1)
      if (next === zoom) return
      const bounds = viewport.getBoundingClientRect()
      // Remember where the pointer was in page coordinates so the same spot
      // stays under the cursor after the page is re-rendered wider or narrower.
      zoomAnchorRef.current = {
        contentX: viewport.scrollLeft + event.clientX - bounds.left,
        contentY: viewport.scrollTop + event.clientY - bounds.top,
        viewX: event.clientX - bounds.left,
        viewY: event.clientY - bounds.top,
        width: renderedWidth,
      }
      changeZoom(next)
    }
    viewport.addEventListener('wheel', onWheel, { passive: false })
    return () => viewport.removeEventListener('wheel', onWheel)
  }, [
    changeZoom,
    effectiveZoomPercent,
    mode,
    onReadingSizeChange,
    readingSize,
    renderedWidth,
    zoom,
  ])

  // Re-apply the scroll position once the page has been rendered at its new
  // size, so the point under the cursor does not drift while zooming.
  useLayoutEffect(() => {
    const anchor = zoomAnchorRef.current
    const viewport = viewportRef.current
    if (!anchor || !viewport) return
    const scale = renderedWidth / Math.max(1, anchor.width)
    if (Math.abs(scale - 1) < 0.001) return
    zoomAnchorRef.current = null
    viewport.scrollLeft = Math.max(0, anchor.contentX * scale - anchor.viewX)
    viewport.scrollTop = Math.max(0, anchor.contentY * scale - anchor.viewY)
  }, [renderedWidth])

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      if (mode !== 'pdf') return
      if (!focusOnCurrentPage || !evidenceFocus) {
        setHighlightRects([])
        setPdfHighlightStatus(null)
        return
      }
      const viewport = viewportRef.current
      const layer = viewport?.querySelector(`.react-pdf__Page[data-page-number="${pageNumber}"] .textLayer`)
      if (!viewport || !layer || loadedFileUrl !== fileUrl) return

      const ranges = findTextRanges(layer, evidenceFocus.text)
      if (ranges.length === 0) {
        setHighlightRects([])
        setPdfHighlightStatus('missing')
        return
      }
      const viewportBounds = viewport.getBoundingClientRect()
      const rectangles = collectHighlightRects(ranges, {
        left: viewportBounds.left - viewport.scrollLeft,
        top: viewportBounds.top - viewport.scrollTop,
      })
      setHighlightRects(rectangles)
      setPdfHighlightStatus(rectangles.length ? 'found' : 'missing')
      if (rectangles[0]) {
        viewport.scrollTo({
          top: Math.max(0, rectangles[0].top - viewport.clientHeight * 0.28),
          behavior: 'smooth',
        })
      }
    })
    return () => window.cancelAnimationFrame(frame)
  }, [evidenceFocus, focusOnCurrentPage, pageNumber, loadedFileUrl, fileUrl, textLayerVersion, mode, renderedWidth])

  /**
   * Note highlights. Unlike the evidence highlight these are persistent: every
   * anchored note on the current page stays marked in its own colour, so the
   * reader can see what was noted without clicking anything. The one that was
   * just located pulses so it is easy to spot after a jump.
   */
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      if (mode !== 'pdf') {
        setNoteBoxes([])
        return
      }
      const viewport = viewportRef.current
      const layer = viewport?.querySelector(`.react-pdf__Page[data-page-number="${pageNumber}"] .textLayer`)
      if (!viewport || !layer || loadedFileUrl !== fileUrl) {
        setNoteBoxes([])
        return
      }
      const viewportBounds = viewport.getBoundingClientRect()
      const origin = {
        left: viewportBounds.left - viewport.scrollLeft,
        top: viewportBounds.top - viewport.scrollTop,
      }
      const boxes: NoteHighlightBox[] = []
      for (const anchor of noteAnchors) {
        if (anchor.pageNumber !== pageNumber) continue
        // A long passage is matched sentence by sentence when the text layer
        // stores it out of order, so every returned range is highlighted —
        // otherwise only the first sentence of a paragraph would light up.
        const ranges = findTextRanges(layer, anchor.quote, 8)
        if (ranges.length === 0) continue
        const rects = collectHighlightRects(ranges, origin)
        if (rects.length > 0) boxes.push({ id: anchor.id, color: anchor.color, rects })
      }
      setNoteBoxes(boxes)
    })
    return () => window.cancelAnimationFrame(frame)
  }, [mode, noteAnchors, pageNumber, loadedFileUrl, fileUrl, textLayerVersion, renderedWidth])

  // Keep the requested page in view while scrolling the reflowed text.

  useEffect(() => {
    if (mode !== 'text') return
    const viewport = viewportRef.current
    if (!viewport) return
    const section = viewport.querySelector<HTMLElement>(`[data-page-number="${pageNumber}"]`)
    if (!section) return
    const target = Math.max(0, section.offsetTop - 10)
    if (Math.abs(target - viewport.scrollTop) < 8) return
    programmaticScrollRef.current = true
    viewport.scrollTo({ top: target })
    const timer = window.setTimeout(() => { programmaticScrollRef.current = false }, 140)
    return () => window.clearTimeout(timer)
  }, [mode, pageNumber, textPages])

  /**
   * Places the note bubble above the highlight, or below it when the passage
   * sits too close to the top of the screen.
   */
  const showNoteBubble = (
    noteId: number,
    rect: { left: number; top: number; width: number; height: number },
  ) => {
    const below = rect.top < BUBBLE_TOP_LIMIT
    setHoveredNote({
      id: noteId,
      x: rect.left + rect.width / 2,
      y: below ? rect.top + rect.height + 10 : rect.top - 10,
      below,
    })
  }

  /**
   * Hovering a note highlight in original mode.
   *
   * The overlay rectangles must keep `pointer-events: none`, otherwise they
   * would swallow text selection across the whole annotated passage. Hover is
   * therefore resolved by hit-testing the pointer against the stored
   * rectangles rather than relying on mouse events on the overlay itself.
   */
  const handleViewportMouseMove = (event: ReactMouseEvent<HTMLDivElement>) => {
    const viewport = viewportRef.current
    // While the page is being dragged the bubble would only get in the way.
    if (panStartRef.current || !viewport || mode !== 'pdf' || noteBoxes.length === 0) {
      if (hoveredNote) setHoveredNote(null)
      return
    }
    const bounds = viewport.getBoundingClientRect()
    const x = event.clientX - bounds.left + viewport.scrollLeft
    const y = event.clientY - bounds.top + viewport.scrollTop

    let hit: NoteHighlightBox | null = null
    for (const box of noteBoxes) {
      const inside = box.rects.some((rect) => (
        x >= rect.left - 2 &&
        x <= rect.left + rect.width + 2 &&
        y >= rect.top - 2 &&
        y <= rect.top + rect.height + 2
      ))
      if (!inside) continue
      hit = box
      break
    }

    if (!hit) {
      if (hoveredNote) setHoveredNote(null)
      return
    }
    if (hoveredNote?.id === hit.id) return

    const first = hit.rects[0]
    showNoteBubble(hit.id, {
      left: first.left - viewport.scrollLeft + bounds.left,
      top: first.top - viewport.scrollTop + bounds.top,
      width: first.width,
      height: first.height,
    })
  }

  /**
   * Drag-to-pan.
   *
   * A zoomed page is wider than the viewport, so the reader has to be able to
   * pull it sideways. Three ways in, all of them presses that cannot be the
   * start of a text selection: the hand tool from the toolbar, the middle mouse
   * button, and the grey backdrop around the page. Presses on a citation are
   * left to pdf.js, so links keep working in every mode.
   *
   * The move/up listeners hang off the window so a drag survives the pointer
   * leaving the viewport, and they write `scrollLeft` / `scrollTop` directly —
   * re-rendering on every move would make the drag stutter.
   */
  const handleViewportPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    const viewport = viewportRef.current
    if (!viewport || mode !== 'pdf') return
    const middleDrag = event.button === 1
    if (!middleDrag && event.button !== 0) return
    const target = event.target as HTMLElement | null
    // Citations keep working through pdf.js, and the selection toolbar must be
    // pressable without starting a drag — it lives inside this viewport.
    if (!target || target.closest('.annotationLayer a, .selection-toolbar')) return
    // Without the hand tool a press inside the page still means "select text".
    if (!middleDrag && !panMode && target.closest('.react-pdf__Page')) return

    event.preventDefault()
    setActiveSelection(null)
    setHoveredNote(null)
    setPanning(true)
    panStartRef.current = {
      x: event.clientX,
      y: event.clientY,
      left: viewport.scrollLeft,
      top: viewport.scrollTop,
    }

    const move = (moveEvent: { clientX: number; clientY: number }) => {
      const start = panStartRef.current
      if (!start) return
      viewport.scrollLeft = start.left - (moveEvent.clientX - start.x)
      viewport.scrollTop = start.top - (moveEvent.clientY - start.y)
    }
    const finish = () => {
      panStartRef.current = null
      setPanning(false)
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', finish)
      window.removeEventListener('pointercancel', finish)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', finish)
    window.addEventListener('pointercancel', finish)
  }

  /**
   * Scrolls to a just-located note when the evidence highlight could not be
   * found (a short quote below the evidence threshold). Runs once per
   * "locate" request, keyed by note and page.
   */
  const noteScrollKeyRef = useRef('')
  useEffect(() => {
    if (mode !== 'pdf' || focusedNoteId === null) return
    const key = `${focusedNoteId}:${pageNumber}`
    if (noteScrollKeyRef.current === key) return
    // The evidence jump already scrolled to the same passage.
    if (highlightRects.length > 0) {
      noteScrollKeyRef.current = key
      return
    }
    const target = noteBoxes.find((box) => box.id === focusedNoteId)?.rects[0]
    const viewport = viewportRef.current
    if (!target || !viewport) return
    noteScrollKeyRef.current = key
    viewport.scrollTo({
      top: Math.max(0, target.top - viewport.clientHeight * 0.28),
      behavior: 'smooth',
    })
  }, [focusedNoteId, highlightRects.length, mode, noteBoxes, pageNumber])

  useEffect(() => {
    if (mode !== 'text') return
    const frame = window.requestAnimationFrame(() => {
      const viewport = viewportRef.current
      const mark = viewport?.querySelector<HTMLElement>('.reader-mark, .reader-note-mark.is-focused')
      if (!viewport || !mark) return
      const delta = mark.getBoundingClientRect().top - viewport.getBoundingClientRect().top
      viewport.scrollTo({
        top: Math.max(0, viewport.scrollTop + delta - viewport.clientHeight * 0.3),
        behavior: 'smooth',
      })
    })
    return () => window.cancelAnimationFrame(frame)
  }, [mode, textHighlight, focusedNoteId])

  const setPage = (nextPage: number) => {
    setActiveSelection(null)
    setHoveredNote(null)
    onPageChange(Math.min(Math.max(nextPage, 1), Math.max(numPages, 1)))
  }

  const handlePageInput = (event: ChangeEvent<HTMLInputElement>) => {
    const nextPage = Number(event.target.value)
    if (Number.isFinite(nextPage)) setPage(nextPage)
  }

  /** Which links on this page the reader can actually click. */
  const handleAnnotationsLoaded = useCallback((annotations: ReadonlyArray<{ subtype?: string }>) => {
    setPageLinkCount(countClickableLinks(annotations))
  }, [])

  /**
   * Scrolls a destination into view, converting its PDF user-space anchor into a
   * share of the rendered page height. The page's own view box is needed for
   * that, which is only known once it has been loaded.
   *
   * Resolves to `false` while the target page is still mounting, so the caller
   * can retry on the next render.
   */
  const placeAtDestination = useCallback(async (pending: PendingDestination): Promise<boolean> => {
    const viewport = viewportRef.current
    // Matching the page number is what makes the retry loop safe: while the
    // previous page is still the one mounted, there is nothing to measure yet.
    const pageElement = viewport?.querySelector<HTMLElement>(
      `.react-pdf__Page[data-page-number="${pending.pageNumber}"]`,
    ) ?? null
    if (!viewport || !pageElement) return false

    let share: number | null = null
    const pdf = pdfProxyRef.current
    if (pending.top !== null && pdf) {
      try {
        const page = await pdf.getPage(pending.pageNumber)
        share = destinationShare(page.view, pending.top)
      } catch {
        share = null
      }
    }

    const bounds = viewport.getBoundingClientRect()
    const pageTop = viewport.scrollTop + (pageElement.getBoundingClientRect().top - bounds.top)
    programmaticScrollRef.current = true
    viewport.scrollTo({
      top: destinationScrollTop(pageTop, pageElement.offsetHeight, viewport.clientHeight, share),
      behavior: 'smooth',
    })
    window.setTimeout(() => { programmaticScrollRef.current = false }, 400)
    return true
  }, [])

  /**
   * Clicks on a link annotation — a citation `[12]`, a `see Section 3`, a DOI.
   *
   * pdf.js routes internal links through `LinkService.goToDestination`, which
   * ends up in react-pdf's `Document.viewer.scrollPageIntoView`. That one can
   * only scroll a page it has mounted — and this reader mounts a single page at
   * a time — or hand the destination to an `onItemClick` callback. Without that
   * callback every citation click fell into a `warning()` and was dropped, so
   * the link looked dead.
   */
  const handleCitationJump = ({ dest, pageNumber: target }: ItemClickArgs) => {
    const clamped = Math.min(Math.max(target, 1), Math.max(numPages, 1))
    const pending: PendingDestination = { pageNumber: clamped, top: destinationTop(dest) }
    if (clamped === pageNumber) {
      pendingDestinationRef.current = null
      void placeAtDestination(pending)
    } else {
      // The page has to mount before its geometry is known, so the exact spot
      // is applied once its text layer reports itself rendered.
      pendingDestinationRef.current = pending
      setPage(clamped)
    }
    setCitationNotice(
      `已跳到引用位置 · 第 ${clamped} 页${pending.top === null ? '（该引用未标注具体位置）' : ''}`,
    )
  }

  // Consumes a citation jump once the target page is really on screen.
  useEffect(() => {
    const pending = pendingDestinationRef.current
    if (!pending || mode !== 'pdf') return
    if (pending.pageNumber !== pageNumber) {
      // The reader turned the page again before the destination was applied.
      pendingDestinationRef.current = null
      return
    }
    const frame = window.requestAnimationFrame(() => {
      void placeAtDestination(pending).then((placed) => {
        if (placed) pendingDestinationRef.current = null
      })
    })
    return () => window.cancelAnimationFrame(frame)
  }, [mode, pageNumber, placeAtDestination, textLayerVersion])

  useEffect(() => {
    if (!citationNotice) return
    const timer = window.setTimeout(() => setCitationNotice(''), 4000)
    return () => window.clearTimeout(timer)
  }, [citationNotice])

  const handleLoadSuccess = (pdf: PDFDocumentProxy) => {
    pdfProxyRef.current = pdf
    setPageLinkCount(null)
    setNumPages(pdf.numPages)
    setLoadError('')
    setLoadedFileUrl(fileUrl)
    if (pageNumber > pdf.numPages) onPageChange(pdf.numPages)
    // Resolving the outline is async and must run once per file, not on every
    // render, so the file itself is the guard.
    if (outlineFileRef.current === fileUrl) return
    outlineFileRef.current = fileUrl
    void buildOutlineFromPdf(pdf)
      .then((entries) => setOutlineReady({ file: fileUrl, entries }))
      .catch(() => setOutlineReady({ file: fileUrl, entries: [] }))
  }

  const handleViewportScroll = () => {
    setActiveSelection(null)
    if (hoveredNote) setHoveredNote(null)
    if (mode !== 'text' || programmaticScrollRef.current) return
    const viewport = viewportRef.current
    if (!viewport) return
    let current = pageNumber
    for (const section of viewport.querySelectorAll<HTMLElement>('[data-page-number]')) {
      if (section.offsetTop - viewport.scrollTop <= 24) {
        current = Number(section.dataset.pageNumber)
      }
    }
    if (Number.isFinite(current) && current !== pageNumber) onPageChange(current)
  }

  const handleTextSelection = () => {
    const viewport = viewportRef.current
    const selection = window.getSelection()
    // The hand tool is a deliberate "no selecting" mode, and a drag that just
    // ended must not be mistaken for a selection either.
    if (panMode || panStartRef.current) {
      setActiveSelection(null)
      return
    }
    if (loadedFileUrl !== fileUrl || !viewport || !selection || selection.isCollapsed || selection.rangeCount === 0) {
      setActiveSelection(null)
      return
    }

    const range = selection.getRangeAt(0)
    if (!viewport.contains(range.commonAncestorContainer)) {
      setActiveSelection(null)
      return
    }

    const text = selection.toString().replace(/\s+/g, ' ').trim().slice(0, 12_000)
    if (!text) {
      setActiveSelection(null)
      return
    }

    const pageElement = (
      range.commonAncestorContainer instanceof Element
        ? range.commonAncestorContainer.closest('[data-page-number]')
        : range.commonAncestorContainer.parentElement?.closest('[data-page-number]')
    )
    const selectedPageNumber = Number(pageElement?.getAttribute('data-page-number'))
    const resolvedPageNumber = Number.isInteger(selectedPageNumber) && selectedPageNumber > 0
      ? selectedPageNumber
      : pageNumber
    const selectionRect = range.getBoundingClientRect()
    const viewportRect = viewport.getBoundingClientRect()
    const unclampedLeft = (
      selectionRect.left
      - viewportRect.left
      + viewport.scrollLeft
      + selectionRect.width / 2
    )
    setActiveSelection({
      text,
      pageNumber: resolvedPageNumber,
      left: Math.min(Math.max(unclampedLeft, 112), Math.max(viewport.scrollWidth - 112, 112)),
      top: Math.max(
        selectionRect.top - viewportRect.top + viewport.scrollTop - 48,
        viewport.scrollTop + 8,
      ),
    })
  }

  const runSelectionAction = (
    event: ReactMouseEvent<HTMLButtonElement>,
    action: SelectionAction,
  ) => {
    event.preventDefault()
    if (!activeSelection) return
    onSelectionAction(action, activeSelection.text, activeSelection.pageNumber)
    setActiveSelection(null)
    window.getSelection()?.removeAllRanges()
  }

  const createNoteFromSelection = (event: ReactMouseEvent<HTMLButtonElement>) => {
    event.preventDefault()
    if (!activeSelection) return
    onNoteFromSelection(activeSelection.text, activeSelection.pageNumber)
    setActiveSelection(null)
    window.getSelection()?.removeAllRanges()
  }

  /**
   * Reflowed text: the temporary evidence highlight plus every note anchored to
   * that page, each in the note's own colour. Computed once per render rather
   * than per page draw, so a long document with many notes stays cheap.
   */
  const textMarks = useMemo(() => {
    const byPage = new Map<number, TextMark[]>()
    if (mode !== 'text') return byPage
    for (const page of textPages) {
      const anchors = noteAnchors.filter((anchor) => anchor.pageNumber === page.pdf_page_number)
      const evidence = textHighlight && textHighlight.pageNumber === page.pdf_page_number
        ? textHighlight
        : null
      if (!page.has_text || (anchors.length === 0 && !evidence)) continue
      const marks = collectTextMarks(page.text, anchors, evidence, focusedNoteId)
      if (marks.length > 0) byPage.set(page.pdf_page_number, marks)
    }
    return byPage
  }, [focusedNoteId, mode, noteAnchors, textHighlight, textPages])

  const renderPageText = (page: PaperPage): ReactNode => {
    const marks = textMarks.get(page.pdf_page_number)
    if (!marks) return page.text

    const nodes: ReactNode[] = []
    let cursor = 0
    marks.forEach((mark, index) => {
      if (mark.start > cursor) nodes.push(page.text.slice(cursor, mark.start))
      const noteId = mark.noteId
      nodes.push(
        <mark
          key={`${noteId ?? 'evidence'}-${index}`}
          className={mark.className}
          // In reflowed mode the mark is real text, so plain hover events work.
          onMouseEnter={noteId === null
            ? undefined
            : (event) => showNoteBubble(noteId, event.currentTarget.getBoundingClientRect())}
          onMouseLeave={noteId === null ? undefined : () => setHoveredNote(null)}
        >
          {page.text.slice(mark.start, mark.end)}
        </mark>,
      )
      cursor = mark.end
    })
    if (cursor < page.text.length) nodes.push(page.text.slice(cursor))
    return nodes
  }

  const hoveredAnchor = hoveredNote
    ? noteAnchors.find((anchor) => anchor.id === hoveredNote.id) ?? null
    : null

  // A located note already carries its own highlight; drawing the evidence
  // rectangles over the same passage would only darken it twice.
  const showEvidenceRects = highlightRects.length > 0 &&
    !(focusedNoteId !== null && noteBoxes.some((box) => box.id === focusedNoteId))

  return (
    <div className="pdf-viewer">
      <div className="pdf-viewer-heading">
        <div>
          <span className="eyebrow">PDF VIEWER</span>
          <h2 title={title}>{title}</h2>
        </div>
        <div className="pdf-viewer-heading-side">
          <span>选择原文可翻译 · 第 {pageNumber} / {numPages || pageCountHint} 页</span>
          <button
            type="button"
            className="pdf-full-translate"
            title="在新窗口中逐页翻译整篇论文"
            onClick={onOpenFullTranslation}
          >
            全文翻译 <span aria-hidden="true">↗</span>
          </button>
        </div>
      </div>

      <div className="pdf-toolbar" aria-label="PDF 阅读控制">
        <div className="reader-panel-switch" role="group" aria-label="导航侧栏">
          <button
            type="button"
            className={panelTab === 'thumbs' ? 'is-active' : ''}
            aria-pressed={panelTab === 'thumbs'}
            title="缩略图"
            onClick={() => togglePanel('thumbs')}
          >
            <svg viewBox="0 0 16 16" aria-hidden="true">
              <rect x="1.5" y="2.5" width="5" height="4.5" rx="1" />
              <rect x="9.5" y="2.5" width="5" height="4.5" rx="1" />
              <rect x="1.5" y="9" width="5" height="4.5" rx="1" />
              <rect x="9.5" y="9" width="5" height="4.5" rx="1" />
            </svg>
          </button>
          <button
            type="button"
            className={panelTab === 'outline' ? 'is-active' : ''}
            aria-pressed={panelTab === 'outline'}
            title="目录"
            onClick={() => togglePanel('outline')}
          >
            <svg viewBox="0 0 16 16" aria-hidden="true">
              <path d="M2 4h1.6M5.5 4H14M2 8h1.6M5.5 8H14M2 12h1.6M5.5 12H14" />
            </svg>
          </button>
        </div>
        <div className="reader-mode-switch" role="group" aria-label="阅读模式">
          <button
            type="button"
            className={mode === 'pdf' ? 'is-active' : ''}
            aria-pressed={mode === 'pdf'}
            onClick={() => selectMode('pdf')}
          >
            原文
          </button>
          <button
            type="button"
            className={mode === 'text' ? 'is-active' : ''}
            aria-pressed={mode === 'text'}
            onClick={() => selectMode('text')}
          >
            文本
          </button>
        </div>
        {mode === 'pdf' && (
          <button
            type="button"
            className={`pdf-pan-toggle${panMode ? ' is-active' : ''}`}
            aria-pressed={panMode}
            aria-label="拖动模式"
            title={panMode
              ? '拖动模式已开启：按住页面任意处平移（暂时不能选词），放大后用它把右侧拉出来'
              : '拖动模式：按住页面平移。放大后看不到右边时，也可以直接按住页面外的灰色空白拖动'}
            onClick={() => {
              setActiveSelection(null)
              setPanMode((current) => !current)
            }}
          >
            <svg viewBox="0 0 16 16" aria-hidden="true">
              <path d="M5.4 8.6V4.4a1 1 0 0 1 2 0v3.1M7.4 7.5V3.6a1 1 0 0 1 2 0v3.9M9.4 7.6V4.6a1 1 0 0 1 2 0v4M11.4 8.4V6.6a1 1 0 0 1 2 0v3.1c0 2.4-1.6 4.1-3.9 4.1H8.6c-2.3 0-3.9-1.7-3.9-4.1V7.4a1 1 0 0 1 2 0" />
            </svg>
          </button>
        )}
        <button type="button" onClick={() => setPage(pageNumber - 1)} disabled={pageNumber <= 1} aria-label="上一页">←</button>
        <label>
          页码
          <input type="number" min={1} max={numPages} value={pageNumber} onChange={handlePageInput} />
        </label>
        <button type="button" onClick={() => setPage(pageNumber + 1)} disabled={pageNumber >= numPages} aria-label="下一页">→</button>
        <span className="pdf-toolbar-spacer" />
        {mode === 'pdf' ? (
          <ZoomMenu
            value={zoom}
            effectivePercent={effectiveZoomPercent}
            onChange={changeZoom}
            onStep={(delta) => changeZoom(stepZoom(effectiveZoomPercent, delta))}
          />
        ) : (
          <ReadingSizeSelect
            value={readingSize}
            onChange={onReadingSizeChange}
            label="字号"
            ariaLabel="正文字号"
          />
        )}
        {mode === 'pdf' && pageLinkCount !== null && (
          pageLinkCount > 0 ? (
            <span className="pdf-link-status" title="本页的引用标记可点击：内部引用跳到被引位置，外部链接在新窗口打开。">
              可点击引用 {pageLinkCount}
            </span>
          ) : (
            <span
              className="pdf-link-status is-none"
              title="这一页没有内嵌超链接。论文本身没做引用超链接时（arXiv 常见，扫描版必然如此），点击文字不会跳转。"
            >
              本页无引用链接
            </span>
          )
        )}
        {citationNotice && <span className="citation-jump-status">{citationNotice}</span>}
        {highlightStatus === 'found' && <span className="evidence-highlight-status">已高亮证据片段</span>}
        {highlightStatus === 'missing' && <span className="evidence-highlight-status is-missing">已跳到页码，未能自动定位原文</span>}
      </div>

      <div className="pdf-body">
        {panelTab && (
          <PdfSidePanel
            fileUrl={fileUrl}
            numPages={numPages}
            pageNumber={pageNumber}
            aspect={pageAspect}
            panelWidth={panelWidth}
            onPanelWidthChange={changePanelWidth}
            notePages={notePages}
            tab={panelTab}
            onTabChange={setPanelTab}
            onClose={() => setPanelTab(null)}
            onSelectPage={setPage}
            outline={outlineView.entries}
            outlineSource={outlineView.source}
            outlineLoading={outlineLoading}
          />
        )}

        <div
          className={`pdf-viewport ${mode === 'text' ? 'is-text-mode' : ''} ${scrollsSideways ? 'is-zoomed' : ''} ${panMode && mode === 'pdf' ? 'is-pan-ready' : ''} ${panning ? 'is-panning' : ''}`}
          ref={viewportRef}
          onPointerDown={handleViewportPointerDown}
          onMouseUp={handleTextSelection}
          onMouseMove={handleViewportMouseMove}
          onMouseLeave={() => setHoveredNote(null)}
          onScroll={handleViewportScroll}
        >
        {activeSelection && (
          <div
            className="selection-toolbar"
            style={{ left: activeSelection.left, top: activeSelection.top }}
            role="toolbar"
            aria-label="选中文本操作"
            onMouseDown={(event) => event.preventDefault()}
          >
            <button type="button" onClick={(event) => runSelectionAction(event, 'translate')}>翻译</button>
            <button type="button" onClick={(event) => runSelectionAction(event, 'explain')}>解释</button>
            <button type="button" onClick={(event) => runSelectionAction(event, 'summarize')}>总结</button>
            <button type="button" className="is-note" onClick={createNoteFromSelection}>笔记</button>
          </div>
        )}
        {mode === 'pdf' && noteBoxes.flatMap((box) => box.rects.map((rect, index) => (
          <span
            key={`note-${box.id}-${index}`}
            // Only the first line of a located note pulses, so the emphasis
            // marks where the passage starts instead of ringing every line.
            className={`note-highlight is-${box.color}${box.id === focusedNoteId && index === 0 ? ' is-focused' : ''}`}
            style={rect}
            aria-hidden="true"
          />
        )))}
        {mode === 'pdf' && showEvidenceRects && highlightRects.map((rect, index) => (
          <span
            key={`${evidenceFocus?.requestId}-${index}`}
            className="evidence-highlight"
            style={rect}
            aria-hidden="true"
          />
        ))}
        {mode === 'pdf' ? (
          <Document
            key={fileUrl}
            file={fileUrl}
            // Internal links (citations, cross references) and the external ones
            // (DOIs) both need a handler: react-pdf cannot scroll to a page it
            // has not mounted, and this reader shows one page at a time.
            externalLinkRel="noopener noreferrer"
            externalLinkTarget="_blank"
            onItemClick={handleCitationJump}
            onLoadSuccess={handleLoadSuccess}
            onLoadError={() => {
              setLoadedFileUrl(null)
              setLoadError('PDF 加载失败，请确认后端仍在运行。')
            }}
            // Every loading state stays inside the reader: suspending here would
            // swap the whole viewer — toolbar and side panel included — for the
            // fallback of the only Suspense boundary, which sits above the app.
            suspense={false}
            loading={<div className="pdf-state">正在加载 PDF…</div>}
            error={<div className="pdf-state is-error">{loadError || 'PDF 加载失败。'}</div>}
            noData={<div className="pdf-state">请选择一篇论文。</div>}
          >
            <Page
              pageNumber={pageNumber}
              width={renderedWidth}
              suspense={false}
              renderAnnotationLayer
              renderTextLayer
              onGetAnnotationsSuccess={handleAnnotationsLoaded}
              onLoadSuccess={(page) => {
                // `width` / `height` on this callback are already scaled by the
                // requested width, so only the original size may be remembered.
                // Feeding the scaled size back caused an unbounded zoom loop.
                if (page.originalWidth > 0) {
                  const nextAspect = page.originalHeight / page.originalWidth
                  setPageAspect((current) => (Math.abs(current - nextAspect) < 0.0005 ? current : nextAspect))
                  setPageNaturalWidth((current) => (
                    Math.abs(current - page.originalWidth) < 0.5 ? current : page.originalWidth
                  ))
                }
              }}
              onRenderTextLayerSuccess={handleTextLayerRendered}
              loading={<div className="pdf-state">正在渲染第 {pageNumber} 页…</div>}
            />
          </Document>
        ) : textPages.length === 0 ? (
          <div className="reader-text">
            <p className="reader-page-empty">这篇论文还没有可重排的文本，请先重新解析或改用原文模式。</p>
          </div>
        ) : (
          <div className="reader-text">
            {textPages.map((page) => (
              <section
                className="reader-page"
                key={page.pdf_page_number}
                data-page-number={page.pdf_page_number}
              >
                <div className="reader-page-label">第 {page.pdf_page_number} 页</div>
                {page.has_text ? (
                  <p className="reader-page-body">{renderPageText(page)}</p>
                ) : (
                  <p className="reader-page-empty">这一页没有可提取的文本，可能是扫描图。切换到原文模式查看。</p>
                )}
              </section>
            ))}
          </div>
        )}
        </div>

        {/* Hover bubble: the note behind a highlight, anchored to the passage.
            `position: fixed` so the panel's `overflow: hidden` cannot clip it. */}
        {hoveredAnchor && hoveredNote && (
          <div
            className={`note-bubble is-${hoveredAnchor.color}${hoveredNote.below ? ' is-below' : ''}`}
            style={{ left: hoveredNote.x, top: hoveredNote.y }}
            role="tooltip"
          >
            <div className="note-bubble-head">
              <i aria-hidden="true" />
              <span>第 {hoveredAnchor.pageNumber} 页 · 你的笔记</span>
            </div>
            <p>{previewNote(hoveredAnchor.content)}</p>
          </div>
        )}

        {returnTarget !== null && returnTarget !== pageNumber && (
          <button
            type="button"
            className="pdf-return"
            title={`返回第 ${returnTarget} 页`}
            onClick={() => setPage(returnTarget)}
          >
            ↩ 返回上次阅读页面
          </button>
        )}
      </div>
    </div>
  )
}

export default PdfViewer
