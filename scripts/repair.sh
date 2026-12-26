#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
if [[ "$(uname -m)" != arm64 || "$(sw_vers -productVersion | cut -d. -f1)" -lt 15 ]]; then
  echo '需要 Apple Silicon 和 macOS 15 或更新版本。' >&2
  exit 1
fi
xcrun --find swiftc >/dev/null || { echo '请先运行 xcode-select --install。'; exit 1; }
command -v python3.12 >/dev/null || { echo '请先安装 Python 3.12。'; exit 1; }
python3.12 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
PYTHONPATH=src .venv/bin/python -B -m unittest discover -s tests -q
/bin/zsh scripts/build.sh
if [[ ! -x node_modules/@larksuite/cli/bin/lark-cli ]]; then
  if ! command -v npm >/dev/null || ! npm ci --no-audit --no-fund; then
    echo '尚未安装飞书 CLI。可先使用本地功能，之后安装 Node.js 再点“接入与授权”。'
  fi
fi
if [[ -x node_modules/@larksuite/cli/bin/lark-cli ]]; then node_modules/@larksuite/cli/bin/lark-cli --version; fi
if [[ "${1:-}" == --speech ]]; then
  .venv/bin/python scripts/models.py
fi
if [[ "${MEETING_NO_OPEN:-}" != 1 ]]; then open "$PWD/需求会助手.app"; fi
