import { useEffect, useState } from "react";
import { getHealth, searchCorpus } from "./api/client.js";

export default function App() {
  const [health, setHealth] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch((err) => setError(err.message));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", padding: "2rem", maxWidth: "48rem" }}>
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
      <Search />
    </main>
  );
}

function Search() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setResults(null);
    try {
      setResults(await searchCorpus(query));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section>
      <h2>Search the Merced College documents</h2>
      <form onSubmit={onSubmit} style={{ display: "flex", gap: "0.5rem" }}>
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="e.g. how many days of bereavement leave do I get?"
          maxLength={500}
          aria-label="Search question"
          style={{ flex: 1, padding: "0.5rem", fontSize: "1rem" }}
        />
        <button type="submit" disabled={loading || !query.trim()} style={{ padding: "0.5rem 1rem", fontSize: "1rem" }}>
          {loading ? "Searching…" : "Search"}
        </button>
      </form>

      {error && <p role="alert">Search failed: {error}</p>}
      {results && results.length === 0 && <p>No matching passages.</p>}
      {results &&
        results.map((r, i) => (
          <article key={r.id} style={{ borderTop: "1px solid #ccc", marginTop: "1rem", paddingTop: "0.5rem" }}>
            <h3 style={{ fontSize: "1rem", margin: "0.5rem 0" }}>
              #{i + 1} {r.section}
            </h3>
            <p style={{ color: "#555", fontSize: "0.85rem", margin: 0 }}>
              {r.source} · part {r.part} of {r.parts} · meaning distance {r.distance.toFixed(3)} (lower = closer)
            </p>
            <p style={{ whiteSpace: "pre-wrap" }}>{r.text}</p>
          </article>
        ))}
    </section>
  );
}
