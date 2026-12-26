import { afterEach, expect, test, vi } from 'vitest'
import { copyText } from './clipboard'

afterEach(() => {
  vi.unstubAllGlobals()
  Reflect.deleteProperty(document, 'execCommand')
})

test('without the clipboard of the browser the text is copied from a field', async () => {
  let copied = ''
  document.execCommand = () => {
    const field = document.activeElement as HTMLTextAreaElement
    copied = field.value.slice(field.selectionStart, field.selectionEnd)
    return true
  }
  expect(navigator.clipboard).toBeUndefined()
  expect(await copyText('Two goals\nin May')).toBe(true)
  expect(copied).toBe('Two goals\nin May')
  expect(document.querySelector('textarea')).toBeNull()
})

test('a refusal of the browser is reported', async () => {
  vi.stubGlobal('navigator', { clipboard: { writeText: () => Promise.reject(new DOMException('no', 'NotAllowedError')) } })
  expect(await copyText('text')).toBe(false)
})
