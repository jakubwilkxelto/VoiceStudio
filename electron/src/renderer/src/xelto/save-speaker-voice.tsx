// XELTO fork: keep a dub speaker's voice as a saved voice (fork plan E3).
//
// The dub extracts each speaker's voice from the recording to clone it, but it
// stayed inside the project. This button saves the same reference the dub uses
// (POST /dub/speaker-profile/{job_id}, backend/xelto/speaker_profile.py), so
// the voice can read any other text in Clone.
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { BookmarkPlusIcon, LoaderCircleIcon } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { apiJson, describeError } from '@/lib/api/client';
import type { Profile } from '@/lib/api/types';
import { queryKeys } from '@/lib/query';
import { useXt } from './i18n';
import { useXeltoUseInClone } from './use-in-clone';

export function xeltoSpeakerProfilePath(jobId: string) {
  return `/dub/speaker-profile/${encodeURIComponent(jobId)}`;
}

export function XeltoSaveSpeakerVoice({
  jobId,
  speaker,
  name,
  disabled,
}: {
  jobId: string;
  /** The speaker id the dub resolves (`Speaker 1`, `SPEAKER_00`). */
  speaker: string;
  /** The name shown for the speaker, used as the voice's name. */
  name: string;
  disabled?: boolean;
}) {
  const xt = useXt();
  const client = useQueryClient();
  const useInClone = useXeltoUseInClone();
  const [saving, setSaving] = useState(false);
  const label = xt('dub.save_speaker_voice', { speaker: name });
  const save = async () => {
    setSaving(true);
    try {
      const profile = await apiJson<Profile>(xeltoSpeakerProfilePath(jobId), {
        method: 'POST',
        body: JSON.stringify({ speaker, name }),
      });
      void client.invalidateQueries({ queryKey: queryKeys.profiles });
      toast.success(xt('dub.speaker_voice_saved', { name: profile.name }), useInClone(profile));
    } catch (error) {
      toast.error(xt('dub.speaker_voice_failed'), { description: describeError(error) });
    } finally {
      setSaving(false);
    }
  };
  return (
    <Button
      size="icon-xs"
      variant="ghost"
      aria-label={label}
      title={label}
      disabled={disabled || saving}
      onClick={save}
      className="shrink-0 text-muted-foreground"
    >
      {saving ? <LoaderCircleIcon className="animate-spin" /> : <BookmarkPlusIcon />}
    </Button>
  );
}
