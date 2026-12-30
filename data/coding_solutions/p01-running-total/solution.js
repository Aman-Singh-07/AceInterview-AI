const parts = readAll().trim().split(/\s+/).filter(Boolean);
if (parts.length > 0) {
  const n = Number(parts[0]);
  if (n > 0) {
    let acc = 0;
    const out = [];
    for (let i = 1; i <= n; i++) {
      acc += Number(parts[i]);
      out.push(String(acc));
    }
    console.log(out.join(' '));
  }
}
