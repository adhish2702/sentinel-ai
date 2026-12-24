import { fmtInt, fmtNum, fmtShare, sentence } from '@/lib/format'
import type { ModelVersion } from '@/types/api'

export const MODEL_LABEL: Record<string, string> = {
  match_outcome: 'Match prediction',
  xg: 'Expected goals',
  player_clusters: 'Playing styles',
  player_anomaly: 'Outlying performances',
  match_anomaly: 'Outlying matches',
  form_sequence: 'Form sequence (LSTM)',
  role_cnn: 'Role from touch map (CNN)',
  player_autoencoder: 'Player autoencoder',
}

const ALGORITHM: Record<string, string> = { kmeans: 'K-means', lightgbm: 'LightGBM', xgboost: 'XGBoost', svm: 'Support vector machine' }
export const algorithmName = (key: string) => ALGORITHM[key] ?? sentence(key)

const WORD: Record<string, string> = {
  cv: 'cross-validated', roc: 'ROC', auc: 'AUC', ovr: '(one against the rest)', ece: 'calibration error', mse: 'squared error',
  pca: 'PCA', elo: 'Elo', statsbomb: 'StatsBomb', f1: 'F1', xg: 'xG', k: 'number of styles',
  GK: 'of goalkeepers', DF: 'of defenders', MF: 'of midfielders', FW: 'of forwards',
}
/** `cv_log_loss` becomes "Cross-validated log loss". */
export const metricName = (key: string) =>
  sentence(key.split(/[._\s]+/).map((word) => WORD[word] ?? word).join(' '))

/** Shows any logged value without long tails of decimals. */
export function fmtFigure(value: unknown): string {
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  const number = typeof value === 'string' && value.trim() !== '' ? Number(value) : value
  if (typeof number !== 'number' || Number.isNaN(number)) return String(value ?? '–')
  if (Number.isInteger(number)) return fmtInt(number)
  return Math.abs(number) < 0.001 ? number.toExponential(1).replace('-', '−') : fmtNum(number, 4)
}

/** The one or two figures that say how good a model is, next to what it has to beat. */
export function headline({ name, metrics }: Pick<ModelVersion, 'name' | 'metrics'>): string {
  const get = (key: string) => (typeof metrics[key] === 'number' ? metrics[key] : null)
  switch (name) {
    case 'match_outcome':
    case 'form_sequence':
      return `Log loss ${fmtNum(get('log_loss'), 4)}, Elo alone ${fmtNum(get('elo_only_log_loss'), 4)}`
    case 'xg':
      return `Log loss ${fmtNum(get('log_loss'), 4)}, StatsBomb's own ${fmtNum(get('statsbomb_log_loss'), 4)}`
    case 'role_cnn':
      return `${fmtShare(get('accuracy'), 1)} right, logistic regression ${fmtShare(get('logistic_accuracy'), 1)}`
    case 'player_autoencoder':
      return `${fmtShare(get('variance_explained'))} of variance kept, PCA ${fmtShare(get('pca_variance_explained'))}`
    case 'player_clusters':
      return `Silhouette ${fmtNum(get('silhouette'), 2)}, ${fmtInt(get('players'))} players`
    default:
      return get('kept') === null ? '–' : `${fmtInt(get('kept'))} of ${fmtInt(get('rows_scored'))} flagged`
  }
}
