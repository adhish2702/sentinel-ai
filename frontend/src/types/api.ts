/**
 * Mirrors backend/schemas/api.py. Change a field here only together with the backend.
 * "Player id" in every players endpoint means a player in one league season.
 */

export type PositionGroup = 'GK' | 'DF' | 'MF' | 'FW'
export type Outcome = 'home' | 'draw' | 'away'
export type ResultLetter = 'W' | 'D' | 'L'
export type Role = 'admin' | 'analyst'
export type Json = string | number | boolean | null | Json[] | { [key: string]: Json }

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

// auth -----------------------------------------------------------------------------------------
export interface RegisterIn {
  email: string
  display_name: string
  password: string
}
export interface LoginIn {
  email: string
  password: string
}
export interface User {
  id: number
  email: string
  display_name: string
  role: Role
  is_active: boolean
  preferences: Record<string, unknown>
  created_at: string
}
export interface TokenOut {
  access_token: string
  token_type: string
  expires_in: number
  user: User
}
export interface ProfileUpdate {
  display_name?: string
  preferences?: Record<string, unknown>
}
export interface PasswordChange {
  current_password: string
  new_password: string
}
export interface PasswordForgotten {
  email: string
}
/** The same for every address: it does not say whether there is an account. */
export interface ResetLink {
  sends_email: boolean
  valid_minutes: number
}
export interface PasswordReset {
  token: string
  new_password: string
}
export interface UserAdminUpdate {
  role?: Role
  is_active?: boolean
}

// reference ------------------------------------------------------------------------------------
export interface Competition {
  id: number
  code: string
  name: string
  country: string
  has_event_data: boolean
}
export interface TeamRef {
  id: number
  name: string
  country: string
}
export interface MetricInfo {
  key: string
  label: string
  group: string
  unit: string
  higher_is_better: boolean
  description: string
}
export interface Filters {
  competitions: Competition[]
  seasons: string[]
  event_seasons: string[]
  position_groups: PositionGroup[]
  metrics: MetricInfo[]
  data_through: string
}

// dashboard ------------------------------------------------------------------------------------
export interface DashboardSummary {
  matches: number
  teams: number
  players: number
  goals: number
  goals_per_match: number
  home_win_pct: number
  draw_pct: number
  away_win_pct: number
  both_scored_pct: number
  over_2_5_pct: number
  shots_per_match: number | null
  cards_per_match: number | null
  xg_per_match: number | null
  event_matches: number
  data_through: string | null
}
export interface LeagueComparisonRow {
  competition: Competition
  matches: number
  goals_per_match: number
  shots_per_match: number | null
  shot_conversion_pct: number | null
  home_win_pct: number
  draw_pct: number
  away_win_pct: number
  both_scored_pct: number
  over_2_5_pct: number
  cards_per_match: number | null
  corners_per_match: number | null
  xg_per_match: number | null
}
export interface TrendPoint {
  season: string
  competition_id: number
  competition: string
  matches: number
  goals_per_match: number
  home_win_pct: number
  draw_pct: number
  away_win_pct: number
  both_scored_pct: number
  over_2_5_pct: number
}
export interface StandingRow {
  position: number
  team: TeamRef
  played: number
  won: number
  drawn: number
  lost: number
  goals_for: number
  goals_against: number
  goal_difference: number
  points: number
  form: ResultLetter[]
}

// matches --------------------------------------------------------------------------------------
export interface MatchRow {
  id: number
  date: string
  season: string
  competition: Competition
  home_team: TeamRef
  away_team: TeamRef
  home_goals: number
  away_goals: number
  result: 'H' | 'D' | 'A'
  home_xg: number | null
  away_xg: number | null
  has_events: boolean
}
export interface Shot {
  id: string
  team_id: number
  player_id: number
  player_name: string
  minute: number
  second: number
  period: number
  x: number
  y: number
  xg: number
  model_xg: number | null
  outcome: string
  is_goal: boolean
  body_part: string
  shot_type: string
  play_pattern: string
}
export interface PassNetworkNode {
  player_id: number
  name: string
  x: number
  y: number
  passes: number
}
export interface PassNetworkEdge {
  source: number
  target: number
  count: number
}
export interface PassNetwork {
  nodes: PassNetworkNode[]
  edges: PassNetworkEdge[]
}
export interface TeamMatchStats {
  team: TeamRef
  goals: number
  shots: number | null
  shots_on_target: number | null
  corners: number | null
  fouls: number | null
  yellows: number | null
  reds: number | null
  xg: number | null
  possession: number | null
  passes: number | null
  pass_accuracy: number | null
  pressures: number | null
  ppda: number | null
  formation: string | null
  pass_network: PassNetwork | null
  touch_grid: number[][] | null
}
export interface PlayerMatchRow {
  player_season_id: number | null
  player_id: number
  name: string
  team_id: number
  position: string
  started: boolean
  minutes: number
  rating: number | null
  goals: number
  assists: number
  shots: number
  xg: number
  xa: number
  key_passes: number
  passes: number
  passes_completed: number
  progressive_passes: number
  dribbles_completed: number
  tackles_won: number
  interceptions: number
  pressures: number
  touches: number
}
export interface MatchDetail extends MatchRow {
  referee: string | null
  stadium: string | null
  home: TeamMatchStats
  away: TeamMatchStats
  shots: Shot[]
  players: PlayerMatchRow[]
}

// teams ----------------------------------------------------------------------------------------
export interface EloPoint {
  date: string
  elo: number
}
export interface TeamDetail {
  team: TeamRef
  season: string
  seasons: string[]
  competition: Competition
  standing: StandingRow
  home_record: Record<string, number>
  away_record: Record<string, number>
  averages: Record<string, number | null>
  elo_history: EloPoint[]
  recent_matches: MatchRow[]
  top_players: PlayerRow[]
}

// predictions ----------------------------------------------------------------------------------
export interface PredictionIn {
  home_team_id: number
  away_team_id: number
  competition_id?: number | null
}
export interface OutcomeProbabilities {
  home: number
  draw: number
  away: number
}
export interface ModelProbabilities extends OutcomeProbabilities {
  algorithm: string
  label: string
  is_active: boolean
}
export interface Scoreline {
  home: number
  away: number
  probability: number
}
export interface MatchPrediction {
  home_team: TeamRef
  away_team: TeamRef
  competition: Competition
  probabilities: OutcomeProbabilities
  expected_home_goals: number
  expected_away_goals: number
  likely_scorelines: Scoreline[]
  models: ModelProbabilities[]
  confidence: { level: 'low' | 'moderate' | 'high'; margin: number; note: string }
  key_features: Record<string, number>
  form: { home: MatchRow[]; away: MatchRow[] }
  head_to_head: MatchRow[]
  model_version: string
  data_through: string
  warnings: string[]
  disclaimer: string
}
export interface Contribution {
  feature: string
  label: string
  value: number | null
  contribution: number
}
export interface PredictionExplanation {
  explained_class: Outcome
  output_space: string
  base_value: number
  shap: Contribution[]
  lime: Contribution[]
  agreement: number | null
  narrative: string[]
  limitations: string[]
  model_version: string
}
export interface CalibrationPoint {
  predicted: number
  observed: number
  count: number
}
export interface ModelMetrics {
  algorithm: string
  label: string
  is_active: boolean
  log_loss: number
  brier: number
  accuracy: number
  f1_macro: number
  precision_macro: number
  recall_macro: number
  roc_auc_ovr: number
  ece: number
  cv_log_loss: number | null
  fit_seconds: number | null
  per_class: Record<string, Record<string, number>>
  confusion_matrix: number[][]
  calibration: { class: string; points: CalibrationPoint[] }[]
}
export interface Baseline {
  name: string
  log_loss: number
  accuracy: number | null
  brier: number | null
}
export interface ModelComparison {
  version: string
  trained_at: string
  train_period: string
  validation_period: string
  test_period: string
  train_rows: number
  test_rows: number
  models: ModelMetrics[]
  baselines: Baseline[]
  notes: string[]
}

// players --------------------------------------------------------------------------------------
export interface PlayerRow {
  id: number
  player_id: number
  name: string
  full_name: string
  country: string | null
  position: string
  position_group: PositionGroup
  team: TeamRef
  competition: Competition
  season: string
  matches: number
  starts: number
  minutes: number
  goals: number
  assists: number
  xg: number
  xa: number
  performance_score: number | null
  cluster_label: string | null
  metrics: Record<string, number | null>
}
export interface MetricValue {
  key: string
  label: string
  group: string
  unit: string
  value: number | null
  percentile: number | null
}
export interface PlayerMatchLog {
  match_id: number
  date: string
  opponent: TeamRef
  is_home: boolean
  result: ResultLetter
  minutes: number
  rating: number | null
  goals: number
  assists: number
  xg: number
  xa: number
}
export interface SimilarPlayer {
  player: PlayerRow
  similarity: number
  shared_traits: string[]
  differences: string[]
}
export interface ScoreComponent {
  key: string
  label: string
  score: number
  weight: number
  contribution: number
}
export interface PlayerDetail extends PlayerRow {
  metric_values: MetricValue[]
  score_components: ScoreComponent[]
  score_explanation: string[]
  role_probabilities: Record<string, number> | null
  hidden_value_index: number | null
  hidden_value_reasons: string[]
  touch_grid: number[][] | null
  shots: Shot[]
  match_log: PlayerMatchLog[]
  strengths: string[]
  weaknesses: string[]
}
export interface ClusterTrait {
  metric: string
  label: string
  z: number
}
export interface ClusterInfo {
  id: number
  label: string
  position_group: PositionGroup
  description: string
  size: number
  defining_traits: ClusterTrait[]
  examples: PlayerRow[]
}
export interface ClusterPoint {
  id: number
  name: string
  team: string
  position_group: PositionGroup
  cluster_id: number
  x: number
  y: number
  performance_score: number
}
export interface ClusterMap {
  clusters: ClusterInfo[]
  points: ClusterPoint[]
  explained_variance: number[]
  silhouette: number | null
  model_version: string
}
export interface RankFilters {
  position_groups: PositionGroup[]
  competition_ids: number[]
  min_minutes: number
  max_minutes?: number | null
  cluster_labels: string[]
}
export interface RankIn {
  weights: Record<string, number>
  filters: RankFilters
  limit: number
}
export interface RankContribution {
  metric: string
  label: string
  percentile: number
  weight: number
  contribution: number
}
export interface RankedPlayer {
  rank: number
  player: PlayerRow
  score: number
  contributions: RankContribution[]
}
export interface HiddenValuePlayer {
  player: PlayerRow
  index: number
  reasons: string[]
}

// reports and analyst --------------------------------------------------------------------------
export interface SourceRef {
  id: string
  kind: 'query' | 'document'
  title: string
  detail: string
  link: string | null
  score: number | null
  data: Record<string, Json>[] | null
}
export interface Report {
  title: string
  content: string
  sources: SourceRef[]
  provider: string
  is_fallback: boolean
  generated_at: string
}
export interface AnalystStatus {
  provider: string
  model: string | null
  is_fallback: boolean
  message: string
  embedding_model: string
  indexed_documents: number
}
export interface ChatSession {
  id: string
  title: string
  created_at: string
}
export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  sources: SourceRef[]
  provider: string | null
  is_fallback: boolean
  suggestions: string[]
  created_at: string
}
export interface ChatSessionDetail extends ChatSession {
  messages: ChatMessage[]
}

// explainability and anomalies -----------------------------------------------------------------
export interface Importance {
  feature: string
  label: string
  importance: number
  direction?: string | null
  group?: string | null
}
export interface Dependence {
  feature: string
  label: string
  points: { value: number; shap: number }[]
}
export interface GlobalExplanation {
  model: string
  label: string
  algorithm: string
  version: string
  method: string
  importances: Importance[]
  dependence: Dependence[]
  limitations: string[]
}
export type EntityKind = 'player_match' | 'player_season' | 'match'
export type AnomalyMethod = 'isolation_forest' | 'autoencoder'
export interface AnomalyDriver {
  feature: string
  label: string
  value: number | null
  typical: number | null
  z: number | null
}
export interface Anomaly {
  id: number
  entity_kind: EntityKind
  method: AnomalyMethod
  score: number
  direction: string
  summary: string
  drivers: AnomalyDriver[]
  player: { id: number | null; player_id: number; name: string; team: string | null } | null
  match: MatchRow | null
}
export interface AnomalyPage extends Page<Anomaly> {
  disclaimer: string
}

// operations -----------------------------------------------------------------------------------
export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
export interface Job<R = Record<string, Json>> {
  id: string
  kind: string
  title: string
  status: JobStatus
  progress: number
  stage: string
  result: R | null
  error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}
export interface JobLog {
  id: number
  created_at: string
  level: string
  message: string
}
export type TimedPoint = [t: number, x: number, y: number]
export interface VideoTrack {
  id: number
  team: number | null
  frames: number
  first_seconds: number
  last_seconds: number
  mean_confidence: number
  distance: number | null
  path: TimedPoint[]
  heatmap: number[][]
}
export interface VideoResult {
  video: { width: number; height: number; fps: number; frames: number; duration_seconds: number }
  processing: {
    model: string
    device: string
    tracker: string
    frames_processed: number
    frame_stride: number
    seconds: number
    fps: number
  }
  files: { annotated?: string | null; thumbnail?: string | null }
  summary: { tracks: number; mean_players_per_frame: number; ball_detected_pct: number }
  teams: { id: number; color: string; tracks: number }[]
  tracks: VideoTrack[]
  ball_path: TimedPoint[]
  team_heatmaps: Record<string, number[][]>
  coordinates: {
    space: string
    units: string
    note: string
    distance_units?: string
    /** Width divided by height of the area the positions cover. */
    aspect?: number
    x_range?: [number, number]
    y_range?: [number, number]
  }
  detections_timeline: { t: number; players: number; ball: boolean }[]
  limitations: string[]
}
/** Lists leave out the heavy parts of a result; only the detail route carries them. */
export type VideoSummary = Omit<VideoResult, 'tracks' | 'ball_path' | 'team_heatmaps' | 'detections_timeline'>
export interface VideoAnalysis<R = VideoResult> {
  job: Job<R>
  media: {
    annotated_video_url: string | null
    thumbnail_url: string | null
    source_video_url: string | null
  }
}
export interface ModelVersion {
  id: number
  name: string
  version: string
  algorithm: string
  task: string
  metrics: Record<string, Json>
  params: Record<string, Json>
  report: Record<string, Json>
  mlflow_run_id: string | null
  data_version: string
  is_active: boolean
  trained_at: string
}
export interface ExperimentRun {
  run_id: string
  name: string
  experiment: string
  status: string
  started_at: string
  duration_seconds: number | null
  metrics: Record<string, number>
  params: Record<string, string>
  tags: Record<string, string>
}
export type Pipeline = 'match_outcome' | 'xg' | 'players' | 'anomaly' | 'deep' | 'all'
export interface DriftFeature {
  feature: string
  label: string
  method: string
  score: number
  threshold: number
  drifted: boolean
  reference_mean: number | null
  current_mean: number | null
}
export interface DriftReport {
  generated_at: string
  reference_period: string
  current_period: string
  dataset_drift: boolean
  drifted_share: number
  features: DriftFeature[]
  engine: string
}
export interface PerformancePoint {
  period: string
  matches: number
  log_loss: number
  accuracy: number
  baseline_log_loss: number | null
}
export interface Monitoring {
  drift: DriftReport | null
  performance: PerformancePoint[]
  predictions_served: number
  median_latency_ms: number | null
}
export interface ColumnProfile {
  name: string
  dtype: string
  missing_pct: number
  unique: number | null
  min?: Json
  max?: Json
  sample?: Json
}
export interface DatasetProfile {
  columns?: ColumnProfile[]
  issues?: (string | Record<string, Json>)[]
  duplicates?: number
  sample_rows?: Record<string, Json>[]
  sample?: Record<string, Json>[]
  [key: string]: unknown
}
export interface Dataset {
  id: number
  name: string
  kind: string
  origin: 'builtin' | 'upload'
  licence: string | null
  source_url: string | null
  sha256: string | null
  size_bytes: number | null
  row_count: number | null
  profile: DatasetProfile
  status: string
  created_at: string
}
export interface ComponentStatus {
  name: string
  status: 'ok' | 'degraded' | 'down'
  detail: string
}
export interface PhoneAccess {
  /** Null while only the server's own computer can open it. */
  address: string | null
  android_app: { size_bytes: number; built_at: string } | null
}
export interface SystemStatus {
  version: string
  environment: string
  components: ComponentStatus[]
  hardware: Record<string, Json>
  counts: Record<string, number>
  active_models: ModelVersion[]
}
