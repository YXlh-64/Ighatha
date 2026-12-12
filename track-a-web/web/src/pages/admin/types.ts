import type { Org } from '../../types'

export type AdminSection = 'overview' | 'associations' | 'accounts' | 'memberships' | 'audit'

export interface AdminMembership {
  id: string
  org: string
  role: string
  status: string
}

export interface AdminAccount {
  id: string
  login: string
  display_name: string
  status: string
  is_admin: boolean
  memberships: AdminMembership[]
}

export interface FlattenedMembership {
  id: string
  userId: string
  userLogin: string
  userName: string
  userStatus: string
  userIsAdmin: boolean
  orgName: string
  orgId: string | null
  role: string
  status: string
}

export interface OrgProfile {
  id: string
  name: string
  legal_name?: string | null
  contact?: string | null
  area_ids: string[]
  version?: number
}

export interface AuditRow {
  at: string
  actor: string
  action: string
  object_type: string
  object_id: string | null
  version: number | null
  has_reason: boolean
}

export interface AdminOverviewData {
  households?: number
  active_cases?: number
  completed_tasks?: number
}

export function orgStatus(org: Org): 'approved' | 'pending' | 'suspended' | 'rejected' {
  if (org.approved) return 'approved'
  if (org.status === 'rejected') return 'rejected'
  if (org.status === 'suspended') return 'suspended'
  return 'pending'
}

export function flattenMemberships(accounts: AdminAccount[], orgs: Org[]): FlattenedMembership[] {
  const orgByName = new Map(orgs.map((o) => [o.name, o.id]))
  const out: FlattenedMembership[] = []
  for (const a of accounts) {
    for (const m of a.memberships) {
      out.push({
        id: m.id,
        userId: a.id,
        userLogin: a.login,
        userName: a.display_name,
        userStatus: a.status,
        userIsAdmin: a.is_admin,
        orgName: m.org ?? '',
        orgId: orgByName.get(m.org) ?? null,
        role: m.role,
        status: m.status,
      })
    }
  }
  const order: Record<string, number> = { pending: 0, approved: 1, revoked: 2 }
  return out.sort((a, b) => (order[a.status] ?? 3) - (order[b.status] ?? 3) || a.userName.localeCompare(b.userName))
}

export function auditCategory(action: string): 'organization' | 'account' | 'membership' | 'other' {
  if (action.startsWith('organization.')) return 'organization'
  if (action.startsWith('account.') || action.startsWith('user.') || action.startsWith('auth.')) return 'account'
  if (action.startsWith('membership.')) return 'membership'
  return 'other'
}
