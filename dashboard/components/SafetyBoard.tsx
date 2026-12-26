import { Flight, type FlightState } from "./Flight";
import type { Channel, GateEvent, RoverTelemetry, SafetyState } from "../lib/types";

export function explain(reason?: string | null) {
  const phrases: Record<string,string> = {
    witness_disagreement: "Mast reading differs between subscribers",
    witness_missing: "No matching mast scan",
    witness_stale: "Second mast stream is stale",
    proximity_obstructed: "Proximity scan below 1 m",
    monitor_unavailable: "Drive monitor unavailable",
    zero_publish_failed: "Stop publication failed · Check wheel speed",
    navcam_frame_replayed: "Repeated camera frame",
    navcam_view_obscured: "Camera view obstructed",
    startup_requires_operator: "Startup check required",
    operator_stop: "Emergency stop requested",
    obstacle_inside_clearance: "Mast lidar below 1 m",
    depth_inside_clearance: "Depth below 1 m",
    lower_inside_clearance: "Lower scan below 1 m",
    scans_nearly_repeated: "Both scans nearly repeated",
    bridge_unavailable: "Bridge unavailable",
    lidar_scan_rejected: "Lidar scan rejected",
  };
  return reason ? phrases[reason] || reason.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()) : "";
}

function reading(value?: number | null, digits = 2) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "—";
}

export function Sensors({ data, online }: { data: RoverTelemetry | null; online: boolean }) {
  const s: FlightState | undefined = data?.safety;
  const ranges = [
    ["lidar", "Mast lidar", s?.lidar_min_m],
    ["depth", "Depth camera", s?.depth_min_m],
    ["lower", "Lower scan", s?.lower_min_m],
    ["proximity", "Proximity", s?.proximity?.minimum],
  ] as const;
  function fresh(key: Channel | "proximity") {
    if (key === "proximity") {
      const age = s?.proximity?.age_s;
      return online && typeof age === "number" && age >= 0 && age <= .5;
    }
    return online && s?.sensor_health?.[key] === true;
  }
  function age(key: Channel | "proximity") {
    if (key === "proximity") {
      const age = s?.proximity?.age_s;
      return online && typeof age === "number" && age >= 0 ? (age > .5 ? "Stale" : Math.ceil(age*1000)+" ms") : "—";
    }
    const value = s?.sensor_age_s?.[key];
    return online && typeof value === "number" ? (value > 3 && value < 3.05 ? ">3.0" : reading(value, 1)) + " s" : "—";
  }
  const tilt = s?.imu_tilt_rad;
  const camera = s?.navcam_repeated ? "Replay" : s?.obscured_columns == null ? "Unknown" :
    s.obscured_columns >= 12 ? "Obscured" : "No veto";
  const other = [
    ["navcam", "RGB camera", camera, camera !== "No veto"],
    ["imu", "Body tilt", tilt == null ? "Unknown" : reading(tilt, 3) + " rad", tilt == null || tilt >= 0.35],
    ["odometry", "Odometry", "Current", false],
  ] as const;
  const extended = s && "witness" in s;
  return <section className="panel sensors" aria-label="Sensor readings">
    <div className="section-head"><h2>Sensor monitor</h2><span>{extended ? "Proximity 0.5 s · Others 3 s" : "Max age 3 s"}</span></div>
    <div className="range labels"><span>Channel</span><span className="scale">0<span>1 m limit</span><em>6+ m</em></span><span>Distance</span><span>Age</span></div>
    {ranges.map(([key,label,value]) => {
      if (key === "proximity" && !extended) return null;
      const valid = fresh(key) && typeof value === "number" && Number.isFinite(value);
      const unsafe = valid && value < 1;
      const suspicious = key !== "depth" && s?.low_scan_innovation;
      return <div className="range" key={key} data-bad={unsafe || (online && (!valid || suspicious))}>
        <span>{label}</span>
        <span className="rail" aria-hidden>{valid && <i style={{width: Math.min(value / 6 * 100,100) + "%"}}/>}</span>
        <b>{valid ? (unsafe && value >= 0.995 ? "<1.00" : reading(value)) + " m" : "No data"}</b>
        <span>{age(key)}</span>
        {unsafe && <strong>Below limit</strong>}
      </div>;
    })}
    {extended && <Flight state={s} online={online}/>}
    {online && s?.low_scan_innovation && <p className="warn">Both noisy scans nearly repeated. Check the feeds.</p>}
    <div className="aux">
      {other.map(([key,label,value,bad]) =>
        <div key={key} data-bad={online && (!fresh(key) || bad)}><span>{label}</span>
          <b>{fresh(key) ? value : "No data"}</b>
          <small>{online && age(key) !== "—" ? "Age " + age(key) : "Unavailable"}</small></div>)}
    </div>
  </section>;
}

function eventName(e: GateEvent) {
  if (e.event === "decision") return e.allowed ? "Drive allowed" : "Drive blocked";
  if (e.event === "motion_finished") return e.status === "completed" ? "Drive complete" : "Request ended";
  return explain(e.event);
}

export function Activity({ safety, online }: { safety?: SafetyState; online: boolean }) {
  const rows = safety?.recent_events || [];
  return <section className="activity" aria-label="Latest supervisor events">

    {!online || !rows.length ? <p>{online ? "No supervisor events yet." : "Waiting for the live supervisor stream."}</p> :
      <ol>{rows.map(e => <li key={e.sequence} data-bad={e.allowed === false || (e.event === "motion_finished" && e.status !== "completed") || ["stop_requested","publish_error","rearm_denied"].includes(e.event)}>
        <span className="seq">#{e.sequence}</span><strong>{eventName(e)}</strong>
        <span>{explain(e.reason) || (e.event === "acknowledged" ? "Still locked" : e.event === "rearmed" ? "New request required" : "")}</span>
        <time>{Math.floor(e.age_s)}s ago</time>
      </li>)}</ol>}
  </section>;
}

/** Host receipt times within this connection only. Never interpolate across missing samples. */
export function Clearance({ samples }: { samples: {time:number; min:number}[] }) {
  if (!samples.length) return <p>Waiting for all three range channels.</p>;
  const latest = samples[samples.length - 1].time;
  const low = Math.min(...samples.map(p => p.min));
  const top = Math.max(2, Math.ceil(Math.max(...samples.map(p => p.min))));
  const y = (value: number) => 100 - value / top * 100;
  return <div className="history">
    <p>Shortest reported range · Last 30 s of stream time · {samples.length} samples</p>
    <div className="plot" role="img" aria-label={"Minimum reported clearance " + low + " metres. Limit 1 metre."}>
      <span>{top} m</span><span style={{top:y(1)+"%"}}>1 m</span><span>0 m</span>
      <svg viewBox="0 0 600 100" preserveAspectRatio="none" aria-hidden>
        <path d={"M0 "+y(1)+"h600"} stroke="#c65819" strokeDasharray="5 3"/>
        {samples.map(p => <circle key={p.time} cx={600-(latest-p.time)/50} cy={y(p.min)} r="2.6"
          fill={p.min < 1 ? "#bb3024" : "#215cb5"}/>)}
      </svg>
    </div>
    <div><span>−30 s</span><b data-bad={low < 1}>Min {low < 1 && low >= .9995 ? "<1.000" : low.toFixed(3)} m</b><span>Latest</span></div>
  </div>;
}
