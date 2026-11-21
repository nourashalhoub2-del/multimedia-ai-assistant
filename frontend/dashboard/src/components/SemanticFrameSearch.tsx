import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, type ApiErrorKind, type SemanticFrameMatch, type ViewerClient } from "../api/client";
import { shortTime } from "../panels/dashboardView";

export function SemanticFrameSearch({
  client,
  onAuthError,
}: {
  client: ViewerClient;
  onAuthError: (kind: ApiErrorKind) => void;
}) {
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<SemanticFrameMatch[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiErrorKind | null>(null);
  const inFlight = useRef<AbortController | null>(null);

  useEffect(() => () => inFlight.current?.abort(), []);

  async function search(event: FormEvent) {
    event.preventDefault();
    const text = query.trim();
    if (!text) return;
    inFlight.current?.abort();
    const controller = new AbortController();
    inFlight.current = controller;
    setLoading(true);
    setError(null);
    try {
      const response = await client.searchFramesByMeaning(text, 12, controller.signal);
      setMatches(response.matches);
    } catch (caught) {
      const kind = caught instanceof ApiError ? caught.kind : "invalid_response";
      if (kind === "aborted") return;
      if (kind === "unauthorized" || kind === "forbidden") onAuthError(kind);
      setError(kind);
      setMatches(null);
    } finally {
      if (inFlight.current === controller) {
        inFlight.current = null;
        setLoading(false);
      }
    }
  }

  return (
    <section className="card" aria-labelledby="semantic-search-title" aria-busy={loading}>
      <div className="card-head">
        <h2 id="semantic-search-title">Search by meaning</h2>
        <p role="status" aria-live="polite" className="count">
          {loading ? "Searching…" : matches ? `${matches.length} matches` : ""}
        </p>
      </div>
      <form className="search-row" onSubmit={search}>
        <label className="visually-hidden" htmlFor="semantic-frame-search">Find frames by meaning</label>
        <input
          id="semantic-frame-search"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Find frames…"
          maxLength={200}
          autoComplete="off"
        />
        <button type="submit" disabled={loading || !query.trim()}>Search</button>
      </form>
      {error && <p role="alert" className="error">Search failed ({error.replaceAll("_", " ")}).</p>}
      {matches?.length === 0 && <p className="empty">No similar frames found.</p>}
      {matches && matches.length > 0 && (
        <ol className="rows" aria-label="Semantic frame matches">
          {matches.map((match) => (
            <li key={match.observation_id} className="row">
              <time dateTime={match.captured_at}>{shortTime(match.captured_at)}</time>
              <span className="row-main">{match.objects.join(", ") || "No objects listed"}</span>
              <span className="row-text" dir="auto">{match.text.join(" · ") || "No text listed"}</span>
              <span className="chip">{Math.round(match.similarity * 100)}% similar</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
