import { expect, test } from 'vitest'
import type { TimedPoint } from '@/types/api'
import { positionAt, scaler, segments } from './positions'

const path: TimedPoint[] = [
  [1, 0.1, 0.5],
  [1.2, 0.2, 0.5],
  [3, 0.8, 0.9],
]

test('positions between two samples are interpolated', () => {
  expect(positionAt(path, 1.1)![1]).toBeCloseTo(0.15)
  expect(positionAt(path, 1)).toEqual([1, 0.1, 0.5])
})

test('a player who is out of sight has no position', () => {
  expect(positionAt(path, 0.5)).toBeNull()
  expect(positionAt(path, 2)).toBeNull()
  expect(positionAt(path, 4)).toBeNull()
  expect(positionAt([], 1)).toBeNull()
})

test('a path is cut where the player was out of sight', () => {
  expect(segments(path).map((part) => part.length)).toEqual([2, 1])
})

test('metres on a pitch and shares of a picture end up on the same scale', () => {
  const base = { units: '', note: '' }
  expect(scaler({ ...base, space: 'image' })([0, 0.25, 0.5])).toEqual([0.25, 0.5])
  expect(scaler({ ...base, space: 'pitch', x_range: [0, 100], y_range: [0, 50] })([0, 25, 25])).toEqual([0.25, 0.5])
})
