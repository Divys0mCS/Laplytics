import json
from datetime import timedelta

import pytest

from app.live.staging.normalize import normalize_packet,LapReport,PositionReport
from app.live.staging.transport import Packet
from test_staging_config import stage_manifest


def packet(topic,**fields):
    manifest=stage_manifest()
    start=manifest.session.starts_at
    row={"driver_number":11,"session_key":42,"meeting_key":7,**fields}
    return Packet(topic,json.dumps(row).encode(),start+timedelta(minutes=5))


def test_lap_receipt_is_distinct_from_approximate_start_and_nullable_sectors():
    manifest=stage_manifest()
    p=packet("v1/laps",lap_number=3,date_start=manifest.session.starts_at.isoformat(),
             lap_duration=91.123,duration_sector_1=31.321,duration_sector_2=None,is_pit_out_lap=False)
    value=normalize_packet(p,manifest)
    assert isinstance(value,LapReport) and value.duration_ms==91123 and value.sector_1_ms==31321
    assert value.sector_2_ms is None and value.received_at==p.received_at
    assert not hasattr(value,"completed_at")


def test_position_and_car_channels_are_independent():
    manifest=stage_manifest()
    date=manifest.session.starts_at.isoformat()
    car=normalize_packet(packet("v1/car_data",date=date,speed=220,brake=0,n_gear=5),manifest)
    assert car.channels.speed_kph==220 and car.channels.brake_active is False and car.channels.rpm is None
    pos=normalize_packet(packet("v1/position",date=date,position=2),manifest)
    assert isinstance(pos,PositionReport) and pos.position==2


@pytest.mark.parametrize("fields",[{"driver_number":99},{"meeting_key":8},{"session_key":True},{"lap_duration":True}])
def test_invalid_report_rejected(fields):
    manifest=stage_manifest()
    with pytest.raises(ValueError):
        normalize_packet(packet("v1/laps",lap_number=1,**fields),manifest)
