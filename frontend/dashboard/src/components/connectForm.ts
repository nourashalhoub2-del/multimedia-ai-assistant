import { isSessionId, isViewerCredential } from "../api/client";

export const DEFAULT_BACKEND_ADDRESS = "http://localhost:8000/api/v1/";

const SESSION_ID_IN_TEXT = /[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}/i;
const VIEWER_CREDENTIAL_IN_TEXT = /\bvs_[A-Za-z0-9_-]+\b/;

export type ConnectField = "sessionId" | "credential" | "combined";

export interface ConnectValues {
  sessionId?: string;
  credential?: string;
}

export function initialBackendAddress(configured: string | undefined): string {
  return configured?.trim() || DEFAULT_BACKEND_ADDRESS;
}

/** Extract both share values when the phone's labelled share block is pasted. */
export function connectValuesFromPaste(field: ConnectField, clipboardText: string): ConnectValues {
  const text = clipboardText.trim();
  const sessionId = text.match(SESSION_ID_IN_TEXT)?.[0];
  const credential = text.match(VIEWER_CREDENTIAL_IN_TEXT)?.[0];

  if (sessionId && credential) return { sessionId, credential };
  if (field === "sessionId") return { sessionId: text };
  if (field === "credential") return { credential: text };
  return {};
}

export function sessionIdValidationError(value: string): string | null {
  if (!value) return null;
  return isSessionId(value) ? null : "Enter a valid session UUID.";
}

/** Shared by QR and paste: populate both fields only after local validation. */
export function validatedCombinedValues(text: string): ConnectValues | null {
  const values = connectValuesFromPaste("combined", text);
  return values.sessionId && values.credential &&
    isSessionId(values.sessionId) && isViewerCredential(values.credential) ? values : null;
}

export function credentialValidationError(value: string): string | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed.startsWith("vs_")) return "The viewer credential must start with vs_.";
  return isViewerCredential(trimmed) ? null : "Enter a valid viewer credential.";
}
