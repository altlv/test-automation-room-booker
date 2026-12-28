// Forgiving search by name or title (SRCH-08), for lists the page already holds. The server does the same in
// booking/matching.py; tests/match_cases.json holds the examples both must get right. See there for the rules.
export const MAX_LENGTH = 80;

export function words(text) {
  return text.toLowerCase().replaceAll('ß', 'ss').normalize('NFKD').replace(/\p{M}/gu, '').match(/[\p{L}\p{N}]+/gu) || [];
}

function distance(a, b) {
  let last = [];
  let before = [];
  let row = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i += 1) {
    [last, before, row] = [before, row, [i]];
    for (let j = 1; j <= b.length; j += 1) {
      row[j] = Math.min(before[j] + 1, row[j - 1] + 1, before[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) row[j] = Math.min(row[j], last[j - 2] + 1);
    }
  }
  return row[b.length];
}

function near(wanted, word) {
  const allowed = wanted.length < 4 || /\d/.test(wanted + word) ? 0 : wanted.length < 8 ? 1 : 2;
  return allowed > 0 && Math.abs(wanted.length - word.length) <= allowed && distance(wanted, word) <= allowed;
}

/** entries: [[item, searchable text]]. Returns the matching items in their order, and whether they are only similar. */
export function find(entries, text) {
  if (!text.trim()) return { items: entries.map(([item]) => item), similar: false };
  const wanted = words(text);
  const prepared = entries.map(([item, searchable]) => [item, words(searchable)]);
  const pick = (fits) => prepared.filter(([, have]) => wanted.length && wanted.every((w) => have.some((h) => fits(w, h)))).map(([item]) => item);
  const exact = pick((w, h) => h.includes(w));
  if (exact.length) return { items: exact, similar: false };
  const items = pick((w, h) => h.includes(w) || near(w, h));
  return { items, similar: items.length > 0 };
}
