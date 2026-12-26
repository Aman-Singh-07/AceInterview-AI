const raw = readAll();
const s = raw.replace(/\r?\n$/, '');
let l = 0, r = s.length - 1, ok = true;
function norm(ch) {
  const c = ch.charCodeAt(0);
  if (c >= 48 && c <= 57) return c;
  if (c >= 65 && c <= 90) return c + 32;
  if (c >= 97 && c <= 122) return c;
  return -1;
}
while (l < r) {
  const a = norm(s[l]); if (a < 0) { l++; continue; }
  const b = norm(s[r]); if (b < 0) { r--; continue; }
  if (a !== b) { ok = false; break; }
  l++; r--;
}
console.log(ok ? 'YES' : 'NO');
