import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties, KeyboardEvent, PointerEvent as ReactPointerEvent } from 'react'
import { Document, Page } from 'react-pdf'
import type { OutlineEntry, OutlineSource } from './outline'
import { scheduleThumbnailMount } from './thumbQueue'
import {
  MAX_PANEL_WIDTH,
  MIN_PANEL_WIDTH,
  PANEL_WIDTH_KEY_STEP,
  PANEL_WIDTH_SLIDER_STEP,
  clampPanelWidth,
  thumbLayout,
} from './zoom'

export type PanelTab = 'thumbs' | 'outline'

interface PdfSidePanelProps {
  fileUrl: string
  numPages: number
  pageNumber: number
  /** Natural page aspect ratio, used to reserve thumbnail space before render. */
  aspect: number
  /** Panel width; the thumbnails fill it, so this is the only size control. */
  panelWidth: number
  onPanelWidthChange: (width: number) => void
  /** Pages that carry at least one note, marked with a dot in the list. */
  notePages: number[]
  tab: PanelTab
  onTabChange: (tab: PanelTab) => void
  onClose: () => void
  onSelectPage: (pageNumber: number) => void
  outline: OutlineEntry[]
  outlineSource: OutlineSource
  outlineLoading: boolean
}

/**
 * One page thumbnail.
 *
 * Every page is queued as soon as the panel opens instead of waiting for it to
 * scroll into view, so the reader never waits for a render and scrolling back
 * up never triggers one. The frame keeps its size whether or not the canvas
 * exists (height from `aspect-ratio`, skeleton as the frame's own background),
 * so the preload never shifts the list.
 *
 * `memo` matters: turning a page in the reader changes `active` for two
 * thumbnails only, and this way the other canvases are not touched at all.
 */
const PageThumbnail = memo(function PageThumbnail({
  pageNumber,
  width,
  aspect,
  active,
  hasNote,
  onSelect,
}: {
  pageNumber: number
  width: number
  aspect: number
  active: boolean
  hasNote: boolean
  onSelect: (pageNumber: number) => void
}) {
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    let cancelled = false
    void scheduleThumbnailMount().then(() => {
      if (!cancelled) setVisible(true)
    })
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <button
      type="button"
      data-thumb-page={pageNumber}
      className={`pdf-thumb ${active ? 'is-active' : ''}`}
      aria-current={active ? 'page' : undefined}
      title={hasNote ? `第 ${pageNumber} 页（有笔记）` : `第 ${pageNumber} 页`}
      onClick={() => onSelect(pageNumber)}
    >
      <span
        className="pdf-thumb-frame"
        style={{ width, aspectRatio: `1 / ${aspect.toFixed(4)}` }}
      >
        {visible && (
          <Page
            pageNumber={pageNumber}
            width={width}
            // Loading a thumbnail must not suspend: the fallback lives at the
            // top of the app, so suspending here would blank the whole reader.
            suspense={false}
            renderTextLayer={false}
            renderAnnotationLayer={false}
            loading={null}
          />
        )}
      </span>
      <span className="pdf-thumb-label">
        {pageNumber}
        {hasNote && <i className="pdf-thumb-note" aria-label="有笔记" />}
      </span>
    </button>
  )
})

interface OutlineRow {
  entry: OutlineEntry
  hasChildren: boolean
}

/** Shallowest level in the outline, treated as the top of the tree. */
function outlineTopLevel(entries: OutlineEntry[]): number {
  if (entries.length === 0) return 0
  return entries.reduce((lowest, entry) => Math.min(lowest, entry.level), entries[0].level)
}

/**
 * Left side panel of the reader: page thumbnails (with a width slider) and the
 * document outline. The width is dragged with the handle on its right edge.
 *
 * Both tabs stay mounted — the inactive one is hidden with `hidden` rather than
 * unmounted — so switching between them never re-renders a thumbnail.
 */
export default function PdfSidePanel({
  fileUrl,
  numPages,
  pageNumber,
  aspect,
  panelWidth,
  onPanelWidthChange,
  notePages,
  tab,
  onTabChange,
  onClose,
  onSelectPage,
  outline,
  outlineSource,
  outlineLoading,
}: PdfSidePanelProps) {
  const listRef = useRef<HTMLDivElement>(null)
  const asideRef = useRef<HTMLElement>(null)
  const [expandedIds, setExpandedIds] = useState<ReadonlySet<string>>(() => new Set())
  /**
   * Only a real change of page, tab or panel width recentres the list. Keying
   * the effect on these values (instead of running on every render) stops the
   * panel from yanking the scroll position while the user drags through it.
   */
  const autoScrollKeyRef = useRef('')

  useEffect(() => {
    const key = `${tab}:${pageNumber}:${panelWidth}`
    if (autoScrollKeyRef.current === key) return
    autoScrollKeyRef.current = key
    if (tab !== 'thumbs') return
    const list = listRef.current
    const node = list?.querySelector<HTMLElement>(`[data-thumb-page="${pageNumber}"]`)
    if (!list || !node) return
    // Measured with rects rather than `offsetTop`: the offset parent is the
    // reader body, not the scrolling list, so offsets would be off by the tab bar.
    const listBounds = list.getBoundingClientRect()
    const nodeBounds = node.getBoundingClientRect()
    if (nodeBounds.top >= listBounds.top && nodeBounds.bottom <= listBounds.bottom) return
    list.scrollTo({
      top: Math.max(
        0,
        list.scrollTop + (nodeBounds.top - listBounds.top) - listBounds.height / 2 + nodeBounds.height / 2,
      ),
      behavior: 'smooth',
    })
  }, [pageNumber, tab, panelWidth])

  const notePageSet = useMemo(() => new Set(notePages), [notePages])
  const pages = Array.from({ length: Math.max(0, numPages) }, (_, index) => index + 1)
  /** One column while narrow, up to three once the panel is wide enough. */
  const { columns, width: thumbWidth } = useMemo(() => thumbLayout(panelWidth), [panelWidth])

  /**
   * Stable page selector for the memoised thumbnails: the callback arriving
   * from the viewer is a new function on every render, which would otherwise
   * re-render every canvas each time the reader turns a page.
   */
  const selectRef = useRef(onSelectPage)
  useEffect(() => {
    selectRef.current = onSelectPage
  }, [onSelectPage])
  const selectPage = useCallback((page: number) => selectRef.current(page), [])

  /** Outline rows plus whether each one has children to expand. */
  const outlineRows = useMemo<OutlineRow[]>(
    () => outline.map((entry, index) => ({
      entry,
      hasChildren: outline[index + 1] !== undefined && outline[index + 1].level > entry.level,
    })),
    [outline],
  )

  /** Only the levels the reader actually opened are listed. */
  const visibleOutline = useMemo(() => {
    const rows: (OutlineRow & { expanded: boolean })[] = []
    let hiddenBelow: number | null = null
    for (const row of outlineRows) {
      if (hiddenBelow !== null && row.entry.level <= hiddenBelow) hiddenBelow = null
      if (hiddenBelow !== null) continue
      const expanded = expandedIds.has(row.entry.id)
      rows.push({ ...row, expanded })
      if (row.hasChildren && !expanded) hiddenBelow = row.entry.level
    }
    return rows
  }, [expandedIds, outlineRows])

  const baseLevel = outlineTopLevel(outline)
  const hiddenCount = outline.length - visibleOutline.length
  const branchIds = useMemo(
    () => outlineRows.filter((row) => row.hasChildren).map((row) => row.entry.id),
    [outlineRows],
  )

  const toggleOutlineNode = (id: string) => {
    setExpandedIds((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  /**
   * The width is written straight to the DOM while dragging and committed to
   * React on release: re-rendering every mounted thumbnail canvas on each
   * pointermove would make the handle stutter.
   */
  const startResize = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault()
    const aside = asideRef.current
    const handle = event.currentTarget
    if (!aside) return
    const startX = event.clientX
    const startWidth = aside.getBoundingClientRect().width
    handle.setPointerCapture(event.pointerId)
    aside.classList.add('is-resizing')

    const move = (moveEvent: PointerEvent) => {
      aside.style.width = `${clampPanelWidth(startWidth + moveEvent.clientX - startX)}px`
    }
    const finish = (finishEvent: PointerEvent) => {
      handle.releasePointerCapture(finishEvent.pointerId)
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', finish)
      handle.removeEventListener('pointercancel', finish)
      aside.classList.remove('is-resizing')
      // React overwrites the inline width with the committed value, so the
      // dragged width is not cleared here: that would flash the old width back
      // for one frame.
      onPanelWidthChange(clampPanelWidth(startWidth + finishEvent.clientX - startX))
    }

    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', finish)
    handle.addEventListener('pointercancel', finish)
  }

  const resizeWithKeyboard = (event: KeyboardEvent<HTMLDivElement>) => {
    const delta = event.key === 'ArrowLeft'
      ? -PANEL_WIDTH_KEY_STEP
      : event.key === 'ArrowRight' ? PANEL_WIDTH_KEY_STEP : 0
    if (delta === 0) return
    event.preventDefault()
    onPanelWidthChange(clampPanelWidth(panelWidth + delta))
  }

  return (
    <aside
      className="pdf-side"
      aria-label="论文导航"
      ref={asideRef}
      style={{ width: panelWidth }}
    >
      <div className="pdf-side-tabs" role="tablist" aria-label="导航方式">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'thumbs'}
          className={tab === 'thumbs' ? 'is-active' : ''}
          onClick={() => onTabChange('thumbs')}
        >
          缩略图
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'outline'}
          className={tab === 'outline' ? 'is-active' : ''}
          onClick={() => onTabChange('outline')}
        >
          目录
        </button>
        <button type="button" className="pdf-side-collapse" aria-label="收起侧栏" title="收起侧栏" onClick={onClose}>
          ‹
        </button>
      </div>

      <div className="pdf-thumb-panel" hidden={tab !== 'thumbs'}>
        <div className="pdf-thumb-zoom">
          <button
            type="button"
            aria-label="收窄导航栏"
            disabled={panelWidth <= MIN_PANEL_WIDTH}
            onClick={() => onPanelWidthChange(clampPanelWidth(panelWidth - PANEL_WIDTH_KEY_STEP))}
          >
            −
          </button>
          <input
            type="range"
            min={MIN_PANEL_WIDTH}
            max={MAX_PANEL_WIDTH}
            step={PANEL_WIDTH_SLIDER_STEP}
            value={panelWidth}
            aria-label="导航栏宽度"
            onChange={(event) => onPanelWidthChange(clampPanelWidth(Number(event.target.value)))}
          />
          <button
            type="button"
            aria-label="拉宽导航栏"
            disabled={panelWidth >= MAX_PANEL_WIDTH}
            onClick={() => onPanelWidthChange(clampPanelWidth(panelWidth + PANEL_WIDTH_KEY_STEP))}
          >
            ＋
          </button>
        </div>
        <div
          className="pdf-thumb-list"
          ref={listRef}
          style={{ '--thumb-columns': columns } as CSSProperties}
        >
          {pages.length === 0 ? (
            <p className="pdf-side-empty">还没有可显示的页面。</p>
          ) : (
            <Document
              file={fileUrl}
              className="pdf-thumb-document"
              // Keep the panel's own loading text instead of suspending: the
              // only Suspense boundary lives above the whole reader.
              suspense={false}
              loading={<span className="pdf-side-empty">正在加载…</span>}
              error={<span className="pdf-side-empty">缩略图加载失败。</span>}
              noData={<span className="pdf-side-empty">请选择一篇论文。</span>}
            >
              {pages.map((page) => (
                <PageThumbnail
                  key={page}
                  pageNumber={page}
                  width={thumbWidth}
                  aspect={aspect}
                  active={page === pageNumber}
                  hasNote={notePageSet.has(page)}
                  onSelect={selectPage}
                />
              ))}
            </Document>
          )}
        </div>
      </div>

      <div className="pdf-outline-panel" hidden={tab !== 'outline'}>
        {outline.length === 0 ? (
          <p className="pdf-side-empty">
            {outlineLoading
              ? '正在读取目录…'
              : '这篇论文没有内嵌书签，也没能从正文中识别出章节。'}
          </p>
        ) : (
          <>
            <div className="pdf-outline-tools">
              <span>{outlineSource === 'text' ? '由正文推断' : `${outline.length} 个条目`}</span>
              <button type="button" onClick={() => setExpandedIds(new Set(branchIds))}>展开全部</button>
              <button type="button" onClick={() => setExpandedIds(new Set())}>收起全部</button>
            </div>
            <div className="pdf-outline-list">
              {visibleOutline.map((row) => (
                <div
                  className="pdf-outline-row"
                  key={row.entry.id}
                  style={{ paddingLeft: 4 + (row.entry.level - baseLevel) * 12 }}
                >
                  {row.hasChildren ? (
                    <button
                      type="button"
                      className={`pdf-outline-toggle${row.expanded ? ' is-open' : ''}`}
                      aria-expanded={row.expanded}
                      aria-label={row.expanded ? `收起 ${row.entry.title}` : `展开 ${row.entry.title}`}
                      onClick={() => toggleOutlineNode(row.entry.id)}
                    >
                      ›
                    </button>
                  ) : (
                    <span className="pdf-outline-toggle is-leaf" aria-hidden="true" />
                  )}
                  <button
                    type="button"
                    className={`pdf-outline-entry ${row.entry.pageNumber === pageNumber ? 'is-active' : ''}`}
                    disabled={row.entry.pageNumber === null}
                    title={row.entry.pageNumber ? `第 ${row.entry.pageNumber} 页` : '没有对应页码'}
                    onClick={() => {
                      if (row.entry.pageNumber) onSelectPage(row.entry.pageNumber)
                    }}
                  >
                    <span>{row.entry.title}</span>
                    {row.entry.pageNumber !== null && <small>{row.entry.pageNumber}</small>}
                  </button>
                </div>
              ))}
            </div>
            {hiddenCount > 0 && (
              <p className="pdf-outline-collapsed-hint">已折叠 {hiddenCount} 个下级条目</p>
            )}
          </>
        )}
      </div>

      <div
        className="pdf-side-resizer"
        role="separator"
        aria-orientation="vertical"
        aria-label="拖动调整导航栏宽度"
        aria-valuemin={MIN_PANEL_WIDTH}
        aria-valuemax={MAX_PANEL_WIDTH}
        aria-valuenow={panelWidth}
        tabIndex={0}
        title="拖动调整宽度"
        onPointerDown={startResize}
        onKeyDown={resizeWithKeyboard}
      />
    </aside>
  )
}
