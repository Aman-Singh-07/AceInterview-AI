import java.util.HashMap;
import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        if (!sc.hasNextInt()) { System.out.println(0); return; }
        int n = sc.nextInt();
        long k = sc.nextLong();
        HashMap<Long, Long> freq = new HashMap<Long, Long>();
        freq.put(0L, 1L);
        long pref = 0, ans = 0;
        for (int i = 0; i < n; i++) {
            pref += sc.nextLong();
            long need = pref - k;
            Long cnt = freq.get(need);
            if (cnt != null) ans += cnt;
            Long cur = freq.get(pref);
            freq.put(pref, cur == null ? 1L : cur + 1L);
        }
        System.out.println(ans);
    }
}
