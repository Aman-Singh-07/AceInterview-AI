import sys
parts = sys.stdin.read().split()
if len(parts) >= 2:
    n = int(parts[0])
    if n > 0:
        r = int(parts[1]) % n
        arr = parts[2:2 + n]
        rotated = arr[n - r:] + arr[:n - r] if r else arr
        print(' '.join(rotated))
