// XELTO fork N3: "Settings | History" beside the Text to Speech script, where
// ElevenLabs keeps them. Upstream has the settings in a popover of the composer
// and the history in the library sidebar; both components are reused here.
import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { HistoryIcon, Settings2Icon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { WorkspacePane } from '@/components/workspace-pane';
import { ProductionSettings } from '@/features/clone/action-bar';
import { RecentTakes } from '@/features/clone/voices-sidebar';
import { useXt } from './i18n';
import { XeltoTtsEnginePicker } from './tts-engine-picker';
import { setXeltoTtsPanel, useReportTtsPanelShown, useXeltoTtsPanel, type TtsPanelTab } from './tts-panel-state';

const TABS = [
  { id: 'settings', icon: Settings2Icon },
  { id: 'history', icon: HistoryIcon },
] as const satisfies readonly { id: TtsPanelTab; icon: typeof HistoryIcon }[];

function useTabLabel(): (id: TtsPanelTab) => string {
  const { t } = useTranslation();
  const xt = useXt();
  return (id) => (id === 'settings' ? t('nav.settings') : xt('tts_panel.history'));
}

/** Header buttons: open the panel on a tab, or close it when that tab is showing. */
export function XeltoTtsPanelButtons({ onOpen }: { onOpen(): void }) {
  const label = useTabLabel();
  const { open, tab } = useXeltoTtsPanel();
  return TABS.map(({ id, icon: Icon }) => {
    const active = open && tab === id;
    return (
      <Button
        key={id}
        variant="ghost"
        size="sm"
        title={label(id)}
        aria-expanded={active}
        onClick={() => {
          if (!active) onOpen();
          setXeltoTtsPanel(!active, id);
        }}
      >
        <Icon data-icon="inline-start" />
        <span className="@max-3xl/clone-header:sr-only">{label(id)}</span>
      </Button>
    );
  });
}

export function XeltoTtsSidePanel({ disabled }: { disabled?: boolean }) {
  return useXeltoTtsPanel().open ? <Panel disabled={disabled} /> : null;
}

function Panel({ disabled }: { disabled?: boolean }) {
  const label = useTabLabel();
  const { tab } = useXeltoTtsPanel();
  const scrollRef = useRef<HTMLDivElement>(null);
  useReportTtsPanelShown();
  const current = TABS.find((item) => item.id === tab)!;
  return (
    <WorkspacePane
      collapsible
      title={label(tab)}
      icon={current.icon}
      onClose={() => setXeltoTtsPanel(false)}
    >
      <Tabs
        value={tab}
        onValueChange={(value) => setXeltoTtsPanel(true, value as TtsPanelTab)}
        className="flex h-full min-h-0 flex-col gap-3"
      >
        <TabsList className="w-full shrink-0">
          {TABS.map(({ id }) => (
            <TabsTrigger key={id} value={id}>
              {label(id)}
            </TabsTrigger>
          ))}
        </TabsList>
        {/* The list measures this element to draw only the rows in view. */}
        <div ref={scrollRef} className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto overscroll-contain">
          <TabsContent value="settings">
            <XeltoTtsEnginePicker disabled={disabled} />
            <ProductionSettings />
          </TabsContent>
          <TabsContent value="history">
            <RecentTakes scrollRef={scrollRef} />
          </TabsContent>
        </div>
      </Tabs>
    </WorkspacePane>
  );
}
