// XELTO fork: the narration script belongs to the Text step (fork plan B4).
//
// "Merge into sentences" lives in the Text pane, but upstream's guide counted
// it toward "Language and voice": the header announced the voice step while
// the missing piece was a switch in another pane. Here the script readiness
// completes the Text step instead, and the Text step's hint names the switch.
import type { TFunction } from 'i18next';

type Completed = [source: boolean, text: boolean, voice: boolean, audio: boolean, exported: boolean];

/** Upstream's step completion with `script` moved from Voice to Text. */
export function xeltoGuideCompleted([source, text, voice, audio, exported]: Completed, script: boolean) {
  return [source, text && script, voice, audio, exported];
}

/** The fork's how-to for a step, or null to keep upstream's. */
export function xeltoGuideHint(step: string, xt: TFunction, t: TFunction) {
  return step === 'text' ? xt('dub.guide_text_hint', { merge: t('dub.narration_merge_title') }) : null;
}
