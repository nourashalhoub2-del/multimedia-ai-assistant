import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  DEFAULT_BACKEND_ADDRESS,
  connectValuesFromPaste,
  credentialValidationError,
  initialBackendAddress,
  sessionIdValidationError,
  validatedCombinedValues,
} from "./connectForm";

const sessionId = "123e4567-e89b-42d3-a456-426614174000";
const credential = "vs_viewer_credential_abcdefghijklmnopqrst";

describe("connect form input", () => {
  it("populates both QR pairing fields and rejects malformed or incomplete access", () => {
    expect(validatedCombinedValues(`${sessionId} ${credential}`)).toEqual({ sessionId, credential });
    expect(validatedCombinedValues(`${sessionId} vs_short`)).toBeNull();
    expect(validatedCombinedValues(`not-a-session ${credential}`)).toBeNull();
    expect(validatedCombinedValues(sessionId)).toBeNull();
  });
  it("prefills the backend address from VITE_API_BASE_URL", () => {
    expect(initialBackendAddress("  http://192.168.10.210:8000/api/v1/  ")).toBe(
      "http://192.168.10.210:8000/api/v1/",
    );
    expect(initialBackendAddress(undefined)).toBe(DEFAULT_BACKEND_ADDRESS);
  });

  it.each(["sessionId", "credential"] as const)(
    "extracts both values when the share block is pasted into %s",
    (field) => {
      expect(
        connectValuesFromPaste(
          field,
          `Session ID: ${sessionId}\r\nViewer credential: ${credential}\r\n`,
        ),
      ).toEqual({ sessionId, credential });
    },
  );

  it("accepts the phone QR payload in the Paste both field", () => {
    expect(connectValuesFromPaste("combined", `${sessionId} ${credential}`)).toEqual({
      sessionId,
      credential,
    });
    expect(connectValuesFromPaste("combined", sessionId)).toEqual({});
  });

  it("trims a session ID pasted by itself", () => {
    expect(connectValuesFromPaste("sessionId", `\r\n ${sessionId} \n`)).toEqual({ sessionId });
  });

  it("trims a viewer credential pasted by itself", () => {
    expect(connectValuesFromPaste("credential", `\n${credential}\r\n`)).toEqual({ credential });
  });

  it("returns a clear UUID error", () => {
    expect(sessionIdValidationError("not-a-uuid")).toBe("Enter a valid session UUID.");
    expect(sessionIdValidationError(sessionId)).toBeNull();
  });

  it("returns a clear credential-prefix error", () => {
    expect(credentialValidationError("viewer_credential")).toBe(
      "The viewer credential must start with vs_.",
    );
    expect(credentialValidationError(credential)).toBeNull();
  });

  it("does not log or persist the credential", () => {
    const componentSource = readFileSync(new URL("./SessionViewer.tsx", import.meta.url), "utf8");
    expect(componentSource).not.toMatch(/\b(?:localStorage|sessionStorage|console\.)/);
  });
});
