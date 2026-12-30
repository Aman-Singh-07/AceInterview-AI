import sys
parts = sys.stdin.read().split()
if len(parts) < 2:
    print('-1 -1')
else:
    n = int(parts[0])
    x = int(parts[1])
    a = [int(parts[2 + i]) for i in range(n)]
    l, r = 0, n
    while l < r:
        m = (l + r) // 2
        if a[m] < x:
            l = m + 1
        else:
            r = m
    first = l
    if first == n or a[first] != x:
        print('-1 -1')
    else:
        l, r = first, n
        while l < r:
            m = (l + r) // 2
            if a[m] <= x:
                l = m + 1
            else:
                r = m
        print(f'{first} {l - 1}')
