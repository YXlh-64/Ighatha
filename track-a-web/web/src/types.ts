// Response shapes from the FastAPI contract (/api/v1/openapi.json).

export type Severity = 'critical' | 'high' | 'normal'

export interface Me {
  user_id: string
  login: string
  display_name: string
  roles: string[]
  field_orgs: string[]
  volunteer_status: string | null
  coordinator_orgs: string[]
  volunteer_id: string | null
  csrf_token: string
}

export interface Area {
  id: string
  name: string
  name_ar: string
}

export interface Item {
  id: string
  code: string
  name: string
  name_ar: string
  category: string
  unit: string
}

export interface Org {
  id: string
  name: string
  status?: string
  approved: boolean
  is_default_intake?: boolean
}

export interface InboxRow {
  id: string
  public_ref: string
  source: 'WEB' | 'MESH' | 'FIELD'
  type: string
  state: string
  severity: Severity | null
  severity_reviewed: boolean
  needs_review: boolean
  needs_reconcile: boolean
  stale: boolean
  cancellation_status: string
  area: Area | null
  landmark: string | null
  location_quality: string
  summary: string
  need_count: number
  source_created_at: string | null
  arrived_at: string
  updated_at: string
  assigned: boolean
  version: number
}

export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface NeedRow {
  id: string
  kind: 'goods' | 'service' | 'other'
  original_label: string
  category: string
  item: { id: string; code: string; name: string; name_ar: string; unit: string } | null
  quantity: number | null
  unit: string | null
  evidence: string | null
  source: string
  review_status: string
  closure_reason: string | null
  delivered: number
  reserved: number
  still_needed: number | null
  open_to_allocation: number | null
  version: number
}

export interface TaskRow {
  id: string
  assignee_id: string | null
  assignee_name: string | null
  role: string
  kind: string
  skill: string
  need_id: string | null
  state: string
  reason: string | null
  outcome: string | null
  created_at: string
  updated_at: string
  version: number
}

export interface ReservationRow {
  version: number
  id: string
  need_id: string
  lot_id: string
  warehouse: string
  warehouse_id: string
  expires_at: string | null
  allocated: number
  consumed: number
  released: number
  remaining: number
  needs_release: boolean
  plan_id: string | null
}

export interface IncidentDetail {
  fix_at?: string | null
  view: 'coordinator' | 'volunteer'
  id: string
  public_ref: string
  source: string
  type: string
  state: string
  accessibility?:string|null
  original_text?: string
  reported_condition?: string | null
  reported_severity?: Severity | null
  reviewed_severity?: Severity | null
  needs_review?: boolean
  needs_reconcile?: boolean
  stale?: boolean
  review_note?: string | null
  cancellation_status: string
  area: Area | null
  landmark: string | null
  lat?: number | null
  lon?: number | null
  accuracy_m?: number | null
  location_quality?: string
  households?: number | null
  people?: number | null
  intake_org?: { id: string; name: string } | null
  grants?: { id: string; name: string }[]
  family?: { id: string; opaque_ref: string; household_size: number | null } | null
  family_history?: { id: string; public_ref: string; state: string; arrived_at: string }[]
  mesh?: { owner_fingerprint: string; request_id: string; source_revision: number } | null
  outcome?: string | null
  source_created_at?: string | null
  arrived_at?: string
  updated_at?: string
  version: number
  needs: NeedRow[]
  tasks: TaskRow[]
  reservations: ReservationRow[]
  timeline?: { at: string; action: string; actor: string | null; reason: string | null; version: number | null }[]
}

export interface VolunteerRow {
  position:{status:string; lat?:number; lon?:number; at?:string}
  id: string
  name: string
  org: string
  org_id: string
  area: { id: string; name: string } | null
  available: boolean
  capacity: number
  active_tasks: number
  skills: { skill: string; verified: boolean; qualification_ref?:string }[]
  eligible: boolean
  ineligible_reasons: string[]
  version: number
}

export interface LotRow {
  quarantined: boolean
  id: string
  item_id: string
  item: string
  expires_at: string | null
  on_hand: number
  reserved: number
  available: number
  version: number
}

export interface WarehouseRow {
  capacity_note:string|null
  operational_status:string
  address:string|null
  latitude:number|null
  longitude:number|null
  version:number
  id: string
  name: string
  org: string
  org_id: string
  area: { id: string; name: string } | null
  coverage: { area_id: string; area: string; travel_cost: number; reachable: boolean }[]
  stock: {
    item_id: string
    code: string
    name: string
    name_ar: string
    unit: string
    on_hand: number
    reserved: number
    available: number
    expiring_7d: number
    expired: number
  }[]
  lots: LotRow[]
}

export interface PlanLine {
  need_id: string
  incident_id: string
  public_ref: string
  label: string
  area: { name: string; name_ar: string } | null
  warehouse: string
  warehouse_id: string
  org: string
  unit: string
  quantity: number
}

export interface PlanSide {
  lines: PlanLine[]
  units_planned: number
  units_open: number
  needs_fully_planned: number
  needs_total: number
  uncovered: { need_id: string; public_ref: string; label: string; area: { name: string; name_ar: string } | null; demand: number; planned: number; shortage: number; reason: string }[]
  chosen?: string
}

export interface PlanView {
  plan_id: string
  version: number
  expires_at: string
  status: string
  solution_status: string
  elapsed_ms: number
  item: { id: string; code: string; name: string; name_ar: string; unit: string }
  baseline: PlanSide
  proposed: PlanSide
  excluded: { need_id: string; incident_id: string; public_ref: string; label: string; reason: string }[]
  warehouses: { id: string; name: string; org: string; supply: number }[]
}

export interface MyTask {
  id: string
  state: string
  role: string
  kind: string
  skill: string
  reason: string | null
  outcome: string | null
  version: number
  created_at: string
  incident: {
    id: string
    public_ref: string
    state: string
    severity: Severity | null
    condition:string|null
    latitude:number|null
    longitude:number|null
    accuracy:number|null
    fix_at:string|null
    landmark: string | null
    area: { name: string; name_ar: string } | null
    cancellation_status: string
  }
  needs: NeedRow[]
  reservations: ReservationRow[]
  custody: {id:string; label:string; unit:string|null; remaining:number; version:number}[]
}

export interface Analytics {
  available_volunteers: number
  registered_households: number
  reached_households: number
  verified_households: number
  unreached_households: number
  inventory: {item: string; item_ar: string; unit: string; available: number; reserved: number; expired: number; quarantined: number; expires_soon: number; in_transit: number}[]
  generated_at: string
  distinct_incidents: number
  open_incidents: number
  unassigned_urgent: number
  awaiting_review: number
  partially_met_needs: number
  confirmed_deliveries: number
  delivered_by_item: { item: string; item_ar: string; unit: string; quantity: number }[]
  outstanding: {
    item_id: string
    item: string
    item_ar: string
    unit: string
    area_id: string | null
    area: string | null
    area_ar: string | null
    still_needed: number
    reserved: number
    open_to_allocation: number
    lines: number
  }[]
  unknown_quantity_lines: number
  open_service_lines: number
  linked_households: number
  unassessed_areas: { id: string; name: string; name_ar: string; has_reports: boolean }[]
}

export interface Suggestion {
  location_text: string | null
  households: number | null
  people: number | null
  needs: { kind: 'goods' | 'service' | 'other'; category: string; label: string; quantity: number | null; unit: string | null; evidence: string }[]
  reported_received: string[]
  clarification: string | null
}

export interface PreviewResult {
  status: 'suggested' | 'manual'
  reason: string | null
  provider: string | null
  suggestion: Suggestion | null
  dropped_needs: number
  elapsed_ms: number
}
