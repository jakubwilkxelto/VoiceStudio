// XELTO fork: per-take TTS engine choice on the Text to Speech screen (fork plan
// V1, docs/fork/plans/voice-engines.md). Upstream renders every take on the one
// engine selected in Settings → Models; /generate already accepts `engine`, so
// the composer may pick another installed engine without switching the global
// one. The choice only applies while the TTS screen is mounted: Dubbing,
// Audiobook and the rest keep following Settings.
import { useEffect, useMemo, useSyncExternalStore } from 'react';
import type { EngineBackend, EnginesResponse } from '@/lib/api/types';

const STORAGE_KEY = 'xelto.ttsEngine';
const OMNIVOICE_FAMILY = new Set(['omnivoice', 'omnivoice-subprocess', 'omnivoice-gguf']);

let choice: string | null = readStored();
let scopes = 0;
const listeners = new Set<() => void>();

function readStored(): string | null {
  try {
    return globalThis.localStorage?.getItem(STORAGE_KEY) || null;
  } catch {
    return null;
  }
}

function emit() {
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The engine picked on the TTS screen (`null` = follow Settings), scope or not. */
export function useXeltoEngineChoice(): string | null {
  return useSyncExternalStore(subscribe, () => choice);
}

/** The choice that applies right now: only while a TTS screen is mounted. */
function scopedChoice(): string | null {
  return scopes > 0 ? choice : null;
}

function useScopedChoice(): string | null {
  return useSyncExternalStore(subscribe, scopedChoice);
}

export function setXeltoEngineChoice(id: string | null) {
  choice = id || null;
  try {
    if (choice) globalThis.localStorage?.setItem(STORAGE_KEY, choice);
    else globalThis.localStorage?.removeItem(STORAGE_KEY);
  } catch {
    // Private mode / quota: the choice still holds for this session.
  }
  emit();
}

/** Mount on the TTS screen: while mounted, the composer renders on the picked engine. */
export function useXeltoTtsScope() {
  useEffect(() => {
    scopes += 1;
    emit();
    return () => {
      scopes -= 1;
      emit();
    };
  }, []);
}

/** The picked backend when it exists and can run; otherwise `null` (Settings wins). */
export function chosenBackend(
  data: EnginesResponse | undefined,
  id: string | null,
): EngineBackend | null {
  if (!id) return null;
  const backend = data?.tts?.backends?.find((item) => item.id === id);
  return backend?.available ? backend : null;
}

/**
 * The engines response as the TTS screen sees it: `tts.active` is the picked
 * engine. `active_model` names the Settings engine's model, so it is dropped;
 * the picked engine's `available` already covers its readiness.
 */
export function withEngineChoice(
  data: EnginesResponse | undefined,
  id: string | null,
): EnginesResponse | undefined {
  const backend = chosenBackend(data, id);
  if (!data || !backend || data.tts.active === backend.id) return data;
  return { ...data, tts: { ...data.tts, active: backend.id, active_model: null } };
}

/** Hook for `useEngines`: the response with the TTS-screen choice applied. */
export function useXeltoEnginesView(data: EnginesResponse | undefined) {
  const id = useScopedChoice();
  return useMemo(() => withEngineChoice(data, id), [data, id]);
}

/** Engine to pin a take to at queue time, when the TTS-screen choice applies. */
export function xeltoPinnedEngine(data: EnginesResponse | undefined): string | null {
  return chosenBackend(data, scopedChoice())?.id ?? null;
}

/**
 * Whether a composer slider applies to the engine. Timing, order, variation
 * and balance are OmniVoice sampler knobs (t_shift, position/class
 * temperature, layer penalty) that only the OmniVoice family reads.
 */
export function xeltoSliderApplies(key: string, engine: EngineBackend | null): boolean {
  if (!['tShift', 'posTemp', 'classTemp', 'layerPenalty'].includes(key)) return true;
  return !engine || OMNIVOICE_FAMILY.has(engine.id);
}

/** Test helper: forget the choice and any mounted scope. */
export function resetXeltoEngineChoiceForTests() {
  choice = null;
  scopes = 0;
  emit();
}
