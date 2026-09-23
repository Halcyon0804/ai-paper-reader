import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties, DragEvent, FormEvent } from 'react'
import './App.css'
import {
  ApiError,
  NOTE_COLORS,
  api,
} from './api'
import type {
  HistoryEntry,
  ModelStatus,
  NoteColor,
  PaperNote,
  PaperPage,
  PaperDocument,
  RAGAnswerResponse,
  SelectionAction,
  SelectionActionResponse,
  SelectionActionStreamEvent,
  VectorIndexStatus,
} from './api'
import ReadingSizeSelect from './ReadingSizeSelect'
import type { NoteAnchor } from './noteHighlight'
import { loadReadPosition, saveReadPosition } from './readPosition'
import {
  loadReadingSize,
  readingMetrics,
  saveReadingSize,
} from './reading'
import type { ReadingSize } from './reading'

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

const NOTE_COLOR_LABELS: Record<NoteColor, string> = {
  amber: '琥珀',
  rose: '玫红',
  sky: '天蓝',
  mint: '薄荷',
  violet: '紫罗兰',
}

type BusyAction = 'upload' | 'index' | 'search' | 'selection' | 'note' | 'rename' | 'delete' | null
type SelectionProgress = {
  stage: string
  message: string
  output: string
}

/**
 * One entry in the assistant result feed. Translations, explanations, summaries
 * and answers live side by side instead of replacing each other, and a pinned
 * entry survives every later action.
 */
type ResultEntry =
  | {
      id: string
      kind: 'selection'
      pinned: boolean
      payload: SelectionActionResponse
    }
  | {
      id: string
      kind: 'rag'
      pinned: boolean
      payload: RAGAnswerResponse
    }

let resultEntrySequence = 0

function nextResultId(kind: ResultEntry['kind']) {
  resultEntrySequence += 1
  return `${kind}-${resultEntrySequence}`
}

/**
 * Append a result, dropping the previous unpinned entry of the same kind.
 * Pinned entries are never removed automatically.
 */
function mergeResult(current: ResultEntry[], entry: ResultEntry): ResultEntry[] {
  const kept = current.filter((item) => item.pinned || item.kind !== entry.kind)
  return [entry, ...kept].slice(0, 20)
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
  const activeDocumentIdRef = useRef<string | null>(null)
  const evidenceRequestIdRef = useRef(0)
  const [backendReady, setBackendReady] = useState(false)
  const [llmStatus, setLlmStatus] = useState<ModelStatus | null>(null)
  const [embeddingStatus, setEmbeddingStatus] = useState<ModelStatus | null>(null)
  const [translationStatus, setTranslationStatus] = useState<ModelStatus | null>(null)
  const [modelsRefreshing, setModelsRefreshing] = useState(false)
  const [documents, setDocuments] = useState<PaperDocument[]>([])
  const [selectedDocument, setSelectedDocument] = useState<PaperDocument | null>(null)
  const [documentPanelOpen, setDocumentPanelOpen] = useState(false)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [renameOpen, setRenameOpen] = useState(false)
  const [renameDraft, setRenameDraft] = useState('')
  const [chunkCount, setChunkCount] = useState(0)
  const [indexStatus, setIndexStatus] = useState<VectorIndexStatus | null>(null)
  const [query, setQuery] = useState(EXAMPLE_QUESTIONS[0])
  const [topK, setTopK] = useState(5)
  const [results, setResults] = useState<ResultEntry[]>([])
  const [selectionProgress, setSelectionProgress] = useState<SelectionProgress | null>(null)
  const [historyEntries, setHistoryEntries] = useState<HistoryEntry[]>([])
  const [conversationHistoryIds, setConversationHistoryIds] = useState<number[]>([])
  const [historyOpen, setHistoryOpen] = useState(false)
  const [notesOpen, setNotesOpen] = useState(false)
  const [notes, setNotes] = useState<PaperNote[]>([])
  const [noteDraft, setNoteDraft] = useState('')
  const [noteColor, setNoteColor] = useState<NoteColor>(NOTE_COLORS[0])
  const [noteWithPage, setNoteWithPage] = useState(true)
  /** PDF passage the draft note is anchored to, if it came from a selection. */
  const [noteQuote, setNoteQuote] = useState<string | null>(null)
  /** Page of that passage; overrides the page currently on screen. */
  const [noteAnchorPage, setNoteAnchorPage] = useState<number | null>(null)
  const [noteColorFilter, setNoteColorFilter] = useState<NoteColor | 'all'>('all')
  const [noteOnlyCurrentPage, setNoteOnlyCurrentPage] = useState(false)
  const [focusedNoteId, setFocusedNoteId] = useState<number | null>(null)
  const [editingNote, setEditingNote] = useState<PaperNote | null>(null)
  const [pages, setPages] = useState<PaperPage[]>([])
  const [readingSize, setReadingSize] = useState<ReadingSize>(() => loadReadingSize('reading'))
  const [resultSize, setResultSize] = useState<ReadingSize>(() => loadReadingSize('result'))
  const [viewerPage, setViewerPage] = useState(1)
  const [evidenceFocus, setEvidenceFocus] = useState<{ pageNumber: number; text: string; requestId: number } | null>(null)
  const [busy, setBusy] = useState<BusyAction>(null)
  const [dragActive, setDragActive] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const pinnedCount = results.filter((item) => item.pinned).length

  /** Notes after the colour / current-page filters of the note panel. */
  const visibleNotes = useMemo(
    () => notes.filter((note) => (
      (noteColorFilter === 'all' || note.color === noteColorFilter) &&
      (!noteOnlyCurrentPage || note.pdf_page_number === viewerPage)
    )),
    [noteColorFilter, noteOnlyCurrentPage, notes, viewerPage],
  )

  /** Pages that carry a note, dotted in the PDF thumbnail list. */
  const notePages = useMemo(
    () => [...new Set(notes
      .map((note) => note.pdf_page_number)
      .filter((page): page is number => page !== null))],
    [notes],
  )

  /** Notes anchored to a passage: highlighted on the page in their colour. */
  const noteAnchors = useMemo<NoteAnchor[]>(
    () => notes
      .filter((note) => note.pdf_page_number !== null && note.quote)
      .map((note) => ({
        id: note.id,
        pageNumber: note.pdf_page_number as number,
        quote: note.quote as string,
        color: note.color,
        content: note.content,
      })),
    [notes],
  )

  const changeReadingSize = useCallback((size: ReadingSize) => {
    setReadingSize(size)
    saveReadingSize('reading', size)
  }, [])

  const changeResultSize = useCallback((size: ReadingSize) => {
    setResultSize(size)
    saveReadingSize('result', size)
  }, [])

  const pushResult = useCallback((entry: ResultEntry) => {
    setResults((current) => mergeResult(current, entry))
  }, [])

  const toggleResultPinned = useCallback((id: string) => {
    setResults((current) => current.map((item): ResultEntry => (
      item.id === id ? { ...item, pinned: !item.pinned } : item
    )))
  }, [])

  const removeResult = useCallback((id: string) => {
    setResults((current) => current.filter((item) => item.id !== id))
  }, [])

  const clearUnpinnedResults = useCallback(() => {
    setResults((current) => current.filter((item) => item.pinned))
  }, [])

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
    activeDocumentIdRef.current = document.id
    setSelectedDocument(document)
    setRenameOpen(false)
    setRenameDraft(document.title)
    setResults([])
    setSelectionProgress(null)
    setHistoryEntries([])
    setConversationHistoryIds([])
    setHistoryOpen(false)
    setNotesOpen(false)
    setNotes([])
    setNoteDraft('')
    setNoteColor(NOTE_COLORS[0])
    setNoteQuote(null)
    setNoteAnchorPage(null)
    setNoteColorFilter('all')
    setNoteOnlyCurrentPage(false)
    setFocusedNoteId(null)
    setEditingNote(null)
    setChunkCount(0)
    setIndexStatus(null)
    setPages([])
    setViewerPage(1)
    setEvidenceFocus(null)
    setError('')
    const [chunks, status, history, savedNotes, documentPages] = await Promise.allSettled([
      api.chunks(document.id),
      api.indexStatus(document.id),
      api.history(document.id),
      api.notes(document.id),
      api.pages(document.id),
    ])
    if (activeDocumentIdRef.current !== document.id) return
    setChunkCount(chunks.status === 'fulfilled' ? chunks.value.total : 0)
    setIndexStatus(status.status === 'fulfilled' ? status.value : null)
    setHistoryEntries(history.status === 'fulfilled' ? history.value.items : [])
    setNotes(savedNotes.status === 'fulfilled' ? savedNotes.value.items : [])
    setPages(documentPages.status === 'fulfilled' ? documentPages.value.items : [])
    const failure = [chunks, status, history, savedNotes, documentPages].find((item) => item.status === 'rejected')
    if (failure?.status === 'rejected') setError(explainError(failure.reason))
    // Reopen the paper where the reader left it off.
    const savedPage = loadReadPosition(document.id)
    const lastPage = document.page_count ?? 0
    if (savedPage !== null && savedPage > 1 && (lastPage === 0 || savedPage <= lastPage)) {
      setViewerPage(savedPage)
      setNotice(`已回到上次阅读的第 ${savedPage} 页。`)
    }
  }, [])

  const handleViewerPageChange = useCallback((page: number) => {
    setViewerPage(page)
    setEvidenceFocus(null)
    const documentId = activeDocumentIdRef.current
    if (documentId) saveReadPosition(documentId, page)
  }, [])

  const refreshHistory = (documentId: string) => {
    void api.history(documentId).then((response) => {
      if (activeDocumentIdRef.current === documentId) setHistoryEntries(response.items)
    }).catch(() => {
      if (activeDocumentIdRef.current === documentId) {
        setError('结果已生成，但历史记录加载失败。请刷新页面后重试。')
      }
    })
  }

  const restoreHistory = (entry: HistoryEntry) => {
    setHistoryOpen(false)
    setError('')
    if (entry.kind === 'rag') {
      pushResult({ id: nextResultId('rag'), kind: 'rag', pinned: false, payload: entry.response })
      setQuery(entry.response.query)
      setConversationHistoryIds([entry.id])
    } else {
      pushResult({ id: nextResultId('selection'), kind: 'selection', pinned: false, payload: entry.response })
    }
  }

  const handleSaveNote = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedDocument || !noteDraft.trim() || busy) return
    const documentId = selectedDocument.id
    setBusy('note')
    setError('')
    try {
      const pageNumber = noteWithPage ? (noteAnchorPage ?? editingNote?.pdf_page_number ?? viewerPage) : null
      await api.saveNote(
        documentId,
        noteDraft.trim(),
        pageNumber,
        noteColor,
        editingNote?.id,
        pageNumber ? noteQuote : null,
        editingNote?.pinned ?? false,
      )
      const response = await api.notes(documentId)
      if (activeDocumentIdRef.current === documentId) {
        setNotes(response.items)
        setNoteDraft('')
        setNoteColor(NOTE_COLORS[0])
        setNoteQuote(null)
        setNoteAnchorPage(null)
        setEditingNote(null)
        setNotice('笔记已保存在本机。')
      }
    } catch (value) {
      setError(explainError(value))
    } finally {
      setBusy(null)
    }
  }

  /** Pinning rewrites the note through the same endpoint, keeping every field. */
  const handleToggleNotePinned = async (note: PaperNote) => {
    if (!selectedDocument || busy) return
    const documentId = selectedDocument.id
    setBusy('note')
    setError('')
    try {
      await api.saveNote(
        documentId,
        note.content,
        note.pdf_page_number,
        note.color,
        note.id,
        note.quote,
        !note.pinned,
      )
      const response = await api.notes(documentId)
      if (activeDocumentIdRef.current === documentId) setNotes(response.items)
    } catch (value) {
      setError(explainError(value))
    } finally {
      setBusy(null)
    }
  }

  /**
   * "笔记" in the PDF selection toolbar: the selected passage becomes the
   * note's anchor so the note can jump back and highlight it later.
   *
   * While an existing note is being edited the passage is attached to that
   * note instead of starting a new one — that is how a note written before
   * quotes existed gets an anchor.
   */
  const handleNoteFromSelection = useCallback((text: string, pageNumber: number) => {
    if (!editingNote) {
      setEditingNote(null)
      setNoteDraft('')
      setNoteColor(NOTE_COLORS[0])
    }
    setNoteQuote(text)
    setNoteAnchorPage(pageNumber)
    setNoteWithPage(true)
    setNoteColorFilter('all')
    setNoteOnlyCurrentPage(false)
    setHistoryOpen(false)
    setNotesOpen(true)
    setNotice(
      editingNote
        ? `已把第 ${pageNumber} 页的原文补进正在编辑的笔记，点「更新笔记」保存。`
        : `已摘录第 ${pageNumber} 页的原文，补充想法后保存笔记。`,
    )
  }, [editingNote])

  const exportNotesAsMarkdown = () => {
    if (!selectedDocument) return
    const title = selectedDocument.title || selectedDocument.original_filename
    const lines = [
      `# ${title}`,
      '',
      `> 导出时间：${new Date().toLocaleString('zh-CN')} · 共 ${visibleNotes.length} 条`,
      '',
    ]
    for (const note of visibleNotes) {
      const where = note.pdf_page_number ? `第 ${note.pdf_page_number} 页` : '整篇论文'
      lines.push(`## ${where} · ${formatDate(note.updated_at)}${note.pinned ? ' · 已置顶' : ''}`, '')
      if (note.quote) lines.push(`> ${note.quote.replace(/\n/g, ' ')}`, '')
      lines.push(note.content, '')
    }
    const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${title.replace(/[\\/:*?"<>|]/g, '_')}-笔记.md`
    link.click()
    URL.revokeObjectURL(url)
    setNotice('笔记已导出为 Markdown。')
  }

  const handleDeleteNote = async (note: PaperNote) => {
    if (!selectedDocument || busy || !window.confirm('确定删除这条笔记吗？此操作无法撤销。')) return
    const documentId = selectedDocument.id
    setBusy('note')
    setError('')
    try {
      await api.deleteNote(documentId, note.id)
      const response = await api.notes(documentId)
      if (activeDocumentIdRef.current === documentId) {
        setNotes(response.items)
        if (editingNote?.id === note.id) {
          setEditingNote(null)
          setNoteDraft('')
          setNoteColor(NOTE_COLORS[0])
          setNoteQuote(null)
          setNoteAnchorPage(null)
        }
      }
    } catch (value) {
      setError(explainError(value))
    } finally {
      setBusy(null)
    }
  }

  const refreshDocuments = useCallback(async () => {
    const response = await api.documents()
    setDocuments(response.items)
    return response.items
  }, [])

  /**
   * Local model self-check. A packaged install has no console to read, so the
   * panel in the sidebar is the only place a reader can learn that the
   * embedding model is what makes indexing unavailable — and the backend
   * supplies the exact command to fix it.
   */
  const refreshModels = useCallback(async () => {
    setModelsRefreshing(true)
    try {
      const models = await api.models()
      setLlmStatus(models.llm)
      setEmbeddingStatus(models.embedding)
      setTranslationStatus(models.translation ?? null)
    } catch {
      setLlmStatus(null)
      setEmbeddingStatus(null)
      setTranslationStatus(null)
    } finally {
      setModelsRefreshing(false)
    }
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
        if (active) await refreshModels()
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
  }, [loadDocumentState, refreshModels])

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

  const handleRename = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedDocument || !renameDraft.trim() || busy) return
    const documentId = selectedDocument.id
    setBusy('rename')
    setError('')
    try {
      const updated = await api.renameDocument(documentId, renameDraft.trim())
      if (activeDocumentIdRef.current === documentId) setSelectedDocument(updated)
      setDocuments((current) => current.map((item) => item.id === documentId ? updated : item))
      setRenameOpen(false)
      setNotice('论文标题已更新，原 PDF 文件保持不变。')
    } catch (value) {
      setError(explainError(value))
    } finally {
      setBusy(null)
    }
  }

  const handleDeleteDocument = async () => {
    if (!selectedDocument || busy) return
    const document = selectedDocument
    if (!window.confirm(`确定永久删除《${document.title}》吗？\n原 PDF、索引、笔记和问答历史都会删除，无法撤销。`)) return
    setBusy('delete')
    setError('')
    try {
      await api.deleteDocument(document.id)
      const remaining = await refreshDocuments()
      if (activeDocumentIdRef.current === document.id) {
        activeDocumentIdRef.current = null
        setSelectedDocument(null)
        setEvidenceFocus(null)
        setResults([])
        setHistoryEntries([])
        setNotes([])
        setPages([])
        setDocumentPanelOpen(true)
        if (remaining[0]) await loadDocumentState(remaining[0])
      }
      setNotice('论文及其本地索引、笔记和问答历史已删除。')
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
      // The provider error says what failed; the model status says how to fix
      // it. Together they replace the silent disabled button.
      setError([explainError(value), embeddingStatus?.hint].filter(Boolean).join(' '))
    } finally {
      setBusy(null)
    }
  }

  const handleSearch = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedDocument || !query.trim() || !canAsk || busy) return
    setBusy('search')
    setError('')
    setNotice('')
    try {
      const response = await api.ask(selectedDocument.id, query.trim(), topK, conversationHistoryIds)
      if (activeDocumentIdRef.current !== response.document_id) return
      pushResult({ id: nextResultId('rag'), kind: 'rag', pinned: false, payload: response })
      if (response.history_id) {
        setConversationHistoryIds((current) => [...current, response.history_id!].slice(-3))
      }
      setHistoryOpen(false)
      setNotesOpen(false)
      refreshHistory(response.document_id)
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
    const documentId = selectedDocument.id
    setBusy('selection')
    setError('')
    setNotice('')
    setHistoryOpen(false)
    setNotesOpen(false)
    setSelectionProgress({ stage: 'verifying', message: '正在校验选中文字…', output: '' })
    try {
      await api.selectionActionStream(
        documentId,
        action,
        text,
        pageNumber,
        (event: SelectionActionStreamEvent) => {
          if (activeDocumentIdRef.current !== documentId) return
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
            if (activeDocumentIdRef.current !== event.document_id) return
            const payload: SelectionActionResponse = {
              document_id: event.document_id,
              action: event.action,
              source_text: event.source_text,
              pdf_page_number: event.pdf_page_number,
              result: event.result,
              llm_provider: event.llm_provider,
              llm_model: event.llm_model,
            }
            pushResult({ id: nextResultId('selection'), kind: 'selection', pinned: false, payload })
            setSelectionProgress(null)
            refreshHistory(event.document_id)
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

  /** "链接到原文": jump to the note's page and highlight the passage. */
  const locateNote = (note: PaperNote) => {
    if (!note.pdf_page_number) return
    setFocusedNoteId(note.id)
    jumpToPdfPage(note.pdf_page_number, note.quote ?? undefined)
    // Saying why nothing lit up beats jumping silently: a note written before
    // quotes existed has nothing to highlight.
    if (!note.quote) {
      setNotice(`第 ${note.pdf_page_number} 页已打开，但这条笔记没有摘录原文。选中原文后点工具栏「笔记」，即可为它补上摘录。`)
    }
  }

  const indexingReady = Boolean(indexStatus?.ready)
  const embeddingReady = Boolean(embeddingStatus?.available)
  // Indexing is offered whenever the paper has chunks. Gating it on the local
  // embedding model made the button permanently disabled on a packaged install
  // with no Ollama — a dead control with no explanation. Clicking now runs the
  // build and reports what is missing, and the sidebar shows the fix.
  const canIndex = Boolean(selectedDocument && chunkCount > 0)
  // Without a vector index the backend answers from a keyword index over the
  // same chunks, so asking stays available.
  const canAsk = Boolean(selectedDocument && chunkCount > 0)
  const llmReady = Boolean(llmStatus?.available)
  const translateReady = Boolean(translationStatus?.available)
  /**
   * Whole-paper translation runs in its own window: a long job deserves its own
   * tab, and the reader keeps the PDF open next to it instead of losing it.
   */
  const openFullTranslation = () => {
    if (!selectedDocument) return
    window.open(
      `/translate.html?doc=${encodeURIComponent(selectedDocument.id)}`,
      '_blank',
      'noopener,noreferrer',
    )
  }

  const jumpToPdfPage = (pageNumber: number, evidenceText?: string) => {
    evidenceRequestIdRef.current += 1
    setEvidenceFocus(evidenceText ? {
      pageNumber,
      text: evidenceText,
      requestId: evidenceRequestIdRef.current,
    } : null)
    setViewerPage(pageNumber)
    window.requestAnimationFrame(() => {
      pdfPanelRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    })
  }

  const renderResultTools = (entry: ResultEntry, pinnedHint: string) => (
    <div className="result-card-tools">
      <button
        type="button"
        className={entry.pinned ? 'is-active' : ''}
        aria-pressed={entry.pinned}
        title={entry.pinned ? '取消钉住，之后会被新结果替换' : pinnedHint}
        onClick={() => toggleResultPinned(entry.id)}
      >
        {entry.pinned ? '已钉住' : '钉住'}
      </button>
      <button type="button" aria-label="移除这条结果" title="移除这条结果" onClick={() => removeResult(entry.id)}>×</button>
    </div>
  )

  const renderResultEntry = (entry: ResultEntry) => {
    if (entry.kind === 'selection') {
      return (
        <article
          className={`selection-result-card ${entry.pinned ? 'is-pinned' : ''}`}
          key={entry.id}
        >
          <div className="result-card-heading">
            <span className="answer-label">{SELECTION_ACTION_LABELS[entry.payload.action]}</span>
            {renderResultTools(entry, '钉住，之后不会被新结果替换')}
          </div>
          <p className="selection-output">{entry.payload.result}</p>
          <div className="selection-source">
            <div>
              <strong>Source · p. {entry.payload.pdf_page_number} · {entry.payload.llm_model}</strong>
              <button
                type="button"
                onClick={() => jumpToPdfPage(entry.payload.pdf_page_number, entry.payload.source_text)}
              >
                打开 ↗
              </button>
            </div>
            <p>{entry.payload.source_text}</p>
          </div>
        </article>
      )
    }

    return (
      <section className={`answer-group ${entry.pinned ? 'is-pinned' : ''}`} key={entry.id}>
        <article className={`answer-card ${entry.payload.refused ? 'is-refused' : ''}`}>
          <div className="result-card-heading">
            <span className="answer-label">{entry.payload.refused ? '已安全拒答' : 'AI 回答'}</span>
            {renderResultTools(entry, '钉住，保留这次回答与引用')}
          </div>
          <p className="answer-query">{entry.payload.query}</p>
          {entry.payload.retrieval_mode === 'keyword' && (
            <p className="answer-mode-note">
              未创建向量索引，本次回答使用关键词检索。安装 Ollama 并创建索引后语义召回会更准。
            </p>
          )}
          <p>{entry.payload.answer}</p>
        </article>

        {entry.payload.citations.length > 0 && (
          <div className="evidence-divider">
            <strong>引用证据</strong>
            <span>召回 {entry.payload.retrieved_evidence_count} 条 · 仅展示回答实际引用的原文</span>
          </div>
        )}

        {entry.payload.citations.map((hit) => (
          <article className="result-card" key={`${entry.id}-${hit.evidence_id}-${hit.chunk_id}`}>
            <div className="result-meta">
              <button
                type="button"
                className="page-citation"
                onClick={() => jumpToPdfPage(hit.pdf_page_number, hit.text)}
                title="在 PDF 中定位并高亮引用原文"
              >
                p. {hit.pdf_page_number} ↗
              </button>
              <span>{hit.evidence_id}</span>
            </div>
            <p>{hit.text}</p>
          </article>
        ))}
      </section>
    )
  }

  const readingVars = readingMetrics(readingSize)
  const resultVars = readingMetrics(resultSize)
  // Two independent scales: PDF 原文 uses --reading-*, the results panel uses --result-*.
  const sizeVars = {
    '--reading-fs': readingVars.fontSize,
    '--reading-lh': readingVars.lineHeight,
    '--reading-fs-small': readingVars.smallSize,
    '--result-fs': resultVars.fontSize,
    '--result-lh': resultVars.lineHeight,
    '--result-fs-small': resultVars.smallSize,
  } as CSSProperties

  return (
    <main className="app-shell" style={sizeVars}>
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
                {renameOpen ? (
                  <form className="sidebar-rename-form" onSubmit={handleRename}>
                    <input aria-label="论文标题" value={renameDraft} onChange={(event) => setRenameDraft(event.target.value)} maxLength={500} autoFocus />
                    <button type="submit" disabled={!renameDraft.trim() || Boolean(busy)}>{busy === 'rename' ? '保存中…' : '保存'}</button>
                    <button type="button" onClick={() => setRenameOpen(false)}>取消</button>
                  </form>
                ) : (
                  <button className="sidebar-rename-trigger" type="button" onClick={() => setRenameOpen(true)}>重命名</button>
                )}
                <button className="sidebar-delete-trigger" type="button" disabled={Boolean(busy)} onClick={() => void handleDeleteDocument()}>
                  {busy === 'delete' ? '删除中…' : '删除论文'}
                </button>
                {!indexingReady && (
                  <button className="sidebar-index-button" type="button" disabled={!canIndex || Boolean(busy)} onClick={handleBuildIndex}>
                    {busy === 'index' ? '创建索引中…' : '创建本地索引'}
                  </button>
                )}
                {(!indexingReady || !embeddingReady || !llmReady) && (
                  <div className="env-check">
                    <div className="env-check-head">
                      <span>本地模型自检</span>
                      <button type="button" disabled={modelsRefreshing} onClick={() => void refreshModels()}>
                        {modelsRefreshing ? '检测中…' : '重新检测'}
                      </button>
                    </div>
                    <ul>
                      <li className={embeddingReady ? 'is-ok' : 'is-missing'}>
                        <i aria-hidden="true" />
                        <span>索引向量模型</span>
                        <small>{embeddingStatus
                          ? `${embeddingStatus.model} · ${embeddingReady ? '就绪' : '未就绪'}`
                          : '无法连接后端'}</small>
                      </li>
                      <li className={llmReady ? 'is-ok' : 'is-missing'}>
                        <i aria-hidden="true" />
                        <span>问答模型</span>
                        <small>{llmStatus
                          ? `${llmStatus.model} · ${llmReady ? '就绪' : '未就绪'}`
                          : '无法连接后端'}</small>
                      </li>
                      {translationStatus && (
                        <li className={translateReady ? 'is-ok' : 'is-missing'}>
                          <i aria-hidden="true" />
                          <span>翻译模型</span>
                          <small>{`${translationStatus.model} · ${translateReady ? '就绪' : '未就绪'}`}</small>
                        </li>
                      )}
                    </ul>
                    {!embeddingReady && (
                      <p className="env-check-hint">
                        {embeddingStatus?.hint || '未检测到本地向量模型（Ollama）。'}
                      </p>
                    )}
                    {!llmReady && llmStatus?.hint && <p className="env-check-hint">{llmStatus.hint}</p>}
                    {!embeddingReady && canAsk && (
                      <p className="env-check-note">未创建向量索引也能直接提问：会改用关键词检索，准确度略低。</p>
                    )}
                  </div>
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
                  evidenceFocus={evidenceFocus}
                  pages={pages}
                  notePages={notePages}
                  noteAnchors={noteAnchors}
                  focusedNoteId={focusedNoteId}
                  readingSize={readingSize}
                  onReadingSizeChange={changeReadingSize}
                  onPageChange={handleViewerPageChange}
                  onSelectionAction={handleSelectionAction}
                  onNoteFromSelection={handleNoteFromSelection}
                  onOpenFullTranslation={openFullTranslation}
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
            <span className={`assistant-status ${indexingReady ? 'is-ready' : canAsk ? 'is-fallback' : ''}`}>
              <i /> {indexingReady ? 'Ready' : canAsk ? '关键词检索' : '需要索引'}
            </span>
          </div>

          <form className="search-form" onSubmit={handleSearch}>
            <label htmlFor="paper-query">{conversationHistoryIds.length ? '继续追问这篇论文' : 'Ask about this paper'}</label>
            {conversationHistoryIds.length > 0 && (
              <div className="conversation-context">
                <span>已关联前 {conversationHistoryIds.length} 轮问答；每次回答仍重新检索论文证据。</span>
                <button type="button" onClick={() => { setConversationHistoryIds([]); setQuery('') }}>新对话</button>
              </div>
            )}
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
                <button type="submit" disabled={!canAsk || !query.trim() || Boolean(busy)}>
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
                {notesOpen
                  ? '阅读笔记'
                  : historyOpen
                  ? '历史记录'
                  : busy === 'selection'
                  ? '正在生成选中文字结果'
                  : '阅读结果'}
              </h2>
              <p>
                {notesOpen
                  ? `笔记仅保存在这台电脑：摘录原文可回跳高亮，共 ${notes.length} 条，可筛选与导出。`
                  : historyOpen
                  ? '点击任意一条可重新载入为结果卡片。'
                  : busy === 'selection'
                  ? '来源已校验，内容正在实时生成。'
                  : '译文与问答各自保留，钉住后不会被后续操作顶掉。'}
              </p>
            </div>
            <div className="results-heading-actions">
              {!notesOpen && !historyOpen && (
                <ReadingSizeSelect
                  value={resultSize}
                  onChange={changeResultSize}
                  label="字号"
                  ariaLabel="译文字号"
                  className="results-size-select"
                />
              )}
              {results.length > 0 && <span>{results.length} 条 · 钉住 {pinnedCount}</span>}
              {results.some((item) => !item.pinned) && (
                <button
                  type="button"
                  className="history-toggle"
                  disabled={Boolean(busy)}
                  onClick={clearUnpinnedResults}
                >
                  清空未钉住
                </button>
              )}
              <button
                type="button"
                className="history-toggle"
                aria-expanded={historyOpen}
                disabled={!selectedDocument || Boolean(busy)}
                onClick={() => { setHistoryOpen((open) => !open); setNotesOpen(false) }}
              >
                {historyOpen ? '返回结果' : `历史记录${historyEntries.length ? ` (${historyEntries.length})` : ''}`}
              </button>
              <button
                type="button"
                className="history-toggle"
                aria-expanded={notesOpen}
                disabled={!selectedDocument || Boolean(busy)}
                onClick={() => { setNotesOpen((open) => !open); setHistoryOpen(false) }}
              >
                {notesOpen ? '返回结果' : `笔记${notes.length ? ` (${notes.length})` : ''}`}
              </button>
            </div>
          </div>

          <div className="results-list">
            {!selectedDocument ? (
              <div className="results-empty"><span>⌁</span><h3>请先上传论文</h3><p>解析、切分并创建索引后即可检索。</p></div>
            ) : notesOpen ? (
              <div className="notes-view">
                <form className="note-form" onSubmit={handleSaveNote}>
                  {noteQuote && (
                    <blockquote className="note-quote">
                      <span>{noteQuote}</span>
                      <button
                        type="button"
                        aria-label="移除摘录"
                        title="移除摘录"
                        onClick={() => { setNoteQuote(null); setNoteAnchorPage(null) }}
                      >
                        ×
                      </button>
                    </blockquote>
                  )}
                  <textarea
                    aria-label="笔记内容"
                    value={noteDraft}
                    onChange={(event) => setNoteDraft(event.target.value)}
                    placeholder={noteQuote ? '为这段摘录补充想法…' : '记下观点、疑问或实验思路…'}
                    maxLength={10000}
                    rows={4}
                  />
                  {editingNote && !noteQuote && editingNote.pdf_page_number !== null && (
                    <p className="note-hint">
                      想让这条笔记能在 PDF 里高亮？在左侧选中原文后点工具栏的「笔记」，摘录会补到这条笔记上，再点「更新笔记」保存。
                    </p>
                  )}
                  <div className="note-color-picker" role="group" aria-label="笔记颜色">
                    {NOTE_COLORS.map((color) => (
                      <button
                        type="button"
                        key={color}
                        className={`note-color-swatch is-${color} ${noteColor === color ? 'is-active' : ''}`}
                        aria-label={NOTE_COLOR_LABELS[color]}
                        aria-pressed={noteColor === color}
                        title={NOTE_COLOR_LABELS[color]}
                        onClick={() => setNoteColor(color)}
                      />
                    ))}
                  </div>
                  <div className="note-form-actions">
                    <label>
                      <input type="checkbox" checked={noteWithPage} onChange={(event) => setNoteWithPage(event.target.checked)} />
                      关联第 {noteAnchorPage ?? editingNote?.pdf_page_number ?? viewerPage} 页
                    </label>
                    {editingNote && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingNote(null)
                          setNoteDraft('')
                          setNoteColor(NOTE_COLORS[0])
                          setNoteQuote(null)
                          setNoteAnchorPage(null)
                          setNoteWithPage(true)
                        }}
                      >
                        取消编辑
                      </button>
                    )}
                    <button type="submit" disabled={!noteDraft.trim() || Boolean(busy)}>{busy === 'note' ? '保存中…' : editingNote ? '更新笔记' : '保存笔记'}</button>
                  </div>
                </form>

                <div className="note-filter" role="group" aria-label="笔记筛选">
                  <button
                    type="button"
                    className={noteColorFilter === 'all' ? 'is-active' : ''}
                    aria-pressed={noteColorFilter === 'all'}
                    onClick={() => setNoteColorFilter('all')}
                  >
                    全部 {notes.length}
                  </button>
                  {NOTE_COLORS.map((color) => (
                    <button
                      type="button"
                      key={color}
                      className={`note-filter-swatch is-${color} ${noteColorFilter === color ? 'is-active' : ''}`}
                      aria-pressed={noteColorFilter === color}
                      aria-label={NOTE_COLOR_LABELS[color]}
                      title={NOTE_COLOR_LABELS[color]}
                      onClick={() => setNoteColorFilter(noteColorFilter === color ? 'all' : color)}
                    />
                  ))}
                  <label>
                    <input
                      type="checkbox"
                      checked={noteOnlyCurrentPage}
                      onChange={(event) => setNoteOnlyCurrentPage(event.target.checked)}
                    />
                    只看第 {viewerPage} 页
                  </label>
                  <button
                    type="button"
                    className="note-export"
                    disabled={visibleNotes.length === 0}
                    onClick={exportNotesAsMarkdown}
                  >
                    导出 Markdown
                  </button>
                </div>

                {visibleNotes.length === 0 ? (
                  <p className="history-empty">
                    {notes.length === 0
                      ? '还没有笔记。选中 PDF 原文后点工具栏的「笔记」即可摘录。'
                      : '当前筛选条件下没有笔记。'}
                  </p>
                ) : visibleNotes.map((note) => (
                  <article className={`note-entry is-${note.color} ${note.pinned ? 'is-pinned' : ''}`} key={note.id}>
                    <div className="note-entry-heading">
                      <span>
                        {note.pdf_page_number ? `第 ${note.pdf_page_number} 页` : '整篇论文'} · {formatDate(note.updated_at)}
                        {note.pinned && <strong className="note-pin-flag">置顶</strong>}
                        {note.pdf_page_number !== null && !note.quote && (
                          <strong className="note-plain-flag" title="这条笔记没有摘录原文，只能跳到页码，无法在 PDF 中高亮">
                            无摘录
                          </strong>
                        )}
                      </span>
                      <div>
                        {note.pdf_page_number && (
                          <button
                            type="button"
                            className="note-link-button"
                            onClick={() => locateNote(note)}
                            aria-label="链接到原文"
                            title={note.quote ? '链接到原文：跳到该页并高亮摘录' : '跳到该页'}
                          >
                            <svg viewBox="0 0 16 16" aria-hidden="true">
                              <path d="M6.6 9.4a2.9 2.9 0 0 0 4.1 0l2.1-2.1a2.9 2.9 0 0 0-4.1-4.1l-.9.9" />
                              <path d="M9.4 6.6a2.9 2.9 0 0 0-4.1 0L3.2 8.7a2.9 2.9 0 0 0 4.1 4.1l.9-.9" />
                            </svg>
                            链接到原文
                          </button>
                        )}
                        <button type="button" onClick={() => void handleToggleNotePinned(note)}>
                          {note.pinned ? '取消置顶' : '置顶'}
                        </button>
                        <button type="button" onClick={() => { setEditingNote(note); setNoteDraft(note.content); setNoteColor(note.color); setNoteQuote(note.quote); setNoteAnchorPage(note.pdf_page_number); setNoteWithPage(note.pdf_page_number !== null) }}>编辑</button>
                        <button type="button" onClick={() => void handleDeleteNote(note)}>删除</button>
                      </div>
                    </div>
                    {note.quote && <p className="note-quote-text">“{note.quote}”</p>}
                    <p>{note.content}</p>
                  </article>
                ))}
              </div>
            ) : historyOpen ? (
              <div className="history-list">
                {historyEntries.length === 0 ? (
                  <p className="history-empty">这篇论文还没有保存的问答或选中文字结果。</p>
                ) : historyEntries.map((entry) => (
                  <button
                    type="button"
                    className="history-entry"
                    key={entry.id}
                    onClick={() => restoreHistory(entry)}
                  >
                    <span className="history-entry-meta">
                      <strong>{entry.kind === 'rag' ? '论文问答' : SELECTION_ACTION_LABELS[entry.response.action]}</strong>
                      <small>{formatDate(entry.created_at)}</small>
                    </span>
                    <span className="history-entry-text">
                      {entry.kind === 'rag' ? entry.response.query : entry.response.source_text}
                    </span>
                    <span className="history-entry-preview">
                      {entry.kind === 'rag' ? entry.response.answer : entry.response.result}
                    </span>
                  </button>
                ))}
              </div>
            ) : (
              <>
                {busy === 'selection' && (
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
                )}
                {results.length > 0 ? results.map(renderResultEntry) : busy ? null : !canAsk ? (
                  <div className="results-empty"><span>◇</span><h3>准备论文索引</h3><p>论文解析完成后即可开始提问；创建向量索引会让检索更准。</p></div>
                ) : (
                  <div className="results-empty"><span>⌕</span><h3>还没有结果</h3><p>选择 PDF 原文可翻译，或在下方提问；结果会逐条保留，不会被覆盖。</p></div>
                )}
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
