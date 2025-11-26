import axios from 'axios'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export const api = axios.create({
  baseURL: `${API_URL}/api/v1`,
  headers: {
    'Content-Type': 'application/json',
  },
})

export interface Run {
  id: number
  created_at: string
  updated_at: string
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled'
  current_stage: string
  progress_percent: number
  stage_timings: Record<
    string,
    {
      started_at?: string
      completed_at?: string
    }
  >
  last_heartbeat_at: string | null
  started_at: string | null
  completed_at: string | null
  seed_topics: string[]
  max_pages_per_query: number
  languages: string[]
  languages_core: string[]
  languages_explore: string[]
  strict_robots: boolean
  continuous_auto: boolean
  auto_seed_snapshot: string[] | null
  auto_seed_sources: string[] | null
  queries_generated: number
  pages_fetched: number
  pages_blocked: number
  pages_parsed: number
  startups_extracted: number
  clusters_formed: number
}

export interface Concept {
  id: number
  concept_name: string
  domain: string | null
  business_model: string | null
  description: string
  market_size_proxy: number | null
  competition_difficulty: string | null
  competitor_examples: string[]
  traction_confidence: number
  replicability_score: number
  momentum_score: number
  startup_count: number
}

export interface Startup {
  id: number
  startup_name: string
  canonical_name: string | null
  concept_label: string | null
  sector: string | null
  short_description: string
  traction_signals: Record<string, any>
  funding_signals: Record<string, any>
  price_or_business_model: string | null
  geo: string | null
  source_urls: string[]
  confidence_score: number
  momentum_score: number | null
  replicability_score: number | null
  can_build_under_100k: boolean | null
}

export interface ManualReviewItem {
  id: number
  run_id: number
  search_result_id: number | null
  url: string
  reason: string
  status: 'pending' | 'resolved'
  notes?: string | null
  created_at?: string | null
}

// Helper functions for run operations
export const cancelRun = async (runId: number): Promise<Run> => {
  const response = await api.post<Run>(`/runs/${runId}/cancel`)
  return response.data
}

export const deleteRun = async (runId: number): Promise<void> => {
  await api.delete(`/runs/${runId}`)
}

