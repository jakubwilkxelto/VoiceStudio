// XELTO fork V2: "My voices" in Gallery. Upstream keeps the user's own voices on
// a separate Saved page, so Gallery (Archetypes, Community, Imports) looked
// read-only: no edit, no delete. This zone reuses that page's list and editor.
import { PencilIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { WorkspacePane } from '@/components/workspace-pane';
import { EditProfile } from '@/features/clone/edit-profile';
import { SavedVoices } from '@/features/clone/voices-sidebar';
import { useProfiles } from '@/hooks/use-profiles';
import { setWorkspace, useWorkspace } from '@/lib/store/workspace';
import { useXt } from './i18n';

export type XeltoGalleryZone = 'mine' | 'archetypes' | 'community' | 'imports';

const ZONES: readonly XeltoGalleryZone[] = ['mine', 'archetypes', 'community', 'imports'];

/** Gallery zones with the fork's "My voices" first. */
export function xeltoGalleryZones<T extends string>(upstream: readonly T[]): (T | 'mine')[] {
  return ['mine', ...upstream.filter((zone) => zone !== 'mine')];
}

/** The zone Gallery opens on: `#/gallery?zone=imports` picks one, otherwise "My voices". */
export function xeltoInitialZone(): XeltoGalleryZone {
  const query = globalThis.location?.hash?.split('?')[1] ?? '';
  const zone = new URLSearchParams(query).get('zone');
  return ZONES.includes(zone as XeltoGalleryZone) ? (zone as XeltoGalleryZone) : 'mine';
}

export function XeltoMyVoices() {
  const { t } = useTranslation();
  const xt = useXt();
  const { editingProfileId } = useWorkspace();
  const profiles = useProfiles();
  const editing = profiles.data?.find((profile) => profile.id === editingProfileId);
  const closeEditor = () => setWorkspace({ editingProfileId: null });
  return (
    <div className="flex min-h-0 flex-1">
      <div className="@container/library min-h-0 min-w-0 flex-1 overflow-y-auto p-4">
        <p className="mb-3 text-xs text-muted-foreground">{xt('gallery_mine.hint')}</p>
        <SavedVoices library onSelected={closeEditor} />
      </div>
      {editing && (
        <WorkspacePane layout="editor" title={t('paneActions.edit')} icon={PencilIcon} onClose={closeEditor}>
          <EditProfile key={editing.id} profile={editing} onDone={closeEditor} />
        </WorkspacePane>
      )}
    </div>
  );
}
