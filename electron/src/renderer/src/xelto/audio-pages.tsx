// XELTO fork N1, N2: pages of the "Audio" menu group. Voice Changer and Sound
// Effects are upstream's Tools panes under their own address.
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { WorkspaceHeader } from '@/components/app-shell/workspace-header';
import { ConvertVoice } from '@/features/tools/convert-voice';
import { SoundEffects } from '@/features/tools/sound-effects';
import { useXt } from './i18n';
import { VoiceIsolator } from './voice-isolator';

function AudioPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <WorkspaceHeader>
        <h1 className="text-sm font-medium">{title}</h1>
      </WorkspaceHeader>
      <section className="min-w-0 flex-1 overflow-y-auto px-6 py-8">{children}</section>
    </div>
  );
}

export function XeltoVoiceChangerPage() {
  const xt = useXt();
  return (
    <AudioPage title={xt('upstream_nav_new.voice_changer')}>
      <ConvertVoice />
    </AudioPage>
  );
}

export function XeltoVoiceIsolatorPage() {
  const xt = useXt();
  return (
    <AudioPage title={xt('upstream_nav_new.voice_isolator')}>
      <VoiceIsolator />
    </AudioPage>
  );
}

export function XeltoSoundEffectsPage() {
  const { t } = useTranslation();
  return (
    <AudioPage title={t('sfx.title')}>
      <SoundEffects />
    </AudioPage>
  );
}
