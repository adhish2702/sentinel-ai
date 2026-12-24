import { useRef, useState, type KeyboardEvent } from 'react'

/** One tab stop for a group of marks. Arrow keys move between them, Home and End jump to the ends. */
export function useRoving(count: number, rowSize = 1) {
  const [current, setCurrent] = useState(0)
  const nodes = useRef(new Map<number, Element>())
  const active = Math.min(current, Math.max(0, count - 1))

  function go(event: KeyboardEvent, next: number) {
    event.preventDefault()
    const target = Math.min(count - 1, Math.max(0, next))
    setCurrent(target)
    ;(nodes.current.get(target) as SVGElement | undefined)?.focus()
  }

  return (index: number) => ({
    tabIndex: index === active ? 0 : -1,
    ref: (node: Element | null) => {
      if (node) nodes.current.set(index, node)
      else nodes.current.delete(index)
    },
    onKeyDown: (event: KeyboardEvent) => {
      if (event.key === 'ArrowRight') go(event, index + rowSize)
      else if (event.key === 'ArrowLeft') go(event, index - rowSize)
      else if (event.key === 'ArrowDown') go(event, index + 1)
      else if (event.key === 'ArrowUp') go(event, index - 1)
      else if (event.key === 'Home') go(event, 0)
      else if (event.key === 'End') go(event, count - 1)
    },
  })
}
