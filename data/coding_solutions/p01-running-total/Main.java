import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        if (!sc.hasNextInt()) return;
        int n = sc.nextInt();
        if (n <= 0) return;
        long acc = 0;
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) {
            acc += sc.nextLong();
            if (i > 0) sb.append(' ');
            sb.append(acc);
        }
        System.out.println(sb.toString());
    }
}
