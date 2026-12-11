// XELTO fork: spoken-language choice when importing from a link (fork plan A3).
// The file wizard asks for it; the link form started ASR on Auto with no way to
// say what language the video is in. `ingestDubUrl` already sends
// `sourceLanguage` as `source_lang`, so the picker only has to set it.
import { useTranslation } from 'react-i18next';
import { LanguagePicker } from '@/features/clone/language-picker';
import { DubFieldRow } from '@/features/dub/dub-section';
import { setDubProduction, useDubSession } from '@/features/dub/dub-session';
import { LANG_CODES } from '@shared/utils/languages';

export function XeltoLinkSourceLanguage({ disabled }: { disabled?: boolean }) {
  const { t } = useTranslation();
  const session = useDubSession();
  const auto = t('dub.num_speakers_auto');
  const value = LANG_CODES.find((item) => item.code === session.sourceLanguage)?.label || auto;
  return (
    <DubFieldRow label={t('dub.source_language')}>
      <LanguagePicker
        ariaLabel={t('dub.source_language')}
        value={value}
        options={[auto, ...LANG_CODES.map((item) => item.label)]}
        disabled={disabled}
        onValueChange={(label) =>
          setDubProduction({ sourceLanguage: LANG_CODES.find((item) => item.label === label)?.code })
        }
      />
    </DubFieldRow>
  );
}
