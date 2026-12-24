import { expect, test } from 'vitest'
import { fmtFigure, headline, metricName } from './labels'

test('logged values are shown without long decimals', () => {
  expect(fmtFigure(0.988858801)).toBe('0.9889')
  expect(fmtFigure('16565')).toBe('16,565')
  expect(fmtFigure(0.00001)).toBe('1.0e−5')
  expect(fmtFigure('cuda')).toBe('cuda')
  expect(fmtFigure(true)).toBe('yes')
  expect(fmtFigure(null)).toBe('–')
})

test('every model is shown next to what it has to beat', () => {
  expect(headline({ name: 'match_outcome', metrics: { log_loss: 0.98886, elo_only_log_loss: 0.98888 } })).toBe('Log loss 0.9889, Elo alone 0.9889')
  expect(headline({ name: 'role_cnn', metrics: { accuracy: 0.8814, logistic_accuracy: 0.8808 } })).toBe('88.1% right, logistic regression 88.1%')
})

test('missing figures never show as NaN', () => {
  expect(headline({ name: 'xg', metrics: {} })).toBe("Log loss –, StatsBomb's own –")
  expect(headline({ name: 'something_new', metrics: {} })).toBe('–')
})

test('logged names read as words', () => {
  expect(metricName('cv_log_loss')).toBe('Cross-validated log loss')
  expect(metricName('roc_auc_ovr')).toBe('ROC AUC (one against the rest)')
  expect(metricName('silhouette_GK')).toBe('Silhouette of goalkeepers')
  expect(metricName('test.log_loss')).toBe('Test log loss')
})
