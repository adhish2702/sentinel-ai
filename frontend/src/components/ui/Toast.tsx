import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'

interface Toast {
  id: number
  text: string
}
const ToastContext = createContext<(text: string) => void>(() => undefined)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([])
  const push = useCallback((text: string) => {
    const id = Date.now() + Math.random()
    setItems((current) => [...current.slice(-2), { id, text }])
    window.setTimeout(() => setItems((current) => current.filter((item) => item.id !== id)), 5000)
  }, [])
  const value = useMemo(() => push, [push])
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div role="status" aria-live="polite" className="fixed inset-x-4 bottom-4 z-50 flex flex-col items-center gap-2 sm:left-auto sm:items-end">
        {items.map((item) => (
          <p key={item.id} className="max-w-sm rounded-md border-l-2 border-flag bg-raise px-4 py-3 text-sm shadow-[0_12px_32px_rgb(0_0_0/0.5)]">
            {item.text}
          </p>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export const useToast = () => useContext(ToastContext)
