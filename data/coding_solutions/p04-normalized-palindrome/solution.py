import sys
s = sys.stdin.readline().rstrip('\r\n')
l, r = 0, len(s) - 1
ok = True
while l < r:
    cl, cr = s[l], s[r]
    if not ('0' <= cl <= '9' or 'a' <= cl <= 'z' or 'A' <= cl <= 'Z'):
        l += 1
        continue
    if not ('0' <= cr <= '9' or 'a' <= cr <= 'z' or 'A' <= cr <= 'Z'):
        r -= 1
        continue
    if cl.lower() != cr.lower():
        ok = False
        break
    l += 1
    r -= 1
print('YES' if ok else 'NO')
