import { describe, expect, it } from 'vitest'
import {
  deviceLabel,
  formatBytes,
  formatClock,
  formatDb,
  formatLength,
  formatRelative,
  formatScale,
  formatTempo,
  formatValue,
} from './format'

describe('format', () => {
  it('formats sizes', () => {
    expect(formatBytes(null)).toBe('–')
    expect(formatBytes(512)).toBe('512 B')
    expect(formatBytes(446_620)).toBe('436 KB')
    expect(formatBytes(12 * 1024 * 1024)).toBe('12 MB')
  })

  it('formats tempo', () => {
    expect(formatTempo(124)).toBe('124 BPM')
    expect(formatTempo(123.456)).toBe('123.46 BPM')
    expect(formatTempo(null)).toBe('–')
  })

  it('formats fader levels', () => {
    expect(formatDb(null)).toBe('−∞ dB')
    expect(formatDb(0)).toBe('0 dB')
    expect(formatDb(-6.02)).toBe('−6.0 dB')
    expect(formatDb(3)).toBe('+3.0 dB')
  })

  it('formats arrangement length from beats and tempo', () => {
    expect(formatLength(960, 100)).toBe('9:36')
    expect(formatLength(0, 120)).toBe('–')
    expect(formatLength(16, null)).toBe('–')
  })

  it('formats both scale formats', () => {
    expect(formatScale(9, 'Minor', null)).toBe('A Minor')
    expect(formatScale(4, null, 2)).toBe('E (scale 2)')
    expect(formatScale(0, null, null)).toBe('C')
    expect(formatScale(null, 'Major', null)).toBe('–')
  })

  it('maps native device names but leaves plugins alone', () => {
    expect(deviceLabel('Eq8', 'native')).toBe('EQ Eight')
    expect(deviceLabel('InstrumentGroupDevice', 'rack')).toBe('Instrument Rack')
    expect(deviceLabel('Eq8', 'plugin')).toBe('Eq8')
    expect(deviceLabel('SomethingNew', 'native')).toBe('SomethingNew')
  })

  it('formats relative times', () => {
    const now = new Date('2026-12-01T12:00:00Z')
    expect(formatRelative('2026-12-01T11:59:30Z', now)).toBe('just now')
    expect(formatRelative('2026-11-30T12:00:00Z', now)).toBe('yesterday')
    expect(formatRelative(null, now)).toBe('–')
  })

  it('formats measurements', () => {
    expect(formatClock(92.4)).toBe('1:32')
    expect(formatValue(null, 'LUFS')).toBe('–')
    expect(formatValue(-9.84, 'LUFS')).toBe('−9.8 LUFS')
    expect(formatValue(0.5, 'dB', 1, true)).toBe('+0.5 dB')
    expect(formatValue(-0.123, '', 2, true)).toBe('−0.12')
  })
})
