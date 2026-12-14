// Types of the explainer data the docs figure kit records from real runs (scripts/docs_figures/explainer.py
// writes website/src/data/<name>.json). The browser only displays these values; it never computes an answer.

export type Tone = "verdigris" | "carmine" | "indigo" | "saffron" | "graphite";

export interface Segment {
  value: number;
  tone: Tone;
  label: string;
  hatched?: boolean;
}

export interface Bar {
  label: string;
  max: number;
  segments: Segment[];
  limit_label?: string;
}

export interface ExplainerStep {
  title: string;
  text: string;
  bars?: Bar[];
  facts?: [string, string][];
  verdict?: { text: string; tone: Tone };
  /** Anything a specialised explainer draws itself (listen for the `explainer:step` event). */
  state?: Record<string, unknown>;
}

export interface ExplainerScenario {
  id: string;
  label: string;
  summary: string;
  steps: ExplainerStep[];
}

export interface ExplainerData {
  id: string;
  title: string;
  intro: string;
  source: string;
  scenarios: ExplainerScenario[];
}

/**
 * Positions of a bar's segments and limit line, as percentages of the track. The limit (`max`) sits at 72 % when
 * everything fits; when the segments add up to more than `max` (unmet demand) the whole bar is scaled so the
 * overflow still fits in the track, and the limit line moves left. Proportions stay exact.
 */
export function layoutBar(bar: Bar): { limit: number; parts: { left: number; width: number }[] } {
  const total = bar.segments.reduce((sum, s) => sum + s.value, 0);
  const max = Math.max(bar.max, 1e-9);
  const scale = Math.min(72 / max, total > 0 ? 98 / total : Infinity);
  let left = 0;
  const parts = bar.segments.map((s) => {
    const width = s.value * scale;
    const part = { left, width };
    left += width;
    return part;
  });
  return { limit: max * scale, parts };
}

/** The detail of the `explainer:step` CustomEvent dispatched on the explainer's root element. */
export interface ExplainerStepEvent {
  scenario: ExplainerScenario;
  step: ExplainerStep;
  index: number;
}
