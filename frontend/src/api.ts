export type Role = 'FAN' | 'ADMIN'

export type User = {
  id: string
  email: string
  name: string
  role: Role
}

export type AuthResponse = {
  token: string
  user: User
}

export type Match = {
  id: string
  name: string
  format: string
  status: string
  cycle: number
  team_a: string
  team_b: string
  innings: number
  runs: number
  wickets: number
  overs: string
  run_rate: number
  result?: string | null
  winner?: string | null
  stage?: string | null
  feed_paused?: boolean
}

export type Ball = {
  type: 'ball'
  seq: number
  cycle: number
  innings: number
  over: number
  ball_in_over: number
  batter: string | null
  bowler: string | null
  runs_off_bat: number
  extras: number
  extra_type: string
  is_legal: boolean
  wicket: boolean
  wicket_type: string | null
  runs: number
  wickets: number
  overs: string
  run_rate: number
  commentary?: string | null
}

export type ChatMessage = {
  id: string
  user: string
  text: string
}

export type LeaderboardRow = {
  user_id: string
  name: string
  points: number
}

export type InningsSummary = {
  cycle: number
  innings: number
  summary: string
  highlights: string[]
}

export type PredictionRecord = {
  cycle: number
  innings: number
  over: number
  bucket: string
  points: number | null
}

export type AdminStatus = {
  simulator_running: boolean
  simulator_paused: boolean
  match_id: string
  match_status: string
}

export type AdminUser = {
  id: string
  email: string
  name: string
  role: Role
  banned: boolean
  timeout_until: string | null
}

export type AdminPrediction = {
  user_id: string
  name: string
  cycle: number
  innings: number
  over: number
  bucket: string
  points: number | null
}

const TOKEN_KEY = 'krikbuzz.token'
const USER_KEY = 'krikbuzz.user'

let unauthorizedHandler: ((message?: string) => void) | null = null

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function getStoredUser(): User | null {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as User
  } catch {
    return null
  }
}

export function storeSession(auth: AuthResponse): void {
  localStorage.setItem(TOKEN_KEY, auth.token)
  localStorage.setItem(USER_KEY, JSON.stringify(auth.user))
}

export function clearSession(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

export function setUnauthorizedHandler(handler: ((message?: string) => void) | null): void {
  unauthorizedHandler = handler
}

function isAccountRestriction(message: string): boolean {
  return message === 'Account banned' || message === 'Account timed out'
}

async function parseError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') return body.detail
    return `Request failed (${response.status})`
  } catch {
    return `Request failed (${response.status})`
  }
}

function authHeaders(token: string): HeadersInit {
  return { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }
}

export function apiBase(): string {
  return (import.meta.env.VITE_API_BASE ?? '').trim().replace(/\/$/, '')
}

export function apiUrl(path: string): string {
  return `${apiBase()}${path}`
}

function withTunnelHeaders(init?: RequestInit): RequestInit {
  const headers = new Headers(init?.headers)
  if (/ngrok/i.test(apiBase())) {
    headers.set('ngrok-skip-browser-warning', 'true')
  }
  return { ...init, headers }
}

async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(apiUrl(path), withTunnelHeaders(init))
  if (!response.ok) {
    const message = await parseError(response)
    if (
      getStoredToken() &&
      ((response.status === 401 && (message === 'Invalid token' || message === 'Not authenticated')) ||
        (response.status === 403 && isAccountRestriction(message)))
    ) {
      clearSession()
      unauthorizedHandler?.(message)
    }
    throw new Error(message)
  }
  return response
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

function isRetryableApiError(error: unknown): boolean {
  if (error instanceof Error && error.name === 'AuthRejected') return false
  const message = error instanceof Error ? error.message : ''
  return (
    message !== 'Invalid token' &&
    message !== 'Not authenticated' &&
    message !== 'Account banned' &&
    message !== 'Account timed out'
  )
}

async function withApiRetry<T>(work: () => Promise<T>, attempts = 24, delayMs = 3000): Promise<T> {
  let lastError: unknown
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      return await work()
    } catch (error) {
      lastError = error
      if (!isRetryableApiError(error) || attempt === attempts - 1) break
      await sleep(delayMs)
    }
  }
  throw lastError
}

export async function getHealth(): Promise<{ status: string }> {
  return withApiRetry(async () => {
    const response = await apiFetch('/api/health')
    const body = (await response.json()) as { status: string }
    if (body.status !== 'ok') throw new Error('API health check failed')
    return body
  })
}

export async function waitForMatches(token: string): Promise<Match[]> {
  return withApiRetry(() => listMatches(token))
}

export async function waitForBalls(token: string, matchId: string, since: number): Promise<Ball[]> {
  return withApiRetry(() => listBalls(token, matchId, since))
}

async function postAuth(path: string, body: Record<string, string>): Promise<AuthResponse> {
  return withApiRetry(async () => {
    const response = await fetch(
      apiUrl(path),
      withTunnelHeaders({
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    )
    if (response.status >= 500) throw new Error(`Request failed (${response.status})`)
    if (!response.ok) {
      const error = new Error(await parseError(response))
      error.name = 'AuthRejected'
      throw error
    }
    return (await response.json()) as AuthResponse
  })
}

export async function signup(email: string, password: string, name: string): Promise<AuthResponse> {
  return postAuth('/api/auth/signup', { email, password, name })
}

export async function login(email: string, password: string): Promise<AuthResponse> {
  return postAuth('/api/auth/login', { email, password })
}

export async function getMe(token: string): Promise<User> {
  return withApiRetry(async () => {
    const response = await apiFetch('/api/auth/me', {
      headers: { Authorization: `Bearer ${token}` },
    })
    return (await response.json()) as User
  })
}

export async function listMatches(token: string): Promise<Match[]> {
  const response = await apiFetch('/api/matches', { headers: { Authorization: `Bearer ${token}` } })
  return (await response.json()) as Match[]
}

export async function listInningsSummaries(matchId: string): Promise<InningsSummary[]> {
  const response = await apiFetch(`/api/matches/${matchId}/innings-summaries`)
  const body = (await response.json()) as { summaries: InningsSummary[] }
  return body.summaries
}

export async function listBalls(token: string, matchId: string, since: number): Promise<Ball[]> {
  const response = await apiFetch(`/api/matches/${matchId}/balls?since=${since}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  const body = (await response.json()) as { balls: Ball[] }
  return body.balls
}

export async function submitPrediction(
  token: string,
  matchId: string,
  innings: number,
  over: number,
  bucket: string,
): Promise<void> {
  await apiFetch(`/api/matches/${matchId}/predictions`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ innings, over, bucket }),
  })
}

export async function listPredictions(token: string, matchId: string): Promise<PredictionRecord[]> {
  const response = await apiFetch(`/api/matches/${matchId}/predictions`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  const body = (await response.json()) as { predictions: PredictionRecord[] }
  return body.predictions
}

export async function getLeaderboard(token: string, matchId: string): Promise<LeaderboardRow[]> {
  const response = await apiFetch(`/api/matches/${matchId}/leaderboard`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  const body = (await response.json()) as { leaderboard: LeaderboardRow[] }
  return body.leaderboard
}

export async function listChat(token: string, matchId: string): Promise<ChatMessage[]> {
  const response = await apiFetch(`/api/matches/${matchId}/chat`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  return (await response.json()) as ChatMessage[]
}

export async function sendChat(token: string, matchId: string, text: string): Promise<ChatMessage> {
  const response = await apiFetch(`/api/matches/${matchId}/chat`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ text }),
  })
  return (await response.json()) as ChatMessage
}

export async function askMatch(token: string, matchId: string, question: string): Promise<string> {
  const response = await apiFetch(`/api/matches/${matchId}/ask`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ question }),
  })
  const body = (await response.json()) as { answer: string }
  return body.answer
}

export async function askMatchVoice(
  token: string,
  matchId: string,
  mimeType: string,
  audioBase64: string,
): Promise<{ question: string; answer: string }> {
  const response = await apiFetch(`/api/matches/${matchId}/ask/voice`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ mime_type: mimeType, audio_base64: audioBase64 }),
  })
  return (await response.json()) as { question: string; answer: string }
}

export async function getPushPublicKey(token: string): Promise<string> {
  const response = await apiFetch('/api/push/public-key', {
    headers: { Authorization: `Bearer ${token}` },
  })
  const body = (await response.json()) as { public_key: string }
  return body.public_key
}

export async function subscribePush(
  token: string,
  subscription: { endpoint: string; keys: { p256dh: string; auth: string } },
): Promise<void> {
  await apiFetch('/api/push/subscribe', {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify(subscription),
  })
}

export async function unsubscribePush(token: string, endpoint: string): Promise<void> {
  await apiFetch('/api/push/unsubscribe', {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ endpoint }),
  })
}

export async function getAdminStatus(token: string): Promise<AdminStatus> {
  const response = await apiFetch('/api/admin/status', {
    headers: { Authorization: `Bearer ${token}` },
  })
  return (await response.json()) as AdminStatus
}

export async function pauseSimulator(token: string): Promise<AdminStatus> {
  const response = await apiFetch('/api/admin/simulator/pause', {
    method: 'POST',
    headers: authHeaders(token),
  })
  return (await response.json()) as AdminStatus
}

export async function resumeSimulator(token: string): Promise<AdminStatus> {
  const response = await apiFetch('/api/admin/simulator/resume', {
    method: 'POST',
    headers: authHeaders(token),
  })
  return (await response.json()) as AdminStatus
}

export async function bowlNextBall(token: string): Promise<Ball> {
  const response = await apiFetch('/api/admin/simulator/ball', {
    method: 'POST',
    headers: authHeaders(token),
  })
  return (await response.json()) as Ball
}

export async function bowlNextOver(token: string): Promise<Ball[]> {
  const response = await apiFetch('/api/admin/simulator/over', {
    method: 'POST',
    headers: authHeaders(token),
  })
  const body = (await response.json()) as { balls: Ball[] }
  return body.balls
}

export async function advanceMatch(token: string, matchId: string): Promise<void> {
  await apiFetch(`/api/admin/matches/${matchId}/advance`, {
    method: 'POST',
    headers: authHeaders(token),
  })
}

export async function listAdminUsers(token: string): Promise<AdminUser[]> {
  const response = await apiFetch('/api/admin/users', {
    headers: { Authorization: `Bearer ${token}` },
  })
  const body = (await response.json()) as { users: AdminUser[] }
  return body.users
}

export async function listAdminPredictions(token: string, matchId: string): Promise<AdminPrediction[]> {
  const response = await apiFetch(`/api/admin/matches/${matchId}/predictions`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  const body = (await response.json()) as { predictions: AdminPrediction[] }
  return body.predictions
}

export async function deleteChatMessage(token: string, matchId: string, messageId: string): Promise<void> {
  await apiFetch(`/api/admin/matches/${matchId}/chat/${messageId}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  })
}

export async function banFan(token: string, userId: string): Promise<AdminUser> {
  const response = await apiFetch(`/api/admin/users/${userId}/ban`, {
    method: 'POST',
    headers: authHeaders(token),
  })
  return (await response.json()) as AdminUser
}

export async function timeoutFan(token: string, userId: string, minutes = 15): Promise<AdminUser> {
  const response = await apiFetch(`/api/admin/users/${userId}/timeout`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ minutes }),
  })
  return (await response.json()) as AdminUser
}

export async function restoreFan(token: string, userId: string): Promise<AdminUser> {
  const response = await apiFetch(`/api/admin/users/${userId}/restore`, {
    method: 'POST',
    headers: authHeaders(token),
  })
  return (await response.json()) as AdminUser
}

export function matchSocketUrl(matchId: string, since: number): string {
  const query = `matchId=${encodeURIComponent(matchId)}&since=${since}`
  const base = apiBase()
  if (base) {
    const url = new URL(base)
    const protocol = url.protocol === 'https:' ? 'wss' : 'ws'
    return `${protocol}://${url.host}/ws?${query}`
  }
  const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${protocol}://${window.location.host}/ws?${query}`
}
