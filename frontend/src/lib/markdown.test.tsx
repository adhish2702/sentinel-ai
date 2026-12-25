import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
import { Markdown } from './markdown'

const show = (text: string) =>
  render(
    <MemoryRouter>
      <Markdown text={text} cite={(id, key) => <sup key={key}>{id}</sup>} />
    </MemoryRouter>,
  ).container

test('a source marker follows the full stop of its sentence', () => {
  expect(show('He scored 26 goals [S1] [S2]. Pressing is low (1.8) [S3, S4].').textContent).toBe('He scored 26 goals. S1 S2 Pressing is low (1.8). S3S4')
})

test('markup in the text stays text and unsafe links lose their address', () => {
  const page = show('<img src=x onerror=alert(1)> [here](javascript:alert) and [Messi](/players/530)')
  expect(page.querySelector('img')).toBeNull()
  expect(screen.getAllByRole('link').map((link) => link.getAttribute('href'))).toEqual(['/players/530'])
})
