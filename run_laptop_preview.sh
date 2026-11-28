#!/usr/bin/env zsh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
APK_PATH="$REPO_ROOT/android-app/app/build/outputs/apk/debug/app-debug.apk"

export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"

AVD_NAME="nodebox_pixel"
SYS_IMAGE="system-images;android-34;default;arm64-v8a"

# 1. Build APK if missing
if [[ ! -f "$APK_PATH" ]]; then
  echo "[nodebox] APK not found — building debug APK..."
  (cd "$REPO_ROOT/android-app" && ./gradlew assembleDebug --no-daemon)
fi

# 2. Install Apple Silicon emulator + lightweight AOSP arm64 image if missing
if [[ ! -x "$ANDROID_HOME/emulator/emulator" ]] || [[ ! -d "$ANDROID_HOME/system-images/android-34/default/arm64-v8a" ]]; then
  echo "[nodebox] Installing Android Emulator + arm64 system image (one-time setup)..."
  yes | sdkmanager --sdk_root="$ANDROID_HOME" --licenses >/dev/null 2>&1 || true
  sdkmanager --sdk_root="$ANDROID_HOME" "emulator" "$SYS_IMAGE"
fi

# 3. Create Pixel 7 AVD if missing
if ! "$ANDROID_HOME/emulator/emulator" -list-avds | grep -qx "$AVD_NAME"; then
  echo "[nodebox] Creating virtual phone '$AVD_NAME' (Pixel 7)..."
  echo "no" | avdmanager create avd \
    --force \
    --name "$AVD_NAME" \
    --package "$SYS_IMAGE" \
    --device "pixel_7"
fi

# 4. Boot emulator window if no emulator is currently running
RUNNING_EMU="$(adb devices | awk '/^emulator-/{print $1; exit}')"
if [[ -z "$RUNNING_EMU" ]]; then
  echo "[nodebox] Launching '$AVD_NAME' window on your Mac..."
  nohup "$ANDROID_HOME/emulator/emulator" \
    -avd "$AVD_NAME" \
    -netdelay none \
    -netspeed full \
    -no-snapshot-save \
    >/tmp/nodebox_emulator.log 2>&1 &
fi

# 5. Wait until Android PackageManager is fully booted
echo "[nodebox] Waiting for Android OS boot to complete..."
adb wait-for-device
for _ in {1..90}; do
  BOOT_DONE="$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)"
  if [[ "$BOOT_DONE" == "1" ]]; then
    break
  fi
  sleep 2
done

# Unlock lockscreen if needed
adb shell input keyevent 82 >/dev/null 2>&1 || true

# 6. Install & launch nodebox
echo "[nodebox] Installing $APK_PATH..."
adb install -r "$APK_PATH"
echo "[nodebox] Opening nodebox on the emulator screen..."
adb shell am start -n com.nodebox.app/.MainActivity
echo "[nodebox] Ready! Interact with the Pixel window on your Mac."
