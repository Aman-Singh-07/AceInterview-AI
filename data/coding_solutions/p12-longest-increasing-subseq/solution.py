import bisect
import sys
parts = sys.stdin.read().split()
if not parts:
    print(0)
else:
    n = int(parts[0])
    tails = []
    for i in range(n):
        x = int(parts[1 + i])
        idx = bisect.bisect_left(tails, x)
        if idx == len(tails):
            tails.append(x)
        else:
            tails[idx] = x
    print(len(tails))
