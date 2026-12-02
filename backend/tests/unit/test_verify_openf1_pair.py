from types import SimpleNamespace

import pytest

from scripts.verify_openf1_pair import verify_pair


def test_downloads_both_before_writing():
    lap = SimpleNamespace(lap_id=1, lap_number=7, session_id=10, driver_id=20)
    second = SimpleNamespace(**(vars(lap) | {"lap_id": 2, "lap_number": 8}))
    events = []

    def download(client, args):
        events.append(("download", args.lap_number))
        return args.lap_id

    def store(db, payload):
        events.append(("store", payload))
        return 50

    assert verify_pair(object(), object(), [lap, second], 123, 44, download, store) == [50, 50]
    assert events == [("download", 7), ("download", 8), ("store", 1), ("store", 2)]

    events.clear()

    def unavailable(client, args):
        if args.lap_id == 2:
            raise ValueError("provider unavailable")
        return download(client, args)

    with pytest.raises(ValueError, match="provider unavailable"):
        verify_pair(object(), object(), [lap, second], 123, 44, unavailable, store)
    assert events == [("download", 7)]
