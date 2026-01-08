# app.py - Gradio Web界面
import gradio as gr
from my_blender_agent import BlenderAgent
import os
import time
import glob
import re

agent = BlenderAgent()

def process_request(user_input, history):
    """处理用户请求"""
    if history is None:
        history = []
    
    # Gradio messages 格式
    history.append({"role": "user", "content": user_input})
    
    # 使用智能执行逻辑（包含自动纠错）
    result = agent.smart_execute(user_input)
    code = result.get("final_code", "")
    
    assistant_content = f"### 生成/修正后的代码：\n```python\n{code}\n```\n\n"
    
    latest_screenshot = None
    
    if result.get("success"):
        assistant_content += "✅ **代码执行成功！** (已通过智能自检)\n"
        
        # 给一点时间等待文件写入
        time.sleep(1)
        
        # 查找最新生成的截图（使用 agent.output_dir，已是项目绝对路径）
        output_dir = agent.output_dir
        if os.path.exists(output_dir):
            screenshots = [os.path.join(output_dir, f) for f in os.listdir(output_dir) 
                          if f.startswith("render_") and f.endswith(".png")]
            if screenshots:
                screenshots.sort(key=lambda x: os.path.getmtime(x), reverse=True)
                latest_screenshot = screenshots[0]
                assistant_content += f"\n📸 **预览结果：** {os.path.basename(latest_screenshot)}\n"
    else:
        assistant_content += "❌ **代码执行失败 (已达到最大修正次数)**\n"
        if result.get("stderr"):
            assistant_content += f"\n最后一次报错信息：\n```\n{result['stderr'][-500:]}\n```"
    
    history.append({"role": "assistant", "content": assistant_content})
    return history, latest_screenshot, code

def load_history_script(filename):
    """从历史记录加载脚本"""
    if not filename:
        return None, "", "请选择文件"
    
    script_path = os.path.join("generated_scripts", filename)
    try:
        with open(script_path, "r", encoding="utf-8") as f:
            code = f.read()
        # 将加载的脚本也记录到 agent 的对话历史（便于生成报告等后续功能寻找代码）
        try:
            agent.conversation_history.append({"role": "assistant", "content": f"生成的代码：\n{code}"})
        except Exception:
            pass
        return None, code, f"已加载脚本: {filename}"
    except Exception as e:
        return None, "", f"读取失败: {str(e)}"

def refresh_scripts():
    """刷新脚本列表（包含成功脚本和失败脚本）。"""
    scripts = glob.glob("generated_scripts/script_*.py") + glob.glob("generated_scripts/failure_*.py")
    scripts = sorted(scripts, reverse=True)
    return gr.Dropdown(choices=[os.path.basename(s) for s in scripts])

def clear_history():
    """清空对话历史"""
    agent.conversation_history = []
    # 返回: history, output_image, code_display, status
    return [], None, "", "历史已清空"

# 创建Gradio界面
with gr.Blocks(title="Blender AI助手") as demo:
    gr.Markdown("# 🎨 Blender AI代码生成助手 (DeepSeek NLU项目)")
    gr.Markdown("输入自然语言指令，自动生成并执行Blender Python代码。")
    
    with gr.Row():
        with gr.Column(scale=2):
            chatbot = gr.Chatbot(label="对话历史", height=450)
            user_input = gr.Textbox(
                label="输入指令",
                placeholder="例如：创建一个红色的立方体，然后在其上方添加一个蓝色的球体",
                lines=3
            )
            
            with gr.Row():
                submit_btn = gr.Button("🚀 生成并执行", variant="primary")
                clear_btn = gr.Button("🗑️ 清空历史")
                report_btn = gr.Button("📊 生成报告")
            
            status = gr.Textbox(label="系统状态", interactive=False)
            
            with gr.Accordion("历史脚本", open=False):
                history_dropdown = gr.Dropdown(label="选择历史生成的脚本", choices=[])
                refresh_btn = gr.Button("🔄 刷新列表")
                load_btn = gr.Button("📂 加载选定代码")
                rerender_btn = gr.Button("✨️ 重新渲染")

            # 设计报告（放在历史脚本下方，便于查看加载的脚本或最近生成的代码的报告）
            report_output = gr.Textbox(label="设计报告", lines=10, interactive=False)

        with gr.Column(scale=1):
            output_image = gr.Image(label="3D渲染结果", height=400)
            code_display = gr.Code(
                label="生成的Python代码",
                language="python",
                interactive=False,
                lines=20
            )
    
    # 绑定事件
    submit_btn.click(
        fn=process_request,
        inputs=[user_input, chatbot],
        outputs=[chatbot, output_image, code_display]
    )
    
    user_input.submit(
        fn=process_request,
        inputs=[user_input, chatbot],
        outputs=[chatbot, output_image, code_display]
    )
    
    clear_btn.click(
        fn=clear_history,
        inputs=[],
        outputs=[chatbot, output_image, code_display, status]
    )
    
    def generate_report(chat_history, code_text):
        """生成设计报告：
        优先使用 UI 上显示的 `code_text`（当你加载脚本或生成后，代码会显示在 `code_display`），
        若不可用则回退到 agent.conversation_history 中寻找最近的助手生成代码消息。
        """
        # 优先使用 UI 中显示的代码（更直观）
        if code_text and code_text.strip():
            try:
                report = agent.generate_design_report(code_text)
                return f"📋 设计报告：\n\n{report}", "已生成报告"
            except Exception as e:
                return "", f"生成报告失败: {e}"

        # 回退：在对话历史中寻找包含代码的最近一条助手消息
        if agent.conversation_history:
            for msg in reversed(agent.conversation_history):
                if msg.get("role") == "assistant" and ("生成的代码" in msg.get("content", "") or "```" in msg.get("content", "") or "生成/修正后的代码" in msg.get("content", "")):
                    content = msg.get("content", "")
                    # 优先提取 ```code``` 块中的代码
                    if "```" in content:
                        parts = content.split("```")
                        # 取倒数第二个片段作为代码块（容错多重 ```）
                        if len(parts) >= 2:
                            code_block = parts[-2]
                        else:
                            code_block = content
                    else:
                        # 如果格式为 "生成的代码：\n{code}"，尝试取冒号后的部分
                        if "生成的代码" in content:
                            parts = content.split("生成的代码")
                            code_block = parts[-1]
                        else:
                            code_block = content

                    try:
                        report = agent.generate_design_report(code_block)
                        return f"📋 设计报告：\n\n{report}", "已生成报告"
                    except Exception as e:
                        return "", f"生成报告失败: {e}"

    report_btn.click(
        fn=generate_report,
        inputs=[chatbot, code_display],
        outputs=[report_output, status]
    )

    refresh_btn.click(
        fn=refresh_scripts,
        inputs=[],
        outputs=[history_dropdown]
    )

    load_btn.click(
        fn=load_history_script,
        inputs=[history_dropdown],
        outputs=[output_image, code_display, status]
    )

    def rerender_handler(filename):
        if not filename:
            return None, "请选择文件进行重新渲染", ""
        # 调用 agent 的 rerender 接口，先做 dry_run 验证修改
        dry = agent.rerender_script(filename, dry_run=True)
        if not dry.get("success"):
            return None, f"读取脚本失败: {dry.get('error')}", ""
        expected = dry.get("expected_image")
        # 实际执行渲染（会尝试调用 Blender）
        result = agent.rerender_script(filename, dry_run=False)
        if result.get("success"):
            # 等待文件写入
            time.sleep(1)
            if os.path.exists(expected):
                return expected, f"✅ 重新渲染成功: {os.path.basename(expected)}", dry.get("modified_code")
            else:
                # 尝试在 output_dir 按前缀查找最新的渲染图
                script_ts_match = re.search(r'script_(\d{8}_\d{6})', filename)
                if script_ts_match:
                    prefix = f"render_{script_ts_match.group(1)}_"
                    candidates = [os.path.join(agent.output_dir, f) for f in os.listdir(agent.output_dir) if f.startswith(prefix) and f.endswith('.png')]
                    candidates.sort(key=lambda x: os.path.getmtime(x), reverse=True)
                    if candidates:
                        return candidates[0], f"✅ 重新渲染成功: {os.path.basename(candidates[0])}", dry.get("modified_code")
                return None, "重新渲染成功但未找到输出图片（若正在后台渲染请稍等）", dry.get("modified_code")
        else:
            err = result.get('error') or result.get('stderr') or '未知错误'
            return None, f"✗ 重新渲染失败: {err}", dry.get("modified_code")

    rerender_btn.click(
        fn=rerender_handler,
        inputs=[history_dropdown],
        outputs=[output_image, status, code_display]
    )
    
    # 页面加载时自动刷新一次列表
    demo.load(fn=refresh_scripts, inputs=[], outputs=[history_dropdown])

if __name__ == "__main__":
    print("正在启动 Gradio 界面...")
    demo.launch(share=False, server_name="127.0.0.1", server_port=7860)
