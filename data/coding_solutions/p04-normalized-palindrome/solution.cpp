#include <iostream>
#include <string>
static int normChar(unsigned char c) {
    if (c >= '0' && c <= '9') return c;
    if (c >= 'A' && c <= 'Z') return c + 32;
    if (c >= 'a' && c <= 'z') return c;
    return -1;
}
int main() {
    std::string s;
    std::getline(std::cin, s);
    int l = 0, r = static_cast<int>(s.size()) - 1;
    while (l < r) {
        int a = normChar(static_cast<unsigned char>(s[l]));
        if (a < 0) { ++l; continue; }
        int b = normChar(static_cast<unsigned char>(s[r]));
        if (b < 0) { --r; continue; }
        if (a != b) { std::cout << "NO\n"; return 0; }
        ++l; --r;
    }
    std::cout << "YES\n";
    return 0;
}
