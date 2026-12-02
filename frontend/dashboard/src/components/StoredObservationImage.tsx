import { useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import type { ApiErrorKind, Observation, ViewerClient } from "../api/client";
import { StoredImageLease, storedImageStatusText, type StoredImageState } from "../panels/storedImage";

function EnlargedImage({ state, timestamp, close, reject }: {
  state: StoredImageState; timestamp: string; close: () => void; reject: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog ref={dialog} className="stored-image-dialog" aria-label={`Stored image at ${timestamp}`}
      onCancel={(event) => { event.preventDefault(); close(); }}>
      <button type="button" onClick={close} autoFocus>Close image</button>
      {state.url
        ? <img src={state.url} alt={`Stored face-blurred image at ${timestamp}`} referrerPolicy="no-referrer" onError={reject} />
        : <p role="status">Rechecking image availability…</p>}
      <p>Automatic face blurring may miss faces. No face recognition is performed.</p>
    </dialog>
  );
}

export function StoredImageDisplay({ state, timestamp, enlarge, close, reject, hideUnavailable = false }: {
  hideUnavailable?: boolean; state: StoredImageState; timestamp: string; enlarge: () => void; close: () => void; reject: () => void;
}) {
  return (
    <div className="stored-observation-image" title={timestamp} data-image-status={state.status}>
      {state.url ? (
        <button type="button" className="stored-image-button" onClick={enlarge}
          aria-label={`Enlarge stored face-blurred image at ${timestamp}`}>
          <img src={state.url} alt={`Stored face-blurred image at ${timestamp}`} width={112} height={72}
            referrerPolicy="no-referrer" onError={reject} />
        </button>
      ) : !hideUnavailable && (
        <span className="stored-image-placeholder">
          {storedImageStatusText(state.status)}
        </span>
      )}
      {state.url && state.status === "refreshing" && <span role="status" className="visually-hidden">Rechecking image…</span>}
      {state.url && <small className="stored-image-caption">{timestamp.split(" · ")[0]}</small>}
      {state.expanded && <EnlargedImage state={state} timestamp={timestamp} close={close} reject={reject} />}
    </div>
  );
}

export default function StoredObservationImage({ client, observation, enabled, sessionExpiresAt, onAuthError, hideUnavailable = false, onStatus }: {
  onStatus?: (id: string, capturedAt: string, status: StoredImageState["status"]) => void;
  hideUnavailable?: boolean; client: ViewerClient; observation: Pick<Observation, "observation_id" | "captured_at">; enabled: boolean;
  sessionExpiresAt: string; onAuthError: (kind: ApiErrorKind) => void;
}) {
  const authHandler = useRef(onAuthError);
  authHandler.current = onAuthError;
  const lease = useMemo(() => new StoredImageLease(client, observation.observation_id,
    observation.captured_at, sessionExpiresAt, enabled, kind => authHandler.current(kind)),
  [client, observation.observation_id, observation.captured_at, sessionExpiresAt, enabled]);
  const state = useSyncExternalStore(lease.subscribe, lease.snapshot, lease.snapshot);
  useEffect(() => {
    onStatus?.(observation.observation_id, observation.captured_at, state.status);
  }, [onStatus, observation.observation_id, observation.captured_at, state.status]);
  useEffect(() => {
    const resume = () => {
      if (document.visibilityState !== "hidden" && navigator.onLine) lease.start();
      else lease.stop();
    };
    resume();
    window.addEventListener("pagehide", lease.stop);
    window.addEventListener("pageshow", resume);
    window.addEventListener("offline", lease.stop);
    window.addEventListener("online", resume);
    document.addEventListener("visibilitychange", resume);
    return () => {
      window.removeEventListener("pagehide", lease.stop);
      window.removeEventListener("pageshow", resume);
      window.removeEventListener("offline", lease.stop);
      window.removeEventListener("online", resume);
      document.removeEventListener("visibilitychange", resume);
      lease.stop();
    };
  }, [lease]);
  return <StoredImageDisplay hideUnavailable={hideUnavailable} state={state} timestamp={`${observation.captured_at} · ${observation.observation_id}`}
    enlarge={lease.expand} close={lease.collapse} reject={lease.discard} />;
}
