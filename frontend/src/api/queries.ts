/** Every query key and its options, in one place, so invalidation never guesses at a key. */
import { keepPreviousData, queryOptions } from '@tanstack/react-query'
import type { Job, JobStatus, RankIn } from '@/types/api'
import { api, type AnomalyQuery, type MatchQuery, type PlayerQuery, type Scope } from './endpoints'

const MINUTE = 60_000

export const isFinished = (status: JobStatus | undefined) =>
  status === 'succeeded' || status === 'failed' || status === 'cancelled'

/** Poll while work is outstanding, stop as soon as it is finished. */
export const pollWhile = (active: boolean, every = 1500) => (active ? every : false)

export const q = {
  overview: () =>
    queryOptions({ queryKey: ['overview'], queryFn: ({ signal }) => api.publicOverview(signal), staleTime: 5 * MINUTE }),
  // Asked again while the page is open: the address changes when the computer joins another Wi-Fi.
  phoneAccess: () => queryOptions({ queryKey: ['phone'], queryFn: ({ signal }) => api.phoneAccess(signal), refetchInterval: 5_000 }),
  me: () => queryOptions({ queryKey: ['me'], queryFn: ({ signal }) => api.me(signal), staleTime: 5 * MINUTE }),
  filters: () =>
    queryOptions({ queryKey: ['filters'], queryFn: ({ signal }) => api.filters(signal), staleTime: 30 * MINUTE }),

  summary: (scope: Scope) =>
    queryOptions({
      queryKey: ['dashboard', 'summary', scope],
      queryFn: ({ signal }) => api.summary(scope, signal),
      placeholderData: keepPreviousData,
    }),
  leagueComparison: (season?: string) =>
    queryOptions({
      queryKey: ['dashboard', 'leagues', season ?? 'all'],
      queryFn: ({ signal }) => api.leagueComparison(season, signal),
      placeholderData: keepPreviousData,
    }),
  trends: (competitionId?: number) =>
    queryOptions({
      queryKey: ['dashboard', 'trends', competitionId ?? 'all'],
      queryFn: ({ signal }) => api.trends(competitionId, signal),
      placeholderData: keepPreviousData,
    }),
  topPlayers: (query: { metric?: string; competition_id?: number; position_group?: string; limit?: number }) =>
    queryOptions({
      queryKey: ['dashboard', 'top-players', query],
      queryFn: ({ signal }) => api.topPlayers(query, signal),
      placeholderData: keepPreviousData,
    }),
  recentMatches: (query: Scope & { limit?: number }) =>
    queryOptions({
      queryKey: ['dashboard', 'recent', query],
      queryFn: ({ signal }) => api.recentMatches(query, signal),
      placeholderData: keepPreviousData,
    }),
  standings: (competition_id: number, season: string) =>
    queryOptions({
      queryKey: ['standings', competition_id, season],
      queryFn: ({ signal }) => api.standings({ competition_id, season }, signal),
    }),

  teams: (query: Scope & { search?: string }) =>
    queryOptions({
      queryKey: ['teams', query],
      queryFn: ({ signal }) => api.teams(query, signal),
      staleTime: 10 * MINUTE,
    }),
  team: (id: number, season?: string) =>
    queryOptions({
      queryKey: ['team', id, season ?? 'latest'],
      queryFn: ({ signal }) => api.team(id, season, signal),
      placeholderData: keepPreviousData,
    }),

  matches: (query: MatchQuery) =>
    queryOptions({
      queryKey: ['matches', query],
      queryFn: ({ signal }) => api.matches(query, signal),
      placeholderData: keepPreviousData,
    }),
  match: (id: number) => queryOptions({ queryKey: ['match', id], queryFn: ({ signal }) => api.match(id, signal) }),

  prediction: (home: number, away: number) =>
    queryOptions({
      queryKey: ['prediction', home, away],
      queryFn: () => api.predict({ home_team_id: home, away_team_id: away }),
      staleTime: 10 * MINUTE,
    }),
  predictionExplanation: (home: number, away: number) =>
    queryOptions({
      queryKey: ['prediction-explanation', home, away],
      queryFn: () => api.explainPrediction({ home_team_id: home, away_team_id: away }),
      staleTime: 10 * MINUTE,
    }),
  modelComparison: () =>
    queryOptions({ queryKey: ['model-comparison'], queryFn: ({ signal }) => api.modelComparison(signal) }),

  players: (query: PlayerQuery) =>
    queryOptions({
      queryKey: ['players', 'list', query],
      queryFn: ({ signal }) => api.players(query, signal),
      placeholderData: keepPreviousData,
    }),
  clusters: () =>
    queryOptions({
      queryKey: ['players', 'clusters'],
      queryFn: ({ signal }) => api.clusters(signal),
      staleTime: 10 * MINUTE,
    }),
  hiddenValue: (query: { position_group?: string; competition_id?: number; limit?: number }) =>
    queryOptions({
      queryKey: ['players', 'hidden-value', query],
      queryFn: ({ signal }) => api.hiddenValue(query, signal),
      placeholderData: keepPreviousData,
    }),
  compare: (ids: number[]) =>
    queryOptions({
      queryKey: ['players', 'compare', ids],
      queryFn: ({ signal }) => api.comparePlayers(ids, signal),
      placeholderData: keepPreviousData,
    }),
  rank: (body: RankIn) =>
    queryOptions({
      queryKey: ['players', 'rank', body],
      queryFn: ({ signal }) => api.rankPlayers(body, signal),
      placeholderData: keepPreviousData,
    }),
  player: (id: number) =>
    queryOptions({ queryKey: ['players', 'detail', id], queryFn: ({ signal }) => api.player(id, signal) }),
  similar: (id: number, query: { k?: number; competition_id?: number }) =>
    queryOptions({
      queryKey: ['players', 'similar', id, query],
      queryFn: ({ signal }) => api.similarPlayers(id, query, signal),
      placeholderData: keepPreviousData,
    }),

  videos: () =>
    queryOptions({
      queryKey: ['videos'],
      queryFn: ({ signal }) => api.videos(signal),
      refetchInterval: (query) => pollWhile(!!query.state.data?.some((v) => !isFinished(v.job.status)), 3000),
    }),
  video: (id: string) =>
    queryOptions({
      queryKey: ['video', id],
      queryFn: ({ signal }) => api.video(id, signal),
      refetchInterval: (query) => pollWhile(!!query.state.data && !isFinished(query.state.data.job.status)),
      // Signed media links expire, but swapping the source mid-playback would restart the video.
      refetchOnWindowFocus: false,
    }),

  analystStatus: () =>
    queryOptions({ queryKey: ['analyst', 'status'], queryFn: ({ signal }) => api.analystStatus(signal) }),
  chatSessions: () =>
    queryOptions({ queryKey: ['analyst', 'sessions'], queryFn: ({ signal }) => api.chatSessions(signal) }),
  chat: (id: string) =>
    queryOptions({ queryKey: ['analyst', 'session', id], queryFn: ({ signal }) => api.chat(id, signal) }),

  explainableModels: () =>
    queryOptions({ queryKey: ['explain', 'models'], queryFn: ({ signal }) => api.explainableModels(signal) }),
  globalExplanation: (name: string) =>
    queryOptions({
      queryKey: ['explain', 'model', name],
      queryFn: ({ signal }) => api.globalExplanation(name, signal),
      staleTime: 10 * MINUTE,
    }),
  anomalies: (query: AnomalyQuery) =>
    queryOptions({
      queryKey: ['anomalies', query],
      queryFn: ({ signal }) => api.anomalies(query, signal),
      placeholderData: keepPreviousData,
    }),

  models: () => queryOptions({ queryKey: ['models'], queryFn: ({ signal }) => api.models(signal) }),
  experiments: () => queryOptions({ queryKey: ['experiments'], queryFn: ({ signal }) => api.experiments(signal) }),
  monitoring: () => queryOptions({ queryKey: ['monitoring'], queryFn: ({ signal }) => api.monitoring(signal) }),

  datasets: () => queryOptions({ queryKey: ['datasets'], queryFn: ({ signal }) => api.datasets(signal) }),
  dataset: (id: number) =>
    queryOptions({ queryKey: ['dataset', id], queryFn: ({ signal }) => api.dataset(id, signal) }),

  systemStatus: () => queryOptions({ queryKey: ['system'], queryFn: ({ signal }) => api.systemStatus(signal) }),
  jobs: (kind?: string) =>
    queryOptions({
      queryKey: ['jobs', kind ?? 'all'],
      queryFn: ({ signal }) => api.jobs(kind, signal),
      refetchInterval: (query) =>
        pollWhile(!!(query.state.data as Job[] | undefined)?.some((job) => !isFinished(job.status)), 2500),
    }),
  jobLogs: (id: string, active: boolean) =>
    queryOptions({
      queryKey: ['job-logs', id],
      queryFn: ({ signal }) => api.jobLogs(id, signal),
      refetchInterval: pollWhile(active, 2000),
    }),
  users: () => queryOptions({ queryKey: ['users'], queryFn: ({ signal }) => api.users(signal) }),
}
