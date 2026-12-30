import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  advanceMatch,
  askMatch,
  askMatchVoice,
  banFan,
  bowlNextBall,
  bowlNextOver,
  clearSession,
  deleteChatMessage,
  getAdminStatus,
  getHealth,
  getLeaderboard,
  getMe,
  getStoredToken,
  getStoredUser,
  listAdminPredictions,
  listAdminUsers,
  listChat,
  listInningsSummaries,
  listMatches,
  waitForBalls,
  waitForMatches,
  listPredictions,
  login,
  matchSocketUrl,
  pauseSimulator,
  restoreFan,
  resumeSimulator,
  sendChat,
  setUnauthorizedHandler,
  signup,
  storeSession,
  submitPrediction,
  timeoutFan,
  type AdminPrediction,
  type AdminStatus,
  type AdminUser,
  type Ball,
  type ChatMessage,
  type InningsSummary,
  type LeaderboardRow,
  type Match,
  type PredictionRecord,
  type User,
} from './api'
import { currentCrease, formatBowlerOvers, inningsScorecard } from './crease'
import { disableWicketAlerts, enableWicketAlerts, showWicketNotification, wicketAlertsEnabled } from './push'
import { loadScorecard, saveScorecard } from './scorecardCache'
import { applyTheme, getPreferredTheme, type Theme } from './theme'
import {
  listenForQuestion,
  recordQuestion,
  speakAnswer,
  speechRecognitionSupported,
  stopSpeaking,
  voiceAskSupported,
} from './voiceAsk'

type Mode = 'login' | 'signup'
type LoadState = 'idle' | 'loading' | 'empty' | 'error'
type SocketState = 'idle' | 'live' | 'reconnecting' | 'error'

const BUCKETS = ['0-5', '6-10', '11+'] as const
const PREDICT_KEY = 'krikbuzz.prediction'
const PREDICT_HISTORY_KEY = 'krikbuzz.prediction.history'

type SavedPrediction = {
  matchId: string
  cycle?: number
  innings: number
  over: number
  bucket: string
}

type PredictionHistoryItem = {
  matchId: string
  cycle: number
  innings: number
  over: number
  bucket: string
}

const fieldClass =
  'mt-1.5 w-full rounded-lg border border-border bg-background px-3 py-2.5 text-sm text-foreground outline-none transition-colors duration-200 placeholder:text-muted-foreground focus-visible:border-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'
const btnPrimary =
  'cursor-pointer rounded-lg bg-primary px-3.5 py-2.5 text-sm font-semibold text-on-primary transition-colors duration-200 hover:bg-primary/90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-40'
const btnGhost =
  'cursor-pointer rounded-lg border border-border bg-transparent px-3.5 py-2.5 text-sm font-medium text-foreground transition-colors duration-200 hover:border-primary/60 hover:bg-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-40'
const cardClass = 'rounded-xl border border-border bg-card p-4 shadow-[var(--kb-shadow)] sm:p-5'

function ballOutcome(ball: Ball) {
  if (ball.wicket) return { label: 'W', className: 'bg-destructive text-white' }
  const extra = ball.extra_type.toUpperCase()
  if (extra && extra !== 'NONE') {
    if (extra.includes('WIDE')) return { label: '1wd', className: 'bg-accent/20 text-accent' }
    if (extra.includes('NO')) return { label: 'Nb', className: 'bg-accent/20 text-accent' }
    if (extra.includes('LEG')) return { label: 'Lb', className: 'bg-muted text-foreground' }
    if (extra.includes('BYE')) return { label: 'B', className: 'bg-muted text-foreground' }
    return { label: ball.extra_type.slice(0, 2), className: 'bg-muted text-foreground' }
  }
  if (ball.runs_off_bat === 4) return { label: '4', className: 'bg-primary/20 text-primary' }
  if (ball.runs_off_bat === 6) return { label: '6', className: 'bg-accent/25 text-accent' }
  return { label: String(ball.runs_off_bat), className: 'bg-muted text-foreground' }
}

function deliveryRuns(ball: Ball) {
  const scored = ball.runs_off_bat + ball.extras
  if (ball.extra_type.toUpperCase().includes('WIDE')) return Math.max(1, scored)
  return scored
}

function bucketForRuns(runs: number) {
  if (runs <= 5) return '0-5'
  if (runs <= 10) return '6-10'
  return '11+'
}

function pointsFor(predicted: string, actual: string) {
  if (predicted === actual) return 10
  if (predicted === '6-10' || actual === '6-10') return 3
  return -5
}

function predictionStorageKey(userId: string) {
  return `${PREDICT_KEY}.${userId}`
}

function predictionHistoryKey(userId: string) {
  return `${PREDICT_HISTORY_KEY}.${userId}`
}

function loadSavedPrediction(matchId: string, userId: string): SavedPrediction | null {
  const raw = localStorage.getItem(predictionStorageKey(userId))
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as SavedPrediction
    return parsed.matchId === matchId ? parsed : null
  } catch {
    return null
  }
}

function predictionSlotKey(item: { cycle: number; innings: number; over: number }) {
  return `${item.cycle}:${item.innings}:${item.over}`
}

function loadPredictionHistory(matchId: string, userId: string): PredictionHistoryItem[] {
  const raw = localStorage.getItem(predictionHistoryKey(userId))
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw) as PredictionHistoryItem[]
    return Array.isArray(parsed) ? parsed.filter((item) => item.matchId === matchId) : []
  } catch {
    return []
  }
}

function persistPredictionHistory(matchId: string, userId: string, rows: PredictionHistoryItem[]) {
  const key = predictionHistoryKey(userId)
  const raw = localStorage.getItem(key)
  let others: PredictionHistoryItem[] = []
  if (raw) {
    try {
      const parsed = JSON.parse(raw) as PredictionHistoryItem[]
      if (Array.isArray(parsed)) others = parsed.filter((item) => item.matchId !== matchId)
    } catch {
      others = []
    }
  }
  localStorage.setItem(key, JSON.stringify([...others, ...rows]))
}

function savedFromPick(matchId: string, pick: PredictionHistoryItem): SavedPrediction {
  return {
    matchId,
    cycle: pick.cycle,
    innings: pick.innings,
    over: pick.over,
    bucket: pick.bucket,
  }
}

function inningsTotals(balls: Ball[], cycle: number, innings: number) {
  const inningsBalls = balls.filter((ball) => ball.cycle === cycle && ball.innings === innings)
  return {
    runs: inningsBalls.reduce((sum, ball) => sum + deliveryRuns(ball), 0),
    wickets: inningsBalls.filter((ball) => ball.wicket).length,
    legal: inningsBalls.filter((ball) => ball.is_legal).length,
    balls: inningsBalls.length,
  }
}

function inningsFinished(balls: Ball[], cycle: number, innings: number) {
  const totals = inningsTotals(balls, cycle, innings)
  if (totals.legal >= 120 || totals.wickets >= 10) return true
  if (innings === 2) {
    const first = inningsTotals(balls, cycle, 1)
    return totals.balls > 0 && totals.runs > first.runs
  }
  return false
}

function nextPredictionSlot(balls: Ball[], matchCycle: number) {
  const cycle = matchCycle || 1
  const cycleBalls = balls.filter((ball) => ball.cycle === cycle)
  if (!cycleBalls.length) return { cycle, innings: 1, over: 0 }
  const last = cycleBalls.reduce((best, ball) => (ball.seq > best.seq ? ball : best), cycleBalls[0])
  if (last.innings === 1 && inningsFinished(cycleBalls, cycle, 1)) {
    return { cycle, innings: 2, over: 0 }
  }
  if (inningsFinished(cycleBalls, cycle, 1) && inningsFinished(cycleBalls, cycle, 2)) {
    return { cycle, innings: 2, over: 19 }
  }
  const inningsBalls = cycleBalls.filter((ball) => ball.innings === last.innings)
  const legal = inningsBalls.filter((ball) => ball.is_legal).length
  const overNumber = Math.floor(legal / 6)
  const started = inningsBalls.some((ball) => ball.over === overNumber)
  if (!started) return { cycle, innings: last.innings, over: overNumber }
  if (overNumber < 19) return { cycle, innings: last.innings, over: overNumber + 1 }
  if (last.innings === 1) return { cycle, innings: 2, over: 0 }
  return { cycle, innings: 2, over: 19 }
}

function mergePredictionHistory(
  matchId: string,
  localRows: PredictionHistoryItem[],
  remoteRows: PredictionRecord[],
  replaceWithRemote = false,
) {
  const merged = new Map<string, PredictionHistoryItem>()
  if (!replaceWithRemote) {
    for (const row of localRows) merged.set(predictionSlotKey(row), row)
  } else {
    for (const row of localRows) {
      const onServer = remoteRows.some(
        (remote) => remote.cycle === row.cycle && remote.innings === row.innings && remote.over === row.over,
      )
      if (!onServer) merged.set(predictionSlotKey(row), row)
    }
  }
  for (const row of remoteRows) {
    merged.set(predictionSlotKey(row), {
      matchId,
      cycle: row.cycle,
      innings: row.innings,
      over: row.over,
      bucket: row.bucket,
    })
  }
  return [...merged.values()].sort((a, b) => a.cycle - b.cycle || a.innings - b.innings || a.over - b.over)
}

function overSnapshot(balls: Ball[], cycle: number, innings: number, over: number) {
  const overBalls = balls.filter((ball) => ball.cycle === cycle && ball.innings === innings && ball.over === over)
  const inningsBalls = balls.filter((ball) => ball.cycle === cycle && ball.innings === innings)
  const runs = overBalls.reduce((sum, ball) => sum + deliveryRuns(ball), 0)
  const legal = overBalls.filter((ball) => ball.is_legal).length
  const wickets = inningsBalls.filter((ball) => ball.wicket).length
  const legalInnings = inningsBalls.filter((ball) => ball.is_legal).length
  const lastOverSeq = overBalls.length ? Math.max(...overBalls.map((ball) => ball.seq)) : 0
  const lastInningsSeq = inningsBalls.length ? Math.max(...inningsBalls.map((ball) => ball.seq)) : 0
  const complete =
    overBalls.length > 0 &&
    (legal >= 6 || (lastOverSeq === lastInningsSeq && (wickets >= 10 || legalInnings >= 120)))
  return {
    started: overBalls.length > 0,
    complete,
    runs,
    legal,
    bucket: bucketForRuns(runs),
  }
}

function predictionResult(pick: string, snapshot: ReturnType<typeof overSnapshot>) {
  if (!snapshot.started) return { label: 'Waiting', tone: 'text-muted-foreground', points: null as number | null }
  if (!snapshot.complete) return { label: 'Live', tone: 'text-accent', points: null as number | null }
  const points = pointsFor(pick, snapshot.bucket)
  if (points === 10) return { label: 'Correct', tone: 'text-primary', points }
  if (points === 3) return { label: 'Close', tone: 'text-accent', points }
  return { label: 'Incorrect', tone: 'text-destructive', points }
}

function timeoutActive(until: string | null) {
  if (!until) return false
  return new Date(until).getTime() > Date.now()
}

function feedLabel(state: SocketState, offline: boolean, paused: boolean) {
  if (offline) return 'offline'
  if (paused) return 'paused'
  if (state === 'reconnecting') return 'reconnecting…'
  if (state === 'live') return 'live'
  if (state === 'error') return 'error'
  return 'idle'
}

function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`${cardClass} ${className}`}>{children}</section>
}

function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className="h-4 w-4">
      <rect x="9" y="3" width="6" height="11" rx="3" stroke="currentColor" strokeWidth="1.8" />
      <path d="M6.5 11.5a5.5 5.5 0 0 0 11 0" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M12 17v3.5M9 20.5h6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  )
}

function SunIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className="h-4 w-4">
      <circle cx="12" cy="12" r="4" stroke="currentColor" strokeWidth="1.8" />
      <path d="M12 3v2.2M12 18.8V21M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M3 12h2.2M18.8 12H21M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  )
}

function MoonIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className="h-4 w-4">
      <path d="M16.5 13.2A6.4 6.4 0 0 1 10.8 4.8 7.2 7.2 0 1 0 19.2 14a6.3 6.3 0 0 1-2.7-.8Z" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
    </svg>
  )
}

async function notifyInApp(title: string, body: string) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return
  try {
    new Notification(title, { body, icon: '/icons/icon-192.png', tag: 'krikbuzz-voice' })
  } catch {
    // In-app banner remains the required notice if the browser blocks notifications.
  }
}

export default function App() {
  const [health, setHealth] = useState<'loading' | 'ok' | 'error'>('loading')
  const [mode, setMode] = useState<Mode>('login')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [user, setUser] = useState<User | null>(() => getStoredUser())
  const [token, setToken] = useState<string | null>(() => getStoredToken())
  const [verifiedAdmin, setVerifiedAdmin] = useState(false)
  const [matches, setMatches] = useState<Match[]>([])
  const [matchesState, setMatchesState] = useState<LoadState>('idle')
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [selectedMatchId, setSelectedMatchId] = useState('demo')

  const liveMatch = matches.find((item) => item.id === 'demo') ?? matches[0] ?? null
  const match = matches.find((item) => item.id === selectedMatchId) ?? liveMatch
  const bracket = matches.filter((item) => item.id !== 'demo' && item.stage)
  const eliminated = bracket
    .filter((item) => item.status === 'completed' && item.winner)
    .map((item) => (item.winner === item.team_a ? item.team_b : item.team_a))
  const champion = bracket.find((item) => item.stage === 'final' && item.winner)?.winner ?? null
  const [balls, setBalls] = useState<Ball[]>([])
  const [feedState, setFeedState] = useState<LoadState>('idle')
  const [socketState, setSocketState] = useState<SocketState>('idle')
  const [commentary, setCommentary] = useState<Record<number, string>>({})
  const [chat, setChat] = useState<ChatMessage[]>([])
  const [chatText, setChatText] = useState('')
  const [chatError, setChatError] = useState<string | null>(null)
  const [leaderboard, setLeaderboard] = useState<LeaderboardRow[]>([])
  const [inningsSummaries, setInningsSummaries] = useState<InningsSummary[]>([])
  const [boardState, setBoardState] = useState<LoadState>('idle')
  const [predictError, setPredictError] = useState<string | null>(null)
  const [savedPrediction, setSavedPrediction] = useState<SavedPrediction | null>(null)
  const [predictionHistory, setPredictionHistory] = useState<PredictionHistoryItem[]>([])
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState<string | null>(null)
  const [askError, setAskError] = useState<string | null>(null)
  const [askHistory, setAskHistory] = useState<Array<{ question: string; answer: string }>>([])
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null)
  const [theme, setTheme] = useState<Theme>(() => getPreferredTheme())
  const lastSeq = useRef(0)
  const [feedReady, setFeedReady] = useState(false)
  const [offline, setOffline] = useState(() => !navigator.onLine)
  const [offlineNote, setOfflineNote] = useState<string | null>(null)
  const [alertStatus, setAlertStatus] = useState<string | null>(null)
  const [alertError, setAlertError] = useState<string | null>(null)
  const [alertsOn, setAlertsOn] = useState(() => wicketAlertsEnabled())
  const [listening, setListening] = useState(false)
  const [installReady, setInstallReady] = useState(false)
  const [feedPaused, setFeedPaused] = useState(false)
  const [adminStatus, setAdminStatus] = useState<AdminStatus | null>(null)
  const [adminUsers, setAdminUsers] = useState<AdminUser[]>([])
  const [adminPredictions, setAdminPredictions] = useState<AdminPrediction[]>([])
  const [adminError, setAdminError] = useState<string | null>(null)
  const [adminNotice, setAdminNotice] = useState<string | null>(null)
  const [adminBusy, setAdminBusy] = useState(false)
  const installEvent = useRef<BeforeInstallPromptEvent | null>(null)

  const matchBalls = useMemo(
    () => balls.filter((ball) => ball.cycle === (match?.cycle ?? 1)),
    [balls, match?.cycle],
  )
  const latest = matchBalls.length ? matchBalls.reduce((best, ball) => (ball.seq > best.seq ? ball : best), matchBalls[0]) : undefined
  const nextOver = useMemo(() => nextPredictionSlot(balls, match?.cycle ?? 1), [balls, match?.cycle])
  const overOpen = match?.status !== 'completed' && nextOver.over <= 19 && !(nextOver.innings === 2 && inningsFinished(matchBalls, match?.cycle ?? 1, 1) && inningsFinished(matchBalls, match?.cycle ?? 1, 2))
  const currentOverBalls = useMemo(() => {
    if (!latest) return []
    return matchBalls.filter((ball) => ball.innings === latest.innings && ball.over === latest.over)
  }, [matchBalls, latest])
  const firstInnings = inningsTotals(matchBalls, match?.cycle ?? 1, 1)
  const secondInnings = inningsTotals(matchBalls, match?.cycle ?? 1, 2)
  const currentOverRuns = currentOverBalls.reduce((sum, ball) => sum + deliveryRuns(ball), 0)
  const currentOverLegal = currentOverBalls.filter((ball) => ball.is_legal).length
  const liveBucket = bucketForRuns(currentOverRuns)
  const creaseInnings = latest?.innings ?? match?.innings ?? 1
  const crease = match
    ? currentCrease(matchBalls, match.cycle, creaseInnings, match.team_a, match.team_b)
    : null
  const firstCard = match ? inningsScorecard(matchBalls, match.cycle, 1, match.team_a) : null
  const secondCard = match ? inningsScorecard(matchBalls, match.cycle, 2, match.team_b) : null
  const viewingArchive = Boolean(match && match.id !== 'demo')
  const trackedBalls = useMemo(() => {
    if (!savedPrediction) return []
    return balls.filter(
      (ball) =>
        ball.cycle === (savedPrediction.cycle ?? match?.cycle ?? latest?.cycle ?? ball.cycle) &&
        ball.innings === savedPrediction.innings &&
        ball.over === savedPrediction.over,
    )
  }, [balls, savedPrediction, match?.cycle])
  const trackedRuns = trackedBalls.reduce((sum, ball) => sum + deliveryRuns(ball), 0)
  const trackedLegal = trackedBalls.filter((ball) => ball.is_legal).length
  const trackedStarted = trackedBalls.length > 0
  const trackedComplete =
    trackedStarted &&
    (trackedLegal >= 6 ||
      Boolean(latest && latest.innings === savedPrediction?.innings && latest.over === savedPrediction.over && (latest.wickets >= 10 || latest.overs === '20.0')))
  const trackedBucket = bucketForRuns(trackedRuns)
  const trackedPoints = savedPrediction && trackedComplete ? pointsFor(savedPrediction.bucket, trackedBucket) : null
  const openPick = predictionHistory.find(
    (row) => row.cycle === nextOver.cycle && row.innings === nextOver.innings && row.over === nextOver.over,
  )
  const predictionLocked = !feedReady || !overOpen || Boolean(openPick) || match?.status === 'completed'

  useEffect(() => {
    applyTheme(theme)
  }, [theme])

  useEffect(() => {
    if (!match || !user) {
      setSavedPrediction(null)
      setPredictionHistory([])
      return
    }
    setSavedPrediction(loadSavedPrediction(match.id, user.id))
    setPredictionHistory(loadPredictionHistory(match.id, user.id))
    setPredictError(null)
  }, [match?.id, user?.id])

  useEffect(() => {
    getHealth()
      .then((body) => setHealth(body.status === 'ok' ? 'ok' : 'error'))
      .catch(() => setHealth('error'))
  }, [])

  useEffect(() => {
    setUnauthorizedHandler((message) => {
      clearSession()
      setUser(null)
      setToken(null)
      setVerifiedAdmin(false)
      setBalls([])
      setAlertsOn(false)
      setSavedPrediction(null)
      setPredictionHistory([])
      setAskHistory([])
      setVoiceNotice(null)
      setAnswer(null)
      setChat([])
      setPredictError(null)
      setChatError(null)
      setAskError(null)
      lastSeq.current = 0
      setFormError(
        message === 'Account banned' || message === 'Account timed out'
          ? message
          : 'Session expired. Please log in again.',
      )
    })
    return () => setUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    if (!token) return
    let cancelled = false
    getMe(token)
      .then((nextUser) => {
        if (cancelled) return
        setUser(nextUser)
        setVerifiedAdmin(nextUser.role === 'ADMIN')
        storeSession({ token, user: nextUser })
      })
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [token])

  useEffect(() => {
    const goOffline = () => {
      setOffline(true)
      const cached = loadScorecard()
      if (cached) {
        setOfflineNote(`Offline scorecard from ${new Date(cached.savedAt).toLocaleTimeString()}`)
      }
    }
    const goOnline = () => {
      setOffline(false)
      setOfflineNote(null)
    }
    window.addEventListener('offline', goOffline)
    window.addEventListener('online', goOnline)
    const onInstall = (event: Event) => {
      event.preventDefault()
      installEvent.current = event as BeforeInstallPromptEvent
      setInstallReady(true)
    }
    window.addEventListener('beforeinstallprompt', onInstall)
    return () => {
      window.removeEventListener('offline', goOffline)
      window.removeEventListener('online', goOnline)
      window.removeEventListener('beforeinstallprompt', onInstall)
    }
  }, [])

  useEffect(() => {
    if (!token) {
      setMatches([])
      setMatchesState('idle')
      return
    }
    setMatchesState('loading')
    waitForMatches(token)
      .then((rows) => {
        setMatches(rows)
        const live = rows.find((item) => item.id === 'demo') ?? rows[0]
        if (live) setFeedPaused(Boolean(live.feed_paused))
        setMatchesState(rows.length === 0 ? 'empty' : 'idle')
        setOffline(!navigator.onLine)
        if (!navigator.onLine) {
          const cached = loadScorecard()
          setOfflineNote(
            cached
              ? `Offline scorecard from ${new Date(cached.savedAt).toLocaleTimeString()}`
              : 'You are offline. Showing the last saved scorecard.',
          )
        } else {
          setOfflineNote(null)
        }
      })
      .catch(() => {
        const cached = loadScorecard()
        if (cached) {
          setMatches([cached.match])
          setMatchesState('idle')
          setOffline(true)
          setOfflineNote(`Offline scorecard from ${new Date(cached.savedAt).toLocaleTimeString()}`)
          return
        }
        setMatchesState('error')
      })
  }, [token, offline])

  useEffect(() => {
    if (!token || !match) return
    let cancelled = false
    setFeedState('loading')
    setFeedReady(false)
    setBalls([])
    setInningsSummaries([])
    setCommentary({})
    waitForBalls(token, match.id, 0)
      .then(async (ballRows) => {
        if (cancelled) return
        setBalls(ballRows)
        lastSeq.current = ballRows.length ? ballRows[ballRows.length - 1].seq : 0
        const nextCommentary = Object.fromEntries(
          ballRows.filter((ball) => ball.commentary).map((ball) => [ball.seq, ball.commentary as string]),
        )
        setCommentary(nextCommentary)
        setFeedState(ballRows.length ? 'idle' : 'empty')
        setFeedReady(true)
        if (navigator.onLine) {
          setOffline(false)
          setOfflineNote(null)
        }
        setInningsSummaries([])
        saveScorecard(match, ballRows, nextCommentary)
        try {
          const [chatRows, board, summaries] = await Promise.all([
            listChat(token, match.id),
            getLeaderboard(token, match.id),
            listInningsSummaries(match.id),
          ])
          if (cancelled) return
          setChat(chatRows)
          setLeaderboard(board)
          setBoardState(board.length ? 'idle' : 'empty')
          setInningsSummaries(summaries.filter((item) => item.cycle === match.cycle))
          try {
            const picks = await listPredictions(token, match.id)
            if (cancelled || !user) return
            const remote = picks.map((row) => ({
              matchId: match.id,
              cycle: row.cycle,
              innings: row.innings,
              over: row.over,
              bucket: row.bucket,
            }))
            persistPredictionHistory(match.id, user.id, remote)
            setPredictionHistory(remote)
            const currentPicks = remote.filter((row) => row.cycle === match.cycle)
            const latestPick = currentPicks[currentPicks.length - 1]
            if (latestPick) {
              const nextSaved = savedFromPick(match.id, latestPick)
              localStorage.setItem(predictionStorageKey(user.id), JSON.stringify(nextSaved))
              setSavedPrediction(nextSaved)
            } else {
              localStorage.removeItem(predictionStorageKey(user.id))
              setSavedPrediction(null)
            }
          } catch {
            // Keep the locally saved picks if the history request is unavailable.
          }
        } catch {
          if (!cancelled) setBoardState((current) => (current === 'idle' ? current : 'empty'))
        }
      })
      .catch(() => {
        if (cancelled) return
        const cached = loadScorecard()
        if (cached && cached.match.id === match.id) {
          setBalls(cached.balls)
          lastSeq.current = cached.balls.length ? cached.balls[cached.balls.length - 1].seq : 0
          setCommentary(cached.commentary)
          setFeedState(cached.balls.length ? 'idle' : 'empty')
          setFeedReady(true)
          setOffline(true)
          setOfflineNote(`Offline scorecard from ${new Date(cached.savedAt).toLocaleTimeString()}`)
          return
        }
        setFeedState('error')
      })
    return () => {
      cancelled = true
    }
  }, [token, match?.id, match?.cycle])

  useEffect(() => {
    if (!token || !match || !feedReady || offline) {
      if (offline) setSocketState('idle')
      return
    }
    if (match.id !== 'demo') {
      setSocketState('idle')
      return
    }
    let socket: WebSocket | null = null
    let closed = false
    let retry: number | undefined

    const connect = () => {
      setSocketState(lastSeq.current > 0 ? 'reconnecting' : 'live')
      socket = new WebSocket(matchSocketUrl(match.id, lastSeq.current))
      socket.onopen = () => setSocketState('live')
      socket.onmessage = (event) => {
        const message = JSON.parse(event.data) as Record<string, unknown>
        if (message.type === 'ping') {
          socket?.send(JSON.stringify({ type: 'pong' }))
          return
        }
        if (message.type === 'ball') {
          const ball = message as unknown as Ball
          setBalls((current) => (current.some((item) => item.seq === ball.seq) ? current : [...current, ball]))
          lastSeq.current = Math.max(lastSeq.current, ball.seq)
          setFeedState('idle')
          setMatches((current) =>
            current.map((item) =>
              item.id === match.id
                ? { ...item, runs: ball.runs, wickets: ball.wickets, overs: ball.overs, run_rate: ball.run_rate, innings: ball.innings }
                : item,
            ),
          )
          if (ball.wicket) {
            void showWicketNotification(
              'Wicket!',
              `${ball.batter ?? 'Batter'} ${ball.wicket_type ?? 'out'} · ${ball.runs}/${ball.wickets} (${ball.overs})`,
            )
          }
        }
        if (message.type === 'commentary' && typeof message.seq === 'number' && typeof message.text === 'string') {
          setCommentary((current) => ({ ...current, [message.seq as number]: message.text as string }))
        }
        if (message.type === 'leaderboard' && Array.isArray(message.leaderboard)) {
          const rows = message.leaderboard as LeaderboardRow[]
          setLeaderboard(rows)
          setBoardState(rows.length ? 'idle' : 'empty')
        }
        if (message.type === 'innings_summary' && typeof message.summary === 'string' && Array.isArray(message.highlights)) {
          const incoming: InningsSummary = {
            cycle: typeof message.cycle === 'number' ? message.cycle : 1,
            innings: typeof message.innings === 'number' ? message.innings : 1,
            summary: message.summary,
            highlights: message.highlights.filter((item): item is string => typeof item === 'string'),
          }
          setInningsSummaries((current) => {
            const next = current.filter((item) => !(item.cycle === incoming.cycle && item.innings === incoming.innings))
            return [...next, incoming]
          })
        }
        if (message.type === 'chat' && typeof message.id === 'string') {
          const incoming = message as unknown as ChatMessage
          setChat((current) => (current.some((item) => item.id === incoming.id) ? current : [...current, incoming]))
        }
        if (message.type === 'chat_delete' && typeof message.id === 'string') {
          setChat((current) => current.filter((item) => item.id !== message.id))
        }
        if (message.type === 'feed' && typeof message.paused === 'boolean') {
          setFeedPaused(message.paused)
        }
        if (message.type === 'match' && typeof message.id === 'string') {
          setMatches((current) =>
            current.map((item) =>
              item.id === message.id
                ? {
                    ...item,
                    name: typeof message.name === 'string' ? message.name : item.name,
                    status: typeof message.status === 'string' ? message.status : item.status,
                    cycle: typeof message.cycle === 'number' ? message.cycle : item.cycle,
                    team_a: typeof message.team_a === 'string' ? message.team_a : item.team_a,
                    team_b: typeof message.team_b === 'string' ? message.team_b : item.team_b,
                    innings: typeof message.innings === 'number' ? message.innings : item.innings,
                    runs: typeof message.runs === 'number' ? message.runs : item.runs,
                    wickets: typeof message.wickets === 'number' ? message.wickets : item.wickets,
                    overs: typeof message.overs === 'string' ? message.overs : item.overs,
                    run_rate: typeof message.run_rate === 'number' ? message.run_rate : item.run_rate,
                    result: typeof message.result === 'string' || message.result === null ? (message.result as string | null) : item.result,
                    winner: typeof message.winner === 'string' || message.winner === null ? (message.winner as string | null) : item.winner,
                    stage: typeof message.stage === 'string' || message.stage === null ? (message.stage as string | null) : item.stage,
                    feed_paused: typeof message.feed_paused === 'boolean' ? message.feed_paused : item.feed_paused,
                  }
                : item,
            ),
          )
        }
      }
      socket.onclose = () => {
        if (closed) return
        setSocketState('reconnecting')
        retry = window.setTimeout(connect, 1500)
      }
      socket.onerror = () => setSocketState('error')
    }

    connect()
    return () => {
      closed = true
      if (retry) window.clearTimeout(retry)
      socket?.close()
    }
  }, [token, match?.id, feedReady, offline])

  useEffect(() => {
    if (!match || balls.length === 0) return
    saveScorecard(match, balls, commentary)
  }, [match, balls, commentary])

  useEffect(() => {
    if (!token || !match) return
    const timer = window.setInterval(() => {
      listMatches(token)
        .then((rows) => {
          setMatches(rows)
          const live = rows.find((item) => item.id === 'demo') ?? rows[0]
          if (live) setFeedPaused(Boolean(live.feed_paused))
          if (navigator.onLine) {
            setOffline(false)
            setOfflineNote(null)
          }
        })
        .catch(() => undefined)
      getLeaderboard(token, match.id)
        .then((rows) => {
          setLeaderboard(rows)
          setBoardState(rows.length ? 'idle' : 'empty')
        })
        .catch(() => setBoardState('error'))
      listPredictions(token, match.id)
        .then((picks) => {
          const remote = picks.map((row) => ({
            matchId: match.id,
            cycle: row.cycle,
            innings: row.innings,
            over: row.over,
            bucket: row.bucket,
          }))
          if (!user) return
          persistPredictionHistory(match.id, user.id, remote)
          setPredictionHistory(remote)
          const currentPicks = remote.filter((row) => row.cycle === match.cycle)
          const latestPick = currentPicks[currentPicks.length - 1]
          if (latestPick) {
            const nextSaved = savedFromPick(match.id, latestPick)
            localStorage.setItem(predictionStorageKey(user.id), JSON.stringify(nextSaved))
            setSavedPrediction(nextSaved)
          } else {
            setSavedPrediction(null)
          }
        })
        .catch(() => undefined)
    }, 4000)
    return () => window.clearInterval(timer)
  }, [token, match?.id, match?.cycle, user?.id])

  useEffect(() => {
    if (!token || !verifiedAdmin) {
      setAdminStatus(null)
      setAdminUsers([])
      setAdminPredictions([])
      return
    }
    let cancelled = false
    const loadAdmin = () => {
      Promise.all([getAdminStatus(token), listAdminUsers(token), match ? listAdminPredictions(token, match.id) : Promise.resolve([])])
        .then(([status, users, picks]) => {
          if (cancelled) return
          setAdminStatus(status)
          setAdminUsers(users)
          setAdminPredictions(picks)
          setFeedPaused(status.simulator_paused)
        })
        .catch((error: unknown) => {
          if (!cancelled) setAdminError(error instanceof Error ? error.message : 'Could not load admin desk')
        })
    }
    loadAdmin()
    const timer = window.setInterval(loadAdmin, 4000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [token, verifiedAdmin, match?.id])

  async function runAdminAction(action: () => Promise<unknown>, notice: string) {
    if (!token) return
    setAdminBusy(true)
    setAdminError(null)
    setAdminNotice(null)
    try {
      const result = await action()
      if (result && typeof result === 'object' && 'simulator_paused' in result) {
        const status = result as AdminStatus
        setAdminStatus(status)
        setFeedPaused(status.simulator_paused)
      }
      setAdminNotice(notice)
      const users = await listAdminUsers(token)
      setAdminUsers(users)
      if (match) {
        const picks = await listAdminPredictions(token, match.id)
        setAdminPredictions(picks)
      }
    } catch (error) {
      setAdminError(error instanceof Error ? error.message : 'Admin action failed')
    } finally {
      setAdminBusy(false)
    }
  }

  async function onDeleteChat(messageId: string) {
    if (!token || !match) return
    setChatError(null)
    try {
      await deleteChatMessage(token, match.id, messageId)
      setChat((current) => current.filter((item) => item.id !== messageId))
    } catch (error) {
      setChatError(error instanceof Error ? error.message : 'Could not remove message')
    }
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    setSubmitting(true)
    try {
      const auth = mode === 'signup' ? await signup(email, password, name) : await login(email, password)
      storeSession(auth)
      setUser(auth.user)
      setToken(auth.token)
      setVerifiedAdmin(auth.user.role === 'ADMIN')
      setPassword('')
    } catch (error) {
      setFormError(error instanceof Error ? error.message : 'Something went wrong')
    } finally {
      setSubmitting(false)
    }
  }

  function onLogout() {
    if (token) {
      void disableWicketAlerts(token).catch(() => undefined)
    }
    clearSession()
    setUser(null)
    setToken(null)
    setVerifiedAdmin(false)
    setBalls([])
    setAlertsOn(false)
    setSavedPrediction(null)
    setPredictionHistory([])
    setAskHistory([])
    setVoiceNotice(null)
    setAnswer(null)
    lastSeq.current = 0
  }

  async function onPredict(bucket: string) {
    if (!token || !match || !user || predictionLocked) return
    setPredictError(null)
    try {
      await submitPrediction(token, match.id, nextOver.innings, nextOver.over, bucket)
      const cycle = latest?.cycle ?? match.cycle
      const nextSaved = { matchId: match.id, cycle, innings: nextOver.innings, over: nextOver.over, bucket }
      localStorage.setItem(predictionStorageKey(user.id), JSON.stringify(nextSaved))
      setSavedPrediction(nextSaved)
      setPredictionHistory((current) => {
        const merged = mergePredictionHistory(match.id, current, [
          { cycle, innings: nextOver.innings, over: nextOver.over, bucket, points: null },
        ])
        persistPredictionHistory(match.id, user.id, merged)
        return merged
      })
    } catch (error) {
      setPredictError(error instanceof Error ? error.message : 'Could not save prediction')
    }
  }

  async function onChat(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token || !match) return
    setChatError(null)
    try {
      const saved = await sendChat(token, match.id, chatText)
      setChat((current) => (current.some((item) => item.id === saved.id) ? current : [...current, saved]))
      setChatText('')
    } catch (error) {
      setChatError(error instanceof Error ? error.message : 'Could not send message')
    }
  }

  async function askQuestion(text: string, spoken: boolean) {
    if (!token || !match) return
    setAskError(null)
    try {
      const reply = await askMatch(token, match.id, text)
      setAnswer(reply)
      setAskHistory((current) => [...current, { question: text, answer: reply }].slice(-5))
      setQuestion('')
      if (spoken) {
        speakAnswer(reply)
        setVoiceNotice(reply)
        void notifyInApp('Ask the match', reply)
      }
    } catch (error) {
      setAskError(error instanceof Error ? error.message : 'Could not ask the match')
    }
  }

  async function onAsk(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    await askQuestion(question, false)
  }

  async function onVoiceAsk() {
    if (!token || !match || listening) return
    stopSpeaking()
    setAskError(null)
    setListening(true)
    setVoiceNotice('Listening for your question')
    void notifyInApp('Ask the match', 'Listening for your question')
    try {
      if (speechRecognitionSupported()) {
        try {
          const spoken = await listenForQuestion()
          setQuestion(spoken)
          setVoiceNotice(`Question: ${spoken}`)
          void notifyInApp('Ask the match', spoken)
          await askQuestion(spoken, true)
          return
        } catch (listenError) {
          const listenMessage = listenError instanceof Error ? listenError.message : ''
          if (!/not supported|could not reach the network|Voice input failed/i.test(listenMessage)) {
            throw listenError
          }
        }
      }
      const recording = await recordQuestion()
      setVoiceNotice('Sending your question…')
      const spoken = await askMatchVoice(token, match.id, recording.mimeType, recording.audioBase64)
      setQuestion(spoken.question)
      setAnswer(spoken.answer)
      setAskHistory((current) => [...current, { question: spoken.question, answer: spoken.answer }].slice(-5))
      setVoiceNotice(spoken.answer)
      speakAnswer(spoken.answer)
      void notifyInApp('Ask the match', spoken.answer)
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Could not hear the question'
      setAskError(message)
      setVoiceNotice(message)
      void notifyInApp('Ask the match', message)
    } finally {
      setListening(false)
    }
  }

  function onToggleTheme() {
    setTheme((current) => (current === 'dark' ? 'light' : 'dark'))
  }

  async function onToggleAlerts() {
    if (!token) return
    setAlertError(null)
    try {
      if (alertsOn) {
        await disableWicketAlerts(token)
        setAlertsOn(false)
        setAlertStatus('Wicket alerts are off.')
        return
      }
      const status = await enableWicketAlerts(token)
      setAlertStatus(status)
      setAlertsOn(true)
    } catch (error) {
      setAlertError(error instanceof Error ? error.message : 'Could not update wicket alerts')
    }
  }

  async function onInstall() {
    const promptEvent = installEvent.current
    if (!promptEvent) return
    await promptEvent.prompt()
    installEvent.current = null
    setInstallReady(false)
  }

  const statusLabel = viewingArchive
    ? match?.status === 'live'
      ? 'live'
      : match?.status ?? 'completed'
    : feedLabel(socketState, offline, feedPaused)
  const isAdmin = verifiedAdmin && user?.role === 'ADMIN'

  return (
    <div className="min-h-svh">
      <header className="sticky top-0 z-20 border-b border-border bg-background">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary font-display text-xl font-bold tracking-wide text-on-primary" aria-hidden="true">
              KB
            </span>
            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-primary">Match centre</p>
              <h1 className="truncate font-display text-2xl font-bold tracking-wide text-foreground sm:text-3xl">Krikbuzz Live</h1>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onToggleTheme}
              className={`${btnGhost} inline-flex items-center gap-2`}
              aria-pressed={theme === 'light'}
              aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            >
              {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
              <span>{theme === 'dark' ? 'Light' : 'Dark'}</span>
            </button>
            {user && match ? (
              <p
                className="hidden items-center gap-2 rounded-full border border-border bg-card px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-foreground sm:inline-flex"
                role="status"
                aria-atomic="true"
              >
                <span className={`live-dot ${statusLabel === 'live' ? 'live-dot-pulse' : ''}`} aria-hidden="true" />
                Feed: {statusLabel}
              </p>
            ) : null}
            {user ? (
              <button type="button" onClick={onLogout} className={`${btnGhost} hidden sm:inline-flex`}>
                Log out
              </button>
            ) : null}
          </div>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-5 sm:gap-5 sm:py-6">
        {offline ? (
          <p className="rounded-lg border border-accent/40 bg-accent/10 px-3 py-2 text-sm text-accent" role="status">
            {offlineNote ?? 'You are offline. Showing the last saved scorecard.'}
          </p>
        ) : null}
        {voiceNotice ? (
          <p className="rounded-lg border border-primary/40 bg-primary/10 px-3 py-2 text-sm text-foreground" role="status" aria-atomic="true">
            {voiceNotice}
          </p>
        ) : null}
        {installReady ? (
          <button type="button" onClick={() => void onInstall()} className={`${btnGhost} w-fit`}>
            Install Krikbuzz
          </button>
        ) : null}

        {!user ? (
          <section className="mx-auto grid w-full max-w-5xl gap-5 lg:grid-cols-[1.1fr_0.9fr] lg:items-center">
            <div className="space-y-4 px-1">
              <p className="text-xs font-semibold uppercase tracking-[0.24em] text-primary">T20 live centre</p>
              <h2 className="max-w-xl font-display text-5xl font-bold leading-none tracking-wide text-foreground sm:text-6xl">
                Follow every ball as it happens.
              </h2>
              <p className="max-w-lg text-base text-muted-foreground">
                Live scorecard, over predictions, fan chat, and Ask the match — built for match day on desktop or phone.
              </p>
            </div>
            <Card className="w-full">
              <div className="mb-4 grid grid-cols-2 gap-2 rounded-lg bg-muted p-1" role="tablist" aria-label="Authentication">
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'login'}
                  className={`cursor-pointer rounded-md px-3 py-2.5 text-sm font-semibold transition-colors duration-200 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${mode === 'login' ? 'bg-primary text-on-primary' : 'text-muted-foreground hover:text-foreground'}`}
                  onClick={() => setMode('login')}
                >
                  Log in
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'signup'}
                  className={`cursor-pointer rounded-md px-3 py-2.5 text-sm font-semibold transition-colors duration-200 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${mode === 'signup' ? 'bg-primary text-on-primary' : 'text-muted-foreground hover:text-foreground'}`}
                  onClick={() => setMode('signup')}
                >
                  Sign up
                </button>
              </div>
              <form className="space-y-3" onSubmit={onSubmit}>
                {mode === 'signup' ? (
                  <label className="block text-sm font-medium text-foreground">
                    Name
                    <input className={fieldClass} value={name} onChange={(event) => setName(event.target.value)} autoComplete="name" required />
                  </label>
                ) : null}
                <label className="block text-sm font-medium text-foreground">
                  Email
                  <input className={fieldClass} type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" required />
                </label>
                <label className="block text-sm font-medium text-foreground">
                  Password
                  <input
                    className={fieldClass}
                    type="password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                    minLength={mode === 'signup' ? 8 : 1}
                    required
                  />
                </label>
                {formError ? (
                  <p className="text-sm text-destructive" role="alert">
                    {formError}
                  </p>
                ) : null}
                <button type="submit" disabled={submitting} className={`${btnPrimary} w-full`}>
                  {submitting ? 'Please wait…' : mode === 'signup' ? 'Create fan account' : 'Log in'}
                </button>
              </form>
            </Card>
          </section>
        ) : (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-3">
              <div>
                <p className="font-medium text-foreground">{user.name}</p>
                <p className="text-sm text-muted-foreground">
                  {user.email} · {user.role}
                </p>
                <p className="mt-1 text-sm text-muted-foreground">
                  {isAdmin
                    ? 'Admin desk: control the live feed, moderate chat, ban or timeout fans, and review every pick.'
                    : 'Fan view: watch the match, predict overs, chat, and ask questions.'}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="button" onClick={() => void onToggleAlerts()} className={btnGhost}>
                  {alertsOn ? 'Disable wicket alerts' : 'Enable wicket alerts'}
                </button>
                <button type="button" onClick={onLogout} className={`${btnGhost} sm:hidden`}>
                  Log out
                </button>
              </div>
            </div>
            {alertStatus ? <p className="text-sm text-primary">{alertStatus}</p> : null}
            {alertError ? (
              <p role="alert" className="text-sm text-destructive">
                {alertError}
              </p>
            ) : null}

            {isAdmin ? (
              <section className="rounded-xl border border-accent/40 bg-card px-4 py-4">
                <div className="flex flex-wrap items-end justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-[0.18em] text-accent">Admin only</p>
                    <h2 className="font-display text-2xl font-semibold tracking-wide text-foreground">Admin desk</h2>
                  </div>
                  <p className="text-sm text-muted-foreground" role="status" aria-atomic="true">
                    Feed {adminStatus?.simulator_paused || feedPaused ? 'paused' : 'running'}
                    {adminStatus?.match_status ? ` · match ${adminStatus.match_status}` : ''}
                  </p>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    className={btnPrimary}
                    disabled={adminBusy || feedPaused}
                    onClick={() => void runAdminAction(() => pauseSimulator(token as string), 'Live feed paused.')}
                  >
                    Pause feed
                  </button>
                  <button
                    type="button"
                    className={btnGhost}
                    disabled={adminBusy || !feedPaused}
                    onClick={() => void runAdminAction(() => resumeSimulator(token as string), 'Live feed resumed.')}
                  >
                    Resume feed
                  </button>
                  {feedPaused ? (
                    <>
                      <button
                        type="button"
                        className={btnGhost}
                        disabled={adminBusy || match?.status === 'completed'}
                        onClick={() => void runAdminAction(() => bowlNextBall(token as string), 'Next ball delivered.')}
                      >
                        Bowl next ball
                      </button>
                      <button
                        type="button"
                        className={btnGhost}
                        disabled={adminBusy || match?.status === 'completed'}
                        onClick={() => void runAdminAction(() => bowlNextOver(token as string), 'Over completed.')}
                      >
                        Next over
                      </button>
                      <button
                        type="button"
                        className={btnGhost}
                        disabled={adminBusy || match?.status !== 'completed'}
                        onClick={() =>
                          void runAdminAction(() => advanceMatch(token as string, match?.id ?? 'demo'), 'Next match started.')
                        }
                      >
                        Go to next match
                      </button>
                    </>
                  ) : null}
                </div>
                {feedPaused ? (
                  <p className="mt-2 text-sm text-muted-foreground">Test controls are available while the feed is paused.</p>
                ) : null}
                {adminNotice ? <p className="mt-2 text-sm text-primary">{adminNotice}</p> : null}
                {adminError ? (
                  <p role="alert" className="mt-2 text-sm text-destructive">
                    {adminError}
                  </p>
                ) : null}
                <div className="mt-4 grid gap-4 lg:grid-cols-2">
                  <div>
                    <h3 className="font-display text-lg font-semibold tracking-wide text-foreground">Registered users</h3>
                    <ul className="mt-2 max-h-64 space-y-2 overflow-y-auto text-sm">
                      {adminUsers.map((row) => {
                        const timedOut = timeoutActive(row.timeout_until)
                        const status = row.banned ? 'Banned' : timedOut ? 'Timed out' : row.role
                        return (
                          <li key={row.id} className="rounded-lg bg-muted/70 px-3 py-2">
                            <div className="flex items-center justify-between gap-2">
                              <span>
                                {row.name} · {row.email}
                              </span>
                              <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{status}</span>
                            </div>
                            {row.role === 'FAN' ? (
                              <div className="mt-2 flex flex-wrap gap-2">
                                <button
                                  type="button"
                                  className={btnGhost}
                                  disabled={adminBusy || row.banned}
                                  onClick={() => void runAdminAction(() => timeoutFan(token as string, row.id, 15), `${row.name} timed out for 15 minutes.`)}
                                >
                                  Timeout 15 min
                                </button>
                                <button
                                  type="button"
                                  className={btnGhost}
                                  disabled={adminBusy || row.banned}
                                  onClick={() => void runAdminAction(() => banFan(token as string, row.id), `${row.name} banned.`)}
                                >
                                  Ban
                                </button>
                                <button
                                  type="button"
                                  className={btnGhost}
                                  disabled={adminBusy || (!row.banned && !timedOut)}
                                  onClick={() => void runAdminAction(() => restoreFan(token as string, row.id), `${row.name} restored.`)}
                                >
                                  Restore
                                </button>
                              </div>
                            ) : null}
                          </li>
                        )
                      })}
                    </ul>
                  </div>
                  <div>
                    <h3 className="font-display text-lg font-semibold tracking-wide text-foreground">All fan picks</h3>
                    {adminPredictions.length === 0 ? (
                      <p className="mt-2 text-sm text-muted-foreground">No predictions yet.</p>
                    ) : (
                      <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto text-sm">
                        {[...adminPredictions].reverse().slice(0, 12).map((row) => (
                          <li key={`${row.user_id}-${row.cycle}-${row.innings}-${row.over}`} className="rounded-lg bg-muted/70 px-3 py-2">
                            {row.name}: {row.bucket} · innings {row.innings} over {row.over + 1}
                            {row.points != null ? ` · ${row.points} pts` : ''}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </section>
            ) : null}

            {matchesState === 'loading' ? (
              <div className="space-y-3" aria-busy="true">
                <div className="h-36 animate-pulse rounded-xl bg-muted" />
                <p className="text-sm text-muted-foreground">Loading matches…</p>
              </div>
            ) : null}
            {matchesState === 'error' ? (
              <p role="alert" className="text-destructive">
                Could not load matches.
              </p>
            ) : null}
            {matchesState === 'empty' ? <p className="text-muted-foreground">No matches yet.</p> : null}

            {bracket.length ? (
              <section className="rounded-xl border border-border bg-card px-4 py-3">
                <div className="flex flex-wrap items-end justify-between gap-2">
                  <h2 className="font-display text-xl font-semibold tracking-wide text-foreground">IPL knockout</h2>
                  {champion ? (
                    <p className="text-sm font-semibold text-accent" role="status" aria-atomic="true">
                      Champions: {champion}
                    </p>
                  ) : null}
                </div>
                <div className="mt-3 grid gap-3 lg:grid-cols-3">
                  {(['quarter-final', 'semi-final', 'final'] as const).map((stage) => (
                    <div key={stage}>
                      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        {stage === 'quarter-final' ? 'Quarter-finals' : stage === 'semi-final' ? 'Semi-finals' : 'Final'}
                      </p>
                      <ul className="mt-2 space-y-2">
                        {bracket
                          .filter((item) => item.stage === stage)
                          .map((item) => {
                            const canOpen = item.status !== 'scheduled' && item.team_a !== 'TBD' && item.team_b !== 'TBD'
                            const selected =
                              selectedMatchId === item.id ||
                              (selectedMatchId === 'demo' &&
                                item.status === 'live' &&
                                liveMatch?.team_a === item.team_a &&
                                liveMatch?.team_b === item.team_b)
                            return (
                              <li key={item.id}>
                                <button
                                  type="button"
                                  disabled={!canOpen}
                                  aria-pressed={selected}
                                  onClick={() => {
                                    if (
                                      item.status === 'live' &&
                                      liveMatch &&
                                      liveMatch.team_a === item.team_a &&
                                      liveMatch.team_b === item.team_b
                                    ) {
                                      setSelectedMatchId('demo')
                                      return
                                    }
                                    setSelectedMatchId(item.id)
                                  }}
                                  className={`w-full rounded-lg border px-3 py-2 text-left transition-colors duration-200 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                                    selected
                                      ? 'border-primary bg-primary/10'
                                      : 'border-border/80 bg-background/70'
                                  } ${canOpen ? 'cursor-pointer hover:border-primary/60' : 'cursor-not-allowed opacity-70'}`}
                                >
                                  <p className="text-sm font-medium text-foreground">
                                    {item.team_a} vs {item.team_b}
                                  </p>
                                  <p className="text-xs uppercase tracking-wide text-muted-foreground">
                                    {item.status}
                                    {item.status !== 'scheduled' ? ` · ${item.runs}/${item.wickets}` : ''}
                                    {item.winner ? ` · ${item.winner} advance` : ''}
                                  </p>
                                </button>
                              </li>
                            )
                          })}
                      </ul>
                    </div>
                  ))}
                </div>
                {eliminated.length ? (
                  <p className="mt-3 text-sm text-muted-foreground">Eliminated: {eliminated.join(', ')}</p>
                ) : null}
              </section>
            ) : null}

            {match ? (
              <div className="grid gap-4 lg:grid-cols-[minmax(0,1.45fr)_minmax(18rem,1fr)]">
                <div className="space-y-4">
                  <section className={`${cardClass} overflow-hidden`} aria-live="polite">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-muted-foreground">
                          {match.stage ? `${match.stage} · ` : ''}
                          {match.format} · {match.status} · innings {match.innings}
                        </p>
                        <p className="mt-1 font-display text-2xl font-semibold tracking-wide text-foreground sm:text-3xl">
                          {match.team_a} <span className="text-muted-foreground">vs</span> {match.team_b}
                        </p>
                      </div>
                      <p
                        className="inline-flex items-center gap-2 rounded-full border border-border bg-muted px-3 py-1 text-xs font-semibold uppercase tracking-wide"
                        role="status"
                        aria-atomic="true"
                      >
                        <span className={`live-dot ${statusLabel === 'live' ? 'live-dot-pulse' : ''}`} aria-hidden="true" />
                        Feed: {statusLabel}
                      </p>
                    </div>
                    {viewingArchive ? (
                      <button
                        type="button"
                        className={`${btnGhost} mt-4`}
                        onClick={() => setSelectedMatchId('demo')}
                      >
                        Back to live match
                      </button>
                    ) : null}
                    {match.status === 'completed' && match.result ? (
                      <p className="mt-4 rounded-lg border border-accent/40 bg-accent/10 px-3 py-2 text-sm font-semibold text-foreground" role="status" aria-atomic="true">
                        {match.result}
                        {viewingArchive ? '' : ' Next match starts in a few seconds.'}
                      </p>
                    ) : null}
                    {inningsSummaries.length ? (
                      <div className="mt-4 space-y-3" aria-live="polite">
                        {inningsSummaries.map((item) => (
                          <section key={`${item.cycle}-${item.innings}`} className="rounded-lg border border-border bg-muted/60 px-3 py-2">
                            <h3 className="text-sm font-semibold text-foreground">Innings {item.innings} summary</h3>
                            <p className="mt-1 text-sm text-muted-foreground">{item.summary}</p>
                            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-foreground">
                              {item.highlights.map((highlight) => (
                                <li key={highlight}>{highlight}</li>
                              ))}
                            </ul>
                          </section>
                        ))}
                      </div>
                    ) : null}
                    <p className="mt-4 font-display text-6xl font-bold leading-none tracking-wide text-accent sm:text-7xl">
                      {match.runs}/{match.wickets}
                    </p>
                    <div className="mt-3 grid gap-2 sm:grid-cols-2">
                      <p className="text-sm text-muted-foreground">
                        {match.team_a}: {firstInnings.runs}/{firstInnings.wickets}
                      </p>
                      <p className="text-sm text-muted-foreground">
                        {match.team_b}: {secondInnings.balls ? `${secondInnings.runs}/${secondInnings.wickets}` : 'yet to bat'}
                      </p>
                    </div>
                    <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
                      <div>
                        <p className="text-xs uppercase tracking-wide text-muted-foreground">Overs</p>
                        <p className="font-display text-2xl font-semibold text-foreground">{match.overs}</p>
                      </div>
                      <div>
                        <p className="text-xs uppercase tracking-wide text-muted-foreground">Run rate</p>
                        <p className="font-display text-2xl font-semibold text-foreground">{match.run_rate.toFixed(2)}</p>
                      </div>
                      {crease ? (
                        <div className="col-span-2 sm:col-span-1">
                          <p className="text-xs uppercase tracking-wide text-muted-foreground">Crease</p>
                          <p className="text-sm font-medium text-foreground">
                            {crease.striker}* · {crease.nonStriker}
                          </p>
                          <p className="text-sm text-muted-foreground">Bowler: {crease.bowler}</p>
                        </div>
                      ) : null}
                    </div>
                    {firstCard && (firstInnings.balls > 0 || secondInnings.balls > 0) ? (
                      <div className="mt-5 space-y-4">
                        {[
                          { title: match.team_a, totals: firstInnings, card: firstCard },
                          { title: match.team_b, totals: secondInnings, card: secondCard },
                        ].map((innings) =>
                          innings.card && innings.totals.balls > 0 ? (
                            <section key={innings.title} className="rounded-lg border border-border bg-muted/40 p-3">
                              <h3 className="font-display text-lg font-semibold tracking-wide text-foreground">
                                {innings.title} · {innings.totals.runs}/{innings.totals.wickets}
                              </h3>
                              <div className="mt-2 overflow-x-auto">
                                <table className="w-full min-w-[28rem] text-left text-sm">
                                  <caption className="sr-only">{innings.title} batting</caption>
                                  <thead className="text-xs uppercase tracking-wide text-muted-foreground">
                                    <tr>
                                      <th className="py-1 pr-3 font-semibold">Batter</th>
                                      <th className="py-1 pr-3 font-semibold">R</th>
                                      <th className="py-1 pr-3 font-semibold">B</th>
                                      <th className="py-1 pr-3 font-semibold">4s</th>
                                      <th className="py-1 pr-3 font-semibold">6s</th>
                                      <th className="py-1 font-semibold">Dismissal</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {innings.card.batting.map((row) => (
                                      <tr key={row.name} className="border-t border-border/70">
                                        <td className="py-1.5 pr-3 font-medium text-foreground">{row.name}</td>
                                        <td className="py-1.5 pr-3">{row.runs}</td>
                                        <td className="py-1.5 pr-3">{row.balls}</td>
                                        <td className="py-1.5 pr-3">{row.fours}</td>
                                        <td className="py-1.5 pr-3">{row.sixes}</td>
                                        <td className="py-1.5 text-muted-foreground">{row.dismissal}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                              <div className="mt-3 overflow-x-auto">
                                <table className="w-full min-w-[20rem] text-left text-sm">
                                  <caption className="sr-only">{innings.title} bowling</caption>
                                  <thead className="text-xs uppercase tracking-wide text-muted-foreground">
                                    <tr>
                                      <th className="py-1 pr-3 font-semibold">Bowler</th>
                                      <th className="py-1 pr-3 font-semibold">O</th>
                                      <th className="py-1 pr-3 font-semibold">R</th>
                                      <th className="py-1 font-semibold">W</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {innings.card.bowling.map((row) => (
                                      <tr key={row.name} className="border-t border-border/70">
                                        <td className="py-1.5 pr-3 font-medium text-foreground">{row.name}</td>
                                        <td className="py-1.5 pr-3">{formatBowlerOvers(row.balls)}</td>
                                        <td className="py-1.5 pr-3">{row.runs}</td>
                                        <td className="py-1.5">{row.wickets}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            </section>
                          ) : null,
                        )}
                      </div>
                    ) : null}
                    {currentOverBalls.length ? (
                      <div className="mt-4">
                        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                          This over · {currentOverRuns} {currentOverRuns === 1 ? 'run' : 'runs'} · {currentOverLegal}/6
                        </p>
                        <ol className="flex flex-wrap gap-2">
                          {currentOverBalls.map((ball) => {
                            const outcome = ballOutcome(ball)
                            const runs = deliveryRuns(ball)
                            const wide = ball.extra_type.toUpperCase().includes('WIDE')
                            return (
                              <li key={ball.seq} className="flex min-w-12 flex-col items-center gap-1">
                                <span className={`inline-flex h-9 min-w-9 items-center justify-center rounded-md px-2 font-display text-lg font-bold ${outcome.className}`}>
                                  {outcome.label}
                                </span>
                                <span className="text-[11px] font-medium text-muted-foreground">
                                  {wide ? '1 run' : `+${runs}`}
                                  {!ball.is_legal && !wide ? ' · extra' : ''}
                                </span>
                              </li>
                            )
                          })}
                        </ol>
                      </div>
                    ) : null}
                  </section>

                  <Card>
                    <div className="mb-3 flex items-center justify-between gap-3">
                      <h2 className="font-display text-2xl font-semibold tracking-wide">Ball feed</h2>
                      <p className="text-xs uppercase tracking-wide text-muted-foreground">{matchBalls.length} deliveries</p>
                    </div>
                    {feedState === 'loading' ? (
                      <div className="space-y-2" aria-busy="true">
                        <div className="h-16 animate-pulse rounded-lg bg-muted" />
                        <div className="h-16 animate-pulse rounded-lg bg-muted" />
                        <p className="text-sm text-muted-foreground">Loading balls…</p>
                      </div>
                    ) : null}
                    {feedState === 'error' ? (
                      <p role="alert" className="text-destructive">
                        Could not load the ball feed.
                      </p>
                    ) : null}
                    {feedState !== 'loading' && matchBalls.length === 0 ? <p className="text-sm text-muted-foreground">No balls yet. Waiting for the first delivery.</p> : null}
                    {socketState === 'reconnecting' ? <p className="mb-3 text-sm text-accent">Reconnecting and catching up missed balls…</p> : null}
                    <ol className="max-h-[28rem] space-y-2 overflow-y-auto pr-1">
                      {[...matchBalls].reverse().map((ball) => {
                        const outcome = ballOutcome(ball)
                        return (
                          <li key={ball.seq} className="rounded-lg border border-border/80 bg-background/70 p-3">
                            <div className="flex items-start gap-3">
                              <span className={`mt-0.5 inline-flex h-9 min-w-9 shrink-0 items-center justify-center rounded-md px-2 font-display text-lg font-bold ${outcome.className}`}>
                                {outcome.label}
                              </span>
                              <div className="min-w-0">
                                <p className="font-medium text-foreground">
                                  #{ball.seq} · {ball.over + 1}.{ball.ball_in_over} · {ball.batter} vs {ball.bowler}
                                </p>
                                <p className="text-sm text-muted-foreground">
                                  {ball.wicket
                                    ? `Wicket · ${ball.wicket_type ?? 'out'}`
                                    : ball.extra_type.toUpperCase().includes('WIDE')
                                      ? 'Wide · 1 run'
                                      : ball.extra_type !== 'NONE'
                                        ? ball.extra_type
                                        : `${ball.runs_off_bat} run(s)`} · {ball.runs}/
                                  {ball.wickets} ({ball.overs})
                                </p>
                                {commentary[ball.seq] ? <p className="mt-1 text-sm text-primary">{commentary[ball.seq]}</p> : null}
                              </div>
                            </div>
                          </li>
                        )
                      })}
                    </ol>
                  </Card>
                </div>

                <div className="space-y-4">
                  <Card>
                    <h2 className="font-display text-2xl font-semibold tracking-wide">
                      Predict over {nextOver.over + 1} · innings {nextOver.innings}
                    </h2>
                    <p className="mt-1 text-sm text-muted-foreground">
                      {predictionLocked && openPick
                        ? `Locked in ${openPick.bucket} for over ${openPick.over + 1}.`
                        : !feedReady
                          ? 'Loading the live over…'
                          : overOpen
                            ? 'Open until the over starts.'
                            : 'Locked. Wait for the next over.'}
                    </p>
                    {latest ? (
                      <div className="mt-3 rounded-lg bg-muted/70 px-3 py-2" aria-live="polite">
                        <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Live over {latest.over + 1}</p>
                        <p className="font-display text-2xl font-semibold text-foreground">
                          {currentOverRuns} {currentOverRuns === 1 ? 'run' : 'runs'} · {currentOverLegal}/6
                        </p>
                        <p className="text-sm text-muted-foreground">Currently tracking {liveBucket}</p>
                        <div className="predict-meter mt-2" aria-hidden="true">
                          <span style={{ width: `${Math.min(100, (currentOverRuns / 16) * 100)}%` }} />
                        </div>
                      </div>
                    ) : null}
                    <div className="mt-3 grid grid-cols-3 gap-2">
                      {BUCKETS.map((bucket) => (
                        <button
                          key={bucket}
                          type="button"
                          disabled={predictionLocked}
                          onClick={() => void onPredict(bucket)}
                          className={`${btnPrimary} ${openPick?.bucket === bucket ? 'ring-2 ring-ring' : ''} ${!predictionLocked && liveBucket === bucket ? 'outline outline-1 outline-accent' : ''}`}
                        >
                          {bucket}
                        </button>
                      ))}
                    </div>
                    {savedPrediction ? (
                      <div className="mt-3 rounded-lg border border-border px-3 py-2" role="status" aria-atomic="true">
                        <p className="text-sm font-medium text-foreground">
                          Your pick: {savedPrediction.bucket} · over {savedPrediction.over + 1}
                        </p>
                        {!trackedStarted ? (
                          <p className="text-sm text-muted-foreground">Waiting for that over to start.</p>
                        ) : (
                          <>
                            <p className="font-display text-xl font-semibold text-foreground">
                              {trackedRuns} {trackedRuns === 1 ? 'run' : 'runs'} · {trackedLegal}/6
                            </p>
                            <p className="text-sm text-muted-foreground">
                              {trackedComplete
                                ? `Over finished ${trackedRuns} · ${trackedBucket} · ${trackedPoints} pts`
                                : trackedRuns > 10 && savedPrediction.bucket !== '11+'
                                  ? 'Already above your bucket.'
                                  : trackedBucket === savedPrediction.bucket
                                    ? 'On track for your bucket.'
                                    : 'Live total is outside your bucket.'}
                            </p>
                          </>
                        )}
                      </div>
                    ) : null}
                    {predictError ? (
                      <p role="alert" className="mt-2 text-sm text-destructive">
                        {predictError}
                      </p>
                    ) : null}
                    <div className="mt-4 overflow-x-auto">
                      <table className="w-full min-w-[22rem] border-collapse text-left text-sm">
                        <caption className="mb-2 text-left font-display text-lg font-semibold tracking-wide text-foreground">
                          Your predictions
                        </caption>
                        <thead>
                          <tr className="border-b border-border text-xs uppercase tracking-wide text-muted-foreground">
                            <th scope="col" className="py-2 pr-3 font-semibold">Over</th>
                            <th scope="col" className="py-2 pr-3 font-semibold">Pick</th>
                            <th scope="col" className="py-2 pr-3 font-semibold">Runs</th>
                            <th scope="col" className="py-2 pr-3 font-semibold">Result</th>
                            <th scope="col" className="py-2 font-semibold">Pts</th>
                          </tr>
                        </thead>
                        <tbody>
                          {predictionHistory.length === 0 ? (
                            <tr>
                              <td colSpan={5} className="py-3 text-muted-foreground">
                                Your over picks will show here after you predict.
                              </td>
                            </tr>
                          ) : (
                            [...predictionHistory].reverse().map((row) => {
                              const snapshot = overSnapshot(balls, row.cycle, row.innings, row.over)
                              const result = predictionResult(row.bucket, snapshot)
                              return (
                                <tr key={predictionSlotKey(row)} className="border-b border-border/70">
                                  <td className="py-2 pr-3 text-foreground">
                                    C{row.cycle} · Inn {row.innings} · {row.over + 1}
                                  </td>
                                  <td className="py-2 pr-3 font-medium text-foreground">{row.bucket}</td>
                                  <td className="py-2 pr-3 text-foreground">
                                    {snapshot.started ? `${snapshot.runs} · ${snapshot.bucket} · ${snapshot.legal}/6` : '—'}
                                  </td>
                                  <td className={`py-2 pr-3 font-semibold ${result.tone}`}>{result.label}</td>
                                  <td className="py-2 text-foreground">{result.points ?? '—'}</td>
                                </tr>
                              )
                            })
                          )}
                        </tbody>
                      </table>
                    </div>
                  </Card>

                  <Card>
                    <h2 className="mb-3 font-display text-2xl font-semibold tracking-wide">Leaderboard</h2>
                    {boardState === 'empty' ? <p className="text-sm text-muted-foreground">No scored predictions yet.</p> : null}
                    {boardState === 'error' ? (
                      <p role="alert" className="text-sm text-destructive">
                        Could not load leaderboard.
                      </p>
                    ) : null}
                    <ol className="space-y-2 text-sm">
                      {leaderboard.map((row, index) => (
                        <li key={row.user_id} className="flex items-center justify-between rounded-lg bg-muted/70 px-3 py-2">
                          <span className="flex items-center gap-2">
                            <span className="font-display text-lg font-semibold text-accent">{index + 1}</span>
                            {row.name}
                          </span>
                          <span className="font-semibold text-foreground">{row.points}</span>
                        </li>
                      ))}
                    </ol>
                  </Card>

                  <Card>
                    <h2 className="mb-3 font-display text-2xl font-semibold tracking-wide">Chat</h2>
                    {chat.length === 0 ? <p className="mb-3 text-sm text-muted-foreground">No messages yet.</p> : null}
                    <ul className="mb-3 max-h-48 space-y-2 overflow-y-auto text-sm">
                      {chat.map((message) => (
                        <li key={message.id} className="flex items-start justify-between gap-2 rounded-lg bg-muted/70 px-3 py-2">
                          <p>
                            <span className="font-semibold text-primary">{message.user}: </span>
                            {message.text}
                          </p>
                          {isAdmin ? (
                            <button
                              type="button"
                              className="shrink-0 text-xs font-semibold uppercase tracking-wide text-destructive"
                              onClick={() => void onDeleteChat(message.id)}
                            >
                              Remove
                            </button>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                    <form className="flex gap-2" onSubmit={onChat}>
                      <label className="sr-only" htmlFor="chat-text">
                        Chat message
                      </label>
                      <input id="chat-text" className={`${fieldClass} mt-0 flex-1`} value={chatText} onChange={(event) => setChatText(event.target.value)} required />
                      <button type="submit" className={btnPrimary}>
                        Send
                      </button>
                    </form>
                    {chatError ? (
                      <p role="alert" className="mt-2 text-sm text-destructive">
                        {chatError}
                      </p>
                    ) : null}
                  </Card>

                  <Card>
                    <h2 className="mb-3 font-display text-2xl font-semibold tracking-wide">Ask the match</h2>
                    {listening ? (
                      <div className="voice-recorder voice-recording" role="status" aria-live="polite">
                        <span className="voice-mic">
                          <span className="voice-ring" aria-hidden="true" />
                          <span className="voice-ring voice-ring-delay" aria-hidden="true" />
                          <MicIcon />
                        </span>
                        <div>
                          <p className="text-sm font-semibold text-foreground">Listening… speak your question</p>
                          <p className="text-xs text-muted-foreground">Speak your question. The match answers from the live scorecard.</p>
                        </div>
                      </div>
                    ) : null}
                    {voiceNotice ? (
                      <p className="mb-3 rounded-lg border border-border bg-muted/70 px-3 py-2 text-sm text-foreground" role="status" aria-atomic="true">
                        {voiceNotice}
                      </p>
                    ) : null}
                    <form className="space-y-2" onSubmit={onAsk}>
                      <label className="block text-sm font-medium" htmlFor="ask-question">
                        Question
                      </label>
                      <input
                        id="ask-question"
                        className={`${fieldClass} mt-0`}
                        value={question}
                        onChange={(event) => setQuestion(event.target.value)}
                        placeholder="Who is the top scorer?"
                        required
                      />
                      <div className="flex flex-wrap gap-2">
                        <button type="submit" className={btnPrimary}>
                          Ask
                        </button>
                        <button
                          type="button"
                          onClick={() => void onVoiceAsk()}
                          disabled={listening || !voiceAskSupported()}
                          className={`${btnGhost} inline-flex items-center gap-2`}
                          aria-label={listening ? 'Listening for a question' : 'Ask by voice'}
                        >
                          <MicIcon />
                          {listening ? 'Listening…' : 'Ask by voice'}
                        </button>
                      </div>
                      {!voiceAskSupported() ? <p className="text-xs text-muted-foreground">Voice ask needs a browser with speech recognition.</p> : null}
                    </form>
                    {askHistory.length ? (
                      <ol className="mt-3 space-y-2">
                        {askHistory.map((turn, index) => (
                          <li key={`${turn.question}-${index}`} className="rounded-lg bg-muted/70 px-3 py-2 text-sm">
                            <p className="font-medium text-foreground">{turn.question}</p>
                            <p className="mt-1 text-muted-foreground">{turn.answer}</p>
                          </li>
                        ))}
                      </ol>
                    ) : answer ? (
                      <p className="mt-3 rounded-lg bg-muted/70 px-3 py-2 text-sm text-foreground">{answer}</p>
                    ) : null}
                    {askError ? (
                      <p role="alert" className="mt-2 text-sm text-destructive">
                        {askError}
                      </p>
                    ) : null}
                  </Card>
                </div>
              </div>
            ) : null}
          </section>
        )}

        <footer className="border-t border-border/70 pt-4 text-xs text-muted-foreground">
          API health:{' '}
          <span className={health === 'ok' ? 'text-primary' : health === 'error' ? 'text-destructive' : 'text-accent'}>
            {health === 'loading' ? 'checking…' : health === 'ok' ? 'ok' : 'unavailable'}
          </span>
        </footer>
      </main>
    </div>
  )
}
