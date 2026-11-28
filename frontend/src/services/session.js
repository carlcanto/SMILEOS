/**
 * Sesión y cliente HTTP de la API de SmileOS.
 *
 * - El token de acceso (15 min) vive solo en memoria.
 * - El token de refresco (7 días, un solo uso) se guarda en localStorage y se rota en
 *   cada renovación.
 * - Ante un 401 se renueva la sesión una vez y se reintenta la petición. Las renovaciones
 *   se serializan: dos renovaciones simultáneas con el mismo token disparan la detección
 *   de reuso del backend y cierran todas las sesiones.
 *
 * Contrato de la API: docs/adr/0004-autenticacion-propia-jwt-y-refresh-rotativo.md
 */
import { reactive } from 'vue'

const REFRESH_KEY = 'smileos.refresh_token'

const state = reactive({ user: null, accessToken: null })

let apiBase = '/api'
let refreshing = null

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
}

export const session = state

export const isAuthenticated = () => state.user !== null

export const hasRole = (role) => state.user?.roles?.includes(role) ?? false

function readRefreshToken() {
  try {
    return localStorage.getItem(REFRESH_KEY)
  } catch {
    return null
  }
}

function writeRefreshToken(token) {
  try {
    if (token) localStorage.setItem(REFRESH_KEY, token)
    else localStorage.removeItem(REFRESH_KEY)
  } catch {
    // Almacenamiento no disponible (modo privado, etc.): la sesión dura hasta recargar.
  }
}

function applySession(body) {
  state.accessToken = body.access_token
  state.user = body.user
  writeRefreshToken(body.refresh_token)
}

function clearSession() {
  state.accessToken = null
  state.user = null
  writeRefreshToken(null)
}

/** Lee /config.json (la URL de la API). Sin el archivo se usa /api, el mismo origen. */
export async function loadConfig() {
  try {
    const response = await fetch('config.json', { cache: 'no-store' })
    if (response.ok) {
      const config = await response.json()
      if (typeof config.apiBaseUrl === 'string' && config.apiBaseUrl) {
        apiBase = config.apiBaseUrl.replace(/\/+$/, '')
      }
    }
  } catch {
    // Sin config.json se mantiene el valor por defecto.
  }
}

async function parse(response) {
  if (response.status === 204) return null
  const text = await response.text()
  let body = null
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    body = null
  }
  if (!response.ok) {
    const error = body?.error
    throw new ApiError(
      response.status,
      error?.code ?? `http_${response.status}`,
      error?.message ?? 'No se pudo completar la operación.',
    )
  }
  return body
}

async function send(path, { method = 'GET', body, auth = true } = {}) {
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (auth && state.accessToken) headers.Authorization = `Bearer ${state.accessToken}`
  let response
  try {
    response = await fetch(`${apiBase}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'network_error', 'No hay conexión con el servidor.')
  }
  return response
}

/** Renueva la sesión con el token de refresco. Una sola renovación a la vez. */
export function refreshSession() {
  if (refreshing) return refreshing
  const token = readRefreshToken()
  if (!token) return Promise.reject(new ApiError(401, 'invalid_token', 'No hay sesión.'))
  refreshing = (async () => {
    try {
      applySession(
        await parse(await send('/v1/auth/refresh', { method: 'POST', body: { refresh_token: token }, auth: false })),
      )
    } catch (error) {
      // Solo un rechazo del servidor invalida la sesión; una caída de red no.
      if (error instanceof ApiError && error.status !== 0) clearSession()
      throw error
    } finally {
      refreshing = null
    }
  })()
  return refreshing
}

/** Petición a la API con el token de acceso; renueva la sesión una vez ante un 401. */
export async function api(path, options = {}) {
  let response = await send(path, options)
  if (response.status === 401 && options.auth !== false && readRefreshToken()) {
    try {
      await refreshSession()
    } catch {
      return parse(response)
    }
    response = await send(path, options)
  }
  return parse(response)
}

export async function login(email, password) {
  applySession(await parse(await send('/v1/auth/login', { method: 'POST', body: { email, password }, auth: false })))
}

export async function logout() {
  const token = readRefreshToken()
  try {
    if (state.accessToken && token) {
      await send('/v1/auth/logout', { method: 'POST', body: { refresh_token: token } })
    }
  } catch {
    // El cierre local no depende de que el servidor responda.
  } finally {
    clearSession()
  }
}

/** Al abrir la aplicación: si hay un token de refresco guardado, recupera la sesión. */
export async function restoreSession() {
  if (!readRefreshToken()) return
  try {
    await refreshSession()
  } catch {
    // Token vencido o revocado: se pedirá iniciar sesión.
  }
}
