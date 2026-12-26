#include <iostream>
#include <string>
#include <vector>
int main() {
    std::string s;
    std::getline(std::cin, s);
    std::vector<int> last(256, -1);
    int left = 0, best = 0;
    for (int r = 0; r < static_cast<int>(s.size()); ++r) {
        unsigned char c = static_cast<unsigned char>(s[r]);
        if (last[c] >= left) left = last[c] + 1;
        last[c] = r;
        if (r - left + 1 > best) best = r - left + 1;
    }
    std::cout << best << '\n';
    return 0;
}
