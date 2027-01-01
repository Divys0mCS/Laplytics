"""Original generated mixed-source historical batch, no provider files."""
import csv
from tests.fixtures.processed_lap_files import fixture, write


def weekend(root, *, season=2025, event="Fictional GP", session="Race"):
    root.mkdir(parents=True,exist_ok=True)
    prefix=f"{season}-{event}-{session}"
    lap={"Driver":"AAA","DriverNumber":"11","Team":"Example","LapNumber":"1",
         "LapTimeSeconds":"90.5","Sector1Time":"30","Sector2Time":"30",
         "Sector3Time":"30.5","Time":"180.5","LapStartTime":"90",
         "Deleted":"False","IsAccurate":"True","FastF1Generated":"False"}
    weather={"Time":"60","AirTemp":"21","TrackTemp":"31","Humidity":"60",
             "Pressure":"1002","Rainfall":"False","WindDirection":"10","WindSpeed":"2"}
    for path,row in ((root/(prefix+".csv"),lap),(root/(prefix+"-weather.csv"),weather)):
        with path.open("w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(row));w.writeheader();w.writerow(row)


def mixed(root):
    weekend(root/"csv-a")
    weekend(root/"csv-b",season=2026,event="Other GP",session="Qualifying")
    fixture(root/"json-a",key=101)
    fixture(root/"json-b",key=201,year=2026)
    plan={"version":1,"weekend":[{"directory":"csv-a"},{"directory":"csv-b"}],
          "processed":[{"directory":"json-a","laps":["AAA:1"]},{"directory":"json-b","laps":["BBB:2"]}]}
    write(root/"plan.json",plan)
    return plan
