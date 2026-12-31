"""Original dashboard fixture adapted to the provider object shape (not real data)."""
from datetime import datetime,timedelta,timezone
import json

from app.live.dashboard_fixture import dashboard_source
from app.live.staging.transport import Packet


async def demo_packets(source):
    last_laps={}
    async for raw in source.events():
        row=raw.payload|{"meeting_key":source.manifest.session.meeting_key}
        receipt=datetime.now(timezone.utc)
        if raw.topic in ("car_data","location"):
            yield Packet("v1/"+raw.topic,json.dumps(row).encode(),receipt)
        elif raw.topic=="timing":
            scope={k:row[k] for k in ("meeting_key","session_key","driver_number")}
            if row["position"] is not None:
                yield Packet("v1/position",json.dumps(scope|{"date":row["date"],"position":row["position"]}).encode(),receipt)
            driver=row["driver_number"]
            count=row["completed_laps"]
            if count>last_laps.get(driver,0):
                last_laps[driver]=count
                start=datetime.fromisoformat(row["date"])-timedelta(milliseconds=row["last_lap_ms"])
                lap=scope|{"lap_number":count,"date_start":start.isoformat(),
                           "lap_duration":row["last_lap_ms"]/1000,"is_pit_out_lap":False}
                lap.update({f"duration_sector_{i}":row[f"sector_{i}_ms"]/1000 for i in (1,2,3)})
                yield Packet("v1/laps",json.dumps(lap).encode(),receipt)
