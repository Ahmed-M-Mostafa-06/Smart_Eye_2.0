/**
 * Centralized emotion mapping.
 *
 * Every emotion label that comes from the backend (or mock API) goes through
 * `mapEmotion()` before it reaches the dashboard or the 3D avatar.
 *
 *  - Labels are normalised (trimmed, lower-cased, punctuation stripped).
 *  - Common variations ("sadness", "Angry", "FEARFUL", "joy" ...) map onto the
 *    five avatar expressions the project supports.
 *  - Unknown labels keep their original text for display, but the avatar falls
 *    back to the Neutral expression (`isKnown: false`).
 *
 * To support a new label variation, add it to the `aliases` list below.
 */

export const EXPRESSIONS = Object.freeze({
  HAPPY: 'happy',
  SAD: 'sad',
  ANGRY: 'angry',
  NEUTRAL: 'neutral',
  FEAR: 'fear',
});

export const EMOTION_META = Object.freeze({
  [EXPRESSIONS.HAPPY]: {
    key: EXPRESSIONS.HAPPY,
    label: 'Happy',
    color: '#facc15',
    description: 'Positive, joyful tone',
    aliases: ['happy', 'happiness', 'joy', 'joyful', 'love', 'excited', 'excitement', 'positive', 'glad', 'cheerful'],
  },
  [EXPRESSIONS.SAD]: {
    key: EXPRESSIONS.SAD,
    label: 'Sad',
    color: '#60a5fa',
    description: 'Sorrowful or low tone',
    aliases: ['sad', 'sadness', 'sorrow', 'grief', 'unhappy', 'depressed', 'down'],
  },
  [EXPRESSIONS.ANGRY]: {
    key: EXPRESSIONS.ANGRY,
    label: 'Angry',
    color: '#f87171',
    description: 'Frustrated or hostile tone',
    aliases: ['angry', 'anger', 'mad', 'rage', 'furious', 'annoyed', 'annoyance', 'frustrated', 'frustration'],
  },
  [EXPRESSIONS.NEUTRAL]: {
    key: EXPRESSIONS.NEUTRAL,
    label: 'Neutral',
    color: '#94a3b8',
    description: 'Calm, factual tone',
    aliases: ['neutral', 'none', 'calm', 'no emotion', 'noemotion', 'other'],
  },
  [EXPRESSIONS.FEAR]: {
    key: EXPRESSIONS.FEAR,
    label: 'Fear',
    color: '#c084fc',
    description: 'Anxious or scared tone',
    aliases: ['fear', 'fearful', 'afraid', 'scared', 'anxious', 'anxiety', 'worried', 'worry', 'nervous', 'terrified', 'panic'],
  },
});

const ALIAS_LOOKUP = Object.values(EMOTION_META).reduce((map, meta) => {
  meta.aliases.forEach((alias) => map.set(alias, meta.key));
  return map;
}, new Map());

/** Lower-case, trim, and drop punctuation / underscores so "Sadness!" → "sadness". */
export function normalizeLabel(label) {
  if (label === null || label === undefined) return '';
  return String(label)
    .trim()
    .toLowerCase()
    .replace(/[_-]+/g, ' ')
    .replace(/[^\p{L}\p{N} ]+/gu, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/**
 * Map any emotion label to an avatar expression.
 * @param {string} rawLabel label as returned by the backend
 * @returns {{ expression: string, isKnown: boolean, displayLabel: string, rawLabel: string, meta: object }}
 */
export function mapEmotion(rawLabel) {
  const normalized = normalizeLabel(rawLabel);
  const compact = normalized.replace(/ /g, '');
  const expression = ALIAS_LOOKUP.get(normalized) ?? ALIAS_LOOKUP.get(compact) ?? null;

  if (expression) {
    const meta = EMOTION_META[expression];
    return { expression, isKnown: true, displayLabel: meta.label, rawLabel: String(rawLabel), meta };
  }

  // Unknown label → show the original text, Neutral face.
  const fallback = EMOTION_META[EXPRESSIONS.NEUTRAL];
  return {
    expression: EXPRESSIONS.NEUTRAL,
    isKnown: false,
    displayLabel: rawLabel ? String(rawLabel) : 'Unknown',
    rawLabel: rawLabel ? String(rawLabel) : '',
    meta: { ...fallback, color: '#94a3b8', description: 'Unrecognised label — avatar shows Neutral' },
  };
}

export const EXPRESSION_LIST = [
  EXPRESSIONS.HAPPY,
  EXPRESSIONS.SAD,
  EXPRESSIONS.ANGRY,
  EXPRESSIONS.NEUTRAL,
  EXPRESSIONS.FEAR,
];
