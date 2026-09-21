const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api'
).replace(/\/$/, '')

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
}

export interface ModelsStatus {
  llm: ModelStatus
  embedding: ModelStatus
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

export type SelectionActionStreamEvent =
  | { type: 'progress'; stage: string; message: string }
  | { type: 'token'; text: string }
  | ({ type: 'done' } & SelectionActionResponse)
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

async function streamSelectionAction(
  documentId: string,
  action: SelectionAction,
  text: string,
  pdfPageNumber: number,
  onEvent: (event: SelectionActionStreamEvent) => void,
): Promise<void> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}/documents/${encodeURIComponent(documentId)}/selection-action/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, text, pdf_page_number: pdfPageNumber }),
    })
  } catch {
    throw new ApiError(
      '无法连接后端。请确认 FastAPI 已在 127.0.0.1:8000 启动。',
      0,
      'network_error',
    )
  }

  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as ApiErrorPayload
    const validationDetail = Array.isArray(payload.detail)
      ? payload.detail.map((item) => item.msg).filter(Boolean).join('；')
      : payload.detail
    throw new ApiError(
      payload.error?.message || validationDetail || `请求失败（HTTP ${response.status}）`,
      response.status,
      payload.error?.code,
    )
  }

  if (!response.body) throw new ApiError('后端未返回可读取的翻译流。', response.status, 'stream_unavailable')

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
    onEvent(JSON.parse(data) as SelectionActionStreamEvent)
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

export const api = {
  health: () => request<HealthStatus>('/health'),
  models: () => request<ModelsStatus>('/models/status'),
  documents: () => request<DocumentListResponse>('/documents?limit=50'),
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
  ask: (documentId: string, query: string, topK: number) =>
    request<RAGAnswerResponse>(`/documents/${documentId}/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, top_k: topK, min_score: 0 }),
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
}

export { API_BASE_URL }
