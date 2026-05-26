#!/usr/bin/env python3
"""
Patch global OpenClaude npm install for Vietnamese Telex/IME input.

Fixes the case where an IME sends DEL (0x7f) + replacement text in the same
input chunk, e.g. typing Telex "vi duj" can become "vi d" instead of "vi dụ".

Works on Windows, macOS, and Linux.

Usage:
  python fix_openclaude_telex.py
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


PATCH_MARKER = "OpenClaude Vietnamese Telex IME patch"
SYSTEM = platform.system()  # "Windows", "Darwin", "Linux"


def npm_root_global() -> Path | None:
    """Return the global npm root directory, or None."""
    npm = shutil.which("npm")
    if npm:
        try:
            out = subprocess.check_output(
                [npm, "root", "-g"],
                text=True,
                stderr=subprocess.STDOUT,
            ).strip()
            if out:
                return Path(out)
        except Exception:
            pass
    return None


def _default_npm_root() -> Path:
    """Platform-specific fallback when `npm root -g` is unavailable."""
    if SYSTEM == "Windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "npm" / "node_modules"
        return Path.home() / "AppData" / "Roaming" / "npm" / "node_modules"

    # macOS / Linux
    home = Path.home()
    # Check common global install locations
    candidates = [
        Path("/usr/local/lib/node_modules"),
        Path("/opt/homebrew/lib/node_modules"),
        home / ".npm-global" / "lib" / "node_modules",
        home / ".local" / "lib" / "node_modules",
        home / ".nvm" / "versions",
    ]
    for candidate in candidates:
        # For .nvm, look deeper
        if candidate.name == "versions":
            nvm_dirs = sorted(candidate.glob("node_v*/lib/node_modules"))
            if nvm_dirs:
                return nvm_dirs[-1]
        elif candidate.exists():
            return candidate
    return candidates[0]  # fallback to /usr/local/lib/node_modules


def find_cli_bundle() -> Path:
    npm_root = npm_root_global()

    candidates: list[Path] = []
    if npm_root:
        candidates.append(npm_root / "@gitlawb" / "openclaude" / "dist" / "cli.mjs")

    # Platform-specific fallbacks
    if SYSTEM == "Windows":
        candidates.append(
            Path(os.environ.get("APPDATA", ""))
            / "npm"
            / "node_modules"
            / "@gitlawb"
            / "openclaude"
            / "dist"
            / "cli.mjs"
        )
        candidates.append(
            Path.home()
            / "AppData"
            / "Roaming"
            / "npm"
            / "node_modules"
            / "@gitlawb"
            / "openclaude"
            / "dist"
            / "cli.mjs"
        )
    else:
        # macOS / Linux brew / npm global fallbacks
        candidates.extend([
            Path("/usr/local/lib/node_modules")
            / "@gitlawb" / "openclaude" / "dist" / "cli.mjs",
            Path("/opt/homebrew/lib/node_modules")
            / "@gitlawb" / "openclaude" / "dist" / "cli.mjs",
            Path.home()
            / ".npm-global" / "lib" / "node_modules"
            / "@gitlawb" / "openclaude" / "dist" / "cli.mjs",
            Path.home()
            / ".local" / "lib" / "node_modules"
            / "@gitlawb" / "openclaude" / "dist" / "cli.mjs",
        ])

    for candidate in candidates:
        if candidate.exists():
            return candidate

    print("Khong tim thay global OpenClaude dist/cli.mjs.")
    print("Da thu cac duong dan:")
    for candidate in candidates:
        print(f"  - {candidate}")
    sys.exit(1)


def replace_once(text: str, old: str, new: str, label: str) -> tuple[str, bool]:
    count = text.count(old)
    if count == 0:
        return text, False
    if count != 1:
        print(f"Khong an toan: tim thay {count} doan can patch cho {label}, can dung 1.")
        sys.exit(1)
    return text.replace(old, new, 1), True


def main() -> None:
    cli = find_cli_bundle()
    text = cli.read_text(encoding="utf-8")

    if PATCH_MARKER in text:
        print("OpenClaude da duoc patch Telex truoc do. Khong can lam gi them.")
        print(f"File: {cli}")
        return

    backup = cli.with_suffix(cli.suffix + ".before-telex-fix.bak")
    if not backup.exists():
        shutil.copy2(cli, backup)
        print(f"Da tao backup: {backup}")
    else:
        print(f"Backup da ton tai: {backup}")

    old_input = '''if (!key.backspace && !key.delete && input.includes("\x7f")) {
      const delCount = (input.match(/\\x7f/g) || []).length;
      let nextCursor2 = currentCursor;
      for (let i3 = 0;i3 < delCount; i3++) {
        nextCursor2 = nextCursor2.deleteTokenBefore() ?? nextCursor2.backspace();
      }
      if (!currentCursor.equals(nextCursor2)) {
        setValue(nextCursor2.text, nextCursor2.offset);
      }
      resetKillAccumulation();
      resetYankState();
      return;
    }
'''

    new_input = '''/* OpenClaude Vietnamese Telex IME patch: keep replacement text after DEL */
    if (!key.backspace && !key.delete && filteredInput.includes("\x7f")) {
      const delCount = (filteredInput.match(/\\x7f/g) || []).length;
      const textAfterDel = filteredInput.replace(/\\x7f/g, "");
      const textKey = textAfterDel.length > 0 && key.raw === input ? { ...key, name: undefined, raw: textAfterDel, sequence: textAfterDel } : key;
      let nextCursor2 = currentCursor;
      for (let i3 = 0;i3 < delCount; i3++) {
        nextCursor2 = nextCursor2.deleteTokenBefore() ?? nextCursor2.backspace();
      }
      if (textAfterDel.length === 0) {
        if (!currentCursor.equals(nextCursor2)) {
          setValue(nextCursor2.text, nextCursor2.offset);
        }
        resetKillAccumulation();
        resetYankState();
        return;
      }
      const textCursor = mapKey(textKey, nextCursor2)(textAfterDel);
      if (textCursor && !currentCursor.equals(textCursor)) {
        setValue(textCursor.text, textCursor.offset);
      }
      resetKillAccumulation();
      resetYankState();
      return;
    }
'''

    old_parser = '''} else {
        keys2.push(parseKeypress(token.value));
      }
    }
  }
'''

    new_parser = '''} else {
        for (const char of token.value) {
          keys2.push(parseKeypress(char));
        }
      }
    }
  }
'''

    text, patched_input = replace_once(text, old_input, new_input, "input DEL handler")
    text, patched_parser = replace_once(text, old_parser, new_parser, "text token parser")

    if not (patched_input and patched_parser):
        print("Khong patch duoc. Co the version OpenClaude cua ban khac voi script nay.")
        print(f"File da backup tai: {backup}")
        sys.exit(1)

    cli.write_text(text, encoding="utf-8")
    print("Da patch thanh cong OpenClaude global install.")
    print(f"File da sua: {cli}")
    print("Hay mo terminal moi hoac chay lai: openclaude")
    print('Test lai bang cach go: "vi duj" -> nen ra "vi dụ" thay vi "vi d"')


if __name__ == "__main__":
    main()
