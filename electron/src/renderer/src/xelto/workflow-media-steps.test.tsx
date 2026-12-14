import { describe, expect, it } from 'vitest';
import { parseWorkflowLibrary, stepSetupIssue, type WorkflowStep } from '@/features/workflows/workflow-model';
import { compileWorkflow } from '@/features/workflows/workflow-runtime';
import {
  xeltoExportUrl,
  xeltoMediaIssue,
  xeltoMediaSummary,
  xeltoParseMediaStep,
} from './workflow-media-steps';
import { curlExample } from './workflow-server-run';

const base = { id: 's', position: { x: 0, y: 0 }, title: '', text: '', phone: '' };

describe('media workflow steps (fork G4)', () => {
  it('keeps their settings through the library parser and clamps what is out of range', () => {
    expect(xeltoParseMediaStep({ kind: 'dub', dub: { language: 'English', voiceId: 'v', preserveBackground: 'yes' } }))
      .toEqual({ dub: { language: 'English', voiceId: 'v', preserveBackground: false, provider: undefined } });
    expect(xeltoParseMediaStep({ kind: 'audiobook', book: { format: 'wav' } }).book?.format).toBe('mp3');
    expect(xeltoParseMediaStep({ kind: 'mix', mix: { assetId: 'a', gainDb: 12 } }).mix)
      .toEqual({ assetId: 'a', name: '', gainDb: 0, loop: true });
    expect(xeltoParseMediaStep({ kind: 'speak', dub: { language: 'x' } })).toEqual({});
  });

  it('flags what the server would refuse', () => {
    expect(xeltoMediaIssue({ kind: 'dub', dub: { language: 'Auto' } })).toBe('dub');
    expect(xeltoMediaIssue({ kind: 'dub', dub: { language: 'German' } })).toBeNull();
    expect(xeltoMediaIssue({ kind: 'mix' })).toBe('mix');
    expect(xeltoMediaIssue({ kind: 'export', export: { name: 'x'.repeat(101) } })).toBe('export');
    expect(stepSetupIssue({ ...base, kind: 'mix', mix: { assetId: '', name: '', gainDb: -18, loop: true } })).toBe('mix');
    expect(stepSetupIssue({ ...base, kind: 'audiobook', book: { format: 'm4b' } })).toBeNull();
  });

  it('summarises a configured step on the canvas', () => {
    expect(xeltoMediaSummary({ kind: 'audiobook', book: { format: 'm4b' } })).toBe('M4B');
    expect(xeltoMediaSummary({ kind: 'mix', mix: { assetId: 'a', name: 'rain.mp3', gainDb: -18, loop: true } })).toBe('rain.mp3');
  });

  it('survives a library round trip', () => {
    const steps: WorkflowStep[] = [
      { ...base, id: 'a', kind: 'audio', media: [] },
      { ...base, id: 'd', kind: 'dub', dub: { language: 'English', preserveBackground: true } },
      { ...base, id: 'z', kind: 'end' },
    ];
    const library = parseWorkflowLibrary(
      JSON.stringify({ version: 1, activeId: 'w', documents: [{ id: 'w', name: 'W', updatedAt: 0, steps, connections: [] }] }),
      'Untitled',
    );
    expect(library.documents[0].steps[1].dub).toEqual({
      language: 'English', voiceId: undefined, preserveBackground: true, provider: undefined,
    });
  });

  it('cannot run in the browser', () => {
    const document = {
      id: 'w', name: 'W', updatedAt: 0,
      steps: [
        { ...base, id: 'a', kind: 'start' as const, text: 'Hi' },
        { ...base, id: 'b', kind: 'audiobook' as const, book: { format: 'mp3' as const } },
        { ...base, id: 'z', kind: 'end' as const },
      ],
      connections: [{ id: 'ab', source: 'a', target: 'b' }, { id: 'bz', source: 'b', target: 'z' }],
    };
    expect(() => compileWorkflow(document)).toThrow('unsupported');
  });

  it('downloads only workflow exports', () => {
    expect(xeltoExportUrl({ id: 'ex1', destination_path: 'workflow://Talk-01-a.wav' })).toContain('/api/xelto/exports/ex1');
    expect(xeltoExportUrl({ id: 'ex2', destination_path: 'C:\\Users\\me\\a.wav' })).toBeNull();
  });

  it('shows a document example for a book workflow', () => {
    expect(curlExample('https://x/hook', false, true)).toContain('document=@book.epub');
    expect(curlExample('https://x/hook', true, true)).toContain('audio=@clip.wav');
  });
});
