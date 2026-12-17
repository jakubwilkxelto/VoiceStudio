// XELTO fork V3: "Languages of this voice" in the voice editor. A voice speaks
// every language its engine knows from one clip; a recording in a given
// language makes that language sound native (backend/xelto/profile_variants.py).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { LoaderCircleIcon, Trash2Icon, UploadIcon } from 'lucide-react';
import { useRef, useState } from 'react';
import { AudioPreviewButton } from '@/components/audio-preview-button';
import { Button } from '@/components/ui/button';
import { LanguagePicker } from '@/features/clone/language-picker';
import { apiJson, apiPath, describeError } from '@/lib/api/client';
import { useXt } from './i18n';

export interface VoiceVariant {
  language: string;
  ref_text: string;
  created_at: number | null;
  audio_url: string;
}

export const variantKeys = {
  index: ['xelto', 'profile-variants'] as const,
  of: (profileId: string) => ['xelto', 'profile-variants', profileId] as const,
};

/** `{profile_id: [languages]}` for every visible voice; one request for a whole list. */
export function useXeltoVariantIndex() {
  return useQuery({
    queryKey: variantKeys.index,
    queryFn: () => apiJson<Record<string, string[]>>('/profiles-variants'),
    staleTime: 30_000,
  });
}

function languageName(code: string, locale: string): string {
  try {
    return new Intl.DisplayNames([locale], { type: 'language' }).of(code) ?? code;
  } catch {
    return code;
  }
}

export function XeltoVoiceLanguages({
  profileId,
  baseLanguage,
  disabled = false,
}: {
  profileId: string;
  baseLanguage?: string | null;
  disabled?: boolean;
}) {
  const xt = useXt();
  const client = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const [language, setLanguage] = useState('');
  const [error, setError] = useState<string | null>(null);
  const locale = document.documentElement.lang || 'en';
  const variants = useQuery({
    queryKey: variantKeys.of(profileId),
    queryFn: () => apiJson<VoiceVariant[]>(`/profiles/${encodeURIComponent(profileId)}/variants`),
  });
  const refresh = () => client.invalidateQueries({ queryKey: variantKeys.index });
  const add = useMutation({
    mutationFn: (file: File) => {
      const body = new FormData();
      body.set('language', language);
      body.set('ref_audio', file, file.name);
      return apiJson<VoiceVariant>(`/profiles/${encodeURIComponent(profileId)}/variants`, {
        method: 'POST',
        body,
      });
    },
    onSuccess: () => {
      setError(null);
      setLanguage('');
      void refresh();
    },
    onError: (err) => setError(describeError(err)),
  });
  const remove = useMutation({
    mutationFn: (code: string) =>
      apiJson(`/profiles/${encodeURIComponent(profileId)}/variants/${encodeURIComponent(code)}`, {
        method: 'DELETE',
      }),
    onSuccess: () => void refresh(),
    onError: (err) => setError(describeError(err)),
  });
  const busy = disabled || add.isPending || remove.isPending;
  const items = variants.data ?? [];
  const canAdd = Boolean(language) && language.toLowerCase() !== 'auto';
  return (
    <section className="space-y-2 rounded-lg border border-border/60 p-3 @min-[620px]:col-span-2">
      <div>
        <h3 className="text-sm font-medium">{xt('voice_languages.title')}</h3>
        <p className="text-xs text-muted-foreground">
          {xt('voice_languages.hint', {
            language: baseLanguage && baseLanguage !== 'Auto' ? baseLanguage : xt('voice_languages.auto'),
          })}
        </p>
      </div>
      {items.length > 0 && (
        <ul className="divide-y divide-border/50 rounded-md border border-border/50">
          {items.map((item) => (
            <li key={item.language} className="flex items-center gap-2 px-2 py-1.5">
              <AudioPreviewButton src={apiPath(item.audio_url)} source={`variant:${profileId}:${item.language}`} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm">
                  {languageName(item.language, locale)}{' '}
                  <span className="text-xs uppercase text-muted-foreground">{item.language}</span>
                </span>
                {item.ref_text && (
                  <span className="block truncate text-xs text-muted-foreground">{item.ref_text}</span>
                )}
              </span>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={xt('voice_languages.remove', { language: item.language })}
                title={xt('voice_languages.remove', { language: item.language })}
                disabled={busy}
                onClick={() => remove.mutate(item.language)}
              >
                <Trash2Icon />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-40 flex-1">
          <LanguagePicker value={language} disabled={busy} onValueChange={setLanguage} />
        </div>
        <input
          ref={fileInput}
          type="file"
          accept="audio/*,.wav,.mp3,.m4a,.flac,.ogg,.opus,.aac,.webm"
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = '';
            if (file) add.mutate(file);
          }}
        />
        <Button size="sm" variant="outline" disabled={busy || !canAdd} onClick={() => fileInput.current?.click()}>
          {add.isPending ? <LoaderCircleIcon className="animate-spin" /> : <UploadIcon />}
          {xt('voice_languages.add')}
        </Button>
      </div>
      {!canAdd && <p className="text-[11px] text-muted-foreground">{xt('voice_languages.pick_first')}</p>}
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </section>
  );
}
