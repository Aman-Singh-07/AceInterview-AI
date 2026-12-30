import sys
parts = sys.stdin.read().split()
if parts:
    n = int(parts[0])
    if n > 0:
        acc = 0
        out = []
        for i in range(1, n + 1):
            acc += int(parts[i])
            out.append(str(acc))
        print(' '.join(out))
