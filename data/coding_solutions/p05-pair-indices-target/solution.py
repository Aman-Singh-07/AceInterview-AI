import sys
parts = sys.stdin.read().split()
out = 'NONE'
if len(parts) >= 2:
    n = int(parts[0])
    target = int(parts[1])
    seen = {}
    for j in range(n):
        v = int(parts[2 + j])
        need = target - v
        if need in seen:
            out = f'{seen[need]} {j}'
            break
        if v not in seen:
            seen[v] = j
print(out)
