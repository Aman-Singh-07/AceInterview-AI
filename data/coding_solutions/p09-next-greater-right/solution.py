import sys
parts = sys.stdin.read().split()
if parts:
    n = int(parts[0])
    if n > 0:
        a = [int(parts[1 + i]) for i in range(n)]
        ans = ['NONE'] * n
        st = []
        for i, v in enumerate(a):
            while st and v > a[st[-1]]:
                ans[st.pop()] = str(v)
            st.append(i)
        print(' '.join(ans))
