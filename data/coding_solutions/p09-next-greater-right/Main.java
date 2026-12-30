import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        if (!sc.hasNextInt()) return;
        int n = sc.nextInt();
        if (n <= 0) return;
        long[] a = new long[n];
        long[] ans = new long[n];
        boolean[] has = new boolean[n];
        for (int i = 0; i < n; i++) a[i] = sc.nextLong();
        int[] st = new int[n];
        int top = 0;
        for (int i = 0; i < n; i++) {
            while (top > 0 && a[i] > a[st[top - 1]]) {
                int idx = st[--top];
                ans[idx] = a[i];
                has[idx] = true;
            }
            st[top++] = i;
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) {
            if (i > 0) sb.append(' ');
            sb.append(has[i] ? String.valueOf(ans[i]) : "NONE");
        }
        System.out.println(sb.toString());
    }
}
