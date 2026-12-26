import java.util.Arrays;
import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        if (!sc.hasNextInt()) { System.out.println(-1); return; }
        int R = sc.nextInt();
        int C = sc.nextInt();
        int total = R * C;
        int[] grid = new int[total];
        for (int i = 0; i < total; i++) grid[i] = sc.nextInt();
        if (grid[0] != 0 || grid[total - 1] != 0) { System.out.println(-1); return; }
        if (total == 1) { System.out.println(0); return; }
        int[] dist = new int[total];
        Arrays.fill(dist, -1);
        int[] q = new int[total];
        int head = 0, tail = 0;
        dist[0] = 0; q[tail++] = 0;
        int[] dr = {-1, 1, 0, 0};
        int[] dc = {0, 0, -1, 1};
        while (head < tail) {
            int cur = q[head++];
            if (cur == total - 1) { System.out.println(dist[cur]); return; }
            int r = cur / C;
            int c = cur - r * C;
            for (int d = 0; d < 4; d++) {
                int nr = r + dr[d];
                int nc = c + dc[d];
                if (nr < 0 || nr >= R || nc < 0 || nc >= C) continue;
                int ni = nr * C + nc;
                if (grid[ni] != 0 || dist[ni] != -1) continue;
                dist[ni] = dist[cur] + 1;
                q[tail++] = ni;
            }
        }
        System.out.println(-1);
    }
}
