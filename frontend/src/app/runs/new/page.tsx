'use client'

import { useEffect, useMemo, useState } from 'react'
import { useRouter } from 'next/navigation'
import { api, type Run } from '@/lib/api'

const RUN_INTERVAL_MINUTES = Number(process.env.NEXT_PUBLIC_RUN_INTERVAL_MINUTES || '180')
const ALL_LANGUAGES = ['en', 'fr', 'ru', 'pt', 'es', 'zh', 'de', 'it', 'uk', 'pl']

export default function NewRunPage() {
  const router = useRouter()
  const [loading, setLoading] = useState(false)
  const [recentRuns, setRecentRuns] = useState<Run[]>([])
  const [formData, setFormData] = useState({
    seed_topics: '',
    max_pages_per_query: 10,
    languages: [] as string[],
    strict_robots: true,
    continuous_auto: false,
  })

  useEffect(() => {
    api
      .get<Run[]>('/runs?limit=5')
      .then(res => setRecentRuns(res.data))
      .catch(() => setRecentRuns([]))
  }, [])

  const lastAutoRun = useMemo(() => recentRuns.find(run => run.continuous_auto), [recentRuns])

  const nextScheduledRunDisplay = useMemo(() => {
    if (!lastAutoRun) return 'Worker will schedule automatically'
    const lastDate = new Date(lastAutoRun.created_at)
    const nextDate = new Date(lastDate.getTime() + RUN_INTERVAL_MINUTES * 60 * 1000)
    return nextDate.toLocaleString()
  }, [lastAutoRun])

  const autoSeedPreview = lastAutoRun?.auto_seed_snapshot?.slice(0, 5) ?? []

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!formData.languages.length && !formData.continuous_auto) {
      alert('Sélectionne au moins une langue.')
      return
    }
    setLoading(true)

    const topics = formData.seed_topics
      .split(',')
      .map(t => t.trim())
      .filter(t => t.length > 0)

    try {
      const response = await api.post('/runs', {
        seed_topics: topics.length ? topics : undefined,
        max_pages_per_query: formData.max_pages_per_query,
        languages_core: formData.languages,
        strict_robots: formData.strict_robots,
        continuous_auto: formData.continuous_auto,
      })
      router.push(`/runs/${response.data.id}`)
    } catch (error) {
      console.error('Error creating run:', error)
      alert('Failed to create run. Please check the console.')
      setLoading(false)
    }
  }

  const toggleLanguage = (lang: string, enabled: boolean) => {
    setFormData(prev => {
      if (enabled) {
        if (prev.languages.includes(lang)) return prev
        return { ...prev, languages: [...prev.languages, lang] }
      }
      return { ...prev, languages: prev.languages.filter(code => code !== lang) }
    })
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="container mx-auto px-4 py-8 max-w-3xl">
        <h1 className="text-3xl font-bold mb-2">New Discovery Run</h1>
        <p className="text-sm text-gray-500 mb-6">
          Launch a manual investigation or flip on autonomous continuous discovery.
        </p>

        <div className="grid gap-6 md:grid-cols-2 mb-6">
          <div className="bg-white rounded-lg shadow p-4">
            <h2 className="text-lg font-semibold mb-2">Continuous Mode Status</h2>
            <p className="text-sm text-gray-600">
              Last auto topics:{' '}
              {autoSeedPreview.length ? autoSeedPreview.join(', ') : 'No automatic runs yet'}
            </p>
            <p className="text-sm text-gray-600">
              Next scheduled run: <span className="font-medium">{nextScheduledRunDisplay}</span>
            </p>
            <p className="text-xs text-gray-500 mt-2">
              Interval configured on the worker (default {RUN_INTERVAL_MINUTES} minutes).
            </p>
          </div>

          <div className="bg-white rounded-lg shadow p-4">
            <h2 className="text-lg font-semibold mb-2">Language Coverage</h2>
            <p className="text-sm text-gray-600">
              Choisis librement parmi EN / FR / RU / PT / ES / ZH / DE / IT / UK / PL. Aucune langue n’est imposée.
            </p>
            <p className="text-xs text-gray-500 mt-2">
              L’UI et les rapports restent en anglais même quand tu explores d’autres langues.
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="bg-white rounded-lg shadow-md p-6 space-y-6">
          <div>
            <label className="flex items-center">
              <input
                type="checkbox"
                checked={formData.continuous_auto}
                onChange={e => setFormData({ ...formData, continuous_auto: e.target.checked })}
                className="mr-2"
              />
              <span className="text-sm font-medium text-gray-700">Enable Continuous Mode</span>
            </label>
            <p className="mt-1 text-sm text-gray-500 ml-6">
              Automatically schedules multilingual runs with auto-generated topics.
            </p>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Seed Topics (comma-separated)
            </label>
            <input
              type="text"
              value={formData.seed_topics}
              onChange={e => setFormData({ ...formData, seed_topics: e.target.value })}
              placeholder="e.g., AI for retail ops, micro-SaaS compliance, field data collection"
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-primary-500"
              required={!formData.continuous_auto}
              disabled={formData.continuous_auto}
            />
            <p className="mt-1 text-sm text-gray-500">
              {formData.continuous_auto
                ? 'Topics will be pulled from Product Hunt, Hacker News, GitHub, and news feeds.'
                : 'Enter topics separated by commas. The system will generate multilingual queries.'}
            </p>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Max Pages per Query
            </label>
            <input
              type="number"
              min={1}
              max={50}
              value={formData.max_pages_per_query}
              onChange={e =>
                setFormData({
                  ...formData,
                  max_pages_per_query: Number.isNaN(parseInt(e.target.value, 10))
                    ? formData.max_pages_per_query
                    : parseInt(e.target.value, 10),
                })
              }
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-primary-500"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Langues à explorer
            </label>
            <div className="grid grid-cols-2 gap-2">
              {ALL_LANGUAGES.map(lang => (
                <label key={lang} className="flex items-center">
                  <input
                    type="checkbox"
                    checked={formData.languages.includes(lang)}
                    onChange={e => toggleLanguage(lang, e.target.checked)}
                    className="mr-2"
                  />
                  <span className="text-sm uppercase">{lang}</span>
                </label>
              ))}
            </div>
            <p className="mt-1 text-sm text-gray-500">
              Aucune langue n’est sélectionnée par défaut pour les runs manuels.
            </p>
          </div>

          <div>
            <label className="flex items-center">
              <input
                type="checkbox"
                checked={formData.strict_robots}
                onChange={e => setFormData({ ...formData, strict_robots: e.target.checked })}
                className="mr-2"
              />
              <span className="text-sm font-medium text-gray-700">
                Strict Robots.txt Mode (Recommended)
              </span>
            </label>
            <p className="mt-1 text-sm text-gray-500 ml-6">
              Disallowed pages are skipped and routed to safe fallback scenarios—never bypassed.
            </p>
          </div>

          <div className="flex justify-end space-x-4">
            <button
              type="button"
              onClick={() => router.back()}
              className="px-4 py-2 border border-gray-300 rounded-md text-gray-700 hover:bg-gray-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-2 bg-primary-600 text-white rounded-md hover:bg-primary-700 disabled:opacity-50"
            >
              {loading
                ? 'Creating...'
                : formData.continuous_auto
                ? 'Start Continuous Run'
                : 'Start Discovery Run'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

