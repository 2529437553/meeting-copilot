# 第三方组件

本项目的 MIT 许可证适用于仓库中的原创代码。安装时取得的程序、模型和依赖各自保留原授权，在线服务受对应账号条款约束。仓库不含语音权重、第三方程序二进制或凭证。

| 组件 | 用途与来源 |
| --- | --- |
| [飞书 CLI](https://github.com/larksuite/cli) | MIT。通过 npm 安装 `@larksuite/cli`，版本由 [package-lock.json](package-lock.json) 固定。会议事件结构参考[官方说明](https://github.com/larksuite/cli/blob/main/skills/lark-meeting/references/lark-vc-meeting-events.md)。 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Apache-2.0。使用 Python 接口，双遍流程参考[麦克风示例](https://github.com/k2-fsa/sherpa-onnx/blob/master/python-api-examples/two-pass-speech-recognition-from-microphone.py)。 |
| [流式中英 Paraformer](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-paraformer-bilingual-zh-en) 与 [中文离线 Paraformer](https://huggingface.co/csukuangfj/sherpa-onnx-paraformer-zh-2023-09-14) | 上游模型卡标示 Apache-2.0。仅用户选择后下载，版本与校验值见 [scripts/models.py](scripts/models.py)。 |
| Python 数据处理依赖 | 版本见 [requirements.txt](requirements.txt)。pypdf、lxml 为 BSD-3-Clause，python-docx、openpyxl、et_xmlfile 为 MIT，typing_extensions 为 PSF-2.0。NumPy 发行包另含多份授权，请查安装包内许可证。 |
| [Codex CLI](https://github.com/openai/codex) | 可选，独立安装并使用官方登录。仓库只实现本地协议对接。 |

本项目与上述平台没有隶属关系。
