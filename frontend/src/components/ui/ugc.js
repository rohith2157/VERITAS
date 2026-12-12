/** The UGC 2018 regulation covers theses and publications, not coursework. Show this next to any level. */
export const UGC_SCOPE_NOTE = 'UGC 2018 levels are a reference scale here. The regulation covers theses, dissertations and publications, not coursework.';

/** Similarity bands follow UGC 2018: up to 10, 40, 60, and above 60 percent. */
export function ugcLevel(score) {
  const s = Number(score) || 0;
  if (s <= 10) return { level: 0, tone: 'ok', label: 'Level 0' };
  if (s <= 40) return { level: 1, tone: 'warn', label: 'Level 1' };
  if (s <= 60) return { level: 2, tone: 'high', label: 'Level 2' };
  return { level: 3, tone: 'danger', label: 'Level 3' };
}
