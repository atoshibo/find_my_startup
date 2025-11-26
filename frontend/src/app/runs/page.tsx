'use client'

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { api, Run, cancelRun, deleteRun } from '@/lib/api'

export default function RunsPage() {
  const [runs, setRuns] = useState<Run[]>([])
  const [loading, setLoading] = useState(true)
  const intervalRef = useRef<NodeJS.Timeout | null>(null)

  useEffect(() => {
    let cancelled = false

    const fetchRuns = () => {
      api
        .get('/runs')
        .then(res => {
          if (!cancelled) {
            setRuns(res.data)
            setLoading(false)
          }
        })
        .catch(err => {
          console.error('Error fetching runs:', err)
          if (!cancelled) {
            setLoading(false)
          }
        })
    }

    fetchRuns()
    intervalRef.current = setInterval(fetchRuns, 5000)

    return () => {
      cancelled = true
      if (intervalRef.current) {
        clearInterval(intervalRef.current)
      }
    }
  }, [])

  const router = useRouter()
  const [deleting, setDeleting] = useState<number | null>(null)
  const [cancelling, setCancelling] = useState<number | null>(null)

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'completed':
        return 'bg-green-100 text-green-800'
      case 'running':
        return 'bg-blue-100 text-blue-800'
      case 'failed':
        return 'bg-red-100 text-red-800'
      case 'cancelled':
        return 'bg-yellow-100 text-yellow-800'
      default:
        return 'bg-gray-100 text-gray-800'
    }
  }

  const handleCancel = async (runId: number) => {
    if (!confirm('Are you sure you want to cancel this run?')) return
    setCancelling(runId)
    try {
      await cancelRun(runId)
      // Refresh the runs list
      const res = await api.get('/runs')
      setRuns(res.data)
    } catch (err) {
      console.error('Error cancelling run:', err)
      alert('Failed to cancel run')
    } finally {
      setCancelling(null)
    }
  }

  const handleDelete = async (runId: number) => {
    if (!confirm('Are you sure you want to delete this run? This action cannot be undone.')) return
    setDeleting(runId)
    try {
      await deleteRun(runId)
      // Remove from list
      setRuns(runs.filter(r => r.id !== runId))
    } catch (err: any) {
      console.error('Error deleting run:', err)
      alert(err.response?.data?.detail || 'Failed to delete run')
    } finally {
      setDeleting(null)
    }
  }

  if (loading) {
    return <div className="container mx-auto px-4 py-8">Loading...</div>
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="container mx-auto px-4 py-8">
        <div className="flex justify-between items-center mb-6">
          <h1 className="text-3xl font-bold">Discovery Runs</h1>
          <Link
            href="/runs/new"
            className="bg-primary-600 text-white px-6 py-2 rounded-lg hover:bg-primary-700"
          >
            New Run
          </Link>
        </div>

        <div className="bg-white rounded-lg shadow overflow-hidden">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">ID</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Topics</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Mode</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Progress</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Created</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {runs.map(run => (
                <tr key={run.id}>
                  <td className="px-6 py-4 whitespace-nowrap text-sm font-medium">{run.id}</td>
                  <td className="px-6 py-4 text-sm text-gray-900">
                    {run.seed_topics.length
                      ? `${run.seed_topics.slice(0, 2).join(', ')}${
                          run.seed_topics.length > 2 ? '…' : ''
                        }`
                      : 'Auto-generated'}
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-500">
                    {run.continuous_auto ? 'Continuous' : 'Manual'}
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className={`px-2 py-1 text-xs font-semibold rounded-full ${getStatusColor(run.status)}`}>
                      {run.status}
                    </span>
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-500">
                    <div className="w-48 space-y-1">
                      <div className="flex justify-between text-xs text-gray-500">
                        <span>{run.current_stage}</span>
                        <span>{run.progress_percent}%</span>
                      </div>
                      <div className="h-2 bg-gray-200 rounded-full">
                        <div
                          className="h-2 bg-primary-500 rounded-full transition-all"
                          style={{ width: `${Math.min(run.progress_percent, 100)}%` }}
                        />
                      </div>
                      <p className="text-xs text-gray-500">
                        {run.startups_extracted} startups · {run.clusters_formed} concepts
                      </p>
                    </div>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                    {new Date(run.created_at).toLocaleDateString()}
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm">
                    <div className="flex items-center gap-2">
                      <Link
                        href={`/runs/${run.id}`}
                        className="text-primary-600 hover:text-primary-800"
                      >
                        View
                      </Link>
                      {(run.status === 'pending' || run.status === 'running') && (
                        <button
                          onClick={() => handleCancel(run.id)}
                          disabled={cancelling === run.id}
                          className="text-orange-600 hover:text-orange-800 disabled:opacity-50"
                        >
                          {cancelling === run.id ? 'Cancelling...' : 'Cancel'}
                        </button>
                      )}
                      {run.status !== 'running' && (
                        <button
                          onClick={() => handleDelete(run.id)}
                          disabled={deleting === run.id}
                          className="text-red-600 hover:text-red-800 disabled:opacity-50"
                        >
                          {deleting === run.id ? 'Deleting...' : 'Delete'}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}


