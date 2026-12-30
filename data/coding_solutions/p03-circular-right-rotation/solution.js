const parts = readAll().trim().split(/\s+/).filter(Boolean);
if (parts.length >= 2) {
  const n = Number(parts[0]);
  if (n > 0) {
    const k = BigInt(parts[1]);
    const r = Number(k % BigInt(n));
    const a = parts.slice(2, 2 + n);
    const out = new Array(n);
    for (let i = 0; i < n; i++) out[(i + r) % n] = a[i];
    console.log(out.join(' '));
  }
}
