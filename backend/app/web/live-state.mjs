// Unfiltered fixture consumer. Cursor state belongs to this page and epoch.
const statuses = new Set(["idle", "running", "completed", "failed"]);
const topics = new Set(["car_data", "location", "timing"]);
const id = n => Number.isSafeInteger(n) && n > 0;
const number = n => typeof n === "number" && Number.isFinite(n);
const optional = (n, test) => n == null || test(n);
const utc = s => typeof s === "string" && /(?:Z|[+-]\d\d:\d\d)$/.test(s) && Number.isFinite(Date.parse(s));
const cursorValid = c => c && typeof c.epoch === "string" &&
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(c.epoch) &&
  Number.isSafeInteger(c.sequence) && c.sequence >= 0;
const require = (ok, message) => { if (!ok) throw new Error(message); };
const keyOf = obs => obs.driver_number + ":" + obs.channels.kind;
export const HISTORY_LIMIT = 240;

export class LiveState {
  constructor(sessionKey, historyLimit = HISTORY_LIMIT) {
    require(id(sessionKey) && Number.isInteger(historyLimit) && historyLimit > 0 && historyLimit <= HISTORY_LIMIT, "Invalid state configuration");
    this.sessionKey = sessionKey;
    this.historyLimit = historyLimit;
    this.reset();
  }
  reset() {
    this.cursor = null;
    this.source = null;
    this.manifest = null;
    this.status = "idle";
    this.latest = new Map();
    this.history = new Map();
    this.resumeHead = null;
    this.lastObserved = null;
  }
  validateEnvelope(frame) {
    require(frame && frame.version === 1 && frame.mode === "fixture" &&
      frame.session_key === this.sessionKey && typeof frame.source === "string" &&
      frame.source.startsWith("fixture:") && frame.source.length <= 256 && cursorValid(frame.cursor), "Invalid stream envelope");
  }
  validateObservation(frame, manifest, epoch, source, ceiling) {
    this.validateEnvelope(frame);
    const o = frame.observation, c = o?.channels;
    require(frame.type === "observation" && frame.source === source && frame.cursor.epoch === epoch &&
      frame.cursor.sequence > 0 && frame.cursor.sequence <= ceiling && o?.schema_version === 1 &&
      o.source === source && o.session_key === this.sessionKey && manifest.drivers.some(d => d.driver_number === o.driver_number) &&
      utc(o.observed_at) && utc(o.received_at) && c && topics.has(c.kind), "Invalid observation");
    if (c.kind === "car_data") {
      const nonnegative = n => number(n) && n >= 0;
      require(optional(c.speed_kph, nonnegative) && optional(c.throttle_pct, n => nonnegative(n) && n <= 100) &&
        optional(c.brake_active, n => typeof n === "boolean") &&
        ["gear", "rpm", "drs"].every(k => optional(c[k], n => Number.isSafeInteger(n) && n >= 0)) &&
        ["speed_kph", "throttle_pct", "brake_active", "gear", "rpm", "drs"].some(k => c[k] != null), "Invalid car channels");
    } else if (c.kind === "timing") {
      require(id(c.lap_number) && Number.isSafeInteger(c.completed_laps) && c.completed_laps >= 0 &&
        c.lap_number === c.completed_laps+1 && optional(c.position,id) &&
        ["last_lap_ms","best_lap_ms","sector_1_ms","sector_2_ms","sector_3_ms"].every(k=>optional(c[k],id)) &&
        optional(c.gap_to_leader_ms,n=>Number.isSafeInteger(n)&&n>=0) &&
        (c.completed_laps>0 || ["last_lap_ms","best_lap_ms","sector_1_ms","sector_2_ms","sector_3_ms"].every(k=>c[k]==null)) &&
        (c.best_lap_ms==null || c.last_lap_ms==null || c.best_lap_ms<=c.last_lap_ms), "Invalid timing report");
    } else {
      require(typeof c.frame === "string" && c.frame.length > 0 && number(c.x) && number(c.y) && optional(c.z, number), "Invalid position");
    }
    return o;
  }
  record(o) {
    const key = keyOf(o), previous = this.latest.get(key), time = Date.parse(o.observed_at);
    if (previous && time <= Date.parse(previous.observed_at)) return;
    this.latest.set(key, o);
    const series = this.history.get(key) || [];
    series.push(o);
    if (series.length > this.historyLimit) series.shift();
    this.history.set(key, series);
    this.lastObserved = Math.max(this.lastObserved ?? time, time);
  }
  apply(frame) {
    this.validateEnvelope(frame);
    const {cursor, type} = frame;
    if (type === "snapshot") {
      const manifest = frame.manifest;
      require(statuses.has(frame.status) && manifest?.session?.source === frame.source &&
        manifest.session.session_key === this.sessionKey && typeof manifest.session.name === "string" &&
        utc(manifest.session.starts_at) && utc(manifest.session.ends_at) &&
        Date.parse(manifest.session.ends_at) > Date.parse(manifest.session.starts_at) &&
        Array.isArray(manifest.drivers) && manifest.drivers.length > 0 && manifest.drivers.length <= 100 &&
        manifest.drivers.every(d => id(d.driver_number) && typeof d.name === "string" && optional(d.code, s => typeof s === "string")) &&
        new Set(manifest.drivers.map(d => d.driver_number)).size === manifest.drivers.length &&
        Array.isArray(frame.observations) && frame.observations.length <= 300, "Invalid snapshot");
      const observations = frame.observations.map(f => this.validateObservation(f, manifest, cursor.epoch, frame.source, cursor.sequence));
      require(new Set(observations.map(keyOf)).size === observations.length, "Duplicate snapshot key");
      this.reset();
      this.manifest = manifest;
      this.source = frame.source;
      this.status = frame.status;
      for (const o of observations) this.record(o);
      this.cursor = {...cursor};
      return;
    }
    require(this.cursor && frame.source === this.source && cursor.epoch === this.cursor.epoch, "Snapshot required");
    if (type === "heartbeat") return; // Never acknowledge a heartbeat.
    if (type === "resume") {
      require(frame.after === this.cursor.sequence && cursor.sequence >= frame.after && statuses.has(frame.status) && this.resumeHead === null, "Invalid resume");
      this.resumeHead = cursor.sequence;
      return;
    }
    if (type === "observation") {
      const observation = this.validateObservation(frame, this.manifest, cursor.epoch, this.source,
        this.resumeHead ?? Number.MAX_SAFE_INTEGER);
      if (cursor.sequence <= this.cursor.sequence) return;
      require(cursor.sequence === this.cursor.sequence + 1, "Stream sequence gap");
      this.record(observation);
      this.cursor = {...cursor};
      return;
    }
    if (type === "status") {
      require(statuses.has(frame.status) && cursor.sequence === this.cursor.sequence &&
        (this.resumeHead === null || cursor.sequence === this.resumeHead), "Invalid status checkpoint");
      this.status = frame.status;
      this.resumeHead = null;
      return;
    }
    throw new Error("Unsupported frame type");
  }
  get(driver, topic) { return this.latest.get(driver + ":" + topic) || null; }
  samples(driver, topic) { return this.history.get(driver + ":" + topic) || []; }
  interrupted() { this.resumeHead = null; }
}
