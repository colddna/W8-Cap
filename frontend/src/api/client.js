import { log } from "../lib/log.js";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export async function getHealth() {
  const url = `${API_BASE_URL}/api/health`;
  log.debug("health.request", { url });
  try {
    const res = await fetch(url);
    // The health endpoint returns a JSON body for both 200 and 503.
    const body = await res.json();
    if (res.ok) {
      log.info("health.ok", { status: res.status, database: body.database });
    } else {
      log.warn("health.degraded", { status: res.status, database: body.database });
    }
    return body;
  } catch (err) {
    log.error("health.unreachable", { url, error: err.message });
    throw err;
  }
}
