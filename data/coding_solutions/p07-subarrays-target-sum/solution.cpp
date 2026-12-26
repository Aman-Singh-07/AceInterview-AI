#include <iostream>
#include <unordered_map>
int main() {
    int n;
    long long k;
    if (!(std::cin >> n >> k)) { std::cout << 0 << '\n'; return 0; }
    std::unordered_map<long long, long long> freq;
    freq.reserve(static_cast<size_t>(n) * 2 + 1);
    freq[0] = 1;
    long long pref = 0, ans = 0, x = 0;
    for (int i = 0; i < n; ++i) {
        std::cin >> x;
        pref += x;
        auto it = freq.find(pref - k);
        if (it != freq.end()) ans += it->second;
        freq[pref]++;
    }
    std::cout << ans << '\n';
    return 0;
}
