import { useCallback, useEffect, useRef, useState } from "react";
import { buildOperatorMessageWithId, parseOperatorAck } from "../livekit/operatorMessages";
import {
  Room,
  RoomEvent,
  Track,
  VideoQuality,
  type RemoteTrack,
  type RemoteTrackPublication,
  type RemoteParticipant,
} from "livekit-client";
import { SessionEventDedupe } from "../livekit/sessionEventDedupe";
import { parseSessionEvent, type SessionDataNotification } from "../livekit/sessionEvents";
import { fetchLiveKitViewerToken, type LiveKitTokenBundle } from "../livekit/viewerToken";
import type { Observation, ViewerClient } from "../api/client";
import {
  containedVideoRect,
  receiveObservation,
  scaleBoundingBox,
  type ArrivedObservation,
  type DisplayRect,
} from "./detectionOverlay";
import { videoAspect } from "../panels/consoleView";

/**
 * No adaptive stream or dynacast: they let LiveKit ask the phone for a smaller
 * picture when this video element is small. The helper and the backend need
 * the full 720p stream, so the highest quality is also requested on subscribe.
 */
export const VIEWER_ROOM_OPTIONS = { adaptiveStream: false, dynacast: false } as const;

export type OperatorSendResult = { ok: boolean; delivered?: boolean; error?: string };

export type LiveStreamPhase = "idle" | "fetching_token" | "connecting" | "connected" | "error" | "disconnected";

export interface LiveStreamPanelProps {
  apiBase: string;
  sessionId: string;
  viewerBearer: string;
  enabled: boolean;
  /** Injected for unit tests — avoids a real WebRTC room. */
  roomFactory?: () => Room;
  tokenFetcher?: typeof fetchLiveKitViewerToken;
  /** Task 37 — notifications only; caller must refresh via HTTP API. */
  onSessionEvent?: (event: SessionDataNotification) => void;
  onPhaseChange?: (phase: LiveStreamPhase) => void;
  liveKitRole?: "viewer" | "operator";
  onOperatorSendReady?: (send: (text: string) => Promise<OperatorSendResult>) => void;
  /** How long to wait for the phone's delivery receipt (tests use a short value). */
  ackTimeoutMs?: number;
  client?: ViewerClient;
  /** Latest observation from the 1 s overlay poll (drives the "Latest" panel). */
  onLatestObservation?: (observation: Observation | null) => void;
}

function attachVideo(track: RemoteTrack, element: HTMLVideoElement | null) {
  if (!element || track.kind !== Track.Kind.Video) return;
  track.attach(element);
}

export function LiveStreamPanel({
  apiBase,
  sessionId,
  viewerBearer,
  enabled,
  roomFactory,
  tokenFetcher = fetchLiveKitViewerToken,
  onSessionEvent,
  onPhaseChange,
  liveKitRole = "viewer",
  onOperatorSendReady,
  client,
  onLatestObservation,
  ackTimeoutMs = 5_000,
}: LiveStreamPanelProps) {
  const pendingAcks = useRef(new Map<string, (delivered: boolean) => void>());
  const latestCallback = useRef(onLatestObservation);
  latestCallback.current = onLatestObservation;
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const roomRef = useRef<Room | null>(null);
  const [phase, setPhase] = useState<LiveStreamPhase>("idle");
  const [detail, setDetail] = useState<string | null>(null);
  const [publisherIdentity, setPublisherIdentity] = useState<string | null>(null);
  const [arrivedObservation, setArrivedObservation] = useState<ArrivedObservation | null>(null);
  const [videoRect, setVideoRect] = useState<DisplayRect | null>(null);
  const [videoSize, setVideoSize] = useState<{ width: number; height: number } | null>(null);
  const [showBoxes, setShowBoxes] = useState(true);
  const dedupeRef = useRef(new SessionEventDedupe());

  useEffect(() => {
    onPhaseChange?.(phase);
  }, [phase, onPhaseChange]);

  useEffect(() => {
    if (!enabled) {
      void (async () => {
        const room = roomRef.current;
        roomRef.current = null;
        if (room) {
          await room.disconnect();
        }
        setPhase("idle");
        setPublisherIdentity(null);
      })();
      return;
    }

    const abort = new AbortController();
    let cancelled = false;

    async function run() {
      setPhase("fetching_token");
      setDetail(null);
      let bundle: LiveKitTokenBundle;
      try {
        bundle = await tokenFetcher({
          apiBase,
          sessionId,
          viewerBearer,
          role: liveKitRole,
          signal: abort.signal,
        });
      } catch {
        if (!cancelled) {
          setPhase("error");
          setDetail("Could not obtain a LiveKit viewer token.");
        }
        return;
      }
      if (cancelled) return;

      const room = roomFactory?.() ?? new Room(VIEWER_ROOM_OPTIONS);
      roomRef.current = room;

      const onTrack = (
        track: RemoteTrack,
        publication: RemoteTrackPublication,
        participant: RemoteParticipant,
      ) => {
        if (participant.isLocal) return;
        setPublisherIdentity(participant.identity);
        if (track.kind === Track.Kind.Video) {
          publication.setVideoQuality?.(VideoQuality.HIGH);
          attachVideo(track, videoRef.current);
        } else if (track.kind === Track.Kind.Audio && audioRef.current) {
          track.attach(audioRef.current);
        }
        if (!cancelled) setPhase("connected");
      };

      const onData = (payload: Uint8Array) => {
        const acked = parseOperatorAck(payload, sessionId);
        if (acked) {
          pendingAcks.current.get(acked)?.(true);
          return;
        }
        const parsed = parseSessionEvent(payload, sessionId);
        if (!parsed || !dedupeRef.current.accept(parsed.dedupeKey)) return;
        onSessionEvent?.(parsed);
      };

      room.on(RoomEvent.TrackSubscribed, onTrack);
      room.on(RoomEvent.DataReceived, onData);
      room.on(RoomEvent.Disconnected, () => {
        if (!cancelled) {
          setPhase("disconnected");
          setDetail("Live stream ended or the room closed.");
        }
      });

      setPhase("connecting");
      try {
        await room.connect(bundle.livekitUrl, bundle.token);
        for (const participant of room.remoteParticipants.values()) {
          for (const pub of participant.trackPublications.values()) {
            if (pub.track) onTrack(pub.track, pub, participant);
          }
        }
        if (!cancelled && room.remoteParticipants.size === 0) {
          setPhase("connecting");
          setDetail("Connected to the room. Waiting for the mobile publisher…");
        }
      } catch {
        if (!cancelled) {
          setPhase("error");
          setDetail("Could not join the LiveKit room on this network.");
        }
        await room.disconnect();
        roomRef.current = null;
      }
    }

    void run();

    return () => {
      cancelled = true;
      abort.abort();
      dedupeRef.current.reset();
      const room = roomRef.current;
      roomRef.current = null;
      if (room) void room.disconnect();
    };
  }, [enabled, apiBase, sessionId, viewerBearer, roomFactory, tokenFetcher, onSessionEvent, liveKitRole]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || phase !== "connected") {
      setVideoRect(null);
      return;
    }
    const update = () => {
      if (video.videoWidth > 0 && video.videoHeight > 0) {
        setVideoSize((current) => current?.width === video.videoWidth && current.height === video.videoHeight
          ? current : { width: video.videoWidth, height: video.videoHeight });
      }
      setVideoRect(
        containedVideoRect(
          { width: video.clientWidth, height: video.clientHeight },
          { width: video.videoWidth, height: video.videoHeight },
        ),
      );
    };
    update();
    video.addEventListener("loadedmetadata", update);
    video.addEventListener("resize", update);
    const resizeObserver = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    resizeObserver?.observe(video);
    return () => {
      video.removeEventListener("loadedmetadata", update);
      video.removeEventListener("resize", update);
      resizeObserver?.disconnect();
    };
  }, [phase]);

  useEffect(() => {
    if (!client || phase !== "connected") {
      setArrivedObservation(null);
      return;
    }
    let cancelled = false;
    let request: AbortController | null = null;
    const poll = async () => {
      request?.abort();
      request = new AbortController();
      try {
        const page = await client.listObservations({ order: "desc", limit: 1, current: true }, request.signal);
        if (cancelled) return;
        const latest = page.observations[0] ?? null;
        setArrivedObservation((current) => receiveObservation(current, latest));
        latestCallback.current?.(receiveObservation(null, latest)?.observation ?? null);
      } catch {
        if (!cancelled) setArrivedObservation(null);
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 1_000);
    return () => {
      cancelled = true;
      request?.abort();
      window.clearInterval(timer);
      setArrivedObservation(null);
    };
  }, [client, phase]);

  useEffect(() => {
    if (!arrivedObservation) return;
    const remaining = Math.max(
      0,
      arrivedObservation.expiresAtMs - Date.now(),
    );
    const timer = window.setTimeout(
      () => setArrivedObservation((current) =>
        current?.observation.observation_id === arrivedObservation.observation.observation_id &&
        Date.now() >= current.expiresAtMs
          ? null
          : current,
      ),
      remaining,
    );
    return () => window.clearTimeout(timer);
  }, [arrivedObservation]);

  const publishOperatorText = useCallback(
    async (text: string): Promise<OperatorSendResult> => {
      const room = roomRef.current;
      if (!room || phase !== "connected") {
        return { ok: false, error: "The live video is not connected." };
      }
      const built = buildOperatorMessageWithId(sessionId, text);
      if (!built) return { ok: false, error: "The message is empty or too long." };
      // Wait briefly for the phone's receipt (ids only); never log the text.
      const delivered = new Promise<boolean>((resolve) => {
        const timer = setTimeout(() => {
          pendingAcks.current.delete(built.messageId);
          resolve(false);
        }, ackTimeoutMs);
        pendingAcks.current.set(built.messageId, (ok) => {
          clearTimeout(timer);
          pendingAcks.current.delete(built.messageId);
          resolve(ok);
        });
      });
      try {
        await room.localParticipant.publishData(new Uint8Array(built.payload), { reliable: true });
      } catch {
        pendingAcks.current.get(built.messageId)?.(false);
        return { ok: false, error: "The message could not be sent." };
      }
      return { ok: true, delivered: await delivered };
    },
    [phase, sessionId, ackTimeoutMs],
  );

  useEffect(() => {
    onOperatorSendReady?.(publishOperatorText);
  }, [onOperatorSendReady, publishOperatorText]);

  if (!enabled) return null;

  const observation = arrivedObservation?.observation ?? null;

  const statusText: Record<LiveStreamPhase, string> = {
    idle: "Inactive",
    fetching_token: "Connecting…",
    connecting: detail ? "Waiting for phone…" : "Connecting…",
    connected: "Live",
    error: "Stream error",
    disconnected: "Stream ended",
  };

  const portrait = videoSize ? videoSize.height > videoSize.width : true;
  const placeholder: Record<LiveStreamPhase, string> = {
    idle: "Live video is starting…",
    fetching_token: "Connecting to the live video…",
    connecting: detail ? "Waiting for the phone to start the camera…" : "Connecting to the live video…",
    connected: "",
    error: detail ?? "The live video could not be opened.",
    disconnected: "The live video ended. The phone may have stopped the session.",
  };

  return (
    <section className="live-panel" aria-labelledby="live-stream-title" aria-busy={phase === "connecting" || phase === "fetching_token"}>
      <div className="card-head">
        <h2 id="live-stream-title">Live camera</h2>
        <div className="live-tools">
          <label className="toggle">
            <input type="checkbox" checked={showBoxes} onChange={(e) => setShowBoxes(e.target.checked)} />
            Show boxes
          </label>
          <p
            role="status"
            aria-live="polite"
            className={phase === "error" ? "pill pill-error" : phase === "connected" ? "pill pill-live" : "pill pill-connecting"}
            title={[
              detail,
              publisherIdentity ? `Publisher: ${publisherIdentity}` : null,
              "Subscribe-only viewer token: the dashboard never publishes camera or microphone. Boxes may lag 1–2 s.",
            ].filter(Boolean).join(" · ")}
          >
            <span className="dot" aria-hidden="true" />
            {statusText[phase]}
          </p>
        </div>
      </div>
      <div
        className={portrait ? "live-video-shell portrait" : "live-video-shell"}
        style={{ aspectRatio: videoAspect(videoSize?.width ?? 0, videoSize?.height ?? 0) }}
      >
        <video ref={videoRef} className="live-video" playsInline autoPlay muted aria-label="Live camera from the phone" />
        {phase === "connected" && <span className="live-badge" aria-hidden="true">LIVE</span>}
        {showBoxes && observation && videoRect && (
          <div className="detection-overlay" aria-label="Recent visual detections">
            {observation.detections.map((detection, index) => {
              const box = scaleBoundingBox(detection.bbox, videoRect);
              return (
                <div
                  className="detection-box"
                  key={`${detection.label}-${index}`}
                  style={{ left: box.left, top: box.top, width: box.width, height: box.height }}
                >
                  <span>{detection.label} {detection.confidence.toFixed(2)}</span>
                </div>
              );
            })}
            {observation.ocr_lines.map((line, index) => {
              const box = scaleBoundingBox(line.bbox, videoRect);
              return (
                <div
                  className="detection-box ocr-box"
                  key={`ocr-${line.text}-${index}`}
                  style={{ left: box.left, top: box.top, width: box.width, height: box.height }}
                >
                  <span dir="auto">{line.text}</span>
                </div>
              );
            })}
          </div>
        )}
        <audio ref={audioRef} autoPlay className="visually-hidden" aria-label="Remote microphone audio" />
        {phase !== "connected" && (
          <p className="live-video-placeholder">{placeholder[phase]}</p>
        )}
      </div>
    </section>
  );
}
