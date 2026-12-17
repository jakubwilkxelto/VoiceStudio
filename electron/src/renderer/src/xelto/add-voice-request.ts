// XELTO fork V2: "New voice → Clone from a recording" opens Text to Speech with
// its voice chooser ("Add voice") showing, without deselecting the current
// voice. A one-shot flag set before navigating; ClonePage consumes it on mount.
import { useEffect } from 'react';

let pending = false;

/** Ask the next Text to Speech mount to show the voice chooser. */
export function requestXeltoAddVoice() {
  pending = true;
}

/** Consume the request (true once per request). */
export function takeXeltoAddVoiceRequest(): boolean {
  const requested = pending;
  pending = false;
  return requested;
}

/** Hook for ClonePage: runs `open` when a request is waiting. */
export function useXeltoAddVoiceRequest(open: () => void) {
  useEffect(() => {
    if (takeXeltoAddVoiceRequest()) open();
    // Mount only: a request is made right before navigating to the page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}
