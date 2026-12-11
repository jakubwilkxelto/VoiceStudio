// XELTO fork: say what the LLM translator and the Agent are missing (fork plan C1, C2).
//
// Upstream labelled an installed-but-unready LLM engine "Not installed" and the
// greyed Agent pointed only at local CLI agents, although the usual cause is a
// disabled LLM skill. The reason comes from the backend (`xelto_reason` on the
// engine, `backend/xelto/translation_reason.py`).
import { Menu } from '@base-ui/react/menu';
import { useNavigate } from '@tanstack/react-router';
import { SparklesIcon } from 'lucide-react';
import type { TranslationEngine } from '@/features/settings/translation-settings';
import { runRendererTask } from '@/lib/global-error-recovery';
import { useXt } from './i18n';

type Xt = ReturnType<typeof useXt>;

export const LLM_ENGINE = 'openai';

function reasonOf(engine: TranslationEngine | undefined): string | undefined {
  const reason = (engine as { xelto_reason?: unknown } | undefined)?.xelto_reason;
  return typeof reason === 'string' && reason ? reason : undefined;
}

/** Short menu detail for an installed engine that is not ready, or `undefined`. */
export function xeltoEngineDetail(engine: TranslationEngine, xt: Xt): string | undefined {
  if (!engine.installed || engine.ready !== false) return undefined;
  switch (reasonOf(engine)) {
    case 'disabled':
      return xt('llm.reason_disabled');
    case 'no_provider':
      return xt('llm.reason_no_provider');
    case 'unconfigured':
      return xt('llm.reason_unconfigured');
    default:
      return undefined;
  }
}

/** The text of the setup row, or `undefined` when nothing LLM-related needs setting up. */
export function xeltoLlmSetupText(
  engines: TranslationEngine[],
  hasLocalAgents: boolean,
  llmAgentReady: boolean,
  xt: Xt,
): string | undefined {
  const llm = engines.find((engine) => engine.id === LLM_ENGINE);
  const detail = llm ? xeltoEngineDetail(llm, xt) : undefined;
  if (detail) return xt('llm.setup_translator', { reason: detail });
  if (!hasLocalAgents && !llmAgentReady) return xt('llm.setup_agent');
  return undefined;
}

/** Translator-menu row that opens Settings → Models → LLM (providers and skills). */
export function XeltoLlmSetupItem({
  engines,
  hasLocalAgents,
  llmAgentReady,
}: {
  engines: TranslationEngine[];
  hasLocalAgents: boolean;
  llmAgentReady: boolean;
}) {
  const xt = useXt();
  const navigate = useNavigate();
  const text = xeltoLlmSetupText(engines, hasLocalAgents, llmAgentReady, xt);
  if (!text) return null;
  return (
    <Menu.Item
      onClick={() =>
        runRendererTask('Open LLM settings', () =>
          navigate({ to: '/settings/models/$family', params: { family: 'llm' } }),
        )
      }
      className="mx-1 flex cursor-default items-start gap-2 rounded-md px-2 py-1.5 text-xs leading-snug outline-none data-[highlighted]:bg-accent"
    >
      <SparklesIcon aria-hidden="true" className="mt-0.5 size-3.5 shrink-0 text-primary" />
      <span>{text}</span>
    </Menu.Item>
  );
}
