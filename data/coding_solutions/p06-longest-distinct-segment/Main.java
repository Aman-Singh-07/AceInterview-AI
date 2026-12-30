import java.util.Arrays;
import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        String s = sc.hasNextLine() ? sc.nextLine() : "";
        int[] last = new int[256];
        Arrays.fill(last, -1);
        int left = 0, best = 0;
        for (int r = 0; r < s.length(); r++) {
            int c = s.charAt(r) & 255;
            if (last[c] >= left) left = last[c] + 1;
            last[c] = r;
            int len = r - left + 1;
            if (len > best) best = len;
        }
        System.out.println(best);
    }
}
