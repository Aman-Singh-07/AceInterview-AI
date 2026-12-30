const parts = readAll().trim().split(/\s+/).filter(Boolean);
if (parts.length < 2) { console.log(-1); } else {
  const R = Number(parts[0]), C = Number(parts[1]);
  const grid = new Uint8Array(R * C);
  for (let i = 0; i < R * C; i++) grid[i] = Number(parts[2 + i]);
  if (grid[0] !== 0 || grid[R * C - 1] !== 0) { console.log(-1); } else if (R === 1 && C === 1) { console.log(0); } else {
    const dist = new Int32Array(R * C).fill(-1);
    const q = new Int32Array(R * C);
    let head = 0, tail = 0;
    dist[0] = 0; q[tail++] = 0;
    const dr = [-1, 1, 0, 0], dc = [0, 0, -1, 1];
    let ans = -1;
    while (head < tail) {
      const cur = q[head++];
      const r = (cur / C) | 0, c = cur - r * C;
      if (r === R - 1 && c === C - 1) { ans = dist[cur]; break; }
      for (let d = 0; d < 4; d++) {
        const nr = r + dr[d], nc = c + dc[d];
        if (nr < 0 || nr >= R || nc < 0 || nc >= C) continue;
        const ni = nr * C + nc;
        if (grid[ni] !== 0 || dist[ni] !== -1) continue;
        dist[ni] = dist[cur] + 1;
        q[tail++] = ni;
      }
    }
    console.log(ans);
  }
}
