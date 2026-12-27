import type { Ball, Match } from './api'

const SCORECARD_KEY = 'krikbuzz.scorecard'

export type ScorecardCache = {
  savedAt: string
  match: Match
  balls: Ball[]
  commentary: Record<number, string>
}

export function saveScorecard(match: Match, balls: Ball[], commentary: Record<number, string>): void {
  const payload: ScorecardCache = {
    savedAt: new Date().toISOString(),
    match,
    balls,
    commentary,
  }
  localStorage.setItem(SCORECARD_KEY, JSON.stringify(payload))
}

export function loadScorecard(): ScorecardCache | null {
  const raw = localStorage.getItem(SCORECARD_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as ScorecardCache
  } catch {
    return null
  }
}
