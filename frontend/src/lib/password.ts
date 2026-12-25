export const MIN_PASSWORD = 10
export const PASSWORD_HINT = `At least ${MIN_PASSWORD} characters`

/** What is wrong with a new password that was typed twice. Empty when it can be sent. */
export function newPasswordProblems(next: string, again: string, current?: string): { next?: string; again?: string } {
  const found: { next?: string; again?: string } = {}
  if (next.length < MIN_PASSWORD) found.next = `Use at least ${MIN_PASSWORD} characters.`
  else if (next === current) found.next = 'Choose a password that differs from the current one.'
  if (next !== again) found.again = 'The two passwords differ.'
  return found
}
