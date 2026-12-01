import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, type ApiErrorKind, type SemanticFrameMatch, type ViewerClient } from "../api/client";
import { shortTime } from "../panels/dashboardView";
import { similarityValue } from "../panels/consoleView";
import StoredObservationImage from "./StoredObservationImage";

export function SemanticFrameResult({ match, client, imagesEnabled, sessionExpiresAt, onAuthError, rank }: {
  match: SemanticFrameMatch; client: ViewerClient; imagesEnabled: boolean; sessionExpiresAt: string;
  onAuthError: (kind: ApiErrorKind) => void; rank?: number;
}) {
  return <li className="frame-card row">
    <span className="frame-media">
      {imagesEnabled ? <StoredObservationImage client={client} observation={match}
        enabled={imagesEnabled} sessionExpiresAt={sessionExpiresAt} onAuthError={onAuthError} hideUnavailable />
        : <span className="thumb-placeholder" title="Photos are not kept for this session"><span aria-hidden="true">📷</span></span>}
    </span>
    <div className="frame-body">
      <div className="frame-head">
        {rank !== undefined && <span className="chip">#{rank}</span>}
        <time dateTime={match.captured_at}>{shortTime(match.captured_at)}</time>
        <span className="similarity">
          <meter min={0} max={1} value={similarityValue(match.similarity)} aria-label="Similarity" />
          <span className="chip">Cosine {match.similarity.toFixed(3)}</span>
        </span>
      </div>
      {match.objects.length
        ? <>
            <span className="visually-hidden">Objects: {match.objects.join(", ")}</span>
            <div className="chips" aria-hidden="true">{match.objects.map((o) => <span key={o} className="chip chip-object">{o}</span>)}</div>
          </>
        : <span className="note">No objects listed</span>}
      <span className="row-text" dir="auto">{match.text.join(" · ") || <span className="note">No text listed</span>}</span>
    </div>
  </li>;
}

export function SemanticFrameSearch({
  client,
  onAuthError,
  imagesEnabled,
  sessionExpiresAt,
}: {
  client: ViewerClient;
  onAuthError: (kind: ApiErrorKind) => void;
  imagesEnabled: boolean;
  sessionExpiresAt: string;
}) {
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<SemanticFrameMatch[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiErrorKind | null>(null);
  const inFlight = useRef<AbortController | null>(null);

  useEffect(() => {
    setMatches(null);
    return () => inFlight.current?.abort();
  }, [client]);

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
      if (controller.signal.aborted) return;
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
    <section aria-labelledby="semantic-search-title" aria-busy={loading}>
      <div className="card-head">
        <h2 id="semantic-search-title">Search by meaning</h2>
        <p className="note">Describe what you are looking for, e.g. "a door with a sign".</p>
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
          placeholder="e.g. a red chair near a window"
          maxLength={200}
          autoComplete="off"
        />
        <button type="submit" disabled={loading || !query.trim()}>Search</button>
      </form>
      {error && <p role="alert" className="error">Search failed ({error.replaceAll("_", " ")}).</p>}
      {!matches && !loading && !error && <p className="empty">Results are ranked by how closely each frame matches your words.</p>}
      {matches?.length === 0 && <p className="empty">No similar frames found.</p>}
      {matches && matches.length > 0 && (
        <ol className="rows" aria-label="Semantic frame matches">
          {matches.map((match, index) => (
            <SemanticFrameResult key={match.observation_id} rank={index + 1} match={match} client={client}
              imagesEnabled={imagesEnabled} sessionExpiresAt={sessionExpiresAt} onAuthError={onAuthError} />
          ))}
        </ol>
      )}
    </section>
  );
}
