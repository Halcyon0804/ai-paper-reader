/**
 * Where the API lives.
 *
 * In development the Vite server (5173) and FastAPI (8000) are separate
 * origins, so the backend has to be addressed explicitly — by hostname rather
 * than 127.0.0.1, so opening the dev server from a phone on the same network
 * still finds the API. In the packaged build the backend serves the web app
 * itself, so a same-origin `/api` is both simpler and immune to the port being
 * changed in `.env`.
 */
function resolveApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL
  if (configured) return configured.replace(/\/$/, '')
  if (!import.meta.env.DEV) return '/api'
  const host = window.location.hostname || '127.0.0.1'
  return `http://${host}:8000/api`
}

const API_BASE_URL = resolveApiBaseUrl()

export interface HealthStatus {
  status: string
  service: string
  environment: string
}

export interface ModelStatus {
  provider: string
  model: string
  available: boolean
  detail: string
  /** Actionable next step from the backend; empty when the component is ready. */
  hint?: string
}

export interface ModelsStatus {
  llm: ModelStatus
  embedding: ModelStatus
  translation?: ModelStatus
}

export interface PaperDocument {
  id: string
  filename: string
  original_filename: string
  title: string
  file_size_bytes: number
  page_count: number
  text_page_count: number
  parse_status: string
  created_at: string
}

export interface DocumentUploadResponse {
  document: PaperDocument
  warning: string | null
}

export interface DocumentListResponse {
  items: PaperDocument[]
  total: number
}

export interface ChunkListResponse {
  total: number
}

export interface PaperPage {
  id: number
  document_id: string
  pdf_page_number: number
  page_label: string | null
  text: string
  has_text: boolean
  char_count: number
  created_at: string
}

export interface PageListResponse {
  items: PaperPage[]
  total: number
}

export interface VectorIndexStatus {
  document_id: string
  provider: string
  model: string
  dimensions: number | null
  total_chunks: number
  indexed_chunks: number
  ready: boolean
}

export interface VectorIndexResponse {
  document_id: string
  provider: string
  model: string
  dimensions: number
  indexed_chunks: number
}

export interface RetrievalHit {
  chunk_id: number
  chunk_index: number
  pdf_page_number: number
  text: string
  char_start: number
  char_end: number
  score: number
}

export interface RetrievalSearchResponse {
  document_id: string
  query: string
  provider: string
  model: string
  hits: RetrievalHit[]
}

export interface RAGCitation extends RetrievalHit {
  evidence_id: string
}

export interface RAGAnswerResponse {
  document_id: string
  query: string
  answer: string
  refused: boolean
  llm_provider: string
  llm_model: string
  embedding_provider: string
  embedding_model: string
  retrieved_evidence_count: number
  citations: RAGCitation[]
  history_id?: number | null
  /** "vector" when the embedding index answered, "keyword" for the fallback. */
  retrieval_mode?: 'vector' | 'keyword'
}

export type SelectionAction = 'translate' | 'explain' | 'summarize'

export interface SelectionActionResponse {
  document_id: string
  action: SelectionAction
  source_text: string
  pdf_page_number: number
  result: string
  llm_provider: string
  llm_model: string
}

export type HistoryEntry =
  | {
      id: number
      document_id: string
      kind: 'rag'
      created_at: string
      response: RAGAnswerResponse
    }
  | {
      id: number
      document_id: string
      kind: 'selection'
      created_at: string
      response: SelectionActionResponse
    }

export interface HistoryListResponse {
  items: HistoryEntry[]
  total: number
}

export type NoteColor = 'amber' | 'rose' | 'sky' | 'mint' | 'violet'

export const NOTE_COLORS: NoteColor[] = ['amber', 'rose', 'sky', 'mint', 'violet']

export interface PaperNote {
  id: number
  document_id: string
  pdf_page_number: number | null
  content: string
  /** The PDF passage the note was created from; used to re-locate it. */
  quote: string | null
  color: NoteColor
  pinned: boolean
  created_at: string
  updated_at: string
}

export interface NoteListResponse {
  items: PaperNote[]
  total: number
}

export type SelectionActionStreamEvent =
  | { type: 'progress'; stage: string; message: string }
  | { type: 'token'; text: string }
  | ({ type: 'done' } & SelectionActionResponse)
  | { type: 'error'; code: string; message: string }

/** Events of the whole-paper translation stream, one page at a time. */
export type FullTranslationEvent =
  | {
      type: 'plan'
      total_blocks: number
      total_pages: number
      pages: number[]
      provider: string
      model: string
    }
  | { type: 'block_start'; index: number; pdf_page_number: number }
  | { type: 'token'; index: number; pdf_page_number: number; text: string }
  | { type: 'block_done'; index: number; pdf_page_number: number; text: string }
  | { type: 'page_done'; pdf_page_number: number; text: string }
  | { type: 'block_error'; index: number; pdf_page_number: number; code: string; message: string }
  | { type: 'done'; translated_pages: number }
  | { type: 'error'; code: string; message: string }

interface ApiErrorPayload {
  error?: {
    code?: string
    message?: string
  }
  detail?: string | Array<{ msg?: string }>
}

export class ApiError extends Error {
  status: number
  code: string

  constructor(message: string, status: number, code = 'api_error') {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, init)
  } catch {
    throw new ApiError(
      '无法连接后端。请确认 FastAPI 已在 127.0.0.1:8000 启动。',
      0,
      'network_error',
    )
  }

  const payload = (await response.json().catch(() => ({}))) as ApiErrorPayload
  if (!response.ok) {
    const validationDetail = Array.isArray(payload.detail)
      ? payload.detail.map((item) => item.msg).filter(Boolean).join('；')
      : payload.detail
    throw new ApiError(
      payload.error?.message || validationDetail || `请求失败（HTTP ${response.status}）`,
      response.status,
      payload.error?.code,
    )
  }
  return payload as T
}

function describeFailure(response: Response, payload: ApiErrorPayload): ApiError {
  const validationDetail = Array.isArray(payload.detail)
    ? payload.detail.map((item) => item.msg).filter(Boolean).join('；')
    : payload.detail
  return new ApiError(
    payload.error?.message || validationDetail || `请求失败（HTTP ${response.status}）`,
    response.status,
    payload.error?.code,
  )
}

/** Read an SSE response and hand each `data:` payload to the caller. */
async function readEventStream<T>(
  response: Response,
  onEvent: (event: T) => void,
): Promise<void> {
  if (!response.body) {
    throw new ApiError('后端未返回可读取的数据流。', response.status, 'stream_unavailable')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  const consumeFrame = (frame: string) => {
    const data = frame
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trim())
      .join('\n')
    if (!data) return
    onEvent(JSON.parse(data) as T)
  }

  while (true) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value, { stream: !done })
    const frames = buffer.split(/\r?\n\r?\n/)
    buffer = frames.pop() ?? ''
    frames.forEach(consumeFrame)
    if (done) break
  }
  if (buffer.trim()) consumeFrame(buffer)
}

async function postStream<T>(
  path: string,
  body: unknown,
  onEvent: (event: T) => void,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    })
  } catch (value) {
    // A cancelled stream is a deliberate stop, not a connection failure.
    if (value instanceof DOMException && value.name === 'AbortError') throw value
    throw new ApiError(
      '无法连接后端。请确认 FastAPI 已在 127.0.0.1:8000 启动。',
      0,
      'network_error',
    )
  }
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as ApiErrorPayload
    throw describeFailure(response, payload)
  }
  await readEventStream<T>(response, onEvent)
}

function streamSelectionAction(
  documentId: string,
  action: SelectionAction,
  text: string,
  pdfPageNumber: number,
  onEvent: (event: SelectionActionStreamEvent) => void,
): Promise<void> {
  return postStream<SelectionActionStreamEvent>(
    `/documents/${encodeURIComponent(documentId)}/selection-action/stream`,
    { action, text, pdf_page_number: pdfPageNumber },
    onEvent,
  )
}

export const api = {
  health: () => request<HealthStatus>('/health'),
  models: () => request<ModelsStatus>('/models/status'),
  documents: () => request<DocumentListResponse>('/documents?limit=50'),
  document: (documentId: string) =>
    request<PaperDocument>(`/documents/${encodeURIComponent(documentId)}`),
  renameDocument: (documentId: string, title: string) =>
    request<PaperDocument>(`/documents/${encodeURIComponent(documentId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    }),
  deleteDocument: (documentId: string) =>
    request<void>(`/documents/${encodeURIComponent(documentId)}`, { method: 'DELETE' }),
  history: (documentId: string) =>
    request<HistoryListResponse>(`/documents/${encodeURIComponent(documentId)}/history?limit=30`),
  notes: (documentId: string) =>
    request<NoteListResponse>(`/documents/${encodeURIComponent(documentId)}/notes`),
  saveNote: (
    documentId: string,
    content: string,
    pageNumber: number | null,
    color: NoteColor,
    noteId?: number,
    quote?: string | null,
    pinned = false,
  ) =>
    request<PaperNote>(`/documents/${encodeURIComponent(documentId)}/notes${noteId ? `/${noteId}` : ''}`, {
      method: noteId ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content, pdf_page_number: pageNumber, color, quote: quote?.trim() || null, pinned }),
    }),
  deleteNote: (documentId: string, noteId: number) =>
    request<void>(`/documents/${encodeURIComponent(documentId)}/notes/${noteId}`, { method: 'DELETE' }),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<DocumentUploadResponse>('/documents/upload', {
      method: 'POST',
      body: form,
    })
  },
  chunks: (documentId: string) =>
    request<ChunkListResponse>(`/documents/${documentId}/chunks?limit=1`),
  pages: (documentId: string) =>
    request<PageListResponse>(`/documents/${encodeURIComponent(documentId)}/pages?limit=300`),
  documentFileUrl: (documentId: string) =>
    `${API_BASE_URL}/documents/${encodeURIComponent(documentId)}/file`,
  indexStatus: (documentId: string) =>
    request<VectorIndexStatus>(`/documents/${documentId}/index/status`),
  buildIndex: (documentId: string) =>
    request<VectorIndexResponse>(`/documents/${documentId}/index`, {
      method: 'POST',
    }),
  search: (documentId: string, query: string, topK: number) =>
    request<RetrievalSearchResponse>(`/documents/${documentId}/search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, top_k: topK, min_score: 0 }),
    }),
  ask: (documentId: string, query: string, topK: number, contextHistoryIds: number[] = []) =>
    request<RAGAnswerResponse>(`/documents/${documentId}/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, top_k: topK, min_score: 0, context_history_ids: contextHistoryIds }),
    }),
  selectionAction: (
    documentId: string,
    action: SelectionAction,
    text: string,
    pdfPageNumber: number,
  ) =>
    request<SelectionActionResponse>(
      `/documents/${documentId}/selection-action`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action,
          text,
          pdf_page_number: pdfPageNumber,
        }),
      },
    ),
  selectionActionStream: (
    documentId: string,
    action: SelectionAction,
    text: string,
    pdfPageNumber: number,
    onEvent: (event: SelectionActionStreamEvent) => void,
  ) => streamSelectionAction(documentId, action, text, pdfPageNumber, onEvent),
  fullTranslationStream: (
    documentId: string,
    options: { startPage?: number; endPage?: number },
    onEvent: (event: FullTranslationEvent) => void,
    signal?: AbortSignal,
  ) =>
    postStream<FullTranslationEvent>(
      `/documents/${encodeURIComponent(documentId)}/full-translation/stream`,
      { start_page: options.startPage ?? null, end_page: options.endPage ?? null },
      onEvent,
      signal,
    ),
}

export { API_BASE_URL }
