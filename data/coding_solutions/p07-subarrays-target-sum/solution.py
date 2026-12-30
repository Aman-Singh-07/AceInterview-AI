import sys
parts = sys.stdin.read().split()
if len(parts) < 2:
    print(0)
else:
    n = int(parts[0])
    k = int(parts[1])
    freq = {0: 1}
    pref = 0
    ans = 0
    for i in range(n):
        pref += int(parts[2 + i])
        ans += freq.get(pref - k, 0)
        freq[pref] = freq.get(pref, 0) + 1
    print(ans)
