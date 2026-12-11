export type Role = 'SUPER_ADMIN' | 'ADMIN' | 'DEVOPS' | 'DEVELOPER' | 'VIEWER'
export type Status = 'WORKING' | 'NOT_WORKING' | 'UNDER_MAINTENANCE' | 'PENDING_VERIFICATION'

export const STATUS_LABEL: Record<Status, string> = {
  WORKING: 'Working',
  NOT_WORKING: 'Not Working',
  UNDER_MAINTENANCE: 'Under Maintenance',
  PENDING_VERIFICATION: 'Pending Verification',
}
export const STATUSES = Object.keys(STATUS_LABEL) as Status[]

export interface User {
  id: number
  username: string
  email: string
  first_name: string
  last_name: string
  role: Role
  role_display: string
  can_access_credentials: boolean
  has_credential_access: boolean
  can_manage_websites: boolean
  can_update_status: boolean
  can_manage_users: boolean
  has_full_access: boolean
  can_add_websites: boolean
  can_add_servers: boolean
  can_manage_servers: boolean
  allowed_servers: number[]
  department: string
  is_active: boolean
  last_login: string | null
}

export interface Page<T> { count: number; next: string | null; previous: string | null; results: T[] }

export interface Website {
  id: number
  serial_number: number
  application_name: string
  website_url: string
  endpoint_url: string
  health_check_url: string
  environment: 'PRODUCTION' | 'TESTING' | 'DEVELOPMENT'
  environment_display: string
  application_type: string
  server: number | null
  server_label: string
  created_by: number | null
  created_by_username: string
  server_name: string
  server_ip: string | null
  application_port: number | null
  admin_url: string
  admin_username: string
  has_admin_password: boolean
  has_pem_key: boolean
  pem_filename: string
  current_status: Status
  status_display: string
  notes: string
  monitoring_enabled: boolean
  check_interval_minutes: number | null
  last_checked_at: string | null
  last_response_code: number | null
  last_response_time_ms: number | null
  last_error_message: string
  ssl_expiry_date: string | null
  ssl_days_remaining: number | null
}

export interface Server {
  can_edit: boolean
  id: number
  name: string
  host: string
  port: number
  username: string
  auth_type: 'PASSWORD' | 'PEM'
  pem_filename: string
  has_password: boolean
  has_pem_key: boolean
  description: string
  last_tested_at: string | null
  last_test_ok: boolean | null
  last_test_message: string
  website_count: number
}

export interface ServerOption { id: number; name: string; host: string; last_test_ok: boolean | null }

export interface HistoryItem {
  id: number
  website: number
  application_name: string
  checked_at: string
  status: Status
  http_status_code: number | null
  response_time_ms: number | null
  is_available: boolean
  error_message: string
  notes: string
  checked_by_username: string
  source_display: string
}

export interface Dashboard {
  monitor: { enabled: boolean; last_scan_at: string | null; stale: boolean }
  total: number
  by_status: Record<Status, number>
  uptime_24h_percent: number | null
  checks_24h: number
  avg_response_ms_24h: number | null
  ssl_warning_days: number
  ssl_expiring: Website[]
  failing: Website[]
  recent_activity: HistoryItem[]
  trend: ({ date: string } & Record<Status, number>)[]
  never_checked: number
}

export interface ChecklistRow {
  website: number
  serial_number: number
  application_name: string
  endpoint_url: string
  environment: string
  record: { status: Status; notes: string; checked_by_username: string; http_status_code: number | null; response_time_ms: number | null } | null
}

export interface Credential {
  id: number
  website: number | null
  application_name: string
  admin_login_url: string
  username: string
  has_password: boolean
  hosting_provider: string
  server_username: string
  database_info: string
  domain_provider: string
  notes: string
  created_by_username: string
}

export interface ActivityLog {
  id: number
  username: string
  action: string
  resource_type: string
  resource_id: string
  details: string
  ip_address: string | null
  created_at: string
}

export interface MonitoringSettings {
  auto_monitoring_enabled: boolean
  default_interval_minutes: number
  request_timeout_seconds: number
  ssl_warning_days: number
}
