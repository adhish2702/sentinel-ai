/**
 * The newest season with a full set of fixtures. The current season holds a handful of rounds, so
 * averages and tables from it say little; pages open on this one instead and name it in the header.
 */
export function latestCompleteSeason(seasons: string[], dataThrough: string): string | undefined {
  const complete = seasons.filter((season) => {
    const end = season.match(/\/(\d{4})$/)?.[1]
    return end !== undefined && `${end}-05-31` <= dataThrough.slice(0, 10)
  })
  return complete.sort().at(-1) ?? seasons[0]
}

export const isPartialSeason = (season: string, dataThrough: string) =>
  `${season.slice(-4)}-05-31` > dataThrough.slice(0, 10)
