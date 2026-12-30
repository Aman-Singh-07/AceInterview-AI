#include <iostream>
#include <vector>
int main() {
    int n;
    long long x;
    if (!(std::cin >> n >> x)) { std::cout << "-1 -1\n"; return 0; }
    std::vector<long long> a(n);
    for (int i = 0; i < n; ++i) std::cin >> a[i];
    int l = 0, r = n;
    while (l < r) { int m = l + (r - l) / 2; if (a[m] < x) l = m + 1; else r = m; }
    int first = l;
    if (first == n || a[first] != x) { std::cout << "-1 -1\n"; return 0; }
    l = first; r = n;
    while (l < r) { int m = l + (r - l) / 2; if (a[m] <= x) l = m + 1; else r = m; }
    std::cout << first << ' ' << (l - 1) << '\n';
    return 0;
}
