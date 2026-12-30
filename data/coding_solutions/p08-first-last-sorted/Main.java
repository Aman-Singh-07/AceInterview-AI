import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        if (!sc.hasNextInt()) { System.out.println("-1 -1"); return; }
        int n = sc.nextInt();
        long x = sc.nextLong();
        long[] a = new long[n];
        for (int i = 0; i < n; i++) a[i] = sc.nextLong();
        int l = 0, r = n;
        while (l < r) { int m = l + (r - l) / 2; if (a[m] < x) l = m + 1; else r = m; }
        int first = l;
        if (first == n || a[first] != x) { System.out.println("-1 -1"); return; }
        l = first; r = n;
        while (l < r) { int m = l + (r - l) / 2; if (a[m] <= x) l = m + 1; else r = m; }
        System.out.println(first + " " + (l - 1));
    }
}
