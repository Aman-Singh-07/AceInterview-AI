const s = readAll().replace(/\r?\n$/, '');
const last = new Int32Array(256).fill(-1);
let left = 0, best = 0;
for (let r = 0; r < s.length; r++) {
  const code = s.charCodeAt(r) & 255;
  if (last[code] >= left) left = last[code] + 1;
  last[code] = r;
  const len = r - left + 1;
  if (len > best) best = len;
}
console.log(best);
