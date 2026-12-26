import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        String s = sc.hasNextLine() ? sc.nextLine() : "";
        String t = sc.hasNextLine() ? sc.nextLine() : "";
        if (t.isEmpty() || s.length() < t.length()) { System.out.println("NONE"); return; }
        int[] need = new int[128];
        for (int i = 0; i < t.length(); i++) need[t.charAt(i) & 127]++;
        int missing = t.length(), l = 0, bestLen = s.length() + 1, bestStart = 0;
        for (int r = 0; r < s.length(); r++) {
            int c = s.charAt(r) & 127;
            if (need[c] > 0) missing--;
            need[c]--;
            while (missing == 0) {
                int cur = r - l + 1;
                if (cur < bestLen) { bestLen = cur; bestStart = l; }
                int lc = s.charAt(l) & 127;
                need[lc]++;
                if (need[lc] > 0) missing++;
                l++;
            }
        }
        System.out.println(bestLen > s.length() ? "NONE" : s.substring(bestStart, bestStart + bestLen));
    }
}
