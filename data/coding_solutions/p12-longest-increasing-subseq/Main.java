import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        if (!sc.hasNextInt()) { System.out.println(0); return; }
        int n = sc.nextInt();
        if (n <= 0) { System.out.println(0); return; }
        long[] tails = new long[n];
        int len = 0;
        for (int i = 0; i < n; i++) {
            long x = sc.nextLong();
            int l = 0, r = len;
            while (l < r) {
                int m = (l + r) >>> 1;
                if (tails[m] < x) l = m + 1; else r = m;
            }
            tails[l] = x;
            if (l == len) len++;
        }
        System.out.println(len);
    }
}
