export class ApiError extends Error {
  status: number
  /** Names of invalid fields, for example "total" or "items.0.amount". */
  fields: string[]

  constructor(status: number, code: string, fields: string[] = []) {
    super(code)
    this.status = status
    this.fields = fields
  }
}

interface Problem {
  loc: (string | number)[]
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const isForm = body instanceof FormData
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined || isForm ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'network')
  }

  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail: unknown = data?.detail
    if (Array.isArray(detail)) {
      const fields = (detail as Problem[]).map((problem) => problem.loc.slice(2).join('.'))
      throw new ApiError(response.status, 'invalid', fields)
    }
    // nginx answers with its own page when a file is too large.
    const code = typeof detail === 'string' ? detail : response.status === 413 ? 'file_too_large' : 'failed'
    throw new ApiError(response.status, code)
  }
  return data as T
}

/** Addresses that the browser opens itself. The demo without a server replaces them, see src/demo. */
export const links = {
  page: (id: number, page: number) => `/api/documents/${id}/pages/${page}`,
  csv: (kind: 'invoices' | 'items') => `/api/export.csv?kind=${kind}`,
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
}
