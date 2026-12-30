const parts = readAll().trim().split(/\s+/).filter(Boolean);
let ans = 0;
if (parts.length >= 2) {
  const n = Number(parts[0]);
  const k = BigInt(parts[1]);
  const freq = new Map();
  freq.set(0n, 1);
  let pref = 0n;
  for (let i = 0; i < n; i++) {
    pref += BigInt(parts[2 + i]);
    const need = pref - k;
    if (freq.has(need)) ans += freq.get(need);
    freq.set(pref, (freq.get(pref) || 0) + 1);
  }
}
console.log(ans);
