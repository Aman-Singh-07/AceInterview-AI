import java.util.Scanner;
public class Main {
    private static int norm(char c) {
        if (c >= '0' && c <= '9') return c;
        if (c >= 'A' && c <= 'Z') return c + 32;
        if (c >= 'a' && c <= 'z') return c;
        return -1;
    }
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        String s = sc.hasNextLine() ? sc.nextLine() : "";
        int l = 0, r = s.length() - 1;
        while (l < r) {
            int a = norm(s.charAt(l));
            if (a < 0) { l++; continue; }
            int b = norm(s.charAt(r));
            if (b < 0) { r--; continue; }
            if (a != b) { System.out.println("NO"); return; }
            l++; r--;
        }
        System.out.println("YES");
    }
}
