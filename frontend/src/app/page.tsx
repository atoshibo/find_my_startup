'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { api } from '@/lib/api'

export default function Home() {
  const [stats, setStats] = useState<any>(null)

  useEffect(() => {
    // Fetch basic stats
    api.get('/runs').then(res => {
      const runs = res.data
      setStats({
        totalRuns: runs.length,
        completedRuns: runs.filter((r: any) => r.status === 'completed').length,
      })
    }).catch(() => {
      // API not available
    })
  }, [])

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100">
      <div className="container mx-auto px-4 py-16">
        <div className="text-center mb-12">
          <h1 className="text-5xl font-bold text-gray-900 mb-4">
            Global Startup Radar
          </h1>
          <p className="text-xl text-gray-600 max-w-2xl mx-auto">
            Automated large-scale, multilingual web discovery and structured analysis 
            of real existing startups with visible traction.
          </p>
        </div>

        <div className="grid md:grid-cols-3 gap-6 mb-12">
          <div className="bg-white rounded-lg shadow-md p-6">
            <h3 className="text-lg font-semibold mb-2">Multilingual Search</h3>
            <p className="text-gray-600">
              Automatically generates and expands search queries in EN/FR/RU and detects new languages
            </p>
          </div>
          <div className="bg-white rounded-lg shadow-md p-6">
            <h3 className="text-lg font-semibold mb-2">Ethical Scraping</h3>
            <p className="text-gray-600">
              Respects robots.txt, rate limits, and never bypasses paywalls or private pages
            </p>
          </div>
          <div className="bg-white rounded-lg shadow-md p-6">
            <h3 className="text-lg font-semibold mb-2">Structured Analysis</h3>
            <p className="text-gray-600">
              Uses LLM to extract structured startup data and clusters by concept
            </p>
          </div>
        </div>

        {stats && (
          <div className="bg-white rounded-lg shadow-md p-6 mb-8">
            <h2 className="text-2xl font-semibold mb-4">Statistics</h2>
            <div className="grid md:grid-cols-2 gap-4">
              <div>
                <p className="text-gray-600">Total Runs</p>
                <p className="text-3xl font-bold text-primary-600">{stats.totalRuns}</p>
              </div>
              <div>
                <p className="text-gray-600">Completed Runs</p>
                <p className="text-3xl font-bold text-green-600">{stats.completedRuns}</p>
              </div>
            </div>
          </div>
        )}

        <div className="text-center">
          <Link
            href="/runs/new"
            className="inline-block bg-primary-600 text-white px-8 py-3 rounded-lg font-semibold hover:bg-primary-700 transition"
          >
            Start New Discovery Run
          </Link>
          <Link
            href="/runs"
            className="inline-block ml-4 bg-gray-200 text-gray-800 px-8 py-3 rounded-lg font-semibold hover:bg-gray-300 transition"
          >
            View All Runs
          </Link>
        </div>
      </div>
    </div>
  )
}


