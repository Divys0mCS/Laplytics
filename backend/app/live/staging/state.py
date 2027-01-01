"""Bounded local staging analytics. Source observations are not interpolated."""
from collections import deque
from dataclasses import asdict, dataclass, replace
from datetime import datetime,timezone
from statistics import mean

from app.live.access import SourceMode
from app.live.contracts import LiveObservation
from app.live.staging.config import StageConfig
from app.live.staging.lifecycle import StageReport
from app.live.staging.operational import current, operational_status
from app.live.staging.normalize import LapReport,PositionReport,NormalizedFrame,normalize_packet


@dataclass(frozen=True)
class ConsumeResult:
    """Transient normalized observation and its disposition; callers may aggregate."""
    disposition: str
    observation: LiveObservation | PositionReport | LapReport


class StageState:
    def __init__(self,config: StageConfig, *, trace_limit=240,lap_limit=128,ingestion_diagnostics=None):
        if not 1<=trace_limit<=500 or not 1<=lap_limit<=200:
            raise ValueError("Invalid state limits")
        self.config=config
        self.ingestion_diagnostics=ingestion_diagnostics
        self.report=StageReport()
        self.trace_limit,self.lap_limit=trace_limit,lap_limit
        self.accepted=self.duplicates=self.conflicts=self.stale=0
        self.clear_current()

    def clear_current(self):
        self.latest={}
        self.positions={}
        self.laps={}
        self.traces={}
        self.last_receipt=None
        self.replay_cursor=None

    def consume(self,packet) -> ConsumeResult:
        if isinstance(packet, NormalizedFrame):
            if packet.manifest!=self.config.manifest or packet.value is None:
                raise ValueError("Rejected normalized frame")
            value=packet.value
        else:
            if self.config.mode == SourceMode.REPLAY and packet.topic == "v1/laps":
                raise ValueError("Historical lap-report availability cannot be reconstructed")
            value=normalize_packet(packet,self.config.manifest)
        if self.config.mode == SourceMode.REPLAY and isinstance(value,LapReport):
            raise ValueError("Historical lap-report availability cannot be reconstructed")
        if self.config.mode == SourceMode.REPLAY:
            self.replay_cursor = max(self.replay_cursor or value.observed_at, value.observed_at)
        original = value
        self.last_receipt=value.received_at
        if isinstance(value,LiveObservation):
            key=(value.driver_number,value.channels.kind)
            prior=self.latest.get(key)
            if prior and value.observed_at<=prior.observed_at:
                if value.observed_at<prior.observed_at:
                    self.stale+=1
                    return ConsumeResult("stale", original)
                elif prior.channels==value.channels:
                    self.duplicates+=1
                    return ConsumeResult("duplicate", original)
                else:
                    self.conflicts+=1
                    return ConsumeResult("conflict", original)
            self.latest[key]=value
            if value.channels.kind=="car_data":
                self.traces.setdefault(value.driver_number,deque(maxlen=self.trace_limit)).append(value)
        elif isinstance(value,PositionReport):
            prior=self.positions.get(value.driver)
            if prior and value.observed_at<=prior.observed_at:
                if value.observed_at<prior.observed_at:
                    self.stale+=1
                    return ConsumeResult("stale", original)
                elif prior.position==value.position:
                    self.duplicates+=1
                    return ConsumeResult("duplicate", original)
                else:
                    self.conflicts+=1
                    return ConsumeResult("conflict", original)
            self.positions[value.driver]=value
        else:
            assert isinstance(value,LapReport)
            reports=self.laps.setdefault(value.driver,{})
            prior=reports.get(value.lap)
            if prior:
                fields=("approximate_start","duration_ms","sector_1_ms","sector_2_ms","sector_3_ms","pit_out")
                if any(getattr(prior,k) is not None and getattr(value,k) is not None
                       and getattr(prior,k)!=getattr(value,k) for k in fields):
                    self.conflicts+=1
                    return ConsumeResult("conflict", original)
                merged=replace(prior,**{k:getattr(value,k) if getattr(prior,k) is None else getattr(prior,k) for k in fields})
                if merged==prior:
                    self.duplicates+=1
                    return ConsumeResult("duplicate", original)
                value=replace(merged,received_at=value.received_at)
            elif len(reports)>=self.lap_limit:
                if value.lap<min(reports):
                    self.stale+=1
                    return ConsumeResult("stale", original)
                del reports[min(reports)]
            reports[value.lap]=value
        self.accepted+=1
        return ConsumeResult("accepted", original)

    def diagnostics(self, *, now=None):
        now = now or datetime.now(timezone.utc)
        result = self.report.diagnostics() | {
            "operational": operational_status(self, now=now),
            "accepted": self.accepted, "duplicates": self.duplicates,
            "conflicts": self.conflicts, "stale": self.stale,
            "last_receipt_age_ms": max(0, round((now - self.last_receipt).total_seconds() * 1000))
                if self.last_receipt else None,
        }
        if self.ingestion_diagnostics is not None:
            result["ingestion"]=self.ingestion_diagnostics()
        return result

    def snapshot(self,driver: int,reference: int | None=None, *, now=None):
        manifest=self.config.manifest
        if driver not in manifest.driver_numbers or reference is not None and reference not in manifest.driver_numbers:
            raise ValueError("Unknown selected driver")
        now=now or datetime.now(timezone.utc)
        def fresh(obs):
            return current(obs, self.config.mode, now, replay_cursor=self.replay_cursor)
        def dump(obs):
            return obs.model_dump(mode="json") if obs else None
        rows=[]
        for entry in manifest.drivers:
            number=entry.driver_number
            recent=self.laps.get(number,{})
            completed=max((r for r in recent.values() if r.duration_ms is not None),key=lambda r:r.lap,default=None)
            pos=self.positions.get(number)
            car=self.latest.get((number,"car_data"))
            loc=self.latest.get((number,"location"))
            rows.append({"driver":entry.model_dump(mode="json"),"position":pos.position if fresh(pos) else None,
                         "last_reported_lap":asdict(completed) if completed else None,
                         "car":dump(car) if fresh(car) else None,
                         "location":dump(loc) if fresh(loc) else None})
        samples=list(self.traces.get(driver,()))
        latest=self.latest.get((driver,"car_data"))
        ref=self.latest.get((reference,"car_data"))
        end=latest.observed_at if latest else None
        window=[r for r in samples if end and 0<=(end-r.observed_at).total_seconds()<=15]
        speed=[r.channels.speed_kph for r in window if r.channels.speed_kph is not None]
        throttle=[r.channels.throttle_pct for r in window if r.channels.throttle_pct is not None]
        brake=[r.channels.brake_active for r in window if r.channels.brake_active is not None]
        delta=None
        if (reference!=driver and fresh(latest) and fresh(ref)
            and abs((latest.observed_at-ref.observed_at).total_seconds())<=.5
            and latest.channels.speed_kph is not None and ref.channels.speed_kph is not None):
            delta=latest.channels.speed_kph-ref.channels.speed_kph
        return {"mode":self.config.mode.value,"manifest":manifest.model_dump(mode="json"),
                "status":self.report.status,"selected_driver":driver,"reference_driver":reference,
                "drivers":rows,"trace":[dump(r) for r in samples],
                "analytics":{"samples":len(window),"mean_speed":mean(speed) if speed else None,
                             "peak_speed":max(speed,default=None),"mean_throttle":mean(throttle) if throttle else None,
                             "brake_sample_percent":100*sum(brake)/len(brake) if brake else None,
                             "aligned_speed_delta":delta,"current":fresh(latest)},
                "diagnostics":self.diagnostics(now=now)}
