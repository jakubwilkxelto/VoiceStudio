// XELTO fork (G5.2, G5.3): "Step map" and "History" in the Workflows page
// header. The map is everywhere; the run history exists only where server runs
// do (multi-user mode).
import { useState } from 'react';
import { HistoryIcon, MapIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useXt } from './i18n';
import { useXeltoUser } from './session';
import { XeltoRunHistory } from './workflow-history';
import { XeltoStepMap } from './workflow-step-map';

export function XeltoWorkflowHeaderActions({
  disabled,
  workflows,
  onOpenWorkflow,
}: {
  disabled?: boolean;
  workflows: { id: string; name: string }[];
  onOpenWorkflow: (id: string) => void;
}) {
  const xt = useXt();
  const user = useXeltoUser();
  const [map, setMap] = useState(false);
  const [history, setHistory] = useState(false);
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setMap(true)}>
        <MapIcon aria-hidden="true" />
        {xt('workflow_types.map_button')}
      </Button>
      {user && (
        <Button size="sm" variant="outline" disabled={disabled} onClick={() => setHistory(true)}>
          <HistoryIcon aria-hidden="true" />
          {xt('workflow_history.button')}
        </Button>
      )}
      <XeltoStepMap open={map} onClose={() => setMap(false)} />
      {user && (
        <XeltoRunHistory
          open={history}
          onClose={() => setHistory(false)}
          workflows={workflows}
          onOpenWorkflow={onOpenWorkflow}
        />
      )}
    </>
  );
}
