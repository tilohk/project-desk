import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Recording, RecordingDetail as Detail, Reference } from '../api'
import { RecordingDetail } from './RecordingDetail'
import { Recordings } from './Recordings'

const take: Recording = {
  id: 1,
  started_at: '2026-12-01T14:32:10Z',
  duration_s: 212.4,
  dropped_frames: 0,
  source: 'ableton',
  file_name: 'take-2026-12-01T143210Z.wav',
  project_id: 3,
  project_name: 'Night Drive',
  version_id: 9,
  version_saved_at: '2026-12-01T14:27:10Z',
  assignment: 'auto',
  analysis_status: 'done',
  analysis_error: null,
  integrated_lufs: -9.84,
  true_peak_dbtp: 0.4,
  clipped_samples: 12,
  issue_counts: { error: 0, warning: 2, info: 1 },
}

const detail: Detail = {
  ...take,
  live_metrics: {},
  worse: [],
  accepted: [],
  measurements: {
    duration_s: 212.4,
    sample_rate: 48_000,
    integrated_lufs: -9.84,
    short_term_max_lufs: -7.1,
    loudness_range_lu: 4.2,
    sample_peak_dbfs: 0.4,
    true_peak_dbtp: 0.6,
    clipped_samples: 12,
    bands_db: { sub: -12, bass: -5, low_mid: -8, mid: -10, high_mid: -16, air: -22 },
    low_end_correlation: 0.98,
    low_end_side_to_mid_db: -30,
    correlation: 0.71,
  },
  issues: [
    {
      rule: 'clipping',
      severity: 'warning',
      message: '12 clipped samples in 2 places, first at 1:32, highest +0.4 dBFS',
      target: 'main output',
      target_id: 'main',
      value: 12,
      threshold: 0,
      unit: 'samples',
      time_ranges: [
        { start_s: 92.1, end_s: 92.2 },
        { start_s: 150, end_s: 153.5 },
      ],
      fingerprint: 'clipping:main',
    },
  ],
  genres: ['techno'],
  reference: { genres: ['techno'], count: 2, bands_db: { sub: -12, bass: -6, low_mid: -11.5, mid: -10, high_mid: -16, air: -22 } },
  rules: [{ id: 'clipping', severity: 'warning', title: 'Clipping', description: 'Samples at 0 dBFS.' }],
}

function json(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

describe('Recordings', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('lists takes with their project, numbers and issue counts, and the references', async () => {
    const references: Reference[] = [
      { id: 4, name: 'Ref A', genre: 'techno', recording_id: 2, created_at: '2026-12-01T10:00:00Z', integrated_lufs: -8, bands_db: null },
    ]
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string) => json(url.startsWith('/api/references') ? references : [take])),
    )

    render(<Recordings />)

    expect(await screen.findByText('Night Drive')).toBeTruthy()
    expect(screen.getByText('3:32')).toBeTruthy()
    expect(screen.getByText('−9.8 LUFS')).toBeTruthy()
    expect(screen.getByText('2 warnings')).toBeTruthy()
    expect(screen.getByText('1 note')).toBeTruthy()
    expect(await screen.findByText('Ref A')).toBeTruthy()
  })

  it('shows issues with time ranges and the band comparison', async () => {
    vi.stubGlobal('fetch', vi.fn(() => json(detail)))

    render(<RecordingDetail id={1} />)

    expect(await screen.findByText(/12 clipped samples in 2 places/)).toBeTruthy()
    expect(screen.getByText('At 1:32, 2:30–2:33')).toBeTruthy()
    expect(screen.getByText(/Compared with the mean of 2 references \(techno\)/)).toBeTruthy()
    expect(screen.getByText('+3.5 dB')).toBeTruthy() // low-mid against the references
    expect(screen.getByText('Use as reference')).toBeTruthy()
  })
})
