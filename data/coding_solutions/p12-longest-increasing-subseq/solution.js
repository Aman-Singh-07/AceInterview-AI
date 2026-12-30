const parts = readAll().trim().split(/\s+/).filter(Boolean);
if (!parts.length) { console.log(0); } else {
  const n = Number(parts[0]);
  const tails = [];
  for (let i = 0; i < n; i++) {
    const x = Number(parts[1 + i]);
    let l = 0, r = tails.length;
    while (l < r) {
      const m = (l + r) >> 1;
      if (tails[m] < x) l = m + 1; else r = m;
    }
    if (l === tails.length) tails.push(x);
    else tails[l] = x;
  }
  console.log(tails.length);
}
