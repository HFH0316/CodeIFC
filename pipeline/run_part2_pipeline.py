# -*- coding: utf-8 -*-
import os
import glob
import re
import sys

# ==================== 0. 导入处理模块 ====================
try:
    # 确保这两脚本在当前根目录下
    import question_code_taxonomy
    import validate_dataset
except ImportError as e:
    print(f"❌ 导入模块失败: {e}")
    print("请确保 'question_code_taxonomy.py' 和 'validate_dataset.py' 在当前脚本同一目录下。")
    sys.exit(1)

# ==================== 1. 文件夹路径配置 ====================

# [输入] 问答对源文件目录
DIR_INPUT_JSONL = "questions_taxonomy"

# [输入] IFC 模型文件目录 (新修改)
DIR_INPUT_IFC = "ifc"

# [输出] 中间文件存放目录 (Step 1 输出 / Step 2 输入)
DIR_MIDDLEWARE = "question_code_taxonomy"

# [输出] 最终文件存放目录 (Step 2 输出)
DIR_FINAL = "question_code_raw"

# 输入文件匹配模式
INPUT_PATTERN = os.path.join(DIR_INPUT_JSONL, "questions_taxonomy_*.jsonl")

def run_pipeline():
    # --- 初始化：检查输入并创建输出文件夹 ---
    if not os.path.exists(DIR_INPUT_JSONL):
        print(f"❌ 错误: 找不到输入文件夹 '{DIR_INPUT_JSONL}'")
        return

    if not os.path.exists(DIR_INPUT_IFC):
        print(f"❌ 错误: 找不到 IFC 模型文件夹 '{DIR_INPUT_IFC}'")
        return

    if not os.path.exists(DIR_MIDDLEWARE):
        os.makedirs(DIR_MIDDLEWARE)
        print(f"📂 创建中间目录: {DIR_MIDDLEWARE}")
    
    if not os.path.exists(DIR_FINAL):
        os.makedirs(DIR_FINAL)
        print(f"📂 创建最终目录: {DIR_FINAL}")

    # --- 扫描任务 ---
    input_files = glob.glob(INPUT_PATTERN)
    print(f"🔎 在 '{DIR_INPUT_JSONL}' 中发现 {len(input_files)} 个任务待处理...\n")

    for input_path in input_files:
        # 获取文件名 (例如: questions_taxonomy_4351_arc.jsonl)
        filename = os.path.basename(input_path)
        
        # 提取项目名称 (例如提取出 4351_arc)
        match = re.match(r"questions_taxonomy_(.+)\.jsonl", filename)
        if not match:
            print(f"⚠️ 跳过格式不匹配的文件: {filename}")
            continue
            
        project_name = match.group(1)
        
        # 构建 IFC 模型路径: ifc/4351_arc.ifc
        ifc_filename = f"{project_name}.ifc"
        ifc_path = os.path.join(DIR_INPUT_IFC, ifc_filename)
        
        print(f"==========================================")
        print(f"🚀 正在处理项目: {project_name}")
        
        # 检查 IFC 文件是否存在 (Step 2 必须)
        if not os.path.exists(ifc_path):
            print(f"❌ 错误: 在 '{DIR_INPUT_IFC}' 文件夹中找不到 '{ifc_filename}'，跳过此项目。")
            continue

        # ==================== 路径定义 ====================
        # Step 1 输出路径: question_code_taxonomy/question_code_taxonomy_xxxx.jsonl
        step1_filename = f"question_code_taxonomy_{project_name}.jsonl"
        step1_output_path = os.path.join(DIR_MIDDLEWARE, step1_filename)
        
        # Step 2 输出路径: question_code_raw/question_code_xxxx.jsonl
        step2_filename = f"question_code_{project_name}.jsonl"
        step2_output_path = os.path.join(DIR_FINAL, step2_filename)

        # ==================== Step 1: 运行 question_code_taxonomy ====================
        print(f"▶️ [1/2] 生成代码 (Taxonomy -> Code)...")
        print(f"   输入: {input_path}")
        print(f"   输出: {step1_output_path}")
        
        # 动态注入参数
        question_code_taxonomy.INPUT_FILE = input_path
        question_code_taxonomy.OUTPUT_FILE = step1_output_path
        
        try:
            question_code_taxonomy.generate_dataset()
        except Exception as e:
            print(f"❌ 生成失败: {e}")
            continue

        # ==================== Step 2: 运行 validate_dataset ====================
        print(f"▶️ [2/2] 验证数据 (Validation)...")
        print(f"   输入: {step1_output_path}")
        print(f"   输出: {step2_output_path}")
        print(f"   模型: {ifc_path}")
        
        # 动态注入参数
        validate_dataset.INPUT_FILE = step1_output_path
        validate_dataset.OUTPUT_FILE = step2_output_path
        validate_dataset.REAL_IFC_PATH = ifc_path
        
        try:
            validate_dataset.validate()
        except Exception as e:
            print(f"❌ 验证失败: {e}")
            continue
            
        print(f"✅ 项目 {project_name} 处理完成！")

    print("\n🎉 所有任务执行完毕。")

if __name__ == "__main__":
    run_pipeline()