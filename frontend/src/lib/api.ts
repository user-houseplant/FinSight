const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1'

let accessToken: string | null = null
let onTokenRefreshed: ((token: string | null) => void) | null = null

export function setApiAccessToken(token: string | null) {
  accessToken = token
}

export function registerTokenObserver(cb: (token: string | null) => void) {
  onTokenRefreshed = cb
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function refreshAccessToken(): Promise<string | null> {
  const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
    method: 'POST',
    credentials: 'include',
  })
  if (!res.ok) {
    setApiAccessToken(null)
    onTokenRefreshed?.(null)
    return null
  }
  const data = (await res.json()) as { access_token: string }
  setApiAccessToken(data.access_token)
  onTokenRefreshed?.(data.access_token)
  return data.access_token
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  retryOnAuth = true,
): Promise<T> {
  const headers = new Headers(options.headers)
  if (!headers.has('Content-Type') && options.body && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  if (accessToken) {
    headers.set('Authorization', `Bearer ${accessToken}`)
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    credentials: 'include',
  })

  if (res.status === 401 && retryOnAuth && !path.startsWith('/auth/')) {
    const newToken = await refreshAccessToken()
    if (newToken) {
      return apiRequest<T>(path, options, false)
    }
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const errBody = (await res.json()) as { detail?: string }
      if (errBody.detail) detail = errBody.detail
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(detail, res.status)
  }

  if (res.status === 204) {
    return undefined as T
  }

  return (await res.json()) as T
}
