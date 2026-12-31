const status = document.querySelector("#live-availability");
const button = document.querySelector("#check-availability");
async function check() {
  button.disabled = true;
  status.textContent = "Checking stream availability…";
  try {
    const response = await fetch("/api/v1/live/health", { cache: "no-store" });
    if (response.status === 404) {
      status.textContent = "Live replay is disabled on this deployment. Historical telemetry is available.";
      return;
    }
    if (!response.ok) throw new Error("Unavailable");
    const health = await response.json();
    if (health.mode !== "fixture") throw new Error("Unexpected source");
    status.textContent = "Synthetic replay is available. No real race feed is connected.";
  } catch {
    status.textContent = "Could not check stream availability. Try again.";
  } finally {
    button.disabled = false;
  }
}
button.addEventListener("click", check);
check();
