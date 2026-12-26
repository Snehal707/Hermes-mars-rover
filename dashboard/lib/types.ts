export interface RoverTelemetry {
  position: { x: number; y: number; z: number };
  orientation: { roll: number; pitch: number; yaw: number };
  velocity: { linear: number; angular: number };
  hazard_detected: boolean;
  uptime_seconds: number;
  sim_connected: boolean;
  safety?: SafetyState;
}

export interface SafetyState {
  navcam_repeated: boolean;
  imu_tilt_rad: number | null;
  sensor_age_s: Partial<Record<Channel, number | null>>;
  recent_events: GateEvent[];
  ack_remaining_s: number;
  incident_id: string | null;
  acknowledged: boolean;
  current_risk: string | null;
  lidar_min_m: number | null;
  obscured_columns: number | null;
  low_scan_innovation: boolean;
  lower_min_m: number | null;
  depth_min_m: number | null;
  latched: boolean;
  operator_required: boolean;
  reason: string | null;
  ready: boolean;
  motion_active: boolean;
  storm_active: boolean;
  zero_command_published: boolean;
  stationary_observed: boolean;
  sensor_health: { navcam: boolean; lower: boolean; imu: boolean; depth: boolean; lidar: boolean; odometry: boolean };
}

export interface Session {
  id?: number;
  session_id: string;
  start_time: string;
  end_time?: string;
  distance_traveled?: number;
  photos_taken?: number;
  hazards_encountered?: number;
  skills_used?: string;
  summary?: string;
}

export interface Hazard {
  id?: number;
  x: number;
  y: number;
  hazard_type: string;
  severity: string;
  description?: string;
  discovered_at?: string;
  session_id?: string;
}

export interface Skill {
  name: string;
  description: string;
  path: string;
}

export interface CommandResponse {
  response: string;
  status: string;
}

export type Channel = keyof SafetyState["sensor_health"];

export interface GateEvent {
  sequence: number;
  event: string;
  allowed?: boolean;
  reason?: string;
  status?: string;
  age_s: number;
}
