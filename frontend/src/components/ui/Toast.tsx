import { createContext, useCallback, useContext, useState, type ReactNode } from 'react'
import { Icon } from '@/app/icons'

type Tone = 'good' | 'bad'
interface Toast {
  id: number
  text: string
  tone: Tone
}
const ToastContext = createContext<(text: string, tone?: Tone) => void>(() => undefined)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([])
  const drop = useCallback((id: number) => setItems((current) => current.filter((item) => item.id !== id)), [])
  const push = useCallback(
    (text: string, tone: Tone = 'good') => {
      const id = Date.now() + Math.random()
      setItems((current) => [...current.slice(-2), { id, text, tone }])
      window.setTimeout(() => drop(id), 5000)
    },
    [drop],
  )
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div role="status" aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-[calc(1rem+max(var(--tabs),var(--inset-bottom)))] z-50 flex flex-col items-center gap-2 sm:left-auto sm:items-end">
        {items.map((item) => (
          <div key={item.id} className="pointer-events-auto flex max-w-sm animate-toast items-start gap-3 float px-4 py-3 text-sm">
            <span className={item.tone === 'good' ? 'mt-0.5 text-accent' : 'mt-0.5 text-loss'}>
              <Icon name={item.tone === 'good' ? 'check' : 'alert'} />
            </span>
            <p>{item.text}</p>
            <button type="button" aria-label="Dismiss" onClick={() => drop(item.id)} className="-mr-1 rounded-sm p-0.5 text-ink-3 transition-colors hover:text-ink">
              <Icon name="close" className="size-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export const useToast = () => useContext(ToastContext)
