#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
cli="$PWD/node_modules/@larksuite/cli/bin/lark-cli"
if [[ ! -x "$cli" ]]; then
  command -v npm >/dev/null || { echo '请先安装 Node.js 与 npm。'; exit 1; }
  npm ci --no-audit --no-fund
fi
echo '飞书用户授权。密钥、验证码只在官方流程中输入。'
if ! "$cli" config show >/dev/null 2>&1; then
  echo '请在官方配置向导中选择已有应用，或按需新建。先核对组织和应用权限。'
  "$cli" config init
fi
echo '请确认应用已发布，开通用户身份只读权限 vc:meeting.meetingevent:read。'
read -r 'choice?回车继续官方授权，输入 q 返回：'
[[ "$choice" != q ]] || exit 0
"$cli" auth login --scope vc:meeting.meetingevent:read
echo '请返回需求会助手，选择飞书并点击查找会议。'
