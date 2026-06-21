import { useChatStore } from '../store/chat'

function fmtTime(seconds: number): string {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = seconds % 60
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  return `${m}:${String(s).padStart(2, '0')}`
}

function fmtBytes(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)}GB`
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)}MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)}KB`
  return `${bytes}B`
}

export function ProgressBar() {
  const wrfProgress = useChatStore((s) => s.wrfProgress)
  const progress = useChatStore((s) => s.progress)

  // WRF progress still uses the dedicated component, but also falls through to generic
  // If we have both wrfProgress and no generic progress, show wrf
  // If we have generic progress, show that (it subsumes wrf)
  const active = progress || (wrfProgress ? {
    label: 'WRF' as const,
    percent: wrfProgress.percent,
    currentTime: wrfProgress.current_time,
    elapsed: wrfProgress.elapsed,
    eta: wrfProgress.eta,
    error: wrfProgress.error,
  } : null)

  if (!active) return null

  const { label, percent, currentTime, elapsed, eta, error, transferred, total, currentFile, progressLine } = active

  // Error state
  if (percent < 0) {
    return (
      <div className="flex items-center gap-3 px-4 py-2 border-t border-border">
        <span className="text-xs font-medium text-red-500 shrink-0">{label}</span>
        <span className="text-xs text-red-400 truncate">{error || '进程异常'}</span>
      </div>
    )
  }

  // Done state — hide quickly
  if (percent === 100) return null

  // Starting state
  const isStarting = percent === 0 && elapsed != null

  return (
    <div className="px-4 py-2 border-t border-border">
      <div className="flex items-center gap-2">
        <span className="text-[11px] font-semibold text-[#22c55e] shrink-0 w-7">{label}</span>
        <div className="flex-1 h-1.5 rounded-full dark:bg-white/10 bg-muted-foreground/20 overflow-hidden">
          {!isStarting && (
            <div
              className="h-full rounded-full bg-[#22c55e] transition-all duration-700 ease-out"
              style={{ width: `${Math.min(100, Math.max(0, percent))}%` }}
            />
          )}
        </div>
        <span className="text-[11px] tabular-nums text-muted-foreground shrink-0 text-right">
          {isStarting ? '运行中...' : `${percent.toFixed(1)}%`}
        </span>
        {currentTime && (
          <span className="text-[10px] tabular-nums text-muted-foreground/50 shrink-0 font-mono hidden sm:inline">
            {currentTime}
          </span>
        )}
      </div>

      {/* Transfer info (download/upload) */}
      {transferred != null && total != null && total > 0 && (
        <div className="flex items-center gap-3 mt-1 ml-9">
          <span className="text-[10px] text-muted-foreground/40 tabular-nums">
            {fmtBytes(transferred)} / {fmtBytes(total)}
          </span>
          {currentFile && (
            <span className="text-[10px] text-muted-foreground/30 truncate max-w-[200px]">
              {currentFile}
            </span>
          )}
        </div>
      )}

      {/* Time info (simulation) */}
      {(elapsed != null || eta != null) && (
        <div className="flex items-center gap-3 mt-1 ml-9">
          {elapsed != null && (
            <span className="text-[10px] text-muted-foreground/40 tabular-nums">
              已用 {fmtTime(elapsed)}
            </span>
          )}
          {eta != null && eta > 0 && (
            <span className="text-[10px] text-muted-foreground/40 tabular-nums">
              预计剩余 {fmtTime(eta)}
            </span>
          )}
        </div>
      )}

      {/* PALM progress line */}
      {progressLine && (
        <div className="flex mt-1 ml-9">
          <span className="text-[10px] text-muted-foreground/30 truncate max-w-full">
            {progressLine}
          </span>
        </div>
      )}
    </div>
  )
}
