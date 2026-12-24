import { http } from '@/api/http'
import type { PrototypeQuestion } from '@/prototype/types'

type DraftUpdate = Pick<
  PrototypeQuestion,
  | 'title'
  | 'content'
  | 'options'
  | 'answer'
  | 'explanation'
  | 'illustration_url'
  | 'version'
>

const bankPath = '/v1/questions'

export function listQuestions() {
  return http<PrototypeQuestion[]>(bankPath)
}

export function getQuestion(id: number, signal?: AbortSignal) {
  return http<PrototypeQuestion>(`${bankPath}/${id}`, { signal })
}

export function updateDraft(id: number, update: DraftUpdate) {
  return http<PrototypeQuestion>(`${bankPath}/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(update),
  })
}

export function confirmQuestion(id: number, version: number) {
  return http<PrototypeQuestion>(`${bankPath}/${id}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ version }),
  })
}

export function rateQuestion(id: number, rating: number, comment: string) {
  return http<PrototypeQuestion>(`${bankPath}/${id}/rating`, {
    method: 'POST',
    body: JSON.stringify({ rating, comment }),
  })
}

export function removeQuestion(id: number) {
  return http<void>(`${bankPath}/${id}`, { method: 'DELETE' })
}

export function exportQuestions(ids: number[]) {
  return http<PrototypeQuestion[]>(`${bankPath}/export`, {
    method: 'POST',
    body: JSON.stringify({ ids }),
  })
}

export interface PdfExportOptions {
  ids: number[]
  title?: string
  include_answers?: boolean
}

/** Download a confirmed question or paper as a server-rendered PDF. */
export async function exportQuestionsPdf(options: PdfExportOptions): Promise<Blob> {
  const headers = new Headers({ 'Content-Type': 'application/json' })
  const token = localStorage.getItem('phyqgen.token')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try {
    response = await fetch(`/api${bankPath}/export/pdf`, {
      method: 'POST',
      headers,
      body: JSON.stringify(options),
    })
  } catch {
    throw new Error('无法连接后端，请检查服务是否已启动')
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => undefined)
    throw new Error(
      typeof payload?.detail === 'string'
        ? payload.detail
        : 'PDF 导出失败，请稍后重试',
    )
  }
  const blob = await response.blob()
  if (!blob.size || !blob.type.includes('pdf')) {
    throw new Error('后端返回的文件不是有效的 PDF')
  }
  return blob
}
