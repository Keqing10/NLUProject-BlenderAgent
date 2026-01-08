import os
import subprocess
import time
from datetime import datetime
from config import DEEPSEEK_API_KEY
from openai import OpenAI

class BlenderAgent:
    def __init__(self):
        self.client = OpenAI(
            api_key=DEEPSEEK_API_KEY,
            base_url="https://api.deepseek.com/v1"
        )
        self.conversation_history = []
        self.generated_scripts = []  # 保存所有生成的脚本
        self.script_dir = "generated_scripts"  # 脚本保存目录
        # 使用 code 目录作为项目根（render_output 位于 code 下）
        self.project_root = os.path.abspath(os.path.dirname(__file__))
        self.output_dir = os.path.join(self.project_root, "render_output")      # 渲染结果保存目录（绝对路径)
        self.default_engine = "CYCLES"         # 默认渲染引擎：可选 'CYCLES', 'BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE' 
        
        # 创建保存目录
        os.makedirs(self.script_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)

        # 清理历史遗留的冗余执行脚本（例如旧版本中生成的 blender_script_ 或 tmp_exec_ 文件）
        try:
            for fname in os.listdir(self.script_dir):
                if fname.startswith("blender_script_") or fname.startswith("tmp_exec_"):
                    path = os.path.join(self.script_dir, fname)
                    try:
                        os.remove(path)
                    except Exception:
                        # 忽略单个文件删除失败
                        continue
        except Exception:
            pass
    
    def save_script(self, code, description):
        """保存生成的脚本"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{self.script_dir}/script_{timestamp}.py"
        
        # 添加注释头
        header = f'''# Blender 脚本 - {description}
# 生成时间: {timestamp}
# 使用方式: blender --background --python "{filename}"
'''
        
        with open(filename, "w", encoding="utf-8") as f:
            f.write(header + "\n" + code)
        
        script_info = {
            "filename": filename,
            "description": description,
            "timestamp": timestamp,
            "code": code
        }
        self.generated_scripts.append(script_info)
        
        print(f"✓ 脚本已保存到: {filename}")
        return script_info

    def save_failure(self, code, description=None, error_context=None):
        """保存失败脚本，使用 failure_ 前缀以供调试"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{self.script_dir}/failure_{timestamp}.py"

        header = f"# Failure Script - {description or 'failed'}\n"
        header += f"# 生成时间: {timestamp}\n"
        if error_context:
            header += f"# Error Context: {str(error_context)[:1000]}\n"
        header += "# 使用方式: blender --background --python \"{filename}\"\n\n"

        with open(filename, "w", encoding="utf-8") as f:
            f.write(header + code)

        info = {
            "filename": filename,
            "description": description,
            "timestamp": timestamp,
            "code": code
        }
        print(f"✗ 已保存失败脚本到: {filename}")
        return info

    def list_scripts(self):
        """列出所有生成的脚本"""
        if not self.generated_scripts:
            print("还没有生成任何脚本")
            return []
        
        print("\n已保存的脚本:")
        print("-" * 60)
        for i, script in enumerate(self.generated_scripts, 1):
            print(f"{i}. [{script['timestamp']}] {script['description']}")
            print(f"   文件: {script['filename']}")
        print("-" * 60)
        return self.generated_scripts
    
    def run_saved_script(self, script_index):
        """运行已保存的脚本"""
        if 0 <= script_index < len(self.generated_scripts):
            script = self.generated_scripts[script_index]
            print(f"\n正在运行脚本: {script['description']}")
            print(f"文件: {script['filename']}")
            
            with open(script['filename'], 'r', encoding='utf-8') as f:
                code = f.read()
            
            # 跳过注释头
            code_lines = code.split('\n')
            actual_code = []
            for line in code_lines:
                if not line.startswith('#') and line.strip():
                    actual_code.append(line)
            
            return self.execute_blender_code('\n'.join(actual_code))
        else:
            return {"success": False, "error": "脚本索引无效"}

    def rerender_script(self, filename, dry_run=False):
        """基于已保存脚本重新渲染：
        - 从脚本 header 或文件名提取 script_ts
        - 生成 run_ts
        - 用 "{script_ts}_{run_ts}" 覆盖脚本中的 `_timestamp` 赋值，使输出命名为 render_{script_ts}_{run_ts}.png
        - 同时确保 `_output_dir` 指向 `self.output_dir`
        如果 dry_run=True，仅返回修改后的代码与期望路径，不会调用 Blender 执行。
        """
        import re
        script_path = os.path.join(self.script_dir, filename)
        try:
            with open(script_path, 'r', encoding='utf-8') as f:
                code = f.read()
        except Exception as e:
            return {"success": False, "error": f"读取失败: {e}"}

        # 尝试从文件头提取脚本生成时间戳
        m = re.search(r'#\s*生成时间:\s*(\d{8}_\d{6})', code)
        if not m:
            m2 = re.search(r'script_(\d{8}_\d{6})\.py', filename)
            m = m2
        script_ts = m.group(1) if m else datetime.now().strftime('%Y%m%d_%H%M%S')
        run_ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        combined_ts = f"{script_ts}_{run_ts}"

        # 尝试替换第一个 _timestamp 的自动赋值为我们需要的 combined_ts
        new_code, n = re.subn(r"_timestamp\s*=\s*datetime\.datetime\.now\(\)\.strftime\([^)]+\)",
                              f"_timestamp = '{combined_ts}'",
                              code,
                              count=1)
        # 确保 _output_dir 指向 agent 的 output_dir
        # 使用 callable 替换以避免 replacement string 中的反斜杠被当作模板转义
        new_code, n2 = re.subn(r"_output_dir\s*=\s*r?\"[^\"]*\"",
                               lambda m: f"_output_dir = r\"{self.output_dir}\"",
                               new_code,
                               count=1)

        # 如果没有找到需要替换的行，直接在脚本顶部注入覆盖
        if n == 0:
            new_code = f"_timestamp = '{combined_ts}'\n" + new_code
        if n2 == 0:
            new_code = f"_output_dir = r\"{self.output_dir}\"\n" + new_code

        expected_image = os.path.join(self.output_dir, f"render_{combined_ts}.png")

        if dry_run:
            return {"success": True, "dry_run": True, "modified_code": new_code, "expected_image": expected_image}

        # 调用已有的执行逻辑执行修改后的脚本
        result = self.execute_blender_code(new_code)
        result["expected_image"] = expected_image
        return result
    
    def modify_and_run_script(self, script_index, modifications):
        """修改并运行已保存的脚本"""
        if 0 <= script_index < len(self.generated_scripts):
            script = self.generated_scripts[script_index]
            
            # 生成修改后的代码
            prompt = f"""请基于以下Blender代码进行修改：
            
原始代码（用于创建{script['description']}）:
```
{script['code']}
```

修改要求：{modifications}

请只返回修改后的完整代码，不要解释。"""
            
            try:
                response = self.client.chat.completions.create(
                    model="deepseek-chat",
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.3,
                    max_tokens=2000
                )
                
                new_code = response.choices[0].message.content
                
                # 提取代码块
                if "```python" in new_code:
                    new_code = new_code.split("```python")[1].split("```")[0]
                elif "```" in new_code:
                    new_code = new_code.split("```")[1].split("```")[0]
                
                print(f"\n修改后的代码:")
                print("-" * 50)
                print(new_code)
                print("-" * 50)
                
                # 保存修改后的脚本
                new_desc = f"{script['description']} (修改版)"
                new_script = self.save_script(new_code, new_desc)
                
                # 运行修改后的脚本
                execute = input("\n是否运行修改后的脚本？(y/n): ").strip().lower()
                if execute == 'y':
                    return self.execute_blender_code(new_code)
                else:
                    return {"success": False, "stdout": "未执行"}
                    
            except Exception as e:
                return {"success": False, "error": f"修改失败: {str(e)}"}
        else:
            return {"success": False, "error": "脚本索引无效"}
        
    def generate_blender_code(self, user_request, error_context=None):
        """生成Blender Python代码，支持基于错误上下文进行修正"""
        
        system_prompt = """你是一个Blender Python代码生成专家。请将用户的需求转换为可直接在Blender中执行的Python代码。

### 关键规则（必须严格遵守）：
1. **显式导入**：代码开头必须包含 `import bpy`, `import os`, `import mathutils`（如果需要）。
2. **只返回代码**：不要有任何解释性文字或 Markdown 装饰。
3. **节点操作安全性**：设置材质节点输入值时，**严禁使用数字索引（如 inputs[1]）**，必须使用字符串名称（如 inputs['Scale']）。
4. **场景清理**：代码开始必须包含：`bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete()`。
5. **环境补全**：必须包含基础的灯光和相机设置。
6. **标准件优先**：尽量使用内置的 `primitive_monkey_add` 等。

### 关于错误修正：
如果你收到带有 [ERROR] 前缀的提示，说明你之前生成的代码报错了。请仔细分析 Traceback，找出原因并修复。

之前的对话历史：
{history}"""
        
        history_text = ""
        if self.conversation_history:
            history_text = "\n".join([f"{msg['role']}: {msg['content']}" 
                                     for msg in self.conversation_history[-6:]])
        
        # 如果有错误上下文，构建修正请求
        current_request = user_request
        if error_context:
            current_request = f"你生成的代码报错了：\n[ERROR]: {error_context}\n请重新生成修复后的代码。需求依然是：{user_request}"

        messages = [
            {"role": "system", "content": system_prompt.format(history=history_text)},
            {"role": "user", "content": current_request}
        ]
        
        try:
            response = self.client.chat.completions.create(
                model="deepseek-chat",
                messages=messages,
                temperature=0.3,
                max_tokens=2000
            )
            
            code = response.choices[0].message.content
            
            # 提取代码块（如果AI用```包装了代码）
            if "```python" in code:
                code = code.split("```python")[1].split("```")[0]
            elif "```" in code:
                code = code.split("```")[1].split("```")[0]
            
            # --- 关键修复：中和 AI 生成的可能导致路径错误的渲染代码 ---
            # 我们注释掉 AI 生成的 render 和 opengl 调用，改用我们强制注入的绝对路径版
            code = code.replace("bpy.ops.render.render", "# [代理已中和] bpy.ops.render.render")
            code = code.replace("bpy.ops.render.opengl", "# [代理已中和] bpy.ops.render.opengl")
            
            # 无论 LLM 是否生成了截图代码，我们都追加一段强制修正代码
            # 这段代码会覆盖之前的任何输出设置，确保路径绝对正确
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            abs_output_dir = os.path.abspath(self.output_dir)
            target_engine = self.default_engine
            
            # --- 代理自动注入（预定义）：确保输出路径和时间戳已定义（防止 AI 生成的代码在引用时出现 NameError） ---
            pre_injection = f'''
# --- 代理自动注入（预定义）：确保输出路径和时间戳已定义 ---
import os
import datetime
abs_output_dir = r"{abs_output_dir}"
_output_dir = abs_output_dir
if not os.path.exists(_output_dir):
    os.makedirs(_output_dir, exist_ok=True)
_timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
'''

            post_injection = f'''
# --- 代理自动注入：性能优化 & 相机优化（依赖预定义的 _output_dir 和 _timestamp） ---
import bpy
import mathutils

# 1. 渲染性能优化：默认使用指定引擎，并尝试开启 GPU 加速
def _setup_performance():
    scene = bpy.context.scene
    scene.render.engine = "{target_engine}"
    
    if scene.render.engine == 'CYCLES':
        try:
            prefs = bpy.context.preferences.addons['cycles'].preferences
            for device_type in ['OPTIX', 'CUDA']:
                try:
                    prefs.compute_device_type = device_type
                    break
                except:
                    continue
            for device in prefs.get_devices():
                if device.type in ['CUDA', 'OPTIX']:
                    device.use = True
            scene.cycles.device = 'GPU'
        except Exception as e:
            print(f"无法开启 GPU 加速，回退至 CPU: {{e}}")
    print(f"当前渲染引擎: {{scene.render.engine}}")

# 2. 相机自动修复与对焦
def _fix_camera():
    scene = bpy.context.scene
    cam = scene.camera
    if not cam:
        print("检测到场景中无相机，正在自动创建...")
        bpy.ops.object.camera_add(location=(8, -8, 6))
        cam = bpy.context.active_object
        scene.camera = cam
    if cam:
        target = mathutils.Vector((0, 0, 0))
        direction = target - cam.location
        rot_quat = direction.to_track_quat('-Z', 'Y')
        cam.rotation_euler = rot_quat.to_euler()
        print(f"相机已就绪，并自动对焦至原点: {{cam.name}}")

try:
    _setup_performance()
    _fix_camera()
except Exception as e:
    print(f"相机或性能优化设置失败: {{e}}")

_save_path = os.path.join(_output_dir, f"render_{{_timestamp}}.png")
bpy.context.scene.render.filepath = _save_path

# 4. 渲染
if bpy.app.background:
    bpy.ops.render.render(write_still=True)
    print(f"渲染成功，图片已保存至: {{_save_path}}")
else:
    bpy.ops.render.render(write_still=True)
    print(f"脚本已在 GUI 中执行完成，预览图已生成至: {{_save_path}}")
# --- 注入结束 ---
'''

            # 将预定义注入放在 AI 生成代码之前，以避免 NameError
            code = pre_injection + code + post_injection
            
            # --- 最终封装：添加脚本头注释，方便在 Blender 客户端查看原始需求 ---
            header = f"# [用户原始需求]: {user_request}\n"
            header += f"# [生成时间]: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            header += "# " + "-"*60 + "\n\n"
            code = header + code
            
            # 更新对话历史
            self.conversation_history.append({"role": "user", "content": user_request})
            self.conversation_history.append({"role": "assistant", "content": f"生成的代码：\n{code}"})
            
            return code.strip()
            
        except Exception as e:
            return f"# 生成代码时出错: {str(e)}\n# 原始异常已被注入为注释，便于排查\n"
    
    def smart_execute(self, user_request, max_retries=3):
        """核心智能执行函数：生成 -> 执行 -> 报错 -> 修正 的闭环逻辑"""
        error_context = None
        last_result = None
        
        for attempt in range(max_retries):
            print(f"\n[尝试 {attempt + 1}/{max_retries}] 正在生成/修正代码...")
            code = self.generate_blender_code(user_request, error_context)
            
            # 如果生成器返回注释化的错误信息（表示生成失败），则不调用 Blender 执行，直接记录并退出循环
            if isinstance(code, str) and code.strip().startswith("# 生成代码时出错"):
                print("✗ 生成器未能生成有效代码，跳过执行并保存失败信息")
                last_result = {"success": False, "stderr": code, "error": "生成器失败", "script_path": None}
                break

            # --- 统一输出命名：尝试将执行时的 _timestamp 设为 script_ts + run_ts，便于追溯与避免覆盖 ---
            try:
                # 1) 尝试从现有代码中提取已有的 _timestamp 值
                import re
                script_ts = None
                m = re.search(r"_timestamp\s*=\s*['\"]([^'\"]+)['\"]", code)
                if m:
                    script_ts = m.group(1)
                # 2) 回退：尝试从头部注释的生成时间提取（格式: # [生成时间]: 2026-01-08 16:04:36 或 # 生成时间: 20260108_160443）
                if not script_ts:
                    m2 = re.search(r"#\s*\[?生成时间\]?:?\s*([0-9\-:\s_]+)", code)
                    if m2:
                        ts_raw = m2.group(1).strip()
                        try:
                            # 试解析 2026-01-08 16:04:36
                            from datetime import datetime as _dt
                            parsed = _dt.strptime(ts_raw, "%Y-%m-%d %H:%M:%S")
                            script_ts = parsed.strftime("%Y%m%d_%H%M%S")
                        except Exception:
                            # 试解析 20260108_160443 或数字组合
                            script_ts = re.sub(r"[^0-9]", "", ts_raw)
                            if len(script_ts) >= 14:
                                script_ts = script_ts[:8] + '_' + script_ts[8:14]
                if not script_ts:
                    from datetime import datetime as _dt
                    script_ts = _dt.now().strftime("%Y%m%d_%H%M%S")

                # 生成 run_ts
                from datetime import datetime as _dt
                run_ts = _dt.now().strftime("%Y%m%d_%H%M%S")
                combined_ts = f"{script_ts}_{run_ts}"

                # 替换或注入 _timestamp
                new_code, n = re.subn(r"_timestamp\s*=\s*datetime\.datetime\.now\(\)\.strftime\([^)]+\)",
                                      f"_timestamp = '{combined_ts}'",
                                      code,
                                      count=1)
                if n == 0:
                    # 尝试替换现有的字符串形式的 _timestamp
                    new_code, n2 = re.subn(r"_timestamp\s*=\s*['\"][^'\"]+['\"]",
                                            lambda m: f"_timestamp = '{combined_ts}'",
                                            code,
                                            count=1)
                    if n2 == 0:
                        # 注入到文件顶部
                        new_code = f"_timestamp = '{combined_ts}'\n" + code
                code_to_execute = new_code
            except Exception:
                # 遇到任何异常则回退使用原始 code
                code_to_execute = code

            # 保存并尝试执行（执行使用替换过的 code）
            result = self.execute_blender_code(code_to_execute)
            last_result = result
            
            if result["success"]:
                # 如果成功，自动保存到脚本库（仅保存成功版本）
                self.save_script(code, user_request[:50])
                print(f"✓ 第 {attempt + 1} 次尝试成功！")
                result["final_code"] = code # 将最终成功的代码返回
                return result
            else:
                # 提取有价值的报错信息（去掉路径干扰，提取最后几行 Traceback）
                stderr = result.get("stderr", "")
                error_context = stderr[-1000:] # 取最后 1000 字符作为上下文
                print(f"✗ 运行失败，正在尝试修正...")
        
        # 如果所有尝试都失败，则保存最后一次失败的脚本以便排查
        try:
            failure_info = self.save_failure(code, description="最终失败脚本", error_context=error_context)
            last_result["failure_script"] = failure_info.get("filename")
        except Exception:
            pass

        last_result["final_code"] = code
        return last_result

    def execute_blender_code(self, code):
        """执行Blender代码（使用临时执行文件，执行结束后清理）。"""
        # 使用临时文件执行，避免在 generated_scripts 下留下大量中间文件
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        tmp_filename = f"tmp_exec_{timestamp}.py"
        tmp_path = os.path.join(self.script_dir, tmp_filename)

        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(code)

            # 查找 Blender 安装路径
            blender_paths = [
                "blender",
                "C:\\Program Files\\Blender Foundation\\Blender\\blender.exe",
                "C:\\Program Files (x86)\\Blender Foundation\\Blender\\blender.exe",
                "/usr/bin/blender",
                "/Applications/Blender.app/Contents/MacOS/Blender"
            ]

            blender_cmd = None
            for path in blender_paths:
                try:
                    if os.path.exists(path) or path == "blender":
                        test = subprocess.run([path, "--version"], capture_output=True, timeout=2)
                        if test.returncode == 0:
                            blender_cmd = [path, "--background", "--python", os.path.abspath(tmp_path)]
                            break
                except Exception:
                    continue

            if not blender_cmd:
                return {"success": False, "error": "找不到Blender安装路径", "script_path": tmp_path}

            result = subprocess.run(
                blender_cmd,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=30
            )

            # 检查可能的 Python 错误
            has_error = False
            error_msg = ""
            full_output = (result.stdout + result.stderr).lower()
            if "traceback (most recent call last)" in full_output:
                has_error = True
                error_msg = "Python 脚本运行异常"
            elif "error" in full_output and "saved" not in full_output:
                has_error = True
                error_msg = "Blender 引擎报错"

            return {
                "success": (result.returncode == 0) and not has_error,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "error": error_msg,
                "script_path": tmp_path
            }

        except subprocess.TimeoutExpired:
            return {"success": False, "error": "执行超时（30秒）", "script_path": tmp_path}
        except Exception as e:
            return {"success": False, "error": str(e), "script_path": tmp_path}
        finally:
            # 总是尝试清理临时文件（如果你希望保留失败样本会在 smart_execute 中专门保存）
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except Exception:
                pass
    
    def generate_design_report(self, code):
        """生成设计报告"""
        prompt = f"""根据以下Blender Python代码，生成一段简短的设计报告（100字以内），描述创建了什么3D模型及其特点：

代码：
{code}

报告："""
        
        try:
            response = self.client.chat.completions.create(
                model="deepseek-chat",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7,
                max_tokens=200
            )
            return response.choices[0].message.content
        except:
            return "无法生成设计报告"
    
    def run_interactive(self):
        """交互式运行"""
        print("=" * 60)
        print("Blender 代码生成助手")
        print("命令说明:")
        print("  'quit' - 退出")
        print("  'clear' - 清空历史")
        print("  'report' - 生成报告")
        print("  'list' - 列出所有脚本")
        print("  'run <编号>' - 运行指定脚本")
        print("  'modify <编号> <修改要求>' - 修改并运行脚本")
        print("=" * 60)
        
        while True:
            try:
                user_input = input("\n请输入需求或命令: ").strip()
            except KeyboardInterrupt:
                print("\n\n程序已退出")
                break
            
            if not user_input:
                continue
            
            # 检查命令
            if user_input.lower() == 'quit':
                break
            elif user_input.lower() == 'clear':
                self.conversation_history = []
                print("对话历史已清空")
                continue
            elif user_input.lower() == 'report':
                if self.conversation_history:
                    last_msg = self.conversation_history[-1]
                    if "生成的代码：" in last_msg['content']:
                        report = self.generate_design_report(last_msg['content'])
                        print(f"\n设计报告：\n{report}")
                else:
                    print("还没有对话历史，无法生成报告")
                continue
            elif user_input.lower() == 'list':
                self.list_scripts()
                continue
            elif user_input.lower().startswith('run '):
                try:
                    script_num = int(user_input.split()[1]) - 1
                    result = self.run_saved_script(script_num)
                    self._print_execution_result(result)
                except (IndexError, ValueError):
                    print("使用方法: run <编号> (使用 'list' 查看编号)")
                continue
            elif user_input.lower().startswith('modify '):
                parts = user_input.split(maxsplit=2)
                if len(parts) >= 3:
                    try:
                        script_num = int(parts[1]) - 1
                        modifications = parts[2]
                        result = self.modify_and_run_script(script_num, modifications)
                        self._print_execution_result(result)
                    except (IndexError, ValueError):
                        print("使用方法: modify <编号> <修改要求>")
                else:
                    print("使用方法: modify <编号> <修改要求>")
                continue
            
            # 普通指令处理
            print("\n正在生成并尝试执行代码（含自动纠错）...")
            result = self.smart_execute(user_input)
            
            if result["success"]:
                print("\n生成的最终修复代码:")
                print("-" * 60)
                print(result.get("final_code", ""))
                print("-" * 60)
                self._print_execution_result(result)
            else:
                print("\n✗ 最终执行仍然失败，请查看报错或尝试换种说法。")
                self._print_execution_result(result)

    def _print_execution_result(self, result):
        """打印执行结果"""
        if result["success"]:
            print("✓ 代码执行成功！")
            if result.get("stdout"):
                print(f"输出：{result['stdout']}")
        else:
            print("✗ 代码执行失败")
            if result.get("error"):
                print(f"错误：{result['error']}")
            if result.get("stderr"):
                error_msg = result['stderr'][-500:]  # 只显示最后500字符
                print(f"错误信息：{error_msg}")

if __name__ == "__main__":
    agent = BlenderAgent()
    agent.run_interactive()
