import sys
s = sys.stdin.readline().rstrip('\r\n')
t = sys.stdin.readline().rstrip('\r\n')
if not t or len(s) < len(t):
    print('NONE')
else:
    need = [0] * 128
    for ch in t:
        need[ord(ch) & 127] += 1
    missing = len(t)
    l = 0
    best_len = len(s) + 1
    best_start = 0
    for r, ch in enumerate(s):
        c = ord(ch) & 127
        if need[c] > 0:
            missing -= 1
        need[c] -= 1
        while missing == 0:
            cur = r - l + 1
            if cur < best_len:
                best_len = cur
                best_start = l
            lc = ord(s[l]) & 127
            need[lc] += 1
            if need[lc] > 0:
                missing += 1
            l += 1
    print('NONE' if best_len > len(s) else s[best_start:best_start + best_len])
