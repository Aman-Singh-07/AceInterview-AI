#include <iostream>
#include <vector>
int main() {
    int R, C;
    if (!(std::cin >> R >> C)) { std::cout << -1 << '\n'; return 0; }
    int total = R * C;
    std::vector<int> grid(total);
    for (int i = 0; i < total; ++i) std::cin >> grid[i];
    if (grid[0] != 0 || grid[total - 1] != 0) { std::cout << -1 << '\n'; return 0; }
    if (total == 1) { std::cout << 0 << '\n'; return 0; }
    std::vector<int> dist(total, -1), q(total);
    int head = 0, tail = 0;
    dist[0] = 0; q[tail++] = 0;
    const int dr[4] = {-1, 1, 0, 0};
    const int dc[4] = {0, 0, -1, 1};
    while (head < tail) {
        int cur = q[head++];
        if (cur == total - 1) { std::cout << dist[cur] << '\n'; return 0; }
        int r = cur / C, c = cur - r * C;
        for (int d = 0; d < 4; ++d) {
            int nr = r + dr[d], nc = c + dc[d];
            if (nr < 0 || nr >= R || nc < 0 || nc >= C) continue;
            int ni = nr * C + nc;
            if (grid[ni] != 0 || dist[ni] != -1) continue;
            dist[ni] = dist[cur] + 1;
            q[tail++] = ni;
        }
    }
    std::cout << -1 << '\n';
    return 0;
}
