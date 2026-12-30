#include <iostream>
int main() {
    int n;
    if (!(std::cin >> n) || n <= 0) return 0;
    long long acc = 0, x = 0;
    for (int i = 0; i < n; ++i) {
        std::cin >> x;
        acc += x;
        if (i) std::cout << ' ';
        std::cout << acc;
    }
    std::cout << '\n';
    return 0;
}
