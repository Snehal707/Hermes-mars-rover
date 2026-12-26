import type { SafetyState } from "./types";

export function hasCurrentSensors(s?: SafetyState) {
  return Boolean(s && (["lidar", "depth", "lower", "navcam", "imu", "odometry"] as const)
    .every(key => s.sensor_health?.[key] === true));
}
