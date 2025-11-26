'use client'

import { useEffect, useRef, useState } from 'react'
import { useParams, useRouter } from 'next/navigation'
import Link from 'next/link'
import { api, Run, Concept, Startup, ManualReviewItem, cancelRun, deleteRun } from '@/lib/api'

export default function RunDetailPage() {
  const params = useParams()
  const runId = params.id as string
  const [run, setRun] = useState<Run | null>(null)
  const [concepts, setConcepts] = useState<Concept[]>([])
  const [startups, setStartups] = useState<Startup[]>([])
  const [manualItems, setManualItems] = useState<ManualReviewItem[]>([])
  const [loading, setLoading] = useState(true)
  const [activeTab, setActiveTab] = useState<'overview' | 'concepts' | 'startups' | 'manual'>('overview')
  const refreshRef = useRef<NodeJS.Timeout | null>(null)
  const router = useRouter()
  const [deleting, setDeleting] = useState(false)
  const [cancelling, setCancelling] = useState(false)

  useEffect(() => {
    let cancelled = false

    const fetchAll = () => {
      Promise.all([
        api.get<Run>(`/runs/${runId}`),
        api.get<Concept[]>(`/runs/${runId}/concepts`),
        api.get<Startup[]>(`/runs/${runId}/startups`),
        api.get<ManualReviewItem[]>(`/runs/${runId}/manual_review`),
      ])
        .then(([runRes, conceptRes, startupRes, manualRes]) => {
          if (cancelled) return
          setRun(runRes.data)
          setConcepts(conceptRes.data)
          setStartups(startupRes.data)
          setManualItems(manualRes.data)
          setLoading(false)

          if (
            refreshRef.current &&
            ['completed', 'failed', 'cancelled'].includes(runRes.data.status)
          ) {
            clearInterval(refreshRef.current)
            refreshRef.current = null
          }
        })
        .catch(err => {
          if (!cancelled) {
            console.error('Error refreshing run data:', err)
            setLoading(false)
          }
        })
    }

    fetchAll()
    refreshRef.current = setInterval(fetchAll, 5000)

    return () => {
      cancelled = true
      if (refreshRef.current) {
        clearInterval(refreshRef.current)
        refreshRef.current = null
      }
    }
  }, [runId])

  if (loading) {
    return <div className="container mx-auto px-4 py-8">Loading...</div>
  }

  if (!run) {
    return <div className="container mx-auto px-4 py-8">Run not found</div>
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="container mx-auto px-4 py-8">
        <Link href="/runs" className="text-primary-600 hover:text-primary-800 mb-4 inline-block">
          ← Back to Runs
        </Link>

        <h1 className="text-3xl font-bold mb-6">Run #{run.id}</h1>

        {/* Status and Progress */}
        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <div className="flex justify-between items-center mb-4">
            <span className={`px-3 py-1 rounded-full text-sm font-semibold ${
              run.status === 'completed' ? 'bg-green-100 text-green-800' :
              run.status === 'running' ? 'bg-blue-100 text-blue-800' :
              run.status === 'failed' ? 'bg-red-100 text-red-800' :
              run.status === 'cancelled' ? 'bg-yellow-100 text-yellow-800' :
              'bg-gray-100 text-gray-800'
            }`}>
              {run.status}
            </span>
            <div className="flex items-center gap-3">
              {(run.status === 'pending' || run.status === 'running') && (
                <button
                  onClick={async () => {
                    if (!confirm('Are you sure you want to cancel this run?')) return
                    setCancelling(true)
                    try {
                      const updatedRun = await cancelRun(parseInt(runId))
                      setRun(updatedRun)
                    } catch (err) {
                      console.error('Error cancelling run:', err)
                      alert('Failed to cancel run')
                    } finally {
                      setCancelling(false)
                    }
                  }}
                  disabled={cancelling}
                  className="px-4 py-2 bg-orange-500 text-white rounded hover:bg-orange-600 disabled:opacity-50"
                >
                  {cancelling ? 'Cancelling...' : 'Cancel Run'}
                </button>
              )}
              {run.status !== 'running' && (
                <button
                  onClick={async () => {
                    if (!confirm('Are you sure you want to delete this run? This action cannot be undone.')) return
                    setDeleting(true)
                    try {
                      await deleteRun(parseInt(runId))
                      router.push('/runs')
                    } catch (err: any) {
                      console.error('Error deleting run:', err)
                      alert(err.response?.data?.detail || 'Failed to delete run')
                      setDeleting(false)
                    }
                  }}
                  disabled={deleting}
                  className="px-4 py-2 bg-red-500 text-white rounded hover:bg-red-600 disabled:opacity-50"
                >
                  {deleting ? 'Deleting...' : 'Delete Run'}
                </button>
              )}
              <a
                href={`${process.env.NEXT_PUBLIC_API_URL}/api/v1/runs/${runId}/export/csv`}
                className="text-primary-600 hover:text-primary-800 text-sm"
              >
                Export CSV
              </a>
            </div>
          </div>

          <div className="mb-6">
            <div className="flex justify-between text-xs text-gray-500 mb-1">
              <span>Stage: {run.current_stage}</span>
              <span>{run.progress_percent}%</span>
            </div>
            <div className="h-2 bg-gray-200 rounded-full">
              <div
                className="h-2 bg-primary-500 rounded-full transition-all"
                style={{ width: `${Math.min(run.progress_percent, 100)}%` }}
              />
            </div>
            <div className="text-xs text-gray-500 mt-2 flex gap-4">
              <span>Started: {run.started_at ? new Date(run.started_at).toLocaleString() : '—'}</span>
              <span>Updated: {new Date(run.updated_at).toLocaleString()}</span>
            </div>
          </div>

          <div className="grid md:grid-cols-4 gap-4">
            <div>
              <p className="text-sm text-gray-600">Queries Generated</p>
              <p className="text-2xl font-bold">{run.queries_generated}</p>
            </div>
            <div>
              <p className="text-sm text-gray-600">Pages Fetched</p>
              <p className="text-2xl font-bold">{run.pages_fetched}</p>
            </div>
            <div>
              <p className="text-sm text-gray-600">Startups Extracted</p>
              <p className="text-2xl font-bold">{run.startups_extracted}</p>
            </div>
            <div>
              <p className="text-sm text-gray-600">Concepts Formed</p>
              <p className="text-2xl font-bold">{run.clusters_formed}</p>
            </div>
          </div>

          <div className="mt-6">
            <h3 className="text-sm font-semibold text-gray-600 mb-2">Stage timeline</h3>
            <div className="grid md:grid-cols-2 gap-2 text-xs text-gray-600">
              {['search','fetch','extract','graph_expansion','link','signals','momentum','replicability','cluster','export'].map(stage => {
                const timings = run.stage_timings[stage] || {}
                const label = stage.split('_').join(' ')
                return (
                  <div key={stage} className="flex justify-between border border-gray-100 rounded px-3 py-2 bg-gray-50">
                    <span className="font-medium capitalize">{label}</span>
                    <span>
                      {timings.completed_at
                        ? new Date(timings.completed_at).toLocaleTimeString()
                        : timings.started_at
                        ? 'running'
                        : 'pending'}
                    </span>
                  </div>
                )
              })}
            </div>
          </div>
        </div>

        {/* Tabs */}
        <div className="bg-white rounded-lg shadow-md mb-6">
          <div className="border-b border-gray-200">
            <nav className="flex -mb-px">
              <button
                onClick={() => setActiveTab('overview')}
                className={`px-6 py-3 text-sm font-medium ${
                  activeTab === 'overview'
                    ? 'border-b-2 border-primary-500 text-primary-600'
                    : 'text-gray-500 hover:text-gray-700'
                }`}
              >
                Overview
              </button>
              <button
                onClick={() => setActiveTab('concepts')}
                className={`px-6 py-3 text-sm font-medium ${
                  activeTab === 'concepts'
                    ? 'border-b-2 border-primary-500 text-primary-600'
                    : 'text-gray-500 hover:text-gray-700'
                }`}
              >
                Concepts ({concepts.length})
              </button>
              <button
                onClick={() => setActiveTab('startups')}
                className={`px-6 py-3 text-sm font-medium ${
                  activeTab === 'startups'
                    ? 'border-b-2 border-primary-500 text-primary-600'
                    : 'text-gray-500 hover:text-gray-700'
                }`}
              >
                Startups ({startups.length})
              </button>
              <button
                onClick={() => setActiveTab('manual')}
                className={`px-6 py-3 text-sm font-medium ${
                  activeTab === 'manual'
                    ? 'border-b-2 border-primary-500 text-primary-600'
                    : 'text-gray-500 hover:text-gray-700'
                }`}
              >
                Manual Review ({manualItems.length})
              </button>
            </nav>
          </div>

          <div className="p-6">
            {activeTab === 'overview' && (
              <div>
                <h2 className="text-xl font-semibold mb-4">Run Details</h2>
                <dl className="grid md:grid-cols-2 gap-4">
                  <div>
                    <dt className="text-sm font-medium text-gray-500">Seed Topics</dt>
                    <dd className="mt-1 text-sm text-gray-900">
                      {run.seed_topics.length ? run.seed_topics.join(', ') : 'Auto-generated'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-sm font-medium text-gray-500">Languages</dt>
                    <dd className="mt-1 text-sm text-gray-900">
                      Core: {run.languages_core.join(', ') || 'n/a'} <br />
                      Explore: {run.languages_explore.join(', ')}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-sm font-medium text-gray-500">Max Pages per Query</dt>
                    <dd className="mt-1 text-sm text-gray-900">{run.max_pages_per_query}</dd>
                  </div>
                  <div>
                    <dt className="text-sm font-medium text-gray-500">Strict Robots Mode</dt>
                    <dd className="mt-1 text-sm text-gray-900">{run.strict_robots ? 'Yes' : 'No'}</dd>
                  </div>
                  <div>
                    <dt className="text-sm font-medium text-gray-500">Continuous Mode</dt>
                    <dd className="mt-1 text-sm text-gray-900">
                      {run.continuous_auto ? 'Enabled' : 'Manual'}
                    </dd>
                  </div>
                  {run.auto_seed_snapshot && (
                    <div>
                      <dt className="text-sm font-medium text-gray-500">Auto Topics Snapshot</dt>
                      <dd className="mt-1 text-sm text-gray-900">
                        {run.auto_seed_snapshot.slice(0, 5).join(', ')}
                        {run.auto_seed_snapshot.length > 5 && '…'}
                      </dd>
                    </div>
                  )}
                </dl>
              </div>
            )}

            {activeTab === 'concepts' && (
              <div>
                <h2 className="text-xl font-semibold mb-4">Concepts</h2>
                <div className="space-y-4">
                  {concepts.map(concept => (
                    <div key={concept.id} className="border border-gray-200 rounded-lg p-4">
                      <div className="flex justify-between items-start mb-2">
                        <h3 className="text-lg font-semibold">{concept.concept_name}</h3>
                        <div className="text-sm text-gray-500 text-right">
                          <p>Momentum: {(concept.momentum_score * 100).toFixed(0)}%</p>
                          <p>Replicability: {(concept.replicability_score * 100).toFixed(0)}%</p>
                        </div>
                      </div>
                      <p className="text-sm text-gray-600 mb-2">{concept.description}</p>
                      <div className="flex flex-wrap gap-2 text-xs">
                        {concept.domain && (
                          <span className="px-2 py-1 bg-blue-100 text-blue-800 rounded">
                            {concept.domain}
                          </span>
                        )}
                        {concept.business_model && (
                          <span className="px-2 py-1 bg-teal-100 text-teal-800 rounded">
                            {concept.business_model}
                          </span>
                        )}
                        <span className="px-2 py-1 bg-green-100 text-green-800 rounded">
                          {concept.startup_count} startups
                        </span>
                        {concept.competition_difficulty && (
                          <span className="px-2 py-1 bg-yellow-100 text-yellow-800 rounded">
                            {concept.competition_difficulty} competition
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeTab === 'startups' && (
              <div>
                <h2 className="text-xl font-semibold mb-4">Startups</h2>
                <div className="space-y-4">
                  {startups.map(startup => (
                    <div key={startup.id} className="border border-gray-200 rounded-lg p-4">
                      <div className="flex justify-between items-start">
                        <div>
                          <h3 className="text-lg font-semibold">{startup.startup_name}</h3>
                          {startup.canonical_name && (
                            <p className="text-xs text-gray-500">Canonical: {startup.canonical_name}</p>
                          )}
                        </div>
                        <div className="text-right text-xs text-gray-600">
                          {startup.momentum_score !== null && (
                            <p>Momentum: {((startup.momentum_score ?? 0) * 100).toFixed(0)}%</p>
                          )}
                          {startup.replicability_score !== null && (
                            <p>Replicable: {((startup.replicability_score ?? 0) * 100).toFixed(0)}%</p>
                          )}
                          {startup.can_build_under_100k !== null && (
                            <p>
                              Under 100k: {startup.can_build_under_100k ? 'Yes' : 'No'}
                            </p>
                          )}
                        </div>
                      </div>
                      <p className="text-sm text-gray-600 mb-2">{startup.short_description}</p>
                      <div className="flex flex-wrap gap-2 text-xs">
                        {startup.sector && (
                          <span className="px-2 py-1 bg-blue-100 text-blue-800 rounded">
                            {startup.sector}
                          </span>
                        )}
                        {startup.price_or_business_model && (
                          <span className="px-2 py-1 bg-teal-100 text-teal-800 rounded">
                            {startup.price_or_business_model}
                          </span>
                        )}
                        {startup.geo && (
                          <span className="px-2 py-1 bg-gray-100 text-gray-800 rounded">
                            {startup.geo}
                          </span>
                        )}
                        <span className="px-2 py-1 bg-purple-100 text-purple-800 rounded">
                          Confidence: {(startup.confidence_score * 100).toFixed(0)}%
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeTab === 'manual' && (
              <div>
                <h2 className="text-xl font-semibold mb-4">Manual Review Queue</h2>
                {manualItems.length === 0 ? (
                  <p className="text-sm text-gray-500">No manual review items.</p>
                ) : (
                  <div className="space-y-4">
                    {manualItems.map(item => (
                      <div key={item.id} className="border border-gray-200 rounded-lg p-4">
                        <div className="flex justify-between items-start mb-2">
                          <div>
                            <p className="text-sm font-medium text-gray-900">{item.url}</p>
                            <p className="text-xs text-gray-500">{item.reason}</p>
                          </div>
                          <span
                            className={`px-2 py-1 text-xs font-semibold rounded-full ${
                              item.status === 'pending'
                                ? 'bg-yellow-100 text-yellow-800'
                                : 'bg-green-100 text-green-800'
                            }`}
                          >
                            {item.status}
                          </span>
                        </div>
                        {item.notes && (
                          <p className="text-sm text-gray-600">{item.notes}</p>
                        )}
                        <p className="text-xs text-gray-400 mt-2">
                          Added: {item.created_at ? new Date(item.created_at).toLocaleString() : '—'}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

