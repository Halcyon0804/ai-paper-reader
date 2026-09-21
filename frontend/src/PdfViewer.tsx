import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, MouseEvent } from 'react'
import { Document, Page, pdfjs } from 'react-pdf'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import type { SelectionAction } from './api'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import 'react-pdf/dist/Page/TextLayer.css'

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString()

interface PdfViewerProps {
  fileUrl: string
  title: string
  pageCountHint: number
  requestedPage: number
  onPageChange: (pageNumber: number) => void
  onSelectionAction: (
    action: SelectionAction,
    text: string,
    pageNumber: number,
  ) => void
}

interface ActiveSelection {
  text: string
  left: number
  top: number
}

function PdfViewer({
  fileUrl,
  title,
  pageCountHint,
  requestedPage,
  onPageChange,
  onSelectionAction,
}: PdfViewerProps) {
  const viewportRef = useRef<HTMLDivElement>(null)
  const [numPages, setNumPages] = useState(pageCountHint)
  const [containerWidth, setContainerWidth] = useState(560)
  const [scale, setScale] = useState(1)
  const [loadError, setLoadError] = useState('')
  const [activeSelection, setActiveSelection] = useState<ActiveSelection | null>(null)

  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport) return
    const updateWidth = () => setContainerWidth(viewport.clientWidth)
    updateWidth()
    const observer = new ResizeObserver(updateWidth)
    observer.observe(viewport)
    return () => observer.disconnect()
  }, [])

  const pageNumber = Math.min(Math.max(requestedPage, 1), Math.max(numPages, 1))
  const setPage = (nextPage: number) => {
    setActiveSelection(null)
    onPageChange(Math.min(Math.max(nextPage, 1), Math.max(numPages, 1)))
  }

  const handlePageInput = (event: ChangeEvent<HTMLInputElement>) => {
    const nextPage = Number(event.target.value)
    if (Number.isFinite(nextPage)) setPage(nextPage)
  }

  const handleLoadSuccess = (pdf: PDFDocumentProxy) => {
    setNumPages(pdf.numPages)
    setLoadError('')
    if (pageNumber > pdf.numPages) onPageChange(pdf.numPages)
  }

  const handleTextSelection = () => {
    const viewport = viewportRef.current
    const selection = window.getSelection()
    if (!viewport || !selection || selection.isCollapsed || selection.rangeCount === 0) {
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
      left: Math.min(Math.max(unclampedLeft, 112), Math.max(viewport.scrollWidth - 112, 112)),
      top: Math.max(
        selectionRect.top - viewportRect.top + viewport.scrollTop - 48,
        viewport.scrollTop + 8,
      ),
    })
  }

  const runSelectionAction = (
    event: MouseEvent<HTMLButtonElement>,
    action: SelectionAction,
  ) => {
    event.preventDefault()
    if (!activeSelection) return
    onSelectionAction(action, activeSelection.text, pageNumber)
    setActiveSelection(null)
    window.getSelection()?.removeAllRanges()
  }

  return (
    <div className="pdf-viewer">
      <div className="pdf-viewer-heading">
        <div>
          <span className="eyebrow">PDF VIEWER</span>
          <h2 title={title}>{title}</h2>
        </div>
        <span>选择原文可翻译 · 第 {pageNumber} / {numPages || pageCountHint} 页</span>
      </div>

      <div className="pdf-toolbar" aria-label="PDF 阅读控制">
        <button type="button" onClick={() => setPage(pageNumber - 1)} disabled={pageNumber <= 1} aria-label="上一页">←</button>
        <label>
          页码
          <input type="number" min={1} max={numPages} value={pageNumber} onChange={handlePageInput} />
        </label>
        <button type="button" onClick={() => setPage(pageNumber + 1)} disabled={pageNumber >= numPages} aria-label="下一页">→</button>
        <span className="pdf-toolbar-spacer" />
        <button type="button" onClick={() => { setActiveSelection(null); setScale((value) => Math.max(0.75, value - 0.25)) }} disabled={scale <= 0.75} aria-label="缩小">−</button>
        <strong>{Math.round(scale * 100)}%</strong>
        <button type="button" onClick={() => { setActiveSelection(null); setScale((value) => Math.min(2, value + 0.25)) }} disabled={scale >= 2} aria-label="放大">＋</button>
      </div>

      <div
        className="pdf-viewport"
        ref={viewportRef}
        onMouseUp={handleTextSelection}
        onScroll={() => setActiveSelection(null)}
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
          </div>
        )}
        <Document
          key={fileUrl}
          file={fileUrl}
          onLoadSuccess={handleLoadSuccess}
          onLoadError={() => setLoadError('PDF 加载失败，请确认后端仍在运行。')}
          loading={<div className="pdf-state">正在加载 PDF…</div>}
          error={<div className="pdf-state is-error">{loadError || 'PDF 加载失败。'}</div>}
          noData={<div className="pdf-state">请选择一篇论文。</div>}
        >
          <Page
            pageNumber={pageNumber}
            width={Math.max(280, containerWidth - 34)}
            scale={scale}
            renderAnnotationLayer
            renderTextLayer
            loading={<div className="pdf-state">正在渲染第 {pageNumber} 页…</div>}
          />
        </Document>
      </div>
    </div>
  )
}

export default PdfViewer
