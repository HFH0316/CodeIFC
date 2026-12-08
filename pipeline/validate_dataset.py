# -*- coding: utf-8 -*-
import json
import io
import sys
import os
import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.util.selector
from contextlib import redirect_stdout  # [新增] 更安全的标准输出重定向工具

# ==================== 用户配置区域 ====================
# 1. 输入文件（由 step_4 生成）
INPUT_FILE = "question_code_taxonomy_4351_arc.jsonl"

# 2. 输出文件（验证通过的高质量数据）
OUTPUT_FILE = "question_code_4351_arc.jsonl"

# 3. 真实模型路径（用于验证代码是否可执行）
# 🔴 请确保此文件存在，否则脚本无法运行
REAL_IFC_PATH = "4351_arc.ifc"

# ==================== 验证核心逻辑 ====================

def validate():
    # --- 1. 环境检查 ---
    if not os.path.exists(INPUT_FILE):
        print(f"❌ 错误：找不到输入文件: {INPUT_FILE}")
        return
    
    if not os.path.exists(REAL_IFC_PATH):
        print(f"❌ 错误：找不到 IFC 模型文件: {REAL_IFC_PATH}")
        print("   请修改脚本顶部的 REAL_IFC_PATH 变量。")
        return

    # --- 2. 性能优化：全局预加载模型 ---
    print("⏳ [性能优化] 正在预加载 IFC 模型到内存 (只读取一次)...")
    try:
        # 保存原始的 open 函数，以防万一需要恢复
        _original_open = ifcopenshell.open
        
        # 加载一次模型
        global_model = _original_open(REAL_IFC_PATH)
        
        # 【核心黑科技】覆盖 ifcopenshell.open 方法
        ifcopenshell.open = lambda file_path: global_model
        
        print(f"✅ 模型加载成功！验证速度将大幅提升。")
        
    except Exception as e:
        print(f"❌ 模型加载失败: {e}")
        return

    # --- 3. 开始批量验证 ---
    valid_count = 0
    total_count = 0
    dropped_count = 0
    
    print(f"🚀 开始验证: {INPUT_FILE} ...")

    with open(INPUT_FILE, "r", encoding="utf-8") as fin, \
         open(OUTPUT_FILE, "w", encoding="utf-8") as fout:
        
        for line in fin:
            if not line.strip(): continue
            total_count += 1
            
            record = json.loads(line)
            code = record["code"]
            qid = record.get("id", "unknown")
            
            # 准备执行环境
            exec_globals = {
                "ifcopenshell": ifcopenshell, # 注入已修改(Mock)过的 ifcopenshell
                "FILE_PATH": REAL_IFC_PATH,   
            }

            captured_output = io.StringIO()

            try:
                # --- 执行代码 ---
                # [修改] 使用上下文管理器，避免手动修改 sys.stdout 导致状态混乱
                with redirect_stdout(captured_output):
                    exec(code, exec_globals)
                
                # --- 获取结果 ---
                result = captured_output.getvalue().strip()
                
                # --- 过滤逻辑 ---
                if (not result) or (result == "None") or (result == "[]"):
                    dropped_count += 1
                else:
                    # --- [核心修改] 严格按照要求重构数据字典 ---
                    final_record = {
                        "id": record.get("id"),
                        "taxonomy_id": record.get("taxonomy_id"),
                        "question": record.get("question"),
                        "info": record.get("info", {}),
                        "code": code,
                        "answer": result  # 将捕获的打印结果存为答案
                    }
                    
                    # 验证通过并写入文件
                    fout.write(json.dumps(final_record, ensure_ascii=False) + "\n")
                    valid_count += 1
                    
            except Exception as e:
                # 代码运行报错 (语法错误、API错误等)
                dropped_count += 1

            # 进度条
            if total_count % 100 == 0:
                print(f"进度: {total_count} | 有效: {valid_count} | 剔除: {dropped_count} | 最新结果: {captured_output.getvalue().strip()[:20]}...", end="\r")

    print("\n" + "=" * 50)
    print(f"🎉 验证完成！")
    print(f"📥 输入总数: {total_count}")
    print(f"✅ 有效保留: {valid_count} (已保存至 {OUTPUT_FILE})")
    print(f"🗑️ 剔除废料: {dropped_count}")
    print("=" * 50)
    
    # 恢复原始 open 函数
    ifcopenshell.open = _original_open

if __name__ == "__main__":
    validate()