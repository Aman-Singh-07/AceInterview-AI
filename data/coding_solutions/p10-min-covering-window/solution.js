const lines = readAll().replace(/\r\n/g, '\n').split('\n');
const s = lines[0] || '';
const t = lines[1] || '';
if (!t.length || s.length < t.length) {
  console.log('NONE');
} else {
  const need = new Int32Array(128);
  for (let i = 0; i < t.length; i++) need[t.charCodeAt(i) & 127]++;
  let missing = t.length, l = 0, bestLen = s.length + 1, bestStart = 0;
  for (let r = 0; r < s.length; r++) {
    const c = s.charCodeAt(r) & 127;
    if (need[c] > 0) missing--;
    need[c]--;
    while (missing === 0) {
      const cur = r - l + 1;
      if (cur < bestLen) { bestLen = cur; bestStart = l; }
      const lc = s.charCodeAt(l) & 127;
      need[lc]++;
      if (need[lc] > 0) missing++;
      l++;
    }
  }
  console.log(bestLen > s.length ? 'NONE' : s.slice(bestStart, bestStart + bestLen));
}
