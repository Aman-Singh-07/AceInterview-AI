const parts = readAll().trim().split(/\s+/).filter(Boolean);
if (parts.length > 0) {
  const n = Number(parts[0]);
  if (n > 0) {
    const a = new Array(n);
    const ans = new Array(n).fill('NONE');
    for (let i = 0; i < n; i++) a[i] = Number(parts[1 + i]);
    const st = [];
    for (let i = 0; i < n; i++) {
      while (st.length > 0 && a[i] > a[st[st.length - 1]]) {
        ans[st.pop()] = String(a[i]);
      }
      st.push(i);
    }
    console.log(ans.join(' '));
  }
}
