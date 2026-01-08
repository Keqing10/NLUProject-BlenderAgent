# Blender AI 代码生成助手 (DeepSeek NLU)

## 简介
这是一个基于 LLM 的 Blender Python 代码生成与执行助手，带有 UI（Gradio）用于交互式生成、执行与调试 Blender 脚本，并包含自动修正、失败脚本保存与重新渲染等实用功能。

主要组件：
- `my_blender_agent.py`：生成、注入与执行 Blender 脚本的核心逻辑（包含自动修正与 rerender 支持）。
- `app.py`：Gradio 前端界面，提供生成、加载历史脚本、重新渲染与生成设计报告的功能。
- `generated_scripts/`：保存成功或失败的 Blender 脚本。
- `render_output/`：渲染输出图片目录。

---

## 功能亮点
- 交互式自然语言-->Blender Python 代码生成与执行（含自动修正循环）。
- 失败脚本自动保存（以 `failure_*.py` 命名并以注释形式记录生成错误）。
- 历史脚本加载与重新渲染，支持多次渲染且不会覆盖旧图。
- 设计报告：可基于当前显示的代码或最近生成的历史代码生成简短设计说明。
- 渲染图片命名：`render_{script_ts}_{run_ts}.png`（脚本生成时间戳 + 本次渲染时间戳），便于追溯与保留历史。

---

## 前置要求
- Python 3.11+ 环境。
- 依赖安装：
```bash
python -m pip install -r requirements.txt
```
- Blender（**必需用于渲染**；若只想测试生成/分析逻辑可临时不安装）：
  - **将 Blender 的可执行目录加入环境变量**，使得在终端中运行 `blender --version` 能正确返回版本信息。
- 配置 DeepSeek API：复制 config.py.example 到 config.py 并填入你的 DeepSeek API 密钥。

---

## 快速运行
1. 激活虚拟环境并安装依赖。  
2. 启动 Gradio 界面：
```bash
python app.py
```
3. 在浏览器打开提示页面，输入自然语言需求，点击“生成并执行”。
4. 成功时会在 `render_output/` 中生成图片，并在界面预览显示。

> 如果本机没有 Blender，会在日志或界面中显示“找不到Blender安装路径”，此时仍然可以测试生成/修复流程和报告功能。
