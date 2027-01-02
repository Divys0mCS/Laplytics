import { driverTag } from "./trace-tools.mjs";

export function setupHistoryPicker(showPair) {
  const byId = id => document.getElementById("history-" + id);
  const session = byId("session");
  const status = byId("status");
  const compare = byId("compare");
  const sides = ["first", "second"].map(side => ({
    driver: byId(side + "-driver"), lap: byId(side + "-lap"), laps: [],
  }));
  let sessions = [];
  let drivers = [];
  let generation = 0;
  let comparing = false;

  async function get(path) {
    const response = await fetch("/api/v1/historical/" + path);
    if (!response.ok) {
      const error = await response.json();
      throw new Error(typeof error.detail === "string" ? error.detail : "Could not load OpenF1 data.");
    }
    return response.json();
  }

  function fill(select, entries, key, label, prompt) {
    select.replaceChildren(new Option(prompt, ""),
      ...entries.map(entry => new Option(label(entry), entry[key])));
    select.disabled = entries.length === 0;
  }

  function updateButton() {
    compare.disabled = comparing || sides.some(side => !side.lap.value)
      || (sides[0].driver.value === sides[1].driver.value && sides[0].lap.value === sides[1].lap.value);
  }

  function updateLabels(side, driver) {
    const tag = driver ? driverTag({...driver, driver: driver.full_name}) : "";
    side.driver.parentElement.firstChild.textContent = tag ? tag + " · Driver and team" : side.driverLabel;
    side.lap.parentElement.firstChild.textContent = tag ? tag + " · Lap" : side.lapLabel;
  }

  for (const side of sides) {
    side.driverLabel = side.driver.parentElement.firstChild.textContent;
    side.lapLabel = side.lap.parentElement.firstChild.textContent;
  }

  function clearDrivers() {
    for (const side of sides) {
      updateLabels(side);
      fill(side.driver, [], "", null, "Choose a driver");
      fill(side.lap, [], "", null, "Choose a lap");
    }
    updateButton();
  }

  document.querySelector("#historical-form").addEventListener("submit", async event => {
    event.preventDefault();
    const version = ++generation;
    fill(session, [], "", null, "Choose a session");
    clearDrivers();
    status.textContent = "Loading sessions…";
    try {
      sessions = await get("sessions?year=" + encodeURIComponent(byId("year").value));
      if (version !== generation) return;
      fill(session, sessions, "session_key", item =>
        item.circuit_short_name + " · " + item.session_name + " · " + item.date_start.slice(0, 10),
      "Choose a session");
      status.textContent = sessions.length ? "" : "No completed sessions found.";
    } catch (error) {
      if (version === generation) status.textContent = error.message;
    }
  });

  session.addEventListener("change", async () => {
    const version = ++generation;
    clearDrivers();
    status.textContent = "";
    if (!session.value) return;
    status.textContent = "Loading drivers…";
    try {
      drivers = await get("sessions/" + session.value + "/drivers");
      if (version !== generation) return;
      for (const side of sides) {
        fill(side.driver, drivers, "driver_number",
          item => (item.team_name || "Unknown team") + " · " + (item.full_name || "Driver") + " · " + driverTag({...item, driver: item.full_name}),
          "Choose a driver");
      }
      status.textContent = drivers.length ? "" : "No drivers found for this session.";
    } catch (error) {
      if (version === generation) status.textContent = error.message;
    }
  });

  for (const side of sides) {
    side.driver.addEventListener("change", async () => {
      const version = generation;
      const driver = side.driver.value;
      updateLabels(side, drivers.find(item => String(item.driver_number) === driver));
      const sequence = side.sequence = (side.sequence || 0) + 1;
      fill(side.lap, [], "", null, "Choose a lap");
      updateButton();
      if (!driver) return;
      try {
        const result = await get("sessions/" + session.value + "/drivers/" + driver + "/laps");
        if (version !== generation || sequence !== side.sequence) return;
        side.laps = result;
        fill(side.lap, result, "lap_number", item =>
          "Lap " + item.lap_number + " · " + item.lap_time_seconds.toFixed(3) + " s", "Choose a lap");
        status.textContent = result.length ? "" : "No timed laps found for this driver.";
      } catch (error) {
        if (version === generation && sequence === side.sequence) status.textContent = error.message;
      }
    });
    side.lap.addEventListener("change", updateButton);
  }

  compare.addEventListener("click", async () => {
    comparing = true;
    updateButton();
    const version = generation;
    const key = session.value;
    const selected = sessions.find(item => String(item.session_key) === key);
    const picks = sides.map(side => ({
      driver: drivers.find(driver => String(driver.driver_number) === side.driver.value),
      lap: side.laps.find(lap => String(lap.lap_number) === side.lap.value),
    }));
    status.textContent = "Loading selected telemetry…";
    try {
      const pair = await Promise.all(picks.map(async ({driver, lap}) => {
        const trace = await get("sessions/" + key + "/drivers/" + driver.driver_number + "/laps/" + lap.lap_number);
        return { trace, metadata: {
          ...lap, lap_id: trace.lap_id, driver: driver.full_name || String(driver.driver_number),
          team: driver.team_name, team_colour: driver.team_colour, driver_number: driver.driver_number, name_acronym: driver.name_acronym, season: Number(selected.date_start.slice(0, 4)),
          race: selected.circuit_short_name, round_number: "openf1-" + key, session: selected.session_name,
        }};
      }));
      if (version !== generation) return;
      showPair(pair);
      status.textContent = "Comparison loaded.";
    } catch (error) {
      if (version === generation) status.textContent = error.message;
    } finally {
      comparing = false;
      updateButton();
    }
  });
}
