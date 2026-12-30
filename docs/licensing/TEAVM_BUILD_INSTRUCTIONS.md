# TeaVM-Javac Source Build Instructions

These instructions reproduce the four source-built Java WebAssembly artifacts currently bundled in `browser_runner/assets/teavm/`.

## Pinned Inputs

| Component | Source / Coordinate | Exact Identifier |
| --- | --- | --- |
| `teavm-javac` integration | `https://github.com/konsoletyper/teavm-javac` | `b414fa1fa7601ac21c593893a0a3f45607061698` (`teavm-javac-b414fa1f.zip`, SHA-256 `7DC3F0A7F46C1B90D129079531BF3983739801CD56ACEEE320BC267743FA28A3`) |
| OpenJDK `javac` source | `https://github.com/openjdk/jdk21` | `890adb6410dab4606a4f26a942aed02fb2f55387` (`jdk-890adb6410dab4606a4f26a942aed02fb2f55387.zip`, SHA-256 `016BE5201082FB671D8622BED40A0A56C2B8C4B161DA8A6A03B00B2F8A045E46`) |
| TeaVM compiler/classlib | `https://teavm.org/maven/repository` | `org.teavm:*:0.13.0-dev-2` (published `Sun, 15 Jun 2025 14:17:18 GMT`) |
| Build JDK | Eclipse Temurin OpenJDK | `21.0.13.1+2` (`OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip`, SHA-256 `BBEBEA1469996B276683C9299C227B294F85C847039C82633218186A4AD4FBF2`) |
| Gradle | Gradle wrapper (`gradle-wrapper.properties`) | `8.14` (`gradle-8.14-bin.zip`) |
| Patch 1 | `docs/licensing/teavm_patches/archivebuilder-posix-separators.patch` | Normalizes `ArchiveBuilder.java` entry separators (`\` → `/`) for Windows builds |
| Patch 2 | `docs/licensing/teavm_patches/bump-teavm-dev2.patch` | Bumps `gradle/libs.versions.toml` from `0.13.0-dev-1` to `0.13.0-dev-2` (matches upstream commit `1d37e0ff8c7022fb4998fe88bfd6eb2a516d9495` version bump) |

> **Important:** Original unmodified `teavm-javac` and `openjdk/jdk21` archives are preserved separately in the external corresponding-source package; patches are applied as overlays, never silently mixed in.

## Build Steps (Isolated Workspace)

1. Extract `teavm-javac-b414fa1f.zip` into a clean temporary directory outside the repository.
2. Apply both patches from `docs/licensing/teavm_patches/`:
   - `compiler/src/main/java/org/teavm/javac/ArchiveBuilder.java` (`\` → `/`).
   - `gradle/libs.versions.toml` (`teavm = "0.13.0-dev-1"` → `teavm = "0.13.0-dev-2"`).
3. Configure isolated environment variables (`JAVA_HOME` pointing to JDK 21, `GRADLE_USER_HOME` and `TEMP`/`TMP` inside the temporary workspace, zero application secrets in env).
4. Execute:
   ```text
   gradlew.bat :compiler:build --no-daemon
   ```
   *(On Linux/macOS: `./gradlew :compiler:build --no-daemon`; Patch 1 is a safe no-op on POSIX.)*
5. Collect the four outputs:
   - `compiler/build/generated/teavm/wasm-gc/compiler.wasm`
   - `compiler/build/generated/teavm/wasm-gc/compiler.wasm-runtime.js`
   - `compiler/build/classlib/compile-classlib-teavm.bin`
   - `compiler/build/classlib/runtime-classlib-teavm.bin`

## Reproducibility Notes (Honest Classification)

- **Classlib entry contents (`compile-classlib-teavm.bin`):** All `1,442/1,442` class entries match the historical `2025-06-15` `teavm.org/playground/` binary byte-for-byte; outer gzip bytes differ due to directory traversal order.
- **Runtime classlib (`runtime-classlib-teavm.bin`):** `2,125/2,126` entries match the historical `2025-06-15` binary byte-for-byte; only repacked `cldr-json.zip` zip metadata differs (`56,773` vs `56,727` B).
- **WASM runtime JS (`compiler.wasm-runtime.js`):** Matches historical `2025-06-15` JS except one 6-character stack-trace regex change introduced in TeaVM commit `369d5790` (`wasm gc: weaken stack trace pattern`).
- **Compiler WASM (`compiler.wasm`):** Matches historical `2025-06-15` size **exactly** (`4,126,432` B) and all **12 WebAssembly section sizes** identically, with `2,994` differing bytes between offsets `314,165..3,724,039`. Therefore classified honestly as **functionally equivalent (`not bit-for-bit identical`)**.
- **Runtime validation:** Verified `17/17` Java compatibility tests, `cancelOk: true`, and `84/84` curated DSA problem-bank runs in Chrome `159.0.8154.113`, plus `17/17`, `cancelOk: true`, and `21/21` in Edge `159.0.4402.78`.
