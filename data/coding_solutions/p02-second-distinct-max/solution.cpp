#include <iostream>
int main() {
    int n;
    if (!(std::cin >> n) || n <= 0) { std::cout << "NONE\n"; return 0; }
    bool has1 = false, has2 = false;
    long long m1 = 0, m2 = 0, x = 0;
    for (int i = 0; i < n; ++i) {
        std::cin >> x;
        if (!has1 || x > m1) {
            if (has1) { m2 = m1; has2 = true; }
            m1 = x; has1 = true;
        } else if (x < m1 && (!has2 || x > m2)) {
            m2 = x; has2 = true;
        }
    }
    if (has2) std::cout << m2 << '\n';
    else std::cout << "NONE\n";
    return 0;
}
