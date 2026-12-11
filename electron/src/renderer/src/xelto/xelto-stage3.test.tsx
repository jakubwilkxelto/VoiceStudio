import '@/i18n';
import i18next from 'i18next';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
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
