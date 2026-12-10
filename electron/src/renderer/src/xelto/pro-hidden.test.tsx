import { act, cleanup, render, renderHook, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const mock = vi.hoisted(() => ({ navigate: vi.fn() }));
vi.mock('@/components/bridge', () => ({ getBridge: () => null }));
vi.mock('react-i18next', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react-i18next')>()),
  useTranslation: () => ({ t: (key: string) => key }),
}));
vi.mock('@tanstack/react-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@tanstack/react-router')>()),
  Link: ({ children, ...rest }: { children?: unknown }) => <a {...rest}>{children as never}</a>,
  useSearch: () => ({}),
  useNavigate: () => mock.navigate,
}));
vi.mock('@/components/app-shell/github-star', () => ({
  GithubStar: () => <span data-testid="github-star" />,
}));

import { SupportShortcut } from '@/components/app-shell/support-shortcut';
import { SupportSettings } from '@/features/settings/support-settings';
import { useXeltoCommands } from './admin-visibility';
import { XeltoUserContext, type XeltoUser } from './session';

const base = { sub: 's', username: 'u', name: '', email: '', roles: [] };
const USER: XeltoUser = { ...base, is_admin: false };
const ADMIN: XeltoUser = { ...base, is_admin: true };

function as(user: XeltoUser | null) {
  return ({ children }: { children: ReactNode }) => (
    <XeltoUserContext.Provider value={user}>{children}</XeltoUserContext.Provider>
  );
}

async function renderAs(user: XeltoUser | null, node: ReactNode) {
  render(node, { wrapper: as(user) });
  await act(async () => {});
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('VoiceStudio Pro in multi-user mode', () => {
  it('keeps every Pro entry point in single-user mode', async () => {
    await renderAs(null, <SupportShortcut />);
    expect(screen.getAllByLabelText('supportPlans.get_pro').length).toBeGreaterThan(0);
    cleanup();
    await renderAs(null, <SupportSettings />);
    expect(screen.getByText('proPage.title')).toBeTruthy();
    const { result } = renderHook(() => useXeltoCommands([{ id: 'clone' }, { id: 'pro' }]), {
      wrapper: as(null),
    });
    expect(result.current.map((item) => item.id)).toEqual(['clone', 'pro']);
  });

  it.each([
    ['a user', USER],
    ['an admin', ADMIN],
  ])('hides the header shortcut for %s but keeps the GitHub star', async (_, user) => {
    await renderAs(user, <SupportShortcut />);
    expect(screen.queryByLabelText('supportPlans.get_pro')).toBeNull();
    expect(screen.queryByText('supportPlans.pro')).toBeNull();
    expect(screen.getByTestId('github-star')).toBeTruthy();
  });

  it.each([
    ['a user', USER],
    ['an admin', ADMIN],
  ])('hides the Pro section of Settings → Support for %s', async (_, user) => {
    await renderAs(user, <SupportSettings />);
    expect(screen.queryByText('proPage.title')).toBeNull();
    expect(screen.queryByText('supportPlans.get_pro')).toBeNull();
    expect(screen.getByText('contact.channels_label')).toBeTruthy();
  });

  it.each([
    ['a user', USER],
    ['an admin', ADMIN],
  ])('drops the Pro command from the command palette for %s', (_, user) => {
    const { result } = renderHook(() => useXeltoCommands([{ id: 'clone' }, { id: 'pro' }]), {
      wrapper: as(user),
    });
    expect(result.current.map((item) => item.id)).toEqual(['clone']);
  });
});
