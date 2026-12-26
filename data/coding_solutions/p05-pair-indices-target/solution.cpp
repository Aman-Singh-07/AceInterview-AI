#include <iostream>
#include <unordered_map>
int main() {
    int n;
    long long target;
    if (!(std::cin >> n >> target)) return 0;
    std::unordered_map<long long, int> seen;
    seen.reserve(static_cast<size_t>(n) * 2 + 1);
    for (int j = 0; j < n; ++j) {
        long long v;
        std::cin >> v;
        long long need = target - v;
        auto it = seen.find(need);
        if (it != seen.end()) {
            std::cout << it->second << ' ' << j << '\n';
            return 0;
        }
        if (seen.find(v) == seen.end()) seen[v] = j;
    }
    std::cout << "NONE\n";
    return 0;
}
