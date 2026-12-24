export class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message)
    this.name = 'HttpError'
  }
}

export async function http<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = localStorage.getItem('phyqgen.token')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  let response: Response
  try {
    response = await fetch(`/api${path}`, { ...init, headers })
  } catch (error) {
    if (init.signal?.aborted) throw error
    throw new Error('无法连接后端，请检查服务是否已启动')
  }
  // Some successful endpoints intentionally return no body (for example a
  // DELETE request with HTTP 204). Avoid treating that valid response as a
  // transport failure. For non-JSON error responses, preserve the server's
  // plain-text message so the user gets a useful explanation.
  let payload: unknown
  if (response.status !== 204) {
    const contentType = response.headers.get('content-type') || ''
    if (contentType.includes('application/json')) {
      payload = await response.json().catch(() => undefined)
    } else {
      const text = await response.text().catch(() => '')
      payload = text ? { detail: text } : undefined
    }
  }
  if (!response.ok) {
    if (response.status === 401 && token && localStorage.getItem('phyqgen.token') === token) {
      localStorage.removeItem('phyqgen.token')
      localStorage.removeItem('phyqgen.user_info')
      localStorage.removeItem('phyqgen.userRole')
      window.location.replace('/login')
    }
    const detail =
      payload &&
      typeof payload === 'object' &&
      'detail' in payload &&
      typeof (payload as { detail?: unknown }).detail === 'string'
        ? (payload as { detail: string }).detail
        : '后端暂不可用，请稍后重试'
    throw new HttpError(response.status, detail)
  }
  return payload as T
}
