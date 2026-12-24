import { decodeWeights, encodeWeights, MAX_WEIGHTS, PROFILES } from './profiles'

const all = () => true

test('weights survive the trip through the address', () => {
  const weights = { xa_p90: 5, turnovers_p90: 0, key_passes_p90: 2.5 }
  expect(decodeWeights(encodeWeights(weights), all)).toEqual(weights)
})

test('the same weights in another order give the same address', () => {
  expect(encodeWeights({ a: 1, b: 2 })).toBe(encodeWeights({ b: 2, a: 1 }))
})

test('unknown measures, negative, too large and unreadable weights are dropped', () => {
  const known = (key: string) => key !== 'nonsense'
  expect(decodeWeights('nonsense:3,xa_p90:-2,shots_p90:9,xg:abc,np_goals_p90:4', known)).toEqual({ np_goals_p90: 4 })
  expect(decodeWeights('nonsense:3', known)).toBeUndefined()
  expect(decodeWeights(undefined, known)).toBeUndefined()
})

test('no more measures than the API accepts', () => {
  const many = Array.from({ length: 20 }, (_, index) => `m${index}:1`).join(',')
  expect(Object.keys(decodeWeights(many, all)!)).toHaveLength(MAX_WEIGHTS)
})

test('every position has a starting profile', () => {
  expect(new Set(PROFILES.map((profile) => profile.position))).toEqual(new Set(['GK', 'DF', 'MF', 'FW']))
})
