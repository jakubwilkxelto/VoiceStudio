import { describe, expect, it } from 'vitest';
import { clampDubBlocksToMedia } from './dub-media-clamp';

const MEDIA = 2023.5726;

describe('clampDubBlocksToMedia', () => {
  it('trims the reported 47 ms overshoot to the end of the media', () => {
    const blocks = [
      { id: 'a', start: 2000, end: 2010 },
      { id: 'b', start: 2010, end: 2023.62 },
    ];
    const out = clampDubBlocksToMedia(blocks, MEDIA);
    expect(out[1].end).toBe(MEDIA);
    expect(out[0]).toBe(blocks[0]);
    expect(blocks[1].end).toBe(2023.62);
  });

  it('keeps a real timing error visible', () => {
    const blocks = [{ start: 2010, end: MEDIA + 0.5 }];
    expect(clampDubBlocksToMedia(blocks, MEDIA)).toEqual(blocks);
  });

  it('does nothing without a known duration', () => {
    const blocks = [{ start: 1, end: 2 }];
    expect(clampDubBlocksToMedia(blocks, 0)).toBe(blocks);
    expect(clampDubBlocksToMedia(blocks, undefined)).toBe(blocks);
  });
});
