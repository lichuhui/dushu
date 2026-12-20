import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

/**
 * Step 01 harness test: the P0 traceability ledger in docs/p0-traceability.md is the
 * single source of truth for "is every P0 requirement mapped to an implementing step and
 * a piece of evidence". A requirement that silently disappears from the ledger must fail
 * the build rather than be discovered during release review.
 */

const LEDGER_PATH = fileURLToPath(new URL('../../docs/p0-traceability.md', import.meta.url))

const P0_REQUIREMENT_IDS = [
  'US-01', 'US-02', 'US-03', 'US-04', 'US-05', 'US-06', 'US-07', 'US-08', 'US-09',
  'ENV-001', 'ENV-002', 'ENV-003', 'ENV-004', 'ENV-005', 'ENV-006', 'ENV-007',
  'COL-001', 'COL-002', 'COL-003', 'COL-004', 'COL-005', 'COL-006', 'COL-007', 'COL-008',
  'KN-001', 'KN-002', 'KN-003', 'KN-004', 'KN-005', 'KN-006', 'KN-007',
  'CHAT-001', 'CHAT-002', 'CHAT-003', 'CHAT-004', 'CHAT-005', 'CHAT-006', 'CHAT-007',
  'TASK-001', 'TASK-002', 'TASK-003', 'TASK-004', 'TASK-005', 'TASK-006', 'TASK-007', 'TASK-008',
  'TASK-009',
  'REV-001', 'REV-002', 'REV-003', 'REV-004', 'REV-005', 'REV-007',
  'MEM-001', 'MEM-002', 'MEM-003', 'MEM-004', 'MEM-005', 'MEM-006', 'MEM-007',
  'SEC-001', 'SEC-002', 'SEC-003', 'SEC-004', 'SEC-005', 'SEC-006', 'SEC-007', 'SEC-008',
  'NF-PERF', 'NF-RELIABILITY', 'NF-RECOVERY', 'NF-ACCESSIBILITY',
]

/** P1/P2 items must be registered but must never read as release blocking. */
const EXCLUDED_FROM_P0 = ['US-10', 'TASK-010', 'REV-006']

const ALLOWED_STATUS = new Set(['pending', 'in-progress', 'implemented', 'verified', 'not in P0'])

type LedgerRow = {
  id: string
  priority: string
  steps: string
  evidence: string
  status: string
}

function parseLedger(): Map<string, LedgerRow> {
  const text = readFileSync(LEDGER_PATH, 'utf8')
  const rows = new Map<string, LedgerRow>()
  for (const line of text.split(/\r?\n/)) {
    if (!line.startsWith('|')) continue
    const cells = line.split('|').slice(1, -1).map((cell) => cell.trim())
    if (cells.length !== 5) continue
    const [id, priority, steps, evidence, status] = cells
    if (!/^(US-\d{2}|[A-Z]{2,4}-\d{3}|NF-[A-Z]+)$/.test(id)) continue
    rows.set(id, { id, priority, steps, evidence, status })
  }
  return rows
}

describe('P0 traceability ledger', () => {
  const rows = parseLedger()

  it('is parseable and non-trivial', () => {
    expect(rows.size).toBeGreaterThan(70)
  })

  it('maps every P0 requirement to implementing steps and evidence', () => {
    const missing = P0_REQUIREMENT_IDS.filter((id) => !rows.has(id))
    expect(missing, `P0 requirements missing from docs/p0-traceability.md: ${missing.join(', ')}`).toEqual([])

    const incomplete = P0_REQUIREMENT_IDS.filter((id) => {
      const row = rows.get(id)!
      return row.priority !== 'P0' || row.steps.trim() === '' || row.evidence.trim() === ''
    }).map((id) => rows.get(id)!)
    expect(incomplete, `P0 rows need priority P0 plus steps and evidence`).toEqual([])
  })

  it('registers P1/P2 exclusions without letting them block release', () => {
    for (const id of EXCLUDED_FROM_P0) {
      const row = rows.get(id)
      expect(row, `${id} must stay visible in the ledger`).toBeDefined()
      expect(row!.priority).not.toBe('P0')
      expect(row!.status).toBe('not in P0')
    }
  })

  it('only uses known status values', () => {
    const unknown = [...rows.values()].filter((row) => !ALLOWED_STATUS.has(row.status))
    expect(unknown, `unknown status values: ${JSON.stringify(unknown)}`).toEqual([])
  })

  it('never marks a P0 requirement as verified without an existing verification artifact', () => {
    // A `verified` row must cite at least one real file under artifacts/verification/; the
    // ledger may not claim verification that no recorded evidence backs. Verification
    // artifacts are generated outputs (git-ignored), so a clean checkout skips this gate
    // until `scripts/verify.ps1` repopulates artifacts/verification/.
    const projectRoot = fileURLToPath(new URL('../../', import.meta.url))
    const artifactsRoot = `${projectRoot}artifacts/verification`
    if (!existsSync(artifactsRoot)) return
    const unbacked = [...rows.values()]
      .filter((row) => row.priority === 'P0' && row.status === 'verified')
      .filter((row) => {
        const cited = [...row.evidence.matchAll(/`(artifacts\/verification\/[^`]+)`/g)].map((match) => match[1])
        return cited.length === 0 || cited.some((relative) => !existsSync(`${projectRoot}${relative}`))
      })
    expect(unbacked.map((row) => row.id)).toEqual([])
  })
})