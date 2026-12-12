export type Role = "ADMIN" | "OPERATOR_1" | "OPERATOR_2" | "OPERATOR_3";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface Threshold {
  id: string;
  refrigerator: string | null;
  min_temperature: string;
  max_temperature: string;
  effective_from: string;
}

export interface Sensor {
  id: string;
  name: string;
  is_active: boolean;
  last_seen_at: string | null;
}

export interface Reading {
  temperature: string;
  humidity: string | null;
  measured_at: string;
  received_at: string;
}

export interface Refrigerator {
  id: string;
  name: string;
  location: string;
  is_active: boolean;
  created_at: string;
  sensors: Sensor[];
  threshold_policy: Threshold | null;
  latest_reading: Reading | null;
  sensor_count?: number;
  open_incident_count?: number;
}

export interface HistoryRow {
  id: string;
  sensor: string;
  temperature: string;
  humidity: string | null;
  measured_at: string;
  received_at: string;
  is_test: boolean;
  test_run_id: string | null;
}

export type IncidentKind = "TEMPERATURE_OUT_OF_RANGE" | "SENSOR_SILENT";
export type IncidentStatus = "OPEN" | "RESOLVED";

export interface Incident {
  id: string;
  refrigerator: { id: string; name: string };
  sensor: { id: string; name: string };
  kind: IncidentKind;
  status: IncidentStatus;
  is_test: boolean;
  started_at: string;
  resolved_at: string | null;
  trigger_measurement: Reading | null;
  resolution_measurement: Reading | null;
  threshold_policy: { id: string; min_temperature: string; max_temperature: string } | null;
}

export interface IncidentUser {
  id: number;
  email: string;
  full_name: string;
}

export interface Acknowledgement {
  id: string;
  user: IncidentUser;
  acknowledged_at: string;
}

export interface Comment {
  id: string;
  author: IncidentUser;
  body: string;
  created_at: string;
}

export interface NotificationEvent {
  id: string;
  recipient: IncidentUser;
  is_test: boolean;
  trigger_type: string;
  escalation_level: number;
  scheduled_for: string;
  acknowledgement_deadline: string | null;
  delivery_status: string;
  acknowledgement_status: string;
  sent_at: string | null;
  missed_at: string | null;
  acknowledgements: Acknowledgement[];
  comments: Comment[];
}

export interface TimelineEvent {
  type: string;
  occurred_at: string;
  data: Record<string, unknown>;
}

export interface Timeline {
  incident: Incident;
  events: TimelineEvent[];
}
