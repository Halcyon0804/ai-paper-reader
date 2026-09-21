import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import type { DragEvent, FormEvent } from 'react'
import './App.css'
import {
  ApiError,
  api,
} from './api'
import type {
  ModelStatus,
  PaperDocument,
  RAGAnswerResponse,
  SelectionAction,
  SelectionActionResponse,
  SelectionActionStreamEvent,
  VectorIndexStatus,
} from './api'

const EXAMPLE_QUESTIONS = [
  '这篇论文使用了什么数据集？',
  '作者提出的方法有什么优势？',
  '论文有哪些局限性？',
]

const PdfViewer = lazy(() => import('./PdfViewer'))

const SELECTION_ACTION_LABELS: Record<SelectionAction, string> = {
  translate: '翻译',
  explain: '解释',
  summarize: '总结',
}

type BusyAction = 'upload' | 'index' | 'search' | 'selection' | null
type SelectionProgress = {
  stage: string
  message: string
  output: string
}

function formatBytes(bytes: number) {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}

function App() {
  const inputRef = useRef<HTMLInputElement>(null)
  const pdfPanelRef = useRef<HTMLElement>(null)
  const [backendReady, setBackendReady] = useState(false)
  const [llmStatus, setLlmStatus] = useState<ModelStatus | null>(null)
  const [embeddingStatus, setEmbeddingStatus] = useState<ModelStatus | null>(null)
  const [documents, setDocuments] = useState<PaperDocument[]>([])
  const [selectedDocument, setSelectedDocument] = useState<PaperDocument | null>(null)
  const [documentPanelOpen, setDocumentPanelOpen] = useState(false)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [chunkCount, setChunkCount] = useState(0)
  const [indexStatus, setIndexStatus] = useState<VectorIndexStatus | null>(null)
  const [query, setQuery] = useState(EXAMPLE_QUESTIONS[0])
  const [topK, setTopK] = useState(5)
  const [ragAnswer, setRagAnswer] = useState<RAGAnswerResponse | null>(null)
  const [selectionResult, setSelectionResult] = useState<SelectionActionResponse | null>(null)
  const [selectionProgress, setSelectionProgress] = useState<SelectionProgress | null>(null)
  const [viewerPage, setViewerPage] = useState(1)
  const [busy, setBusy] = useState<BusyAction>(null)
  const [dragActive, setDragActive] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const explainError = (value: unknown) => {
    if (value instanceof ApiError) {
      if (value.code === 'selection_source_mismatch') {
        return '无法确认选中文字来自当前 PDF 页。请重新选择同一页内的一段连续正文后重试。'
      }
      return value.message
    }
    if (value instanceof Error) return value.message
    return '操作失败，请稍后重试。'
  }

  const loadDocumentState = useCallback(async (document: PaperDocument) => {
    setSelectedDocument(document)
    setRagAnswer(null)
    setSelectionResult(null)
    setViewerPage(1)
    setError('')
    try {
      const [chunks, status] = await Promise.all([
        api.chunks(document.id),
        api.indexStatus(document.id),
      ])
      setChunkCount(chunks.total)
      setIndexStatus(status)
    } catch (value) {
      setChunkCount(0)
      setIndexStatus(null)
      setError(explainError(value))
    }
  }, [])

  const refreshDocuments = useCallback(async () => {
    const response = await api.documents()
    setDocuments(response.items)
    return response.items
  }, [])

  useEffect(() => {
    let active = true
    const initialize = async () => {
      try {
        const [health, papers] = await Promise.all([
          api.health(),
          api.documents(),
        ])
        if (!active) return
        setBackendReady(health.status === 'ok')
        setDocuments(papers.items)
        if (papers.items[0]) await loadDocumentState(papers.items[0])
        try {
          const models = await api.models()
          if (active) {
            setLlmStatus(models.llm)
            setEmbeddingStatus(models.embedding)
          }
        } catch {
          if (active) {
            setLlmStatus(null)
            setEmbeddingStatus(null)
          }
        }
      } catch (value) {
        if (!active) return
        setBackendReady(false)
        setError(explainError(value))
      }
    }
    void initialize()
    return () => {
      active = false
    }
  }, [loadDocumentState])

  const acceptFile = (file?: File) => {
    setError('')
    setNotice('')
    if (!file) return
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
      setError('请选择 PDF 文件。')
      return
    }
    setDocumentPanelOpen(true)
    setSelectedFile(file)
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setDragActive(false)
    acceptFile(event.dataTransfer.files[0])
  }

  const handleUpload = async () => {
    if (!selectedFile || busy) return
    setBusy('upload')
    setError('')
    setNotice('')
    try {
      const result = await api.upload(selectedFile)
      const updated = await refreshDocuments()
      const uploaded = updated.find((item) => item.id === result.document.id) ?? result.document
      await loadDocumentState(uploaded)
      setDocumentPanelOpen(false)
      setSelectedFile(null)
      setNotice(result.warning || 'PDF 已解析，可以开始阅读。')
    } catch (value) {
      setError(explainError(value))
    } finally {
      setBusy(null)
    }
  }

  const handleBuildIndex = async () => {
    if (!selectedDocument || busy) return
    setBusy('index')
    setError('')
    setNotice('')
    try {
      await api.buildIndex(selectedDocument.id)
      const status = await api.indexStatus(selectedDocument.id)
      setIndexStatus(status)
      setNotice('论文索引已创建，可以开始提问。')
    } catch (value) {
      setError(explainError(value))
    } finally {
      setBusy(null)
    }
  }

  const handleSearch = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedDocument || !query.trim() || !indexStatus?.ready || busy) return
    setBusy('search')
    setError('')
    setNotice('')
    try {
      const response = await api.ask(selectedDocument.id, query.trim(), topK)
      setRagAnswer(response)
      setSelectionResult(null)
      if (response.refused) setNotice('当前检索证据不足，系统已拒绝生成无依据的结论。')
    } catch (value) {
      setError(explainError(value))
    } finally {
      setBusy(null)
    }
  }

  const handleSelectionAction = async (
    action: SelectionAction,
    text: string,
    pageNumber: number,
  ) => {
    if (!selectedDocument || busy) return
    setBusy('selection')
    setError('')
    setNotice('')
    setSelectionResult(null)
    setRagAnswer(null)
    setSelectionProgress({ stage: 'verifying', message: '正在校验选中文字…', output: '' })
    try {
      await api.selectionActionStream(
        selectedDocument.id,
        action,
        text,
        pageNumber,
        (event: SelectionActionStreamEvent) => {
          if (event.type === 'progress') {
            setSelectionProgress((current) => ({
              stage: event.stage,
              message: event.message,
              output: current?.output ?? '',
            }))
            return
          }
          if (event.type === 'token') {
            setSelectionProgress((current) => ({
              stage: 'generating',
              message: '正在生成翻译内容…',
              output: `${current?.output ?? ''}${event.text}`,
            }))
            return
          }
          if (event.type === 'done') {
            setSelectionResult(event)
            setSelectionProgress(null)
            setNotice(`${SELECTION_ACTION_LABELS[action]}完成，来源已校验为 PDF 第 ${event.pdf_page_number} 页。`)
            return
          }
          throw new ApiError(event.message, 502, event.code)
        },
      )
    } catch (value) {
      setSelectionProgress(null)
      setError(explainError(value))
    } finally {
      setBusy(null)
    }
  }

  const indexingReady = Boolean(indexStatus?.ready)
  const canIndex = Boolean(selectedDocument && chunkCount > 0 && embeddingStatus?.available)
  const jumpToPdfPage = (pageNumber: number) => {
    setViewerPage(pageNumber)
    window.requestAnimationFrame(() => {
      pdfPanelRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    })
  }

  return (
    <main className="app-shell">
      <header className="app-header">
        <div className="brand-mark" aria-hidden="true">P</div>
        <div className="brand-copy">
          <strong>AI Paper Reader</strong>
          <span>Academic workspace</span>
        </div>
        <div className="header-document" title={selectedDocument?.original_filename || '未选择论文'}>
          {selectedDocument?.title || selectedDocument?.original_filename || '未选择论文'}
        </div>
        <span
          className={`system-status ${backendReady ? 'is-ready' : 'is-down'}`}
          title={`FastAPI ${backendReady ? '已连接' : '未连接'} · Ollama ${embeddingStatus?.available ? '可用' : '未就绪'} · DeepSeek ${llmStatus?.available ? '可用' : '未就绪'}`}
        >
          <i /> {backendReady ? 'Online' : 'Offline'}
        </span>
      </header>

      {(error || notice) && (
        <div className={`message-bar ${error ? 'is-error' : 'is-success'}`} role="status">
          <span>{error || notice}</span>
          <button type="button" onClick={() => { setError(''); setNotice('') }} aria-label="关闭提示">×</button>
        </div>
      )}

      <section
        className={`workspace ${documentPanelOpen || !selectedDocument ? 'is-sidebar-open' : 'is-sidebar-collapsed'}`}
        aria-label="论文检索工作区"
      >
        {documentPanelOpen || !selectedDocument ? (
          <aside className={`library-sidebar ${selectedDocument ? 'has-document' : 'is-required'}`} aria-label="论文库">
            <div className="sidebar-header">
              <div>
                <span className="sidebar-kicker">PAPERS</span>
                <h1>论文库</h1>
              </div>
              {selectedDocument && (
                <button
                  className="sidebar-close"
                  type="button"
                  aria-label="收起论文库"
                  onClick={() => setDocumentPanelOpen(false)}
                >
                  ‹
                </button>
              )}
            </div>

            <button className="sidebar-add-button" type="button" onClick={() => inputRef.current?.click()}>
              <span aria-hidden="true">＋</span> 添加 PDF
            </button>
            <input
              ref={inputRef}
              type="file"
              accept="application/pdf,.pdf"
              onChange={(event) => acceptFile(event.target.files?.[0])}
              hidden
            />

            {(!selectedDocument || selectedFile) && (
              <div
                className={`sidebar-upload ${dragActive ? 'is-dragging' : ''}`}
                onDragEnter={(event) => { event.preventDefault(); setDragActive(true) }}
                onDragOver={(event) => event.preventDefault()}
                onDragLeave={() => setDragActive(false)}
                onDrop={handleDrop}
              >
                <strong>{selectedFile ? selectedFile.name : '拖入 PDF 文件'}</strong>
                <small>{selectedFile ? `${formatBytes(selectedFile.size)} · 准备上传` : '本地保存论文与索引'}</small>
                <div className="sidebar-upload-actions">
                  <button className="sidebar-select-button" type="button" onClick={() => inputRef.current?.click()}>
                    选择文件
                  </button>
                  {selectedFile && (
                    <button className="sidebar-upload-button" type="button" disabled={Boolean(busy)} onClick={handleUpload}>
                      {busy === 'upload' ? '解析中…' : '上传'}
                    </button>
                  )}
                </div>
              </div>
            )}

            {selectedDocument && (
              <div className="sidebar-current">
                <div className="sidebar-current-title">
                  <span className="sidebar-file-icon" aria-hidden="true">P</span>
                  <div>
                    <strong>{selectedDocument.title || selectedDocument.original_filename}</strong>
                    <small>{selectedDocument.page_count} pages · {indexingReady ? 'indexed' : 'not indexed'}</small>
                  </div>
                </div>
                {!indexingReady && (
                  <button className="sidebar-index-button" type="button" disabled={!canIndex || Boolean(busy)} onClick={handleBuildIndex}>
                    {busy === 'index' ? '创建索引中…' : '创建本地索引'}
                  </button>
                )}
              </div>
            )}

            <div className="sidebar-list-heading">
              <span>Recent papers</span>
              <span>{documents.length}</span>
            </div>
            <div className="document-list">
              {documents.length === 0 ? (
                <p className="list-empty">上传后的论文会出现在这里。</p>
              ) : documents.map((document) => (
                <button
                  type="button"
                  className={`document-row ${selectedDocument?.id === document.id ? 'is-selected' : ''}`}
                  key={document.id}
                  onClick={() => void loadDocumentState(document)}
                >
                  <span className="mini-file">P</span>
                  <span className="document-row-copy">
                    <strong>{document.title || document.original_filename}</strong>
                    <small>{document.page_count} pages · {formatDate(document.created_at)}</small>
                  </span>
                  <span aria-hidden="true">›</span>
                </button>
              ))}
            </div>
          </aside>
        ) : (
          <button className="sidebar-trigger" type="button" aria-label="展开论文库" onClick={() => setDocumentPanelOpen(true)}>
            <span aria-hidden="true">☰</span>
            Papers
          </button>
        )}

        <section className="paper-column">
          {selectedDocument && (
            <article className="panel pdf-panel" ref={pdfPanelRef}>
              <Suspense fallback={<div className="pdf-module-loading">正在加载 PDF 阅读器…</div>}>
                <PdfViewer
                  key={selectedDocument.id}
                  fileUrl={api.documentFileUrl(selectedDocument.id)}
                  title={selectedDocument.title || selectedDocument.original_filename}
                  pageCountHint={selectedDocument.page_count}
                  requestedPage={viewerPage}
                  onPageChange={setViewerPage}
                  onSelectionAction={handleSelectionAction}
                />
              </Suspense>
            </article>
          )}
        </section>

        <aside className="panel search-panel">
          <div className="panel-heading search-heading">
            <div>
              <span className="eyebrow">ASSISTANT</span>
              <h1>Paper Assistant</h1>
            </div>
            <span className={`assistant-status ${indexingReady ? 'is-ready' : ''}`}>
              <i /> {indexingReady ? 'Ready' : 'Index needed'}
            </span>
          </div>

          <form className="search-form" onSubmit={handleSearch}>
            <label htmlFor="paper-query">Ask about this paper</label>
            <div className="query-box">
              <textarea
                id="paper-query"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="例如：这篇论文使用了什么数据集？"
                rows={3}
                disabled={!selectedDocument}
              />
              <div className="query-controls">
                <label>
                  返回
                  <select value={topK} onChange={(event) => setTopK(Number(event.target.value))}>
                    {[3, 5, 8, 10].map((value) => <option key={value} value={value}>Top {value}</option>)}
                  </select>
                </label>
                <button type="submit" disabled={!indexingReady || !query.trim() || Boolean(busy)}>
                  {busy === 'search' ? 'Thinking…' : 'Ask'} <span aria-hidden="true">↑</span>
                </button>
              </div>
            </div>
            <div className="example-questions">
              {EXAMPLE_QUESTIONS.map((question) => (
                <button type="button" key={question} onClick={() => setQuery(question)}>{question}</button>
              ))}
            </div>
          </form>

          <div className="results-heading">
            <div>
              <h2>
                {busy === 'selection'
                  ? '正在生成选中文字结果'
                  : selectionResult
                  ? `${SELECTION_ACTION_LABELS[selectionResult.action]}结果`
                  : ragAnswer
                    ? (ragAnswer.refused ? '证据不足' : '回答')
                    : '开始对话'}
              </h2>
              <p>
                {busy === 'selection'
                  ? '来源已校验，内容正在实时生成。'
                  : selectionResult
                  ? '选中文字与页码已由论文原文核对。'
                  : '回答基于论文原文，引用会标注对应页码。'}
              </p>
            </div>
            {selectionResult
              ? <span>p. {selectionResult.pdf_page_number}</span>
              : ragAnswer && <span>召回 {ragAnswer.retrieved_evidence_count} 条证据</span>}
          </div>

          <div className="results-list">
            {!selectedDocument ? (
              <div className="results-empty"><span>⌁</span><h3>请先上传论文</h3><p>解析、切分并创建索引后即可检索。</p></div>
            ) : busy === 'selection' ? (
              <article className="selection-progress-card" aria-live="polite">
                <div className="selection-progress-heading">
                  <span className="progress-spinner" aria-hidden="true" />
                  <div>
                    <strong>{selectionProgress?.message ?? '正在准备翻译…'}</strong>
                    <small>内容会随着模型生成逐段出现</small>
                  </div>
                  <span className="progress-stage">
                    {selectionProgress?.stage === 'generating' ? '3/3' : selectionProgress?.stage === 'requesting' ? '2/3' : '1/3'}
                  </span>
                </div>
                <div className="selection-progress-track">
                  <i className={`is-${selectionProgress?.stage ?? 'verifying'}`} />
                </div>
                {selectionProgress?.output && (
                  <p className="selection-stream-preview">{selectionProgress.output}<span className="stream-caret" aria-hidden="true">▌</span></p>
                )}
              </article>
            ) : selectionResult ? (
              <article className="selection-result-card">
                <div className="answer-label">
                  <span>{SELECTION_ACTION_LABELS[selectionResult.action]}</span>
                </div>
                <p className="selection-output">{selectionResult.result}</p>
                <div className="selection-source">
                  <div>
                    <strong>Source · p. {selectionResult.pdf_page_number}</strong>
                    <button
                      type="button"
                      onClick={() => jumpToPdfPage(selectionResult.pdf_page_number)}
                    >
                      打开 ↗
                    </button>
                  </div>
                  <p>{selectionResult.source_text}</p>
                </div>
              </article>
            ) : !indexingReady ? (
              <div className="results-empty"><span>◇</span><h3>准备论文索引</h3><p>在论文库中创建索引后即可开始提问。</p></div>
            ) : !ragAnswer ? (
              <div className="results-empty"><span>⌕</span><h3>Ask a question</h3><p>试着问问这篇论文的贡献、数据集或局限性。</p></div>
            ) : (
              <>
                <article className={`answer-card ${ragAnswer.refused ? 'is-refused' : ''}`}>
                  <div className="answer-label">
                    <span>{ragAnswer.refused ? '已安全拒答' : 'AI 回答'}</span>
                  </div>
                  <p>{ragAnswer.answer}</p>
                </article>

                {ragAnswer.citations.length > 0 && (
                  <div className="evidence-divider">
                    <strong>引用证据</strong>
                    <span>仅展示回答实际引用的原文</span>
                  </div>
                )}

                {ragAnswer.citations.map((hit) => (
                  <article className="result-card" key={`${hit.evidence_id}-${hit.chunk_id}`}>
                    <div className="result-meta">
                      <button
                        type="button"
                        className="page-citation"
                        onClick={() => jumpToPdfPage(hit.pdf_page_number)}
                        title="在 PDF 中打开该页"
                      >
                        p. {hit.pdf_page_number} ↗
                      </button>
                      <span>{hit.evidence_id}</span>
                    <span>Evidence</span>
                    </div>
                    <p>{hit.text}</p>
                  </article>
                ))}
              </>
            )}
          </div>

        </aside>
      </section>

      <footer className="app-footer">
        <span>论文与索引仅保存在本机</span>
      </footer>
    </main>
  )
}

export default App
