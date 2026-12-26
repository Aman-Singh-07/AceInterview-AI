#include <iostream>
#include <vector>
int main() {
    int n;
    long long k;
    if (!(std::cin >> n >> k) || n <= 0) return 0;
    std::vector<long long> a(n);
    for (int i = 0; i < n; ++i) std::cin >> a[i];
    int r = static_cast<int>(k % n);
    for (int i = 0; i < n; ++i) {
        if (i) std::cout << ' ';
        std::cout << a[(i - r + n) % n];
    }
    std::cout << '\n';
    return 0;
}
