#include <iostream>
#include <string>
int main() {
    std::string s, t;
    std::getline(std::cin, s);
    std::getline(std::cin, t);
    if (t.empty() || s.size() < t.size()) { std::cout << "NONE\n"; return 0; }
    int need[128] = {0};
    for (unsigned char ch : t) need[ch & 127]++;
    int missing = static_cast<int>(t.size());
    int l = 0, bestLen = static_cast<int>(s.size()) + 1, bestStart = 0;
    for (int r = 0; r < static_cast<int>(s.size()); ++r) {
        int c = static_cast<unsigned char>(s[r]) & 127;
        if (need[c] > 0) --missing;
        --need[c];
        while (missing == 0) {
            int cur = r - l + 1;
            if (cur < bestLen) { bestLen = cur; bestStart = l; }
            int lc = static_cast<unsigned char>(s[l]) & 127;
            ++need[lc];
            if (need[lc] > 0) ++missing;
            ++l;
        }
    }
    if (bestLen > static_cast<int>(s.size())) std::cout << "NONE\n";
    else std::cout << s.substr(bestStart, bestLen) << '\n';
    return 0;
}
