/**
 * A small Markdown subset rendered straight to React elements. Model output is untrusted: there is no
 * HTML path at all, so tags in the text are shown as text, and links may only be in-app or http(s).
 */
import { Fragment, type ReactNode } from 'react'
import { Link } from 'react-router'

type CiteRenderer = (id: string, key: string) => ReactNode

const INLINE =
  /(\*\*[^*\n]+?\*\*|__[^_\n]+?__|`[^`\n]+?`|\[[^\]\n]+?\]\([^)\s]+?\)|\[S\d+(?:\s*,\s*S\d+)*\]|\*[^*\s][^*\n]*?\*)/g

/** `goals [S1].` reads `goals. [S1]`: a full stop after a marker could end up alone on the next line. */
const CITE_THEN_STOP = /((?:\s*\[S\d+(?:\s*,\s*S\d+)*\])+)([.,;:])(?=\s|$)/g

function safeLink(target: string): { to: string; internal: boolean } | null {
  if (/^\/(?![/\\])/.test(target)) return { to: target, internal: true }
  if (/^https?:\/\//i.test(target)) return { to: target, internal: false }
  return null
}

function inline(text: string, cite: CiteRenderer, prefix: string): ReactNode[] {
  return text.replace(CITE_THEN_STOP, '$2$1').split(INLINE).map((part, index) => {
    const key = `${prefix}-${index}`
    if (index % 2 === 0) return <Fragment key={key}>{part}</Fragment>
    if (part.startsWith('**') || part.startsWith('__'))
      return <strong key={key}>{inline(part.slice(2, -2), cite, key)}</strong>
    if (part.startsWith('`')) return <code key={key}>{part.slice(1, -1)}</code>
    if (part.startsWith('*')) return <em key={key}>{inline(part.slice(1, -1), cite, key)}</em>
    const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
    if (link) {
      const target = safeLink(link[2]!)
      if (!target) return <Fragment key={key}>{link[1]}</Fragment>
      return target.internal ? (
        <Link key={key} to={target.to} className="link">
          {link[1]}
        </Link>
      ) : (
        <a key={key} href={target.to} target="_blank" rel="noreferrer noopener" className="link">
          {link[1]}
        </a>
      )
    }
    const ids = part.slice(1, -1).split(/\s*,\s*/)
    return <Fragment key={key}>{ids.map((id) => cite(id, `${key}-${id}`))}</Fragment>
  })
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map((cell) => cell.trim())

export function Markdown({ text, cite }: { text: string; cite?: CiteRenderer }) {
  const renderCite: CiteRenderer = cite ?? ((id, key) => <Fragment key={key}>[{id}]</Fragment>)
  const lines = text.replace(/\r\n?/g, '\n').split('\n')
  const blocks: ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]!
    const key = `b${i}`
    if (!line.trim()) {
      i += 1
      continue
    }
    const heading = line.match(/^(#{1,6})\s+(.*)$/)
    if (heading) {
      const content = inline(heading[2]!, renderCite, key)
      blocks.push(heading[1]!.length <= 2 ? <h2 key={key}>{content}</h2> : <h3 key={key}>{content}</h3>)
      i += 1
      continue
    }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      blocks.push(<hr key={key} className="border-line" />)
      i += 1
      continue
    }
    if (line.includes('|') && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] ?? '')) {
      const head = cells(line)
      const body: string[][] = []
      i += 2
      while (i < lines.length && lines[i]!.includes('|')) {
        body.push(cells(lines[i]!))
        i += 1
      }
      blocks.push(
        <div key={key} className="overflow-x-auto" role="region" aria-label="Table" tabIndex={0}>
          <table>
            <thead>
              <tr>
                {head.map((cell, c) => (
                  <th key={c} scope="col">
                    {inline(cell, renderCite, `${key}h${c}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((row, r) => (
                <tr key={r}>
                  {row.map((cell, c) => (
                    <td key={c}>{inline(cell, renderCite, `${key}r${r}c${c}`)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
      continue
    }
    const marker = line.match(/^\s*(?:[-*+]|(\d+)[.)])\s+/)
    if (marker) {
      const ordered = marker[1] !== undefined
      const items: string[] = []
      while (i < lines.length) {
        const item = lines[i]!.match(/^\s*(?:[-*+]|\d+[.)])\s+(.*)$/)
        if (item) items.push(item[1]!)
        else if (/^\s{2,}\S/.test(lines[i]!) && items.length) items[items.length - 1] += ` ${lines[i]!.trim()}`
        else break
        i += 1
      }
      const children = items.map((item, n) => <li key={n}>{inline(item, renderCite, `${key}i${n}`)}</li>)
      blocks.push(ordered ? <ol key={key}>{children}</ol> : <ul key={key}>{children}</ul>)
      continue
    }
    if (line.startsWith('>')) {
      const quoted: string[] = []
      while (i < lines.length && lines[i]!.startsWith('>')) {
        quoted.push(lines[i]!.replace(/^>\s?/, ''))
        i += 1
      }
      blocks.push(
        <blockquote key={key} className="border-l-2 border-edge pl-3 text-ink-2">
          {inline(quoted.join(' '), renderCite, key)}
        </blockquote>,
      )
      continue
    }
    const paragraph: string[] = []
    while (i < lines.length && lines[i]!.trim() && !/^(#{1,6}\s|>|\s*(?:[-*+]|\d+[.)])\s)/.test(lines[i]!)) {
      paragraph.push(lines[i]!.trim())
      i += 1
    }
    // Always consume a line, so that odd input can never stall the loop.
    if (paragraph.length === 0) paragraph.push(lines[i++]!.trim())
    blocks.push(<p key={key}>{inline(paragraph.join(' '), renderCite, key)}</p>)
  }
  return <>{blocks}</>
}
