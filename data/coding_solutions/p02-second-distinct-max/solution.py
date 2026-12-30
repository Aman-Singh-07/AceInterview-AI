import sys
parts = sys.stdin.read().split()
if not parts:
    print('NONE')
else:
    n = int(parts[0])
    m1 = None
    m2 = None
    for i in range(1, n + 1):
        x = int(parts[i])
        if m1 is None or x > m1:
            if m1 is not None:
                m2 = m1
            m1 = x
        elif x < m1 and (m2 is None or x > m2):
            m2 = x
    print('NONE' if m2 is None else m2)
