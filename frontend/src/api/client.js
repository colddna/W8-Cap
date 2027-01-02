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

export async function searchCorpus(query) {
  const url = `${API_BASE_URL}/api/search`;
  log.debug("search.request", { url });
  let res;
  try {
    res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    });
  } catch (err) {
    log.error("search.unreachable", { url, error: err.message });
    throw new Error("The search service could not be reached.");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    log.warn("search.failed", { status: res.status });
    // 422 = empty or too-long question (detail is a list); 503 = vector store not loaded.
    const detail = typeof body.detail === "string" ? body.detail : "Please enter a question (up to 500 characters).";
    throw new Error(detail);
  }
  log.info("search.ok", { status: res.status, results: body.results.length });
  return body.results;
}

// Returns { answer, source }. source is null when the answer is "I don't know".
export async function askQuestion(question) {
  const url = `${API_BASE_URL}/api/ask`;
  log.debug("ask.request", { url });
  let res;
  try {
    res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
  } catch (err) {
    log.error("ask.unreachable", { url, error: err.message });
    throw new Error("The answer service could not be reached.");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    log.warn("ask.failed", { status: res.status });
    throw new Error(typeof body.detail === "string" ? body.detail : "Please enter a question (up to 500 characters).");
  }
  log.info("ask.ok", { status: res.status, answered: body.source !== null });
  return body;
}
