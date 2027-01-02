import { useEffect, useState } from "react";
import { askQuestion, getHealth, searchCorpus } from "./api/client.js";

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
      <Ask />
      <Search />
    </main>
  );
}

const I_DONT_KNOW = "I don't know, the documents I have don't cover that."; // same line as backend/app/services/ask.py

function Ask() {
  const [question, setQuestion] = useState("");
  const [reply, setReply] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setReply(null);
    try {
      setReply({ ...(await askQuestion(question)), question });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  const unknown = reply?.answer === I_DONT_KNOW;
  return (
    <section>
      <h2>Ask the Merced College documents</h2>
      <form onSubmit={onSubmit} style={{ display: "flex", gap: "0.5rem" }}>
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. is there a work from home stipend?"
          maxLength={500}
          aria-label="Your question"
          style={{ flex: 1, padding: "0.5rem", fontSize: "1rem" }}
        />
        <button type="submit" disabled={loading || !question.trim()} style={{ padding: "0.5rem 1rem", fontSize: "1rem" }}>
          {loading ? "Asking…" : "Ask"}
        </button>
      </form>

      <div aria-live="polite">
        {loading && <p>Reading the documents…</p>}
        {reply && (
          <article
            style={{
              marginTop: "1rem",
              padding: "1rem",
              borderRadius: "0.5rem",
              color: "#1f2937",
              background: unknown ? "#f3f4f6" : "#eef6f1",
              borderLeft: `4px solid ${unknown ? "#9ca3af" : "#2f855a"}`,
            }}
          >
            <p style={{ color: "#4b5563", fontSize: "0.85rem", margin: 0 }}>{reply.question}</p>
            <p style={{ fontSize: "1.15rem", margin: "0.5rem 0" }}>{reply.answer}</p>
            <p style={{ color: "#4b5563", fontSize: "0.9rem", margin: 0 }}>
              {unknown && "Try different words, or search the passages below."}
              {!unknown && (reply.source ? `Reference: ${reply.source}` : "No reference was named, so check this answer.")}
            </p>
          </article>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
    </section>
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
