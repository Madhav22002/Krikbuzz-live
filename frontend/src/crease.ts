import type { Ball } from './api'
import { squadFor } from './teams'

export function battingSide(teamA: string, teamB: string, innings: number) {
  return innings === 2 ? { batting: teamB, bowling: teamA } : { batting: teamA, bowling: teamB }
}

export function creaseState(balls: Ball[], cycle: number, innings: number, battingTeam: string) {
  const batters = squadFor(battingTeam).batters
  let striker = batters[0]
  let nonStriker = batters[1] ?? batters[0]
  let nextBatter = 2
  let legal = 0
  const inningsBalls = balls
    .filter((ball) => ball.cycle === cycle && ball.innings === innings)
    .sort((a, b) => a.seq - b.seq)
  for (const ball of inningsBalls) {
    if (ball.wicket) {
      if (nextBatter < batters.length) {
        striker = batters[nextBatter]
        nextBatter += 1
      } else {
        striker = batters[batters.length - 1]
      }
    } else if (ball.runs_off_bat % 2 === 1) {
      ;[striker, nonStriker] = [nonStriker, striker]
    }
    if (ball.is_legal) {
      legal += 1
      if (legal % 6 === 0) {
        ;[striker, nonStriker] = [nonStriker, striker]
      }
    }
  }
  return { striker, nonStriker }
}

export function currentCrease(balls: Ball[], cycle: number, innings: number, teamA: string, teamB: string) {
  const { batting, bowling } = battingSide(teamA, teamB, innings)
  const { striker, nonStriker } = creaseState(balls, cycle, innings, batting)
  const legal = balls.filter((ball) => ball.cycle === cycle && ball.innings === innings && ball.is_legal).length
  const overNumber = Math.min(Math.floor(legal / 6), 19)
  const bowlers = squadFor(bowling).bowlers
  return {
    striker,
    nonStriker,
    bowler: bowlers[overNumber % bowlers.length],
    batting,
    bowling,
  }
}

export type BatterCard = {
  name: string
  runs: number
  balls: number
  fours: number
  sixes: number
  dismissal: string
}

export type BowlerCard = {
  name: string
  balls: number
  runs: number
  wickets: number
}

export function inningsScorecard(balls: Ball[], cycle: number, innings: number, battingTeam: string) {
  const batting = new Map<string, BatterCard>()
  const bowling = new Map<string, BowlerCard>()
  const order: string[] = []
  const dismissed = new Set<string>()

  const ensureBatter = (name: string) => {
    if (!batting.has(name)) {
      batting.set(name, { name, runs: 0, balls: 0, fours: 0, sixes: 0, dismissal: 'not out' })
      order.push(name)
    }
    return batting.get(name) as BatterCard
  }

  const inningsBalls = balls
    .filter((ball) => ball.cycle === cycle && ball.innings === innings)
    .sort((a, b) => a.seq - b.seq)

  if (inningsBalls.length) {
    for (const name of squadFor(battingTeam).batters.slice(0, 2)) ensureBatter(name)
  }

  for (const ball of inningsBalls) {
    if (ball.batter) {
      const row = ensureBatter(ball.batter)
      row.runs += ball.runs_off_bat
      if (ball.is_legal) row.balls += 1
      if (ball.runs_off_bat === 4) row.fours += 1
      if (ball.runs_off_bat === 6) row.sixes += 1
      if (ball.wicket) {
        dismissed.add(ball.batter)
        row.dismissal = ball.wicket_type ? `${ball.wicket_type}${ball.bowler ? ` · ${ball.bowler}` : ''}` : 'out'
      }
    }
    if (ball.bowler) {
      const row = bowling.get(ball.bowler) ?? { name: ball.bowler, balls: 0, runs: 0, wickets: 0 }
      row.runs += ball.runs_off_bat + ball.extras
      if (ball.is_legal) row.balls += 1
      if (ball.wicket) row.wickets += 1
      bowling.set(ball.bowler, row)
    }
  }

  if (inningsBalls.length) {
    const crease = creaseState(balls, cycle, innings, battingTeam)
    for (const name of [crease.striker, crease.nonStriker]) {
      if (!batting.has(name)) continue
      const row = ensureBatter(name)
      if (!dismissed.has(name)) row.dismissal = 'not out'
    }
  }

  return {
    batting: order.map((name) => batting.get(name) as BatterCard),
    bowling: [...bowling.values()],
  }
}

export function formatBowlerOvers(legalBalls: number) {
  return `${Math.floor(legalBalls / 6)}.${legalBalls % 6}`
}
