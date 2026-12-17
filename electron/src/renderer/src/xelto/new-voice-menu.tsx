// XELTO fork V2: one "New voice" entry point in Gallery: design from a
// description, clone from a recording, or import a clip.
import { useNavigate } from '@tanstack/react-router';
import { FingerprintIcon, ImportIcon, PlusIcon, WandSparklesIcon } from 'lucide-react';
import { useState } from 'react';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/popover';
import { buttonVariants } from '@/components/ui/button';
import { runRendererTask } from '@/lib/global-error-recovery';
import { cn } from '@/lib/utils';
import { requestXeltoAddVoice } from './add-voice-request';
import { useXt } from './i18n';

export function XeltoNewVoiceMenu({
  onImport,
  disabled = false,
}: {
  onImport: () => void;
  disabled?: boolean;
}) {
  const xt = useXt();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const items = [
    {
      key: 'design',
      icon: WandSparklesIcon,
      run: () => runRendererTask('Open voice design', () => navigate({ to: '/voice-design' })),
    },
    {
      key: 'clone',
      icon: FingerprintIcon,
      run: () => {
        requestXeltoAddVoice();
        runRendererTask('Open voice cloning', () => navigate({ to: '/clone' }));
      },
    },
    { key: 'import', icon: ImportIcon, run: onImport },
  ];
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        disabled={disabled}
        className={cn(buttonVariants({ size: 'sm' }), 'ms-auto h-7 shrink-0 gap-1.5')}
      >
        <PlusIcon aria-hidden="true" />
        {xt('new_voice.button')}
      </PopoverTrigger>
      <PopoverContent align="end" sideOffset={6} className="w-72 p-1">
        <ul className="flex flex-col">
          {items.map(({ key, icon: Icon, run }) => (
            <li key={key}>
              <button
                type="button"
                className="flex w-full items-start gap-2.5 rounded-md px-2.5 py-2 text-left hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
                onClick={() => {
                  setOpen(false);
                  run();
                }}
              >
                <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{xt(`new_voice.${key}`)}</span>
                  <span className="block text-xs text-muted-foreground">{xt(`new_voice.${key}_hint`)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
