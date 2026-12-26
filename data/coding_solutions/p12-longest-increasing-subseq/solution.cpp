#include <algorithm>
#include <iostream>
#include <vector>
int main() {
    int n;
    if (!(std::cin >> n) || n <= 0) { std::cout << 0 << '\n'; return 0; }
    std::vector<long long> tails;
    tails.reserve(n);
    for (int i = 0; i < n; ++i) {
        long long x;
        std::cin >> x;
        auto it = std::lower_bound(tails.begin(), tails.end(), x);
        if (it == tails.end()) tails.push_back(x);
        else *it = x;
    }
    std::cout << tails.size() << '\n';
    return 0;
}
