"""Check the imported Silverstone pair through the running explorer API."""

import argparse

import httpx


def check_pair(client):
    client.get("/health/ready").raise_for_status()
    matches = {20: [], 23: []}
    after = 0
    while True:
        response = client.get("/api/v1/telemetry/laps", params={"after": after, "limit": 200})
        response.raise_for_status()
        page = response.json()
        for lap in page:
            if (lap["season"], lap["round_number"], lap["session"], lap["driver"]) == (
                2024, 10, "QUALIFYING", "Max Verstappen"
            ) and lap["lap_number"] in matches:
                matches[lap["lap_number"]].append(lap)
        if len(page) < 200:
            break
        after = page[-1]["lap_id"]

    result = []
    for number, matching in matches.items():
        if len(matching) != 1:
            raise ValueError(f"Expected one qualifying record for lap {number}, found {len(matching)}")
        lap, = matching
        response = client.get(f"/api/v1/telemetry/laps/{lap['lap_id']}")
        response.raise_for_status()
        trace = response.json()
        if trace["source"] != "OpenF1 · session 9554 · car 1":
            raise ValueError(f"Lap {number} has unexpected telemetry provenance")
        samples = trace["samples"]
        if len(samples) < 2 or any(sample["elapsed_seconds"] is None for sample in samples):
            raise ValueError(f"Lap {number} lacks usable timed telemetry")
        result.append((number, lap["lap_time_seconds"], len(samples)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    try:
        with httpx.Client(base_url=args.base_url, timeout=10) as client:
            result = check_pair(client)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Silverstone check failed: {exc}\n")
    for number, seconds, count in result:
        print(f"Lap {number}: {seconds:.3f} s, {count} timed speed observations")
    print(f"Lap 23 minus Lap 20: {result[1][1] - result[0][1]:+.3f} s")


if __name__ == "__main__":
    main()
