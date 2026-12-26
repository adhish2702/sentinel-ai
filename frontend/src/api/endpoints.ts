import type * as T from '@/types/api'
import { request, upload } from './client'

const post = <R>(path: string, body?: unknown) => request<R>(path, { method: 'POST', body })
type Signal = AbortSignal | undefined

export interface Scope {
  competition_id?: number
  season?: string
}
export interface MatchQuery extends Scope {
  team_id?: number
  has_events?: boolean
  page?: number
  page_size?: number
}
export interface PlayerQuery {
  search?: string
  competition_id?: number
  team_id?: number
  position_group?: string
  cluster?: string
  min_minutes?: number
  sort?: string
  order?: 'asc' | 'desc'
  metrics?: string[]
  page?: number
  page_size?: number
}
export interface AnomalyQuery {
  entity_kind?: string
  method?: string
  direction?: string
  page?: number
  page_size?: number
}

export const api = {
  publicOverview: (signal: Signal) => request<T.DashboardSummary>('/public/overview', { signal }),

  phoneAccess: (signal: Signal) => request<T.PhoneAccess>('/public/phone', { signal }),

  register: (body: T.RegisterIn) => post<T.TokenOut>('/auth/register', body),
  login: (body: T.LoginIn) => post<T.TokenOut>('/auth/login', body),
  forgotPassword: (body: T.PasswordForgotten) => post<T.ResetLink>('/auth/forgot-password', body),
  resetPassword: (body: T.PasswordReset) => post<T.TokenOut>('/auth/reset-password', body),
  me: (signal: Signal) => request<T.User>('/auth/me', { signal }),
  updateMe: (body: T.ProfileUpdate) => request<T.User>('/auth/me', { method: 'PATCH', body }),
  /** Answers with a fresh token: changing the password invalidates every earlier one. */
  changePassword: (body: T.PasswordChange) => post<T.TokenOut>('/auth/change-password', body),

  filters: (signal: Signal) => request<T.Filters>('/meta/filters', { signal }),

  summary: (query: Scope, signal: Signal) =>
    request<T.DashboardSummary>('/dashboard/summary', { query: { ...query }, signal }),
  leagueComparison: (season: string | undefined, signal: Signal) =>
    request<T.LeagueComparisonRow[]>('/dashboard/league-comparison', { query: { season }, signal }),
  trends: (competition_id: number | undefined, signal: Signal) =>
    request<T.TrendPoint[]>('/dashboard/trends', { query: { competition_id }, signal }),
  topPlayers: (
    query: { metric?: string; competition_id?: number; position_group?: string; limit?: number },
    signal: Signal,
  ) => request<T.PlayerRow[]>('/dashboard/top-players', { query: { ...query }, signal }),
  recentMatches: (query: Scope & { limit?: number }, signal: Signal) =>
    request<T.MatchRow[]>('/dashboard/recent-matches', { query: { ...query }, signal }),
  standings: (query: Required<Scope>, signal: Signal) =>
    request<T.StandingRow[]>('/standings', { query: { ...query }, signal }),

  teams: (query: Scope & { search?: string }, signal: Signal) =>
    request<T.TeamRef[]>('/teams', { query: { ...query }, signal }),
  team: (id: number, season: string | undefined, signal: Signal) =>
    request<T.TeamDetail>(`/teams/${id}`, { query: { season }, signal }),

  matches: (query: MatchQuery, signal: Signal) =>
    request<T.Page<T.MatchRow>>('/matches', { query: { ...query }, signal }),
  match: (id: number, signal: Signal) => request<T.MatchDetail>(`/matches/${id}`, { signal }),
  matchSummary: (id: number) => post<T.Report>(`/matches/${id}/summary`),

  predict: (body: T.PredictionIn) => post<T.MatchPrediction>('/predictions', body),
  explainPrediction: (body: T.PredictionIn) => post<T.PredictionExplanation>('/predictions/explain', body),
  modelComparison: (signal: Signal) => request<T.ModelComparison>('/predictions/models', { signal }),

  players: (query: PlayerQuery, signal: Signal) =>
    request<T.Page<T.PlayerRow>>('/players', { query: { ...query }, signal }),
  clusters: (signal: Signal) => request<T.ClusterMap>('/players/clusters', { signal }),
  hiddenValue: (query: { position_group?: string; competition_id?: number; limit?: number }, signal: Signal) =>
    request<T.HiddenValuePlayer[]>('/players/hidden-value', { query: { ...query }, signal }),
  comparePlayers: (ids: number[], signal: Signal) =>
    request<T.PlayerDetail[]>('/players/compare', { query: { ids }, signal }),
  rankPlayers: (body: T.RankIn, signal: Signal) =>
    request<T.RankedPlayer[]>('/players/rank', { method: 'POST', body, signal }),
  player: (id: number, signal: Signal) => request<T.PlayerDetail>(`/players/${id}`, { signal }),
  similarPlayers: (id: number, query: { k?: number; competition_id?: number }, signal: Signal) =>
    request<T.SimilarPlayer[]>(`/players/${id}/similar`, { query: { ...query }, signal }),
  playerReport: (id: number) => post<T.Report>(`/players/${id}/report`),

  uploadVideo: (file: File, onProgress: (share: number) => void, signal?: AbortSignal) =>
    upload<T.VideoAnalysis>('/videos', file, onProgress, signal),
  sampleVideo: () => post<T.VideoAnalysis>('/videos/sample'),
  videos: (signal: Signal) => request<T.VideoAnalysis<T.VideoSummary>[]>('/videos', { signal }),
  video: (id: string, signal: Signal) => request<T.VideoAnalysis>(`/videos/${id}`, { signal }),
  cancelVideo: (id: string) => post<T.VideoAnalysis>(`/videos/${id}/cancel`),
  deleteVideo: (id: string) => request<void>(`/videos/${id}`, { method: 'DELETE' }),

  analystStatus: (signal: Signal) => request<T.AnalystStatus>('/analyst/status', { signal }),
  chatSessions: (signal: Signal) => request<T.ChatSession[]>('/analyst/sessions', { signal }),
  createChat: () => post<T.ChatSession>('/analyst/sessions'),
  chat: (id: string, signal: Signal) => request<T.ChatSessionDetail>(`/analyst/sessions/${id}`, { signal }),
  deleteChat: (id: string) => request<void>(`/analyst/sessions/${id}`, { method: 'DELETE' }),
  sendMessage: (id: string, content: string) =>
    post<T.ChatMessage>(`/analyst/sessions/${id}/messages`, { content }),

  explainableModels: (signal: Signal) => request<{ name: string; label: string }[]>('/explain/models', { signal }),
  globalExplanation: (name: string, signal: Signal) =>
    request<T.GlobalExplanation>(`/explain/models/${encodeURIComponent(name)}`, { signal }),
  anomalies: (query: AnomalyQuery, signal: Signal) =>
    request<T.AnomalyPage>('/anomalies', { query: { ...query }, signal }),

  models: (signal: Signal) => request<T.ModelVersion[]>('/models', { signal }),
  activateModel: (id: number) => post<T.ModelVersion>(`/models/${id}/activate`),
  train: (pipeline: T.Pipeline) => post<T.Job>('/models/train', { pipeline }),
  experiments: (signal: Signal) => request<T.ExperimentRun[]>('/experiments', { signal }),
  monitoring: (signal: Signal) => request<T.Monitoring>('/monitoring', { signal }),
  runDrift: () => post<T.Job>('/monitoring/drift'),

  datasets: (signal: Signal) => request<T.Dataset[]>('/datasets', { signal }),
  dataset: (id: number, signal: Signal) => request<T.Dataset>(`/datasets/${id}`, { signal }),
  uploadDataset: (file: File, onProgress: (share: number) => void) =>
    upload<T.Dataset>('/datasets', file, onProgress),
  ingestDataset: (id: number) => post<T.Job>(`/datasets/${id}/ingest`),
  deleteDataset: (id: number) => request<void>(`/datasets/${id}`, { method: 'DELETE' }),

  systemStatus: (signal: Signal) => request<T.SystemStatus>('/system/status', { signal }),
  jobs: (kind: string | undefined, signal: Signal) => request<T.Job[]>('/jobs', { query: { kind }, signal }),
  job: (id: string, signal: Signal) => request<T.Job>(`/jobs/${id}`, { signal }),
  jobLogs: (id: string, signal: Signal) => request<T.JobLog[]>(`/jobs/${id}/logs`, { signal }),

  users: (signal: Signal) => request<T.User[]>('/users', { signal }),
  updateUser: (id: number, body: T.UserAdminUpdate) => request<T.User>(`/users/${id}`, { method: 'PATCH', body }),
}
