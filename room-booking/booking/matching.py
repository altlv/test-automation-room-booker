"""Forgiving search by name or title (SRCH-08). static/js/match.js does the same on the page; tests/match_cases.json holds
the examples both must get right.

Every word looked for must be found in the entry. Exact comes first: capitals and accents do not matter, and part of a word
is enough. Only when nothing matches exactly do near misses count: one wrong, missing, extra or swapped letter in a word
of 4 to 7 letters, two from 8. A word with a digit in it is never guessed: "Room 12" is not "Room 13"."""
import re
import unicodedata

MAX_LENGTH = 80          # the API refuses longer text before it gets here
WORD = re.compile(r'[^\W_]+')


def words(text):
    plain = text.casefold()
    if not plain.isascii():          # most text has no accents to take off, and thousands of titles are read per search
        plain = ''.join(c for c in unicodedata.normalize('NFKD', plain) if not unicodedata.combining(c))
    return WORD.findall(plain)


def distance(a, b):
    """Letters to change, drop, add or swap with their neighbour to get from a to b."""
    before, row = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        before, last, row = row, before, [i]
        for j, y in enumerate(b, 1):
            best = min(before[j] + 1, row[j - 1] + 1, before[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, last[j - 2] + 1)
            row.append(best)
    return row[-1]


def near(wanted, word):
    allowed = 0 if len(wanted) < 4 or re.search(r'\d', wanted + word) else 1 if len(wanted) < 8 else 2
    return allowed > 0 and abs(len(wanted) - len(word)) <= allowed and distance(wanted, word) <= allowed


def find(entries, text):
    """entries: [(item, searchable text)]. Returns (matching items in their order, whether they are only similar)."""
    if not text.strip():
        return [item for item, _ in entries], False
    wanted = words(text)
    prepared = [(item, words(searchable)) for item, searchable in entries]
    exact = [item for item, have in prepared if wanted and all(any(w in h for h in have) for w in wanted)]
    if exact or not wanted:
        return exact, False
    vocabulary = {h for _, have in prepared for h in have}          # each different word is compared once
    fits = {w: {h for h in vocabulary if w in h or near(w, h)} for w in wanted}
    similar = [item for item, have in prepared if all(fits[w].intersection(have) for w in wanted)]
    return similar, bool(similar)
