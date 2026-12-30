#include <iostream>
#include <vector>
int main() {
    int n;
    if (!(std::cin >> n) || n <= 0) return 0;
    std::vector<long long> a(n), ans(n, 0);
    std::vector<char> has(n, 0);
    for (int i = 0; i < n; ++i) std::cin >> a[i];
    std::vector<int> st;
    st.reserve(n);
    for (int i = 0; i < n; ++i) {
        while (!st.empty() && a[i] > a[st.back()]) {
            int idx = st.back();
            st.pop_back();
            ans[idx] = a[i];
            has[idx] = 1;
        }
        st.push_back(i);
    }
    for (int i = 0; i < n; ++i) {
        if (i) std::cout << ' ';
        if (has[i]) std::cout << ans[i];
        else std::cout << "NONE";
    }
    std::cout << '\n';
    return 0;
}
