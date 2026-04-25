export async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url, {
    headers: {
      Accept: 'application/json',
    },
  })

  if (!response.ok) {
    throw new Error(`request_failed:${response.status}`)
  }

  return (await response.json()) as T
}

export interface JsonResult<T> {
  ok: boolean
  status: number
  data: T | null
}

export async function postJson<T>(url: string, payload: unknown): Promise<JsonResult<T>> {
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify(payload ?? {}),
  })

  let data: T | null = null
  try {
    data = (await response.json()) as T
  } catch {
    data = null
  }

  return {
    ok: response.ok,
    status: response.status,
    data,
  }
}
