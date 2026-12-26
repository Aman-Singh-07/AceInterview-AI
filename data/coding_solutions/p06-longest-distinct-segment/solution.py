import sys
s = sys.stdin.readline().rstrip('\r\n')
last = {}
left = 0
best = 0
for r, ch in enumerate(s):
    prev = last.get(ch, -1)
    if prev >= left:
        left = prev + 1
    last[ch] = r
    if r - left + 1 > best:
        best = r - left + 1
print(best)
