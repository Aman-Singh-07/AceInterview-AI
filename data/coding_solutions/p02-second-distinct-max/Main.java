import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        if (!sc.hasNextInt()) { System.out.println("NONE"); return; }
        int n = sc.nextInt();
        boolean has1 = false, has2 = false;
        long m1 = 0, m2 = 0;
        for (int i = 0; i < n; i++) {
            long x = sc.nextLong();
            if (!has1 || x > m1) {
                if (has1) { m2 = m1; has2 = true; }
                m1 = x; has1 = true;
            } else if (x < m1 && (!has2 || x > m2)) {
                m2 = x; has2 = true;
            }
        }
        System.out.println(has2 ? String.valueOf(m2) : "NONE");
    }
}
