const parts = readAll().trim().split(/\s+/).filter(Boolean);
let out = 'NONE';
if (parts.length >= 2) {
  const n = Number(parts[0]);
  const target = BigInt(parts[1]);
  const seen = new Map();
  for (let j = 0; j < n; j++) {
    const v = BigInt(parts[2 + j]);
    const need = target - v;
    if (seen.has(need)) {
      out = seen.get(need) + ' ' + j;
      break;
    }
    if (!seen.has(v)) seen.set(v, j);
  }
}
console.log(out);
