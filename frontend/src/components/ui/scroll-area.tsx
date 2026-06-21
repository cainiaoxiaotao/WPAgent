import { cn } from '../../lib/utils'
import type { ReactNode } from 'react'
import { useRef } from 'react'

interface ScrollAreaProps {
  children: ReactNode
  className?: string
}

export function ScrollArea({ children, className }: ScrollAreaProps) {
  const ref = useRef<HTMLDivElement>(null)

  return (
    <div ref={ref} className={cn('overflow-y-auto', className)}>
      {children}
    </div>
  )
}
