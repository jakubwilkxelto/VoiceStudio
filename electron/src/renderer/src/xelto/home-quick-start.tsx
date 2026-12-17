// XELTO fork N4: type a text, pick a voice and generate, straight from Home.
// It edits the same draft as Text to Speech, so nothing typed there is replaced.
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { AudioLinesIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { VoicePickerButton } from '@/features/longform/setting-row';
import { useProfiles } from '@/hooks/use-profiles';
import { runRendererTask } from '@/lib/global-error-recovery';
import { setCloneSetting, useCloneSetting } from '@/lib/store/clone-settings';
import { selectCloneProfile } from '@/lib/store/reference';
import { openTake } from '@/lib/store/takes';
import { useXt } from './i18n';
import { useXeltoNavLabel } from './nav-hints';
import { requestXeltoQuickStart } from './quick-start';
import { xeltoCloneUsable } from './use-in-clone';

export function XeltoHomeQuickStart() {
  const { t } = useTranslation();
  const xt = useXt();
  const navigate = useNavigate();
  const { data: profiles = [] } = useProfiles();
  const text = useCloneSetting('text');
  const selected = useCloneSetting('selectedProfileId');
  const title = useXeltoNavLabel('/clone') ?? t('nav.clone');
  const voices = profiles.filter(xeltoCloneUsable);
  const voice = voices.some((profile) => profile.id === selected) ? selected : null;
  const start = () => {
    if (!text.trim()) return;
    openTake(null);
    // Without a voice the page opens on its voice chooser; the click there is the next step.
    if (voice) requestXeltoQuickStart();
    runRendererTask('Open Text to Speech', () => navigate({ to: '/clone' }));
  };
  return (
    <form
      aria-label={title}
      className="studio-panel mb-6 space-y-3 p-4"
      onSubmit={(event) => {
        event.preventDefault();
        start();
      }}
    >
      <textarea
        dir="auto"
        rows={3}
        aria-label={xt('home.quick_text')}
        placeholder={xt('home.quick_text')}
        value={text}
        onChange={(event) => setCloneSetting('text', event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== 'Enter' || !(event.ctrlKey || event.metaKey)) return;
          event.preventDefault();
          start();
        }}
        className="max-h-60 w-full resize-none bg-transparent text-base leading-7 outline-none [field-sizing:content] placeholder:text-muted-foreground"
      />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="w-56 max-w-full">
          <VoicePickerButton
            required
            label={t('batch.voice_kicker')}
            profiles={voices}
            value={voice}
            onSelect={(id) => {
              const profile = profiles.find((item) => item.id === id);
              if (profile) selectCloneProfile(profile);
              else setCloneSetting('selectedProfileId', id);
            }}
          />
        </div>
        <Button type="submit" disabled={!text.trim()}>
          <AudioLinesIcon />
          {t('clone.synthesize')}
        </Button>
      </div>
    </form>
  );
}
