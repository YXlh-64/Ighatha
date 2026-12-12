export interface DraftLine {
  evidence: string
  label: string
  candidates: { id: string; label: string }[]
  item_id: string | null
  quantity: number | null
  condition: string | null
  batch: string
  expires_at: string | null
}
export interface DonationDraft {
  id: string
  version: number
  items: DraftLine[]
  method: string | null
  location: string | null
  availability: string | null
  missing: string[]
}
export interface Result {
  site_id?: string | null
  turn_id: string
  conversation_id: string
  type: 'answer' | 'information' | 'guidance' | 'draft' | 'unsupported' | 'unavailable' | 'clarification'
  message: string
  as_of: string | null
  count: number | null
  actions: string[]
  workflow: WorkflowDraft | null
  draft: DonationDraft | null
  cards: {
    evidence_id: string
    label: string
    value: string
    record_id: string | null
    target: string | null
    facts: { label: string; value: string | number; unit: string | null }[]
  }[]
}
export interface Capabilities {
  idle_seconds: number
  enabled: boolean
  suggestions: string[]
}
export const targets: Record<string, [string, string]> = {
  donations: ['/personal?section=donations', 'con.history'],
  offer: ['/personal?section=offer', 'con.donate'],
  enroll: ['/personal?section=enroll', 'con.volunteer'],
  tasks: ['/tasks', 'nav.tasks'],
  emergency: ['/emergency', 'space.interventions'],
  field: ['/field', 'space.fieldTasks'],
  families: ['/families', 'family.title'],
  inbox: ['/inbox', 'nav.inbox'],
  coverage: ['/coverage', 'nav.coverage'],
  warehouse: ['/warehouse', 'stock.manage'],
  transfers: ['/transfers', 'tr.title'],
  incoming: ['/contributions', 'con.incoming'],
  admin: ['/admin', 'nav.admin'],
  request: ['/request', 'nav.request'],
}
export function destination(target: string, id?: string | null, site?: string) {
  const route = targets[target]?.[0]
  if (!route) return undefined
  if (id && /^[0-9a-f-]{36}$/i.test(id)) {
    if (target === 'inbox') return '/incidents/' + id
    if (target === 'donations' || target === 'incoming')
      return route.split('?')[0] + '?record=' + id + '&section=donation-' + id
    if (['tasks', 'field', 'emergency'].includes(target)) return route + '?section=mission-' + id
  }
  if (site && ['warehouse', 'incoming', 'transfers'].includes(target))
    return route + '?site=' + encodeURIComponent(site)
  return route
}

export interface WorkflowDraft {
  org_id?: string | null
  id: string
  version: number
  kind: 'profile' | 'availability' | 'assessment' | 'report' | 'transfer'
  target: string
  evidence: string
  missing: string[]
  experience: string | null
  skill: string | null
  available: boolean | null
  available_from: string | null
  available_until: string | null
  item_id: string | null
  quantity: number | null
  received: string | null
  household_id: string | null
  mission_id: string | null
  missions: { id: string; label: string }[]
  source: string | null
  destination: string | null
}
