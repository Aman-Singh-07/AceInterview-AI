const parts = readAll().trim().split(/\s+/).filter(Boolean);
let out = 'NONE';
if (parts.length > 0) {
  const n = Number(parts[0]);
  let has1 = false, has2 = false, m1 = 0, m2 = 0;
  for (let i = 1; i <= n; i++) {
    const x = Number(parts[i]);
    if (!has1 || x > m1) {
      if (has1) { m2 = m1; has2 = true; }
      m1 = x; has1 = true;
    } else if (x < m1 && (!has2 || x > m2)) {
      m2 = x; has2 = true;
    }
  }
  if (has2) out = String(m2);
}
console.log(out);
