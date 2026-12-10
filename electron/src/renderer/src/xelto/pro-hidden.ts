// XELTO fork: no VoiceStudio Pro upsell on a multi-user server.
//
// Pro is the upstream author's paid desktop build; on a company server it
// means nothing to anyone signed in, admins included. The entry points
// (header shortcut, Settings → Support, command palette) are hidden; /pro
// itself stays routable, a static page with nothing for the backend to guard.
import { useXeltoUser } from './session';

/** Command palette id of the upstream "Pro" command. */
export const PRO_COMMAND = 'pro';

/** True in multi-user mode: VoiceStudio Pro entry points are hidden. */
export function useXeltoProHidden(): boolean {
  return useXeltoUser() !== null;
}
