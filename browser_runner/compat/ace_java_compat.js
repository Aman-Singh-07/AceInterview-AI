/**
 * AceInterview Clean-Room Java Compatibility Layer for TeaVM-Javac (Phase 5D-A3)
 *
 * SPDX-License-Identifier: Apache-2.0
 *
 * Independent clean-room implementation (zero code copied from any third-party
 * playground or proprietary website). Works around verified gaps in the prebuilt
 * `teavm.org/playground/` TeaVM `0.13.0-dev-2` Wasm-GC classlib (source-built in closure):
 *   1. `java.util.Scanner` is absent from `compile-classlib-teavm.bin`.
 *   2. `java.lang.System.setIn` is absent.
 *   3. `java.io.InputStreamReader` / `CharsetDecoder` triggers `TByteBuffer.@JSByRef`,
 *      which is rejected by TeaVM's Wasm-GC backend.
 *   4. `System.out.printf` / `String.format` trigger internal errors in `compiler.wasm`.
 *   5. `StringBuilder.append(Integer)` can hit overload ambiguity on boxed returns.
 *
 * Design:
 *   - Pure Java classes placed in default package (`__AceCompat.java`) to avoid
 *     nested-package filename issues observed in `teavm-javac`.
 *   - Pure Java UTF-8 encoder/decoder (zero `java.nio.ByteBuffer`, zero `@JSByRef`).
 *   - Comment/string/char-literal-aware token-level source adapter that preserves
 *     exact line counts (`\n`) so `javac` diagnostics keep accurate line numbers.
 */

export function encodeJavaInputChunks(rawStdin, chunkSize = 4000) {
  const s = typeof rawStdin === 'string' ? rawStdin : '';
  const chunks = [];
  for (let i = 0; i < s.length; i += chunkSize) {
    // Avoid splitting a UTF-16 surrogate pair across chunks
    let end = Math.min(i + chunkSize, s.length);
    if (end < s.length) {
      const code = s.charCodeAt(end - 1);
      if (code >= 0xd800 && code <= 0xdbff) end--;
    }
    const part = s.slice(i, end);
    i = end - chunkSize; // loop adds chunkSize
    let escaped = '';
    for (let j = 0; j < part.length; j++) {
      const ch = part.charCodeAt(j);
      if (ch === 0x5c) escaped += '\\\\';
      else if (ch === 0x22) escaped += '\\"';
      else if (ch === 0x0a) escaped += '\\n';
      else if (ch === 0x0d) escaped += '\\r';
      else if (ch === 0x09) escaped += '\\t';
      else if (ch < 0x20 || ch === 0x7f) escaped += '\\u' + ch.toString(16).padStart(4, '0');
      else escaped += part[j];
    }
    chunks.push(escaped);
  }
  return chunks;
}

export function buildAceCompatJavaSource(rawStdin) {
  const chunks = encodeJavaInputChunks(rawStdin);
  const chunkLines = chunks.length
    ? chunks.map((c) => `        sb.append("${c}");`).join('\n')
    : '        // empty stdin';

  return `import java.io.IOException;
import java.io.InputStream;
import java.io.Reader;
import java.util.NoSuchElementException;

final class __AceStdio {
    private static final String RAW_INPUT;
    private static final byte[] UTF8_BYTES;
    static final InputStream IN;

    static {
        StringBuilder sb = new StringBuilder();
${chunkLines}
        RAW_INPUT = sb.toString();
        UTF8_BYTES = toUtf8(RAW_INPUT);
        IN = new __AceByteInputStream(UTF8_BYTES);
    }

    private static byte[] toUtf8(String s) {
        int n = s.length();
        // Worst-case 3 bytes per UTF-16 code unit (surrogate pairs take 4 for 2 units)
        byte[] tmp = new byte[n * 3];
        int p = 0;
        for (int i = 0; i < n; i++) {
            char c = s.charAt(i);
            if (c < 0x80) {
                tmp[p++] = (byte) c;
            } else if (c < 0x800) {
                tmp[p++] = (byte) (0xC0 | (c >> 6));
                tmp[p++] = (byte) (0x80 | (c & 0x3F));
            } else if (c >= 0xD800 && c <= 0xDBFF && i + 1 < n) {
                char c2 = s.charAt(i + 1);
                if (c2 >= 0xDC00 && c2 <= 0xDFFF) {
                    int cp = 0x10000 + (((c - 0xD800) << 10) | (c2 - 0xDC00));
                    tmp[p++] = (byte) (0xF0 | (cp >> 18));
                    tmp[p++] = (byte) (0x80 | ((cp >> 12) & 0x3F));
                    tmp[p++] = (byte) (0x80 | ((cp >> 6) & 0x3F));
                    tmp[p++] = (byte) (0x80 | (cp & 0x3F));
                    i++;
                } else {
                    tmp[p++] = (byte) '?';
                }
            } else {
                tmp[p++] = (byte) (0xE0 | (c >> 12));
                tmp[p++] = (byte) (0x80 | ((c >> 6) & 0x3F));
                tmp[p++] = (byte) (0x80 | (c & 0x3F));
            }
        }
        byte[] out = new byte[p];
        System.arraycopy(tmp, 0, out, 0, p);
        return out;
    }

    static void printf(String fmt, Object... args) {
        System.out.print(__AceFormatter.format(fmt, args));
    }

    static String getRawInput() {
        return RAW_INPUT;
    }
}

final class __AceByteInputStream extends InputStream {
    private final byte[] data;
    private int pos = 0;

    __AceByteInputStream(byte[] data) {
        this.data = data;
    }

    @Override
    public int read() throws IOException {
        if (pos >= data.length) return -1;
        return data[pos++] & 0xFF;
    }

    @Override
    public int read(byte[] b, int off, int len) throws IOException {
        if (b == null) throw new NullPointerException();
        if (off < 0 || len < 0 || len > b.length - off) throw new IndexOutOfBoundsException();
        if (len == 0) return 0;
        if (pos >= data.length) return -1;
        int n = Math.min(len, data.length - pos);
        System.arraycopy(data, pos, b, off, n);
        pos += n;
        return n;
    }

    @Override
    public int available() throws IOException {
        return Math.max(0, data.length - pos);
    }

    @Override
    public void close() throws IOException {
    }
}

final class __AceInputStreamReader extends Reader {
    private final InputStream in;
    private boolean closed = false;

    __AceInputStreamReader(InputStream in) {
        this.in = in;
    }

    __AceInputStreamReader(InputStream in, String charsetName) {
        this.in = in;
    }

    @Override
    public int read() throws IOException {
        if (closed) throw new IOException("Stream closed");
        int b1 = in.read();
        if (b1 < 0) return -1;
        if (b1 < 0x80) return b1;
        if ((b1 & 0xE0) == 0xC0) {
            int b2 = in.read();
            if (b2 < 0) return '?';
            return ((b1 & 0x1F) << 6) | (b2 & 0x3F);
        }
        if ((b1 & 0xF0) == 0xE0) {
            int b2 = in.read();
            int b3 = in.read();
            if (b2 < 0 || b3 < 0) return '?';
            return ((b1 & 0x0F) << 12) | ((b2 & 0x3F) << 6) | (b3 & 0x3F);
        }
        // 4-byte UTF-8 fallback replacement (BMP char)
        if ((b1 & 0xF8) == 0xF0) {
            in.read(); in.read(); in.read();
            return '?';
        }
        return b1;
    }

    @Override
    public int read(char[] cbuf, int off, int len) throws IOException {
        if (closed) throw new IOException("Stream closed");
        if (len == 0) return 0;
        int count = 0;
        for (int i = 0; i < len; i++) {
            int c = read();
            if (c < 0) return count == 0 ? -1 : count;
            cbuf[off + i] = (char) c;
            count++;
        }
        return count;
    }

    @Override
    public void close() throws IOException {
        closed = true;
        in.close();
    }
}

final class __AceScanner {
    private final String text;
    private int pos = 0;
    private boolean closed = false;

    __AceScanner(InputStream in) {
        if (in == __AceStdio.IN) {
            this.text = __AceStdio.getRawInput();
        } else {
            this.text = readAllFromStream(in);
        }
    }

    __AceScanner(String src) {
        this.text = src == null ? "" : src;
    }

    private static String readAllFromStream(InputStream in) {
        try {
            StringBuilder sb = new StringBuilder();
            __AceInputStreamReader r = new __AceInputStreamReader(in);
            int c;
            while ((c = r.read()) >= 0) sb.append((char) c);
            return sb.toString();
        } catch (IOException e) {
            return "";
        }
    }

    private void ensureOpen() {
        if (closed) throw new IllegalStateException("Scanner closed");
    }

    private static boolean isWs(char c) {
        return c == ' ' || c == '\\t' || c == '\\n' || c == '\\r' || c == '\\f' || c == 0x0B;
    }

    private int nextTokenStart(int from) {
        int i = from;
        int n = text.length();
        while (i < n && isWs(text.charAt(i))) i++;
        return i;
    }

    private String peekToken() {
        ensureOpen();
        int start = nextTokenStart(pos);
        int n = text.length();
        if (start >= n) return null;
        int end = start;
        while (end < n && !isWs(text.charAt(end))) end++;
        return text.substring(start, end);
    }

    public boolean hasNext() {
        ensureOpen();
        return nextTokenStart(pos) < text.length();
    }

    public boolean hasNextLine() {
        ensureOpen();
        return pos < text.length();
    }

    public String next() {
        ensureOpen();
        int start = nextTokenStart(pos);
        int n = text.length();
        if (start >= n) throw new NoSuchElementException();
        int end = start;
        while (end < n && !isWs(text.charAt(end))) end++;
        pos = end;
        return text.substring(start, end);
    }

    public String nextLine() {
        ensureOpen();
        int n = text.length();
        if (pos >= n) throw new NoSuchElementException();
        int start = pos;
        while (pos < n && text.charAt(pos) != '\\n' && text.charAt(pos) != '\\r') pos++;
        String line = text.substring(start, pos);
        if (pos < n) {
            if (text.charAt(pos) == '\\r' && pos + 1 < n && text.charAt(pos + 1) == '\\n') pos += 2;
            else pos++;
        }
        return line;
    }

    public boolean hasNextInt() {
        String tok = peekToken();
        if (tok == null) return false;
        try { Integer.parseInt(tok); return true; } catch (NumberFormatException e) { return false; }
    }

    public int nextInt() {
        String tok = peekToken();
        if (tok == null) throw new NoSuchElementException();
        try {
            int v = Integer.parseInt(tok);
            next();
            return v;
        } catch (NumberFormatException e) {
            throw new RuntimeException("InputMismatchException: expected int, got '" + tok + "'");
        }
    }

    public boolean hasNextLong() {
        String tok = peekToken();
        if (tok == null) return false;
        try { Long.parseLong(tok); return true; } catch (NumberFormatException e) { return false; }
    }

    public long nextLong() {
        String tok = peekToken();
        if (tok == null) throw new NoSuchElementException();
        try {
            long v = Long.parseLong(tok);
            next();
            return v;
        } catch (NumberFormatException e) {
            throw new RuntimeException("InputMismatchException: expected long, got '" + tok + "'");
        }
    }

    public boolean hasNextDouble() {
        String tok = peekToken();
        if (tok == null) return false;
        try { Double.parseDouble(tok); return true; } catch (NumberFormatException e) { return false; }
    }

    public double nextDouble() {
        String tok = peekToken();
        if (tok == null) throw new NoSuchElementException();
        try {
            double v = Double.parseDouble(tok);
            next();
            return v;
        } catch (NumberFormatException e) {
            throw new RuntimeException("InputMismatchException: expected double, got '" + tok + "'");
        }
    }

    public float nextFloat() {
        String tok = peekToken();
        if (tok == null) throw new NoSuchElementException();
        try {
            float v = Float.parseFloat(tok);
            next();
            return v;
        } catch (NumberFormatException e) {
            throw new RuntimeException("InputMismatchException: expected float, got '" + tok + "'");
        }
    }

    public void close() {
        closed = true;
    }
}

final class __AceFormatter {
    static String format(String fmt, Object... args) {
        if (fmt == null) return "null";
        StringBuilder out = new StringBuilder();
        int argIdx = 0;
        int n = fmt.length();
        for (int i = 0; i < n; i++) {
            char c = fmt.charAt(i);
            if (c != '%' || i + 1 >= n) {
                out.append(c);
                continue;
            }
            i++;
            if (fmt.charAt(i) == '%') { out.append('%'); continue; }
            if (fmt.charAt(i) == 'n') { out.append('\\n'); continue; }

            boolean leftAlign = false;
            boolean zeroPad = false;
            boolean grouping = false;
            while (i < n) {
                char f = fmt.charAt(i);
                if (f == '-') { leftAlign = true; i++; }
                else if (f == '0') { zeroPad = true; i++; }
                else if (f == ',') { grouping = true; i++; }
                else break;
            }
            int width = 0;
            while (i < n && fmt.charAt(i) >= '0' && fmt.charAt(i) <= '9') {
                width = width * 10 + (fmt.charAt(i) - '0');
                i++;
            }
            int precision = -1;
            if (i < n && fmt.charAt(i) == '.') {
                i++;
                precision = 0;
                while (i < n && fmt.charAt(i) >= '0' && fmt.charAt(i) <= '9') {
                    precision = precision * 10 + (fmt.charAt(i) - '0');
                    i++;
                }
            }
            if (i >= n) break;
            char spec = fmt.charAt(i);
            Object val = (args != null && argIdx < args.length) ? args[argIdx++] : null;
            String rendered;
            switch (spec) {
                case 's':
                    rendered = val == null ? "null" : String.valueOf(val);
                    if (precision >= 0 && rendered.length() > precision) rendered = rendered.substring(0, precision);
                    break;
                case 'd': {
                    long lv = val instanceof Number ? ((Number) val).longValue() : Long.parseLong(String.valueOf(val));
                    rendered = grouping ? groupInt(lv) : Long.toString(lv);
                    break;
                }
                case 'x':
                case 'X': {
                    long lv = val instanceof Number ? ((Number) val).longValue() : Long.parseLong(String.valueOf(val));
                    String hex = Long.toHexString(lv);
                    rendered = spec == 'X' ? hex.toUpperCase() : hex;
                    break;
                }
                case 'f': {
                    double dv = val instanceof Number ? ((Number) val).doubleValue() : Double.parseDouble(String.valueOf(val));
                    int dec = precision < 0 ? 6 : precision;
                    rendered = formatFixed(dv, dec, grouping);
                    break;
                }
                case 'c':
                    rendered = val instanceof Character ? String.valueOf(((Character) val).charValue()) : String.valueOf(val);
                    break;
                case 'b':
                    rendered = val == null ? "false" : (val instanceof Boolean ? String.valueOf(((Boolean) val).booleanValue()) : "true");
                    break;
                default:
                    rendered = val == null ? "null" : String.valueOf(val);
                    break;
            }
            if (rendered.length() < width) {
                int pad = width - rendered.length();
                char pc = (!leftAlign && zeroPad && (spec == 'd' || spec == 'f' || spec == 'x' || spec == 'X')) ? '0' : ' ';
                if (leftAlign) {
                    out.append(rendered);
                    for (int k = 0; k < pad; k++) out.append(' ');
                } else {
                    if (pc == '0' && rendered.startsWith("-")) {
                        out.append('-');
                        for (int k = 0; k < pad; k++) out.append('0');
                        out.append(rendered.substring(1));
                    } else {
                        for (int k = 0; k < pad; k++) out.append(pc);
                        out.append(rendered);
                    }
                }
            } else {
                out.append(rendered);
            }
        }
        return out.toString();
    }

    private static String groupInt(long v) {
        boolean neg = v < 0;
        String s = neg ? Long.toString(-v) : Long.toString(v);
        StringBuilder sb = new StringBuilder();
        int len = s.length();
        for (int i = 0; i < len; i++) {
            if (i > 0 && (len - i) % 3 == 0) sb.append(',');
            sb.append(s.charAt(i));
        }
        return neg ? "-" + sb.toString() : sb.toString();
    }

    private static String formatFixed(double v, int decimals, boolean grouping) {
        if (Double.isNaN(v)) return "NaN";
        if (Double.isInfinite(v)) return v < 0 ? "-Infinity" : "Infinity";
        boolean neg = v < 0;
        double abs = neg ? -v : v;
        double scale = 1.0;
        for (int i = 0; i < decimals; i++) scale *= 10.0;
        long rounded = Math.round(abs * scale);
        long intPart = decimals == 0 ? rounded : rounded / (long) scale;
        String intStr = grouping ? groupInt(intPart) : Long.toString(intPart);
        String res;
        if (decimals == 0) {
            res = intStr;
        } else {
            long fracPart = rounded % (long) scale;
            String fracStr = Long.toString(fracPart);
            StringBuilder sb = new StringBuilder();
            sb.append(intStr).append('.');
            for (int i = fracStr.length(); i < decimals; i++) sb.append('0');
            sb.append(fracStr);
            res = sb.toString();
        }
        return neg ? "-" + res : res;
    }
}
`;
}

/**
 * Comment/string/char-literal-aware Java source adapter.
 * Preserves exact newline count so `javac` diagnostics report accurate line numbers.
 */
export function adaptJavaSourceForTeaVM(source) {
  const src = String(source || '');
  const tokens = [];
  let i = 0;
  const n = src.length;

  while (i < n) {
    const ch = src[i];
    // Line comment
    if (ch === '/' && src[i + 1] === '/') {
      const start = i;
      i += 2;
      while (i < n && src[i] !== '\n') i++;
      tokens.push({ kind: 'comment', text: src.slice(start, i) });
      continue;
    }
    // Block comment
    if (ch === '/' && src[i + 1] === '*') {
      const start = i;
      i += 2;
      while (i < n && !(src[i] === '*' && src[i + 1] === '/')) i++;
      if (i < n) i += 2;
      tokens.push({ kind: 'comment', text: src.slice(start, i) });
      continue;
    }
    // String or text block literal
    if (ch === '"') {
      const start = i;
      if (src.slice(i, i + 3) === '"""') {
        i += 3;
        while (i < n && src.slice(i, i + 3) !== '"""') {
          if (src[i] === '\\' && i + 1 < n) i += 2;
          else i++;
        }
        if (i < n) i += 3;
      } else {
        i++;
        while (i < n && src[i] !== '"') {
          if (src[i] === '\\' && i + 1 < n) i += 2;
          else i++;
        }
        if (i < n) i++;
      }
      tokens.push({ kind: 'str', text: src.slice(start, i) });
      continue;
    }
    // Char literal
    if (ch === "'") {
      const start = i;
      i++;
      while (i < n && src[i] !== "'") {
        if (src[i] === '\\' && i + 1 < n) i += 2;
        else i++;
      }
      if (i < n) i++;
      tokens.push({ kind: 'char', text: src.slice(start, i) });
      continue;
    }
    // Identifier
    if (/[A-Za-z_$]/.test(ch)) {
      const start = i;
      i++;
      while (i < n && /[A-Za-z0-9_$]/.test(src[i])) i++;
      tokens.push({ kind: 'id', text: src.slice(start, i) });
      continue;
    }
    // Whitespace
    if (/\s/.test(ch)) {
      const start = i;
      i++;
      while (i < n && /\s/.test(src[i])) i++;
      tokens.push({ kind: 'ws', text: src.slice(start, i) });
      continue;
    }
    tokens.push({ kind: 'sym', text: ch });
    i++;
  }

  // Helper: peek next non-whitespace/non-comment token index
  const nextSig = (idx) => {
    let k = idx + 1;
    while (k < tokens.length && (tokens[k].kind === 'ws' || tokens[k].kind === 'comment')) k++;
    return k < tokens.length ? k : -1;
  };
  const prevSig = (idx) => {
    let k = idx - 1;
    while (k >= 0 && (tokens[k].kind === 'ws' || tokens[k].kind === 'comment')) k--;
    return k >= 0 ? k : -1;
  };

  // Detect whether `Scanner` / `InputStreamReader` are imported from standard java packages
  let usesJavaUtilScanner = false;
  let usesJavaIoISR = false;
  for (let idx = 0; idx < tokens.length; idx++) {
    if (tokens[idx].kind === 'id' && tokens[idx].text === 'import') {
      let line = '';
      let k = idx + 1;
      while (k < tokens.length && tokens[k].text !== ';') {
        if (tokens[k].kind !== 'ws' && tokens[k].kind !== 'comment') line += tokens[k].text;
        k++;
      }
      if (line === 'java.util.Scanner' || line === 'java.util.*') usesJavaUtilScanner = true;
      if (line === 'java.io.InputStreamReader' || line === 'java.io.*') usesJavaIoISR = true;
    }
  }

  // Strip `import java.util.Scanner;` and `import java.io.InputStreamReader;` cleanly (preserving newlines!)
  // and replace `java.util.Scanner`, `Scanner`, `java.io.InputStreamReader`, `InputStreamReader`,
  // `System.in`, `System.out.printf`, and `String.format`.
  const out = [];
  for (let idx = 0; idx < tokens.length; idx++) {
    const tok = tokens[idx];

    // Remove `import java.util.Scanner;` (keep whitespace/newlines)
    if (tok.kind === 'id' && tok.text === 'import') {
      let line = '';
      let k = idx + 1;
      while (k < tokens.length && tokens[k].text !== ';') {
        if (tokens[k].kind !== 'ws' && tokens[k].kind !== 'comment') line += tokens[k].text;
        k++;
      }
      if (k < tokens.length && (line === 'java.util.Scanner' || line === 'java.io.InputStreamReader')) {
        // Skip import statement up to ';' while retaining any newlines inside it
        const skipped = tokens.slice(idx, k + 1).map((t) => t.text).join('');
        out.push(skipped.replace(/[^\n]/g, ''));
        idx = k;
        continue;
      }
    }

    // Qualified `java.util.Scanner` -> `__AceScanner`
    if (tok.kind === 'id' && tok.text === 'java') {
      const i1 = nextSig(idx);
      const i2 = i1 >= 0 ? nextSig(i1) : -1;
      const i3 = i2 >= 0 ? nextSig(i2) : -1;
      const i4 = i3 >= 0 ? nextSig(i3) : -1;
      if (
        i4 >= 0 &&
        tokens[i1].text === '.' && tokens[i2].text === 'util' &&
        tokens[i3].text === '.' && tokens[i4].text === 'Scanner'
      ) {
        out.push('__AceScanner');
        idx = i4;
        continue;
      }
      if (
        i4 >= 0 &&
        tokens[i1].text === '.' && tokens[i2].text === 'io' &&
        tokens[i3].text === '.' && tokens[i4].text === 'InputStreamReader'
      ) {
        out.push('__AceInputStreamReader');
        idx = i4;
        continue;
      }
    }

    // `System.in` -> `__AceStdio.IN` and `System.out.printf` -> `__AceStdio.printf`
    if (tok.kind === 'id' && tok.text === 'System') {
      const i1 = nextSig(idx);
      const i2 = i1 >= 0 ? nextSig(i1) : -1;
      if (i2 >= 0 && tokens[i1].text === '.' && tokens[i2].text === 'in') {
        out.push('__AceStdio.IN');
        idx = i2;
        continue;
      }
      const i3 = i2 >= 0 ? nextSig(i2) : -1;
      const i4 = i3 >= 0 ? nextSig(i3) : -1;
      if (
        i4 >= 0 &&
        tokens[i1].text === '.' && tokens[i2].text === 'out' &&
        tokens[i3].text === '.' && tokens[i4].text === 'printf'
      ) {
        out.push('__AceStdio.printf');
        idx = i4;
        continue;
      }
    }

    // `String.format` -> `__AceFormatter.format`
    if (tok.kind === 'id' && tok.text === 'String') {
      const i1 = nextSig(idx);
      const i2 = i1 >= 0 ? nextSig(i1) : -1;
      if (i2 >= 0 && tokens[i1].text === '.' && tokens[i2].text === 'format') {
        out.push('__AceFormatter.format');
        idx = i2;
        continue;
      }
    }

    // Bare `Scanner` -> `__AceScanner` (when imported from java.util.Scanner or java.util.*)
    if (tok.kind === 'id' && tok.text === 'Scanner' && usesJavaUtilScanner) {
      const prev = prevSig(idx);
      if (!(prev >= 0 && tokens[prev].text === '.')) {
        out.push('__AceScanner');
        continue;
      }
    }

    // Bare `InputStreamReader` -> `__AceInputStreamReader` (when imported from java.io)
    if (tok.kind === 'id' && tok.text === 'InputStreamReader' && usesJavaIoISR) {
      const prev = prevSig(idx);
      if (!(prev >= 0 && tokens[prev].text === '.')) {
        out.push('__AceInputStreamReader');
        continue;
      }
    }

    out.push(tok.text);
  }

  return out.join('');
}
