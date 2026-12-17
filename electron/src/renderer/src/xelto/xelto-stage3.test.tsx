import { setAppLanguage } from '@/i18n';
import i18next from 'i18next';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import type { EngineBackend } from '@/lib/api/types';
import { XELTO_LOCALES, XELTO_NS } from './i18n';

const engines = vi.hoisted(() => ({ activeTts: null as unknown }));
vi.mock('@/hooks/use-engines', () => ({ useEngines: () => engines }));
const restricted = vi.hoisted(() => ({ value: false }));
vi.mock('./session', async (original) => ({
  ...(await original<object>()),
  useXeltoRestricted: () => restricted.value,
}));

import { XeltoDubEngine, xeltoDubEngineLine } from './dub-engine';
import { XeltoNarrationTimesNotice } from './narration-notice';
import { XeltoLongTextHint, isLongDesignText, nextDesignSeed } from './design-seed';
import { xeltoDescriptionStatus } from './describe-status';
import { makeCallWorkflow, makeStep, stepSetupIssue } from '@/features/workflows/workflow-model';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});

const xt = ((key: string, options?: Record<string, unknown>) =>
  i18next.t(key, { ns: XELTO_NS, ...options })) as never;

function engine(supports_cloning: boolean | null): EngineBackend {
  return { id: 'wilga', display_name: 'Wilga', supports_cloning } as EngineBackend;
}

describe('D2: dub engine line', () => {
  beforeEach(() => {
    restricted.value = false;
  });

  it('names the engine and its cloning support', () => {
    expect(xeltoDubEngineLine(engine(true), xt)).toEqual({
      tone: 'ok',
      text: 'Voice: Wilga · cloning ✓',
    });
    expect(xeltoDubEngineLine(engine(null), xt)?.text).toContain('depends on the selected model');
    expect(xeltoDubEngineLine(engine(false), xt)).toMatchObject({ tone: 'warning' });
    expect(xeltoDubEngineLine(null, xt)).toBeNull();
  });

  it('renders nothing without a query client (upstream tests mount the review bare)', () => {
    engines.activeTts = engine(false);
    const { container } = render(<XeltoDubEngine />);
    expect(container).toBeEmptyDOMElement();
  });

  it('warns a restricted user to ask an administrator', () => {
    engines.activeTts = engine(false);
    restricted.value = true;
    render(
      <QueryClientProvider client={new QueryClient()}>
        <XeltoDubEngine />
      </QueryClientProvider>,
    );
    expect(screen.getByRole('alert')).toHaveTextContent("Wilga can't clone voices");
    expect(screen.getByText('Ask an administrator to change it.')).toBeInTheDocument();
  });
});

describe('B3: edited narration times', () => {
  it('is a neutral status with restoring as an option', () => {
    const restore = vi.fn();
    render(<XeltoNarrationTimesNotice onRestore={restore} />);
    const notice = screen.getByRole('status');
    expect(notice).toHaveTextContent('Times were changed by hand and differ from the SRT.');
    expect(notice.className).not.toContain('text-destructive');
    expect(screen.queryByRole('alert')).toBeNull();
    fireEvent.click(screen.getByRole('button'));
    expect(restore).toHaveBeenCalledOnce();
  });
});

describe('E1: a new seed per Design take', () => {
  const rng = () => 0.5;

  it('re-rolls a seed that the last take already used', () => {
    const next = nextDesignSeed({ seed: 1028936997, keep: false, linked: false, lastSent: 1028936997, rng });
    expect(next).not.toBe(1028936997);
  });

  it('keeps the seed when kept, linked to a saved voice, or not used yet', () => {
    const base = { seed: 7, lastSent: 7, rng };
    expect(nextDesignSeed({ ...base, keep: true, linked: false })).toBe(7);
    expect(nextDesignSeed({ ...base, keep: false, linked: true })).toBe(7);
    expect(nextDesignSeed({ seed: 7, keep: false, linked: false, lastSent: 3, rng })).toBe(7);
    expect(nextDesignSeed({ seed: 7, keep: false, linked: false, lastSent: null, rng })).toBe(7);
  });

  it('hints at Clone for text longer than about ten seconds', () => {
    expect(isLongDesignText('Hello there, this is a short line.')).toBe(false);
    expect(isLongDesignText('word '.repeat(40))).toBe(true);
    render(<XeltoLongTextHint text={'word '.repeat(40)} />);
    expect(screen.getByRole('note')).toHaveTextContent('Design the voice on a short sample');
  });
});

describe('E2: recognized description traits', () => {
  const t = i18next.t.bind(i18next) as never;
  const base = {
    t,
    xt,
    description: 'deep elderly British, warm',
    freeform: false,
    mapped: { Gender: 'Auto', Age: 'Elderly', Pitch: 'Low Pitch', EnglishAccent: 'British Accent' },
    mapper: { pending: false, matched: true, failed: false, unmatched: ['warm'] },
  };

  it('lists the recognized traits and the words it skipped', () => {
    const text = xeltoDescriptionStatus(base);
    expect(text).toMatch(/^Recognized: .+ · .+ · .+\. Not recognized: warm\.$/);
  });

  it('says nothing was recognized and points at Details', () => {
    const text = xeltoDescriptionStatus({
      ...base,
      description: 'warm, confident',
      mapped: {},
      mapper: { ...base.mapper, matched: false, unmatched: ['warm', 'confident'] },
    });
    expect(text).toBe('The description was not recognized. Set the traits in Details below.');
  });

  it("leaves upstream's text for free-form engines, pending or empty descriptions", () => {
    expect(xeltoDescriptionStatus({ ...base, freeform: true })).toBeUndefined();
    expect(xeltoDescriptionStatus({ ...base, mapper: { ...base.mapper, pending: true } })).toBeUndefined();
    expect(xeltoDescriptionStatus({ ...base, description: '  ' })).toBeUndefined();
  });
});

describe('G4: draft workflow steps block Run', () => {
  it('flags agent and call steps before the run', () => {
    const at = { x: 0, y: 0 };
    expect(stepSetupIssue(makeStep('agent', at))).toBe('draft');
    expect(stepSetupIssue(makeStep('call', at))).toBe('draft');
    expect(stepSetupIssue({ ...makeStep('condition', at), text: 'yes' })).toBeNull();
    const call = makeCallWorkflow('Call', 'Book a table');
    expect(call.steps.filter((step) => step.kind === 'call').map(stepSetupIssue)).toEqual(['draft']);
  });

  it("explains it with upstream's dynamic key, in every locale", async () => {
    expect(i18next.t('workflowRun.invalid_draft', { lng: 'en' })).toBe(
      "This step is a draft and can't run yet. Remove it to run the workflow.",
    );
    // The fork's keys join a locale once upstream has loaded it.
    await setAppLanguage('pl');
    expect(i18next.t('workflowRun.invalid_draft')).toContain('szkic');
    await setAppLanguage('en');
    // Upstream's own keys are never replaced.
    expect(i18next.t('workflowRun.invalid_voice', { lng: 'en' })).toBe(
      'Choose a saved voice for each speech or conversion step.',
    );
  });
});
