import { useEffect, useState } from "react";
import { getHealth } from "./api/client.js";

export default function App() {
  const [health, setHealth] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch((err) => setError(err.message));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", padding: "2rem" }}>
      <h1>Health check</h1>
      {error && <p>Frontend: ok · Backend: unreachable ({error})</p>}
      {!error && !health && <p>Checking…</p>}
      {health && (
        <ul>
          <li>Frontend: ok</li>
          <li>Backend API: {health.api}</li>
          <li>Database: {health.database}</li>
          <li>Overall: {health.status}</li>
        </ul>
      )}
    </main>
  );
}
