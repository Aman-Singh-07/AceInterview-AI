const parts = readAll().trim().split(/\s+/).filter(Boolean);
if (parts.length < 2) { console.log('-1 -1'); } else {
  const n = Number(parts[0]);
  const x = BigInt(parts[1]);
  const a = new Array(n);
  for (let i = 0; i < n; i++) a[i] = BigInt(parts[2 + i]);
  let l = 0, r = n;
  while (l < r) { const m = (l + r) >> 1; if (a[m] < x) l = m + 1; else r = m; }
  const first = l;
  if (first === n || a[first] !== x) { console.log('-1 -1'); } else {
    l = first; r = n;
    while (l < r) { const m = (l + r) >> 1; if (a[m] <= x) l = m + 1; else r = m; }
    console.log(first + ' ' + (l - 1));
  }
}
