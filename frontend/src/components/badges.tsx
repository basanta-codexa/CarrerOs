import type { Segment, WorkMode } from '../api/types'
import { segmentLabel, workModeLabel } from '../lib/format'

export function SegmentBadge({ segment }: { segment: Segment | null }) {
  if (!segment) return <span className="text-tertiary">—</span>
  const modifier =
    segment === 'startup'
      ? ' badge--accent'
      : segment === 'mnc'
        ? ' badge--info'
        : ''
  return <span className={`badge${modifier}`}>{segmentLabel(segment)}</span>
}

export function WorkModeBadge({ mode }: { mode: WorkMode }) {
  if (mode === 'unknown') return <span className="text-tertiary">—</span>
  const modifier =
    mode === 'remote'
      ? ' badge--success'
      : mode === 'hybrid'
        ? ' badge--warning'
        : ''
  return <span className={`badge${modifier}`}>{workModeLabel(mode)}</span>
}
