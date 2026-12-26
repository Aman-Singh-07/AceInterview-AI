import java.util.HashMap;
import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        if (!sc.hasNextInt()) return;
        int n = sc.nextInt();
        long target = sc.nextLong();
        HashMap<Long, Integer> seen = new HashMap<Long, Integer>();
        for (int j = 0; j < n; j++) {
            long v = sc.nextLong();
            long need = target - v;
            if (seen.containsKey(need)) {
                System.out.println(seen.get(need) + " " + j);
                return;
            }
            if (!seen.containsKey(v)) seen.put(v, j);
        }
        System.out.println("NONE");
    }
}
