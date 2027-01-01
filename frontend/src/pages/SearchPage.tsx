import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { api, ApiError } from '../api/client'
import type {
  JobSourceOut,
  SearchRunStatus,
  SearchRunStatusValue,
  Segment,
  SmartSearchResponse,
} from '../api/types'
import { SegmentBadge } from '../components/badges'
import {
  formatDateTime,
  formatRelativeDate,
  segmentLabel,
} from '../lib/format'

const SEGMENT_ORDER = ['startup', 'mnc', 'service_based'] as const
type SegmentValue = (typeof SEGMENT_ORDER)[number]

const SEGMENT_TOGGLE_LABELS: Record<SegmentValue, string> = {
  startup: 'Startup',
  mnc: 'MNC',
  service_based: 'Service-based',
}

const POLL_INTERVAL_MS = 1000

function parseRunId(value: string | null): number | null {
  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function isWorkingStatus(status: SearchRunStatusValue): boolean {
  return status === 'queued' || status === 'running'
}

function runStatusLabel(status: SearchRunStatusValue): string {
  switch (status) {
    case 'queued':
      return 'Queued'
    case 'running':
      return 'Running'
    case 'succeeded':
      return 'Completed'
    case 'failed':
      return 'Failed'
  }
}

function SearchResult({ result }: { result: SmartSearchResponse }) {
  const aggregates = new Map<
    string | null,
    {
      sources: number
      fetched: number
      newJobs: number
      closed: number
      errors: number
    }
  >()
  for (const stats of result.per_source) {
    const agg =
      aggregates.get(stats.segment) ??
      { sources: 0, fetched: 0, newJobs: 0, closed: 0, errors: 0 }
    agg.sources += 1
    agg.fetched += stats.fetched
    agg.newJobs += stats.new
    agg.closed += stats.closed
    if (stats.error) agg.errors += 1
    aggregates.set(stats.segment, agg)
  }

  return (
    <div style={{ marginTop: 20 }}>
      <div className="chips-row">
        {result.query_source === 'groq' ? (
          <span className="badge badge--accent">
            Titles planned by Groq
            {result.query_model ? ` · ${result.query_model}` : ''}
          </span>
        ) : (
          <span className="badge badge--warning">Fallback title expansion</span>
        )}
        {result.query_note && (
          <span className="text-tertiary text-sm">{result.query_note}</span>
        )}
      </div>

      <h3 className="match-section-title">Titles searched</h3>
      <div className="chips-row">
        {result.titles.map((title) => (
          <span key={title} className="badge">
            {title}
          </span>
        ))}
      </div>

      <div className="stat-grid" style={{ marginTop: 16 }}>
        <div className="stat-tile">
          <div className="stat-value stat-value--accent">{result.new}</div>
          <div className="stat-label">New jobs discovered</div>
        </div>
        <div className="stat-tile">
          <div className="stat-value">{result.fetched}</div>
          <div className="stat-label">Fetched</div>
        </div>
        <div className="stat-tile">
          <div className="stat-value">{result.existing}</div>
          <div className="stat-label">Already stored</div>
        </div>
        <div className="stat-tile">
          <div className="stat-value">{result.closed}</div>
          <div className="stat-label">Closed / delisted</div>
        </div>
        <div className="stat-tile">
          <div
            className={`stat-value${result.errors > 0 ? ' stat-value--danger' : ''}`}
          >
            {result.errors}
          </div>
          <div className="stat-label">Source errors</div>
        </div>
      </div>

      <p className="text-secondary text-sm" style={{ marginTop: 12 }}>
        Seeds: {result.seed_registered} registered · {result.seed_existing}{' '}
        already present · {result.seed_unverified} unverified
      </p>

      {result.unverified_sources.length > 0 && (
        <div className="stack-col" style={{ marginTop: 12 }}>
          {result.unverified_sources.map((outcome) => (
            <div key={outcome.name} className="alert alert--warning">
              <span>
                <span className="mono">{outcome.name}</span>
                {outcome.error ? ` — ${outcome.error}` : ' — could not be verified'}
              </span>
            </div>
          ))}
        </div>
      )}

      <h3 className="match-section-title">By segment</h3>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Segment</th>
              <th scope="col">Sources</th>
              <th scope="col">Fetched</th>
              <th scope="col">New</th>
              <th scope="col">Closed</th>
              <th scope="col">Errors</th>
            </tr>
          </thead>
          <tbody>
            {[...aggregates.entries()].map(([segment, agg]) => (
              <tr key={segment ?? 'untagged'}>
                <td>
                  <SegmentBadge segment={segment as Segment | null} />
                </td>
                <td>{agg.sources}</td>
                <td>{agg.fetched}</td>
                <td className="font-medium">{agg.newJobs}</td>
                <td>{agg.closed > 0 ? agg.closed : '—'}</td>
                <td>{agg.errors > 0 ? agg.errors : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <details>
        <summary>Per-source details ({result.per_source.length} sources)</summary>
        <div className="table-wrap" style={{ marginTop: 12 }}>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Source</th>
                <th scope="col">Segment</th>
                <th scope="col">Fetched</th>
                <th scope="col">New</th>
                <th scope="col">Existing</th>
                <th scope="col">Closed</th>
                <th scope="col">Error</th>
              </tr>
            </thead>
            <tbody>
              {result.per_source.map((stats) => (
                <tr key={stats.source_name}>
                  <td className="mono text-xs">{stats.source_name}</td>
                  <td>
                    <SegmentBadge segment={stats.segment as Segment | null} />
                  </td>
                  <td>{stats.fetched}</td>
                  <td>{stats.new}</td>
                  <td>{stats.existing}</td>
                  <td>{stats.closed > 0 ? stats.closed : '—'}</td>
                  <td>
                    {stats.error ? (
                      <span
                        className="text-danger truncate"
                        style={{ maxWidth: 260 }}
                        title={stats.error}
                      >
                        {stats.error}
                      </span>
                    ) : (
                      <span className="text-tertiary">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      <p style={{ marginTop: 16 }}>
        <Link className="btn" to="/jobs">
          View discovered jobs
        </Link>
      </p>
    </div>
  )
}

function SmartSearchCard() {
  const [selected, setSelected] = useState<Set<SegmentValue>>(
    new Set(SEGMENT_ORDER),
  )
  const [hints, setHints] = useState('')
  const [limit, setLimit] = useState('50')
  const [remoteOnly, setRemoteOnly] = useState(false)
  const [seedSources, setSeedSources] = useState(true)
  const [searchParams, setSearchParams] = useSearchParams()
  const runId = parseRunId(searchParams.get('run'))
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [runState, setRunState] = useState<{
    id: number
    run: SearchRunStatus | null
    error: string | null
  } | null>(null)
  const [recent, setRecent] = useState<SearchRunStatus[]>([])

  useEffect(() => {
    if (runId === null) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const poll = async () => {
      try {
        const run = await api.getSmartSearchRun(runId)
        if (cancelled) return
        setRunState({ id: runId, run, error: null })
        if (isWorkingStatus(run.status)) {
          timer = setTimeout(poll, POLL_INTERVAL_MS)
        }
      } catch (err) {
        if (cancelled) return
        setRunState({
          id: runId,
          run: null,
          error:
            err instanceof ApiError
              ? err.message
              : 'Could not load the search run. Please try again.',
        })
      }
    }
    void poll()
    return () => {
      cancelled = true
      if (timer) clearTimeout(timer)
    }
  }, [runId, reloadKey])

  const currentRun = runState?.id === runId ? runState.run : null
  const loadError = runState?.id === runId ? runState.error : null
  const runWorking =
    runId !== null &&
    loadError === null &&
    (currentRun === null || isWorkingStatus(currentRun.status))
  const working = starting || runWorking

  useEffect(() => {
    let cancelled = false
    api
      .listSmartSearchRuns(5)
      .then((runs) => {
        if (!cancelled) setRecent(runs)
      })
      .catch(() => {
        // Recent history is a convenience; the search form still works.
      })
    return () => {
      cancelled = true
    }
  }, [runId, currentRun?.status, reloadKey])

  function toggleSegment(value: SegmentValue) {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(value)) next.delete(value)
      else next.add(value)
      return next
    })
  }

  function openRun(id: number) {
    setStartError(null)
    const next = new URLSearchParams(searchParams)
    next.set('run', String(id))
    setSearchParams(next, { replace: true })
  }

  async function run() {
    if (working || selected.size === 0) return
    setStarting(true)
    setStartError(null)
    try {
      const titles = hints
        .split(',')
        .map((part) => part.trim())
        .filter(Boolean)
      const started = await api.startSmartSearch({
        titles: titles.length > 0 ? titles : undefined,
        remote_only: remoteOnly,
        limit: Number(limit),
        segments: SEGMENT_ORDER.filter((segment) => selected.has(segment)),
        seed_sources: seedSources,
      })
      setRunState({ id: started.id, run: started, error: null })
      const next = new URLSearchParams(searchParams)
      next.set('run', String(started.id))
      setSearchParams(next, { replace: true })
    } catch (err) {
      setStartError(
        err instanceof ApiError ? err.message : 'Smart search failed. Please try again.',
      )
    } finally {
      setStarting(false)
    }
  }

  const succeededResult =
    currentRun?.status === 'succeeded' ? currentRun.result : null
  const runError =
    currentRun?.status === 'failed'
      ? (currentRun.error ?? 'Smart search failed.')
      : currentRun?.status === 'succeeded' && currentRun.result === null
        ? 'The search finished without a result.'
        : null

  return (
    <section className="card card-pad" aria-label="Run smart search">
      <h2 className="panel-title">Run smart search</h2>

      <div className="form-group">
        <span className="form-label">Company segments</span>
        <div className="segmented" role="group" aria-label="Company segments">
          {SEGMENT_ORDER.map((segment) => (
            <button
              key={segment}
              type="button"
              className="segmented-btn"
              aria-pressed={selected.has(segment)}
              onClick={() => toggleSegment(segment)}
            >
              {SEGMENT_TOGGLE_LABELS[segment]}
            </button>
          ))}
        </div>
      </div>

      <div className="form-row">
        <div className="form-field form-field--grow">
          <label className="form-label" htmlFor="search-hints">
            Title hints (optional, comma-separated)
          </label>
          <input
            id="search-hints"
            className="input"
            type="text"
            placeholder="AI Engineer, Data Scientist"
            value={hints}
            onChange={(event) => setHints(event.target.value)}
          />
        </div>
        <div className="form-field">
          <label className="form-label" htmlFor="search-limit">
            Limit per source
          </label>
          <select
            id="search-limit"
            className="select"
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
          >
            <option value="25">25</option>
            <option value="50">50</option>
            <option value="100">100</option>
            <option value="200">200</option>
          </select>
        </div>
      </div>

      <div className="checkbox-row">
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={remoteOnly}
            onChange={(event) => setRemoteOnly(event.target.checked)}
          />
          Remote only
        </label>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={seedSources}
            onChange={(event) => setSeedSources(event.target.checked)}
          />
          Seed missing catalog sources first
        </label>
      </div>

      <div style={{ marginTop: 16, display: 'flex', alignItems: 'center', gap: 12 }}>
        <button
          type="button"
          className="btn btn--primary"
          disabled={working || selected.size === 0}
          onClick={run}
        >
          {working ? 'Searching…' : 'Run smart search'}
        </button>
        {selected.size === 0 && (
          <span className="text-tertiary text-sm">Select at least one segment.</span>
        )}
      </div>
      <p className="text-tertiary text-xs" style={{ marginTop: 8 }}>
        Live boards are fetched one by one — a full run can take a few minutes.
        Runs continue in the background, so you can leave or reload this page
        and the result will still be here. Titles are planned by Groq from your
        confirmed profile
        {seedSources
          ? ', and missing catalog sources are verified and registered first.'
          : '.'}
      </p>

      {starting && runId === null && (
        <div
          className="alert"
          role="status"
          aria-live="polite"
          style={{ marginTop: 14 }}
        >
          Starting search…
        </div>
      )}

      {runId !== null && currentRun && isWorkingStatus(currentRun.status) && (
        <div
          className="alert"
          role="status"
          aria-live="polite"
          style={{ marginTop: 14 }}
        >
          Run #{currentRun.id} is{' '}
          {currentRun.status === 'queued' ? 'queued' : 'running'}
          {currentRun.attempts > 0 ? ` (attempt ${currentRun.attempts})` : ''} in
          the background. You can leave or reload this page — it will pick the
          run back up.{' '}
          {currentRun.status === 'queued' && currentRun.error
            ? currentRun.error
            : ''}
        </div>
      )}

      {runId !== null && currentRun === null && loadError === null && (
        <div
          className="alert"
          role="status"
          aria-live="polite"
          style={{ marginTop: 14 }}
        >
          Loading search run #{runId}…
        </div>
      )}

      {loadError && (
        <div className="alert alert--error" role="alert" style={{ marginTop: 14 }}>
          <span style={{ flex: 1 }}>{loadError}</span>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {startError && (
        <div className="alert alert--error" role="alert" style={{ marginTop: 14 }}>
          {startError}
        </div>
      )}

      {runError && (
        <div className="alert alert--error" role="alert" style={{ marginTop: 14 }}>
          {runId !== null ? `Run #${runId} failed: ${runError}` : runError}
        </div>
      )}

      {recent.length > 0 && (
        <div style={{ marginTop: 20 }}>
          <h3 className="match-section-title">Recent runs</h3>
          <div className="chips-row">
            {recent.slice(0, 5).map((entry) => (
              <button
                key={entry.id}
                type="button"
                className="btn btn--sm"
                aria-pressed={entry.id === runId}
                onClick={() => openRun(entry.id)}
              >
                #{entry.id} · {runStatusLabel(entry.status)} ·{' '}
                {formatRelativeDate(entry.created_at)}
              </button>
            ))}
          </div>
        </div>
      )}

      {succeededResult && <SearchResult result={succeededResult} />}
    </section>
  )
}

const SEED_TARGETS = [
  { value: 'all', label: 'Seed all' },
  { value: 'startup', label: 'Startup' },
  { value: 'mnc', label: 'MNC' },
  { value: 'service_based', label: 'Service-based' },
] as const

function SourcesCard() {
  const [reloadKey, setReloadKey] = useState(0)
  const [loadState, setLoadState] = useState<{
    reloadKey: number
    sources: JobSourceOut[] | null
    error: string | null
  }>({ reloadKey: 0, sources: null, error: null })
  const [seedBusy, setSeedBusy] = useState<string | null>(null)
  const [seedNotice, setSeedNotice] = useState<string | null>(null)
  const [seedError, setSeedError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .listSources()
      .then((sources) => {
        if (cancelled) return
        setLoadState({ reloadKey, sources, error: null })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setLoadState({
          reloadKey,
          sources: null,
          error:
            err instanceof ApiError
              ? err.message
              : 'Failed to load job sources. Please try again.',
        })
      })
    return () => {
      cancelled = true
    }
  }, [reloadKey])

  const current = loadState.reloadKey === reloadKey ? loadState : null
  const sources = current?.sources ?? null
  const error = current?.error ?? null
  const loading = sources === null && error === null
  const enabledCount = sources?.filter((source) => source.enabled).length ?? 0

  async function seed(segment: string) {
    if (seedBusy) return
    setSeedBusy(segment)
    setSeedNotice(null)
    setSeedError(null)
    try {
      const result = await api.seedSources(segment)
      const label =
        segment === 'all' ? 'all segments' : segmentLabel(segment as Segment)
      setSeedNotice(
        `Seeded ${label}: ${result.registered} registered, ` +
          `${result.existing} already present, ${result.unverified} unverified.`,
      )
      setReloadKey((key) => key + 1)
    } catch (err) {
      setSeedError(
        err instanceof ApiError ? err.message : 'Seeding failed. Please try again.',
      )
    } finally {
      setSeedBusy(null)
    }
  }

  return (
    <section className="card card-pad" aria-label="Job sources">
      <div className="panel-header">
        <h2 className="panel-title">Job sources</h2>
        {sources && (
          <span className="badge">
            {enabledCount} of {sources.length} enabled
          </span>
        )}
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        <span className="text-secondary text-sm">Seed catalogs:</span>
        {SEED_TARGETS.map((target) => (
          <button
            key={target.value}
            type="button"
            className="btn btn--sm"
            disabled={seedBusy !== null}
            onClick={() => seed(target.value)}
          >
            {seedBusy === target.value
              ? 'Seeding…'
              : target.value === 'all'
                ? target.label
                : `Seed ${target.label}`}
          </button>
        ))}
      </div>

      {seedNotice && (
        <div className="alert alert--success" style={{ marginTop: 12 }}>
          {seedNotice}
        </div>
      )}
      {seedError && (
        <div className="alert alert--error" role="alert" style={{ marginTop: 12 }}>
          {seedError}
        </div>
      )}

      {error && (
        <div className="alert alert--error" role="alert" style={{ marginTop: 14 }}>
          <span style={{ flex: 1 }}>{error}</span>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {loading && (
        <div className="table-wrap" style={{ marginTop: 16 }} aria-busy="true">
          {Array.from({ length: 6 }, (_, index) => (
            <div key={index} className="skeleton-row" />
          ))}
        </div>
      )}

      {!loading && !error && sources && sources.length === 0 && (
        <div className="empty-state">
          <h2>No sources registered</h2>
          <p>Seed a catalog above to verify and register public job boards.</p>
        </div>
      )}

      {!loading && !error && sources && sources.length > 0 && (
        <div className="table-wrap" style={{ marginTop: 16 }}>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Source</th>
                <th scope="col">Segment</th>
                <th scope="col">Type</th>
                <th scope="col">Status</th>
                <th scope="col">Last sync</th>
                <th scope="col">Found</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((source) => (
                <tr key={source.id}>
                  <td>
                    <span className="title-cell">
                      <span className="mono text-xs font-medium">{source.name}</span>
                      {source.company_name && (
                        <span className="title-sub">{source.company_name}</span>
                      )}
                    </span>
                  </td>
                  <td>
                    <SegmentBadge segment={source.segment} />
                  </td>
                  <td className="text-secondary">{source.source_type}</td>
                  <td>
                    {source.enabled ? (
                      <span className="badge badge--success">Enabled</span>
                    ) : (
                      <span className="badge">Disabled</span>
                    )}
                  </td>
                  <td>
                    <span
                      className="text-secondary nowrap"
                      title={formatDateTime(source.last_successful_sync_at)}
                    >
                      {formatRelativeDate(source.last_successful_sync_at)}
                    </span>
                    {source.last_error && (
                      <span
                        className="text-danger truncate text-xs"
                        style={{ maxWidth: 280 }}
                        title={source.last_error}
                      >
                        {source.last_error}
                      </span>
                    )}
                  </td>
                  <td className="nowrap">
                    {source.last_discovered_count ?? '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export default function SearchPage() {
  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Job search</h1>
          <p className="page-subtitle">
            Run Groq-planned discovery across startup, MNC, and service-based
            boards, and manage the registered sources.
          </p>
        </div>
      </div>
      <div className="stack-sections">
        <SmartSearchCard />
        <SourcesCard />
      </div>
    </div>
  )
}
