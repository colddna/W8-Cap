const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export async function getHealth() {
  const res = await fetch(`${API_BASE_URL}/api/health`);
  // The health endpoint returns a JSON body for both 200 and 503.
  return res.json();
}
