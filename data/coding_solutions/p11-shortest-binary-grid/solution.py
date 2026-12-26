from collections import deque
import sys
parts = sys.stdin.read().split()
if len(parts) < 2:
    print(-1)
else:
    R, C = int(parts[0]), int(parts[1])
    grid = [int(parts[2 + i]) for i in range(R * C)]
    if grid[0] != 0 or grid[R * C - 1] != 0:
        print(-1)
    elif R == 1 and C == 1:
        print(0)
    else:
        dist = [-1] * (R * C)
        dist[0] = 0
        q = deque([0])
        ans = -1
        while q:
            cur = q.popleft()
            if cur == R * C - 1:
                ans = dist[cur]
                break
            r, c = divmod(cur, C)
            nd = dist[cur] + 1
            if r > 0:
                ni = cur - C
                if grid[ni] == 0 and dist[ni] == -1:
                    dist[ni] = nd; q.append(ni)
            if r + 1 < R:
                ni = cur + C
                if grid[ni] == 0 and dist[ni] == -1:
                    dist[ni] = nd; q.append(ni)
            if c > 0:
                ni = cur - 1
                if grid[ni] == 0 and dist[ni] == -1:
                    dist[ni] = nd; q.append(ni)
            if c + 1 < C:
                ni = cur + 1
                if grid[ni] == 0 and dist[ni] == -1:
                    dist[ni] = nd; q.append(ni)
        print(ans)
