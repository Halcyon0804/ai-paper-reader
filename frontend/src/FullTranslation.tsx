import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import './fullTranslation.css'
import { ApiError, api } from './api'
import type { FullTranslationEvent, PaperDocument, PaperPage } from './api'
import ReadingSizeSelect from './ReadingSizeSelect'
import { loadReadingSize, readingMetrics, saveReadingSize } from './reading'
import type { ReadingSize } from './reading'
import {
  clearTranslatedPages,
  documentIdFromLocation,
  downloadText,
  loadTranslatedPages,
  markdownFilename,
  saveTranslatedPages,
  translationToMarkdown,
} from './fullTranslation'
import type { TranslatedPage } from './fullTranslation'

/** How often the in-progress page is pushed to React while tokens stream in. */
const STREAM_FLUSH_MS = 120

/**
 * Pages the backend will translate. It skips near-empty pages, so the window
 * has to use the same rule — otherwise the progress bar could never reach 100%
 * and "continue" would keep re-requesting a page that is never translated.
 */
const MIN_TRANSLATABLE_CHARS = 40

function needsTranslation(page: PaperPage): boolean {
  return page.has_text && page.text.trim().length >= MIN_TRANSLATABLE_CHARS
}

interface StreamingPage {
  pageNumber: number
  text: string
}

function explain(value: unknown): string {
  if (value instanceof ApiError) return value.message
  if (value instanceof Error) return value.message
  return '发生未知错误。'
}

function FullTranslation() {
  const documentId = useMemo(() => documentIdFromLocation(window.location.search), [])
  const [document, setDocument] = useState<PaperDocument | null>(null)
  const [pages, setPages] = useState<PaperPage[]>([])
  const [translated, setTranslated] = useState<TranslatedPage[]>([])
  const [streaming, setStreaming] = useState<StreamingPage | null>(null)
  const [running, setRunning] = useState(false)
  const [model, setModel] = useState('')
  const [error, setError] = useState('')
  const [readingSize, setReadingSize] = useState<ReadingSize>(() => loadReadingSize('result'))

  const streamRef = useRef<StreamingPage | null>(null)
  const flushTimerRef = useRef(0)
  const abortRef = useRef<AbortController | null>(null)
  /** Pages already finished, kept in a ref so token callbacks never go stale. */
  const translatedRef = useRef<TranslatedPage[]>([])

  const flushStream = useCallback(() => {
    flushTimerRef.current = 0
    setStreaming(streamRef.current ? { ...streamRef.current } : null)
  }, [])

  const scheduleFlush = useCallback(() => {
    if (flushTimerRef.current) return
    flushTimerRef.current = window.setTimeout(flushStream, STREAM_FLUSH_MS)
  }, [flushStream])

  const commitPage = useCallback((pageNumber: number, text: string) => {
    const next = [
      ...translatedRef.current.filter((item) => item.pageNumber !== pageNumber),
      { pageNumber, text },
    ].sort((left, right) => left.pageNumber - right.pageNumber)
    translatedRef.current = next
    setTranslated(next)
    if (documentId) saveTranslatedPages(documentId, next)
  }, [documentId])

  useEffect(() => {
    if (!documentId) return
    translatedRef.current = loadTranslatedPages(documentId)
    setTranslated(translatedRef.current)
  }, [documentId])

  useEffect(() => {
    if (!documentId) return
    let active = true
    const load = async () => {
      try {
        const [documentInfo, pageList] = await Promise.all([
          api.document(documentId),
          api.pages(documentId),
        ])
        if (!active) return
        setDocument(documentInfo)
        setPages([...pageList.items].sort((left, right) => left.pdf_page_number - right.pdf_page_number))
        window.document.title = `${documentInfo.title || documentInfo.original_filename} · 全文翻译`
      } catch (value) {
        if (active) setError(explain(value))
      }
    }
    void load()
    return () => { active = false }
  }, [documentId])

  useEffect(() => () => {
    if (flushTimerRef.current) window.clearTimeout(flushTimerRef.current)
    abortRef.current?.abort()
  }, [])

  const handleEvent = useCallback((event: FullTranslationEvent) => {
    switch (event.type) {
      case 'plan':
        setModel(`${event.provider} · ${event.model}`)
        break
      case 'block_start':
        streamRef.current = { pageNumber: event.pdf_page_number, text: '' }
        scheduleFlush()
        break
      case 'token':
        if (!streamRef.current || streamRef.current.pageNumber !== event.pdf_page_number) {
          streamRef.current = { pageNumber: event.pdf_page_number, text: '' }
        }
        streamRef.current.text += event.text
        scheduleFlush()
        break
      case 'page_done':
        streamRef.current = null
        setStreaming(null)
        commitPage(event.pdf_page_number, event.text)
        break
      case 'block_error':
        setError(`第 ${event.pdf_page_number} 页有一段没有翻译成功：${event.message}`)
        break
      case 'error':
        setError(event.message)
        break
      default:
        break
    }
  }, [commitPage, scheduleFlush])

  /** First page that still needs translating, or undefined when the paper is done. */
  const firstPendingPage = useMemo(() => {
    const done = new Set(translated.map((page) => page.pageNumber))
    return pages.find((page) => needsTranslation(page) && !done.has(page.pdf_page_number))?.pdf_page_number
  }, [pages, translated])

  const start = useCallback(async (fromPage?: number) => {
    if (!documentId || running) return
    setRunning(true)
    setError('')
    const controller = new AbortController()
    abortRef.current = controller
    try {
      // Resuming only sends the pages that are still missing, so a paper that
      // was interrupted halfway is not translated again from the start.
      await api.fullTranslationStream(
        documentId,
        { startPage: fromPage },
        handleEvent,
        controller.signal,
      )
    } catch (value) {
      if (value instanceof DOMException && value.name === 'AbortError') {
        setError('已停止。已完成的页面会保留。')
      } else {
        setError(explain(value))
      }
    } finally {
      abortRef.current = null
      streamRef.current = null
      setStreaming(null)
      setRunning(false)
    }
  }, [documentId, handleEvent, running])

  const stop = () => {
    abortRef.current?.abort()
  }

  const restart = () => {
    if (!documentId) return
    abortRef.current?.abort()
    clearTranslatedPages(documentId)
    translatedRef.current = []
    setTranslated([])
    setStreaming(null)
    void start()
  }

  const exportMarkdown = () => {
    const title = document?.title || document?.original_filename || 'paper'
    downloadText(markdownFilename(title), translationToMarkdown(title, translated))
  }

  const handleReadingSize = (size: ReadingSize) => {
    setReadingSize(size)
    saveReadingSize('result', size)
  }

  const metrics = readingMetrics(readingSize)
  const sizeVars = {
    '--result-fs': metrics.fontSize,
    '--result-lh': metrics.lineHeight,
    '--result-fs-small': metrics.smallSize,
  } as CSSProperties
  const doneCount = translated.length
  const readablePages = pages.filter(needsTranslation).length
  const progress = readablePages > 0
    ? Math.min(100, Math.round((doneCount / readablePages) * 100))
    : 0
  const finished = readablePages > 0 && firstPendingPage === undefined

  if (!documentId) {
    return (
      <div className="translation-shell" style={sizeVars}>
        <p className="translation-missing">没有指定论文。请在阅读器里点击「全文翻译」重新打开这个窗口。</p>
      </div>
    )
  }

  return (
    <div className="translation-shell" style={sizeVars}>
      <header className="translation-header">
        <div className="translation-heading">
          <span className="translation-kicker">FULL TRANSLATION</span>
          <h1>{document?.title || document?.original_filename || '正在载入论文…'}</h1>
          <small>
            {doneCount} / {readablePages || '–'} 页已完成
            {model && ` · ${model}`}
            {running && ' · 正在翻译'}
            {finished && ' · 已全部翻译'}
          </small>
        </div>
        <div className="translation-actions">
          <ReadingSizeSelect
            value={readingSize}
            onChange={handleReadingSize}
            label="字号"
            ariaLabel="译文字号"
          />
          {running ? (
            <button type="button" className="is-stop" onClick={stop}>停止</button>
          ) : (
            <button
              type="button"
              className="is-primary"
              disabled={finished || readablePages === 0}
              onClick={() => void start(firstPendingPage)}
            >
              {finished ? '已全部翻译' : doneCount > 0 ? '继续翻译' : '开始翻译'}
            </button>
          )}
          <button type="button" disabled={doneCount === 0} onClick={exportMarkdown}>导出 Markdown</button>
          <button type="button" disabled={running || doneCount === 0} onClick={restart}>重新翻译</button>
        </div>
      </header>

      <div className="translation-progress" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}>
        <i style={{ width: `${progress}%` }} />
      </div>

      {error && (
        <div className="translation-message" role="status">
          <span>{error}</span>
          <button type="button" onClick={() => setError('')} aria-label="关闭提示">×</button>
        </div>
      )}

      <main className="translation-body">
        {pages.length === 0 && !error && <p className="translation-empty">正在读取论文内容…</p>}
        {pages.map((page) => {
          const done = translated.find((item) => item.pageNumber === page.pdf_page_number)
          const live = streaming?.pageNumber === page.pdf_page_number ? streaming.text : null
          return (
            <article className="translation-page" key={page.pdf_page_number}>
              <div className="translation-page-head">
                <span>第 {page.pdf_page_number} 页</span>
                <span className={`translation-page-state ${done ? 'is-done' : live !== null ? 'is-live' : ''}`}>
                  {done
                    ? '已翻译'
                    : live !== null
                    ? '翻译中…'
                    : needsTranslation(page) ? '等待翻译' : '可略过'}
                </span>
              </div>
              {done || live !== null ? (
                <p className="translation-text">
                  {done?.text ?? live}
                  {live !== null && !done && <span className="translation-caret" aria-hidden="true">▌</span>}
                </p>
              ) : (
                <p className="translation-placeholder">
                  {needsTranslation(page) ? '这一页排在翻译队列中。' : '这一页没有可提取的文本，可能是扫描图或纯图表页。'}
                </p>
              )}
              {page.has_text && (done || live !== null) && (
                <details className="translation-source">
                  <summary>对照原文</summary>
                  <p>{page.text}</p>
                </details>
              )}
            </article>
          )
        })}
      </main>
    </div>
  )
}

export default FullTranslation
