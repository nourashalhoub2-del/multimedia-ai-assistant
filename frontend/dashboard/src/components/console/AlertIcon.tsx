import type { ProactiveAlert } from "../../api/client";

/** Inline SVG paths (24x24, stroked with currentColor): no font or emoji needed. */
const PATHS: Record<ProactiveAlert["alert_type"], string[]> = {
  // Wall: brick rows.
  wall: ["M3 5h18v14H3z", "M3 9.7h18M3 14.3h18", "M9 5v4.7M15 9.7v4.6M9 14.3V19"],
  // Door with a handle.
  closed_door: ["M6 3h12v18H6z", "M3 21h18", "M14.5 12h.01"],
  // Camera with a slash: something is covering the lens.
  camera_blocked: ["M4 7h3l2-2h6l2 2h3v12H4z", "M12 10a3 3 0 1 0 0 6 3 3 0 0 0 0-6z", "M3 3l18 18"],
  // Sign on a post.
  sign: ["M4 4h16v9H4z", "M12 13v8", "M8 8.5h8"],
  // Object close to the camera.
  proximity: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", "M12 8v5", "M12 16h.01"],
  new_object: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", "M12 8v8M8 12h8"],
  new_text: ["M5 6h14M12 6v13", "M8 19h8"],
  scene_change: ["M20 12a8 8 0 1 1-2.3-5.6", "M20 4v5h-5"],
};

export function AlertIcon({ type, size = 22 }: { type: ProactiveAlert["alert_type"]; size?: number }) {
  return (
    <svg
      className="alert-svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      data-alert-icon={type}
    >
      {(PATHS[type] ?? PATHS.proximity).map((d) => <path key={d} d={d} />)}
    </svg>
  );
}
