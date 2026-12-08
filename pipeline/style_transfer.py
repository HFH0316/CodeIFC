# -*- coding: utf-8 -*-
import json
import os
import re
import time
import glob
from openai import OpenAI
import httpx

# ==================== 1. 批量配置区域 ====================
CONFIG = {
    "INPUT_DIR": "question_code_raw",           
    "OUTPUT_DIR": "style_transfer",       
    "ERROR_LOG_FILE": "construction_logs/style_transfer_errors.jsonl",
    
    "API_KEY": os.getenv("DEEPSEEK_API_KEY", "YOUR_API_KEY_HERE"),
    "BASE_URL": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    "MODEL": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
    "TARGET_LANG": "English", 
    "MAX_RETRIES": 5
}

# 🔴 [极严苛的防假死策略] 分别设置连接、读取、写入的硬性超时
timeout_config = httpx.Timeout(
    connect=10.0, # 连接最长 10 秒
    read=20.0,    # 两次接收数据间的最长等待时间 20 秒 (绝杀假死)
    write=10.0,   # 发送请求最长 10 秒
    pool=10.0
)

client = OpenAI(
    api_key=CONFIG["API_KEY"], 
    base_url=CONFIG["BASE_URL"],
    timeout=timeout_config
)

# ==================== 2. 二维意图路由 & 占位符引擎 ====================

def encode_ids(text):
    text = re.sub(r"element\('GlobalId':\s*'([^']+)'\)", r'element("GlobalId": "\1")', text)
    pattern = r'(element\("GlobalId":\s*"[^"]+"\))'
    matches = re.findall(pattern, text)
    id_map = {}
    encoded_text = text
    for i, match in enumerate(matches):
        placeholder = f"[ELEM_{i+1}]"
        id_map[placeholder] = match
        encoded_text = encoded_text.replace(match, placeholder)
    return encoded_text, id_map

def decode_ids(text, id_map):
    for placeholder, original in id_map.items():
        text = text.replace(placeholder, original)
    return text

def build_system_prompt(tid):
    prefix, suffix = str(tid).split(".")
    
    rule = "[CRITICAL QUESTION SEMANTICS (VARY YOUR PHRASING)]\n"
    rule += "You must follow the logical intent below, but VARY your sentence structures and use synonyms. Make it sound natural!\n\n"
    
    if suffix == "1":
        rule += "- INTENT: Retrieve a specific value.\n"
        rule += "- ALLOWED PHRASING IDEAS: 'What's the...', 'Can you check the...', 'Tell me the...', 'Find out the...'\n"
        rule += "- PROHIBITED: Do not ask Yes/No questions.\n"
    elif suffix == "2":
        rule += "- INTENT: Verify if a condition is true or false.\n"
        rule += "- ALLOWED PHRASING IDEAS: 'Is it true that...', 'Does [ELEM_1] have...', 'Can you verify if...', 'Check whether...'\n"
    elif suffix == "3":
        if prefix == "2":
            rule += "- INTENT: Compare which element has a LARGER/GREATER value.\n"
            rule += "- ALLOWED PHRASING IDEAS: 'Which one is bigger, [ELEM_1] or [ELEM_2]?', 'Who has the larger...', 'Compare them and tell me which has more...'\n"
        elif prefix == "4":
            rule += "- INTENT: Compare which element has MORE connections.\n"
            rule += "- ALLOWED PHRASING IDEAS: 'Which one has more...', 'Who connects to more stuff...'\n"
        else:
            rule += "- INTENT: Check if two elements are EXACTLY EQUAL in a property.\n"
            rule += "- ALLOWED PHRASING IDEAS: 'Do [ELEM_1] and [ELEM_2] match?', 'Are they identical in...', 'Is the [property] the same for both?'\n"
            rule += "- PROHIBITED: NEVER ask 'What is the difference'. Even if the Robotic Input asks for the difference, you MUST completely rephrase it to ask if they match.\n"
    elif suffix == "4":
        if prefix == "2":
            rule += "- INTENT: Calculate the TOTAL SUM of a value.\n"
            rule += "- ALLOWED PHRASING IDEAS: 'What is the total...', 'Calculate the sum of...', 'Give me the combined...'\n"
        else:
            rule += "- INTENT: COUNT the quantity of a specific component type.\n"
            rule += "- RULE: You MUST use the 'Type' from the [Context Info] (e.g., IfcWall -> walls, IfcOpeningElement -> openings).\n"
            rule += "- ALLOWED PHRASING IDEAS: 'How many [type]...', 'Count the number of...', 'Find the total amount of...'\n"
    elif suffix == "5":
        rule += "- INTENT: Global search to list all matching elements.\n"
        rule += "- ALLOWED PHRASING IDEAS: 'List all...', 'Show me every...', 'Pull up all the...', 'Give me the IDs for...'\n"

    rule += "\n[CRITICAL ANSWER CONSTRAINTS]\n"
    rule += "1. **STRICT ANTI-ROUNDING (FATAL ERROR IF FAILED)**: If [Raw Answer] is a decimal number (e.g. 0.9166666666666666), COPY IT EXACTLY. NEVER ROUND IT.\n"
    
    if suffix == "3" and prefix == "2":
        rule += "2. **COMPARISON RESULT**: The raw answer is 'Element A' (refers to [ELEM_1]), 'Element B' (refers to [ELEM_2]), or 'Equal'. State this clearly using the placeholders (e.g., '[ELEM_2] is larger'). Do not just say Yes/No.\n"
    elif suffix == "2" or (suffix == "3" and prefix != "2"):
        rule += "2. **BOOLEANS**: If Raw Answer is 'True'/'False', answer naturally ('Yes, it is' / 'No, they don't match' / 'Yes, they are identical').\n"
    else:
        rule += "2. **DIRECT ANSWER**: Output the answer naturally based on the [Raw Answer].\n"
        
    return rule

BASE_SYSTEM_PROMPT = f"""
# ROLE
You are a pragmatic Construction Site Foreman. Rewrite BIM queries into casual {CONFIG["TARGET_LANG"]}.

# GENERAL RULES:
1. **PLACEHOLDERS**: You will see placeholders like `[ELEM_1]`, `[ELEM_2]` in the [Robotic Input]. You MUST keep these placeholders exactly as they are in your rewritten question. DO NOT translate or modify them.
2. **NATURAL TONE**: Speak directly, removing robotic/academic fluff.

# OUTPUT FORMAT (STRICT JSON):
{{
    "styled_question": "<rewritten question based on the CRITICAL RULE>",
    "styled_answer": "<natural answer based on Raw Answer>"
}}
"""

# ==================== 3. 核心处理逻辑 ====================

def sanitize_context(original_q, info):
    if 'element("GlobalId"' not in original_q:
        clean_info = json.loads(json.dumps(info))
        keys_to_clean = ["ReferenceElement", "Element", "Element_A", "Element_B", "ConnectedObject", "Subject"]
        for k in keys_to_clean:
            if k in clean_info and isinstance(clean_info[k], dict):
                clean_info[k] = {"Type": clean_info[k].get("Type", "Unknown")}
        return clean_info
    return info

def process_single_record(record):
    original_q = record.get("question", "")
    raw_answer = str(record.get("answer", ""))  
    tid = record.get("taxonomy_id", "1.1")
    
    encoded_q, id_map = encode_ids(original_q)
    safe_info = sanitize_context(original_q, record.get("info", {}))
    
    dynamic_rule = build_system_prompt(tid)
    dynamic_system_prompt = BASE_SYSTEM_PROMPT + "\n" + dynamic_rule
    
    is_list_answer = raw_answer.strip().startswith("[") and raw_answer.strip().endswith("]")
    display_raw_answer = "OMITTED_LIST" if is_list_answer else raw_answer

    user_prompt = f"""
[Taxonomy]: {tid}
[Context Info]: {json.dumps(safe_info)}
[Robotic Input]: {encoded_q}
[Raw Answer]: {display_raw_answer}

Generate valid JSON.
"""
    last_error_msg = "" 

    for attempt in range(CONFIG["MAX_RETRIES"]):
        try:
            response = client.chat.completions.create(
                model=CONFIG["MODEL"],
                messages=[
                    {"role": "system", "content": dynamic_system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.4, 
                max_tokens=1000  
            )
            
            res_json = json.loads(response.choices[0].message.content.strip())
            styled_q_encoded = res_json.get("styled_question", encoded_q)
            
            missing_placeholder = any(p not in styled_q_encoded for p in id_map.keys())
            if missing_placeholder:
                last_error_msg = "Placeholder Missing"
                print(f"  [!] 警告: 占位符丢失。触发重试... ({attempt+1}/{CONFIG['MAX_RETRIES']})")
                continue
                
            styled_q_decoded = decode_ids(styled_q_encoded, id_map)
            styled_a_encoded = raw_answer if is_list_answer else res_json.get("styled_answer", raw_answer)
            styled_a_decoded = decode_ids(styled_a_encoded, id_map)
            
            return True, styled_q_decoded, styled_a_decoded, ""
            
        except httpx.TimeoutException:
            last_error_msg = "API Timeout"
            print(f"  [!] API 请求超时，强制阻断！触发重试... ({attempt+1}/{CONFIG['MAX_RETRIES']})")
            time.sleep(1)
        except Exception as e:
            last_error_msg = f"JSON/API Error: {str(e)}"
            print(f"  [!] API 异常/JSON 解析失败: {e}. 重试... ({attempt+1}/{CONFIG['MAX_RETRIES']})")
            time.sleep(1)
            
    return False, original_q, raw_answer, last_error_msg

# ==================== 4. 批量主流程 (断点续传版) ====================
def batch_process():
    if not os.path.exists(CONFIG["INPUT_DIR"]): 
        print(f"❌ 找不到输入文件夹: {CONFIG['INPUT_DIR']}")
        return
    
    os.makedirs(CONFIG["OUTPUT_DIR"], exist_ok=True)
    os.makedirs(os.path.dirname(CONFIG["ERROR_LOG_FILE"]), exist_ok=True)
    
    jsonl_files = glob.glob(os.path.join(CONFIG["INPUT_DIR"], "*.jsonl"))
    
    if not jsonl_files:
        print(f"⚠️ 在 {CONFIG['INPUT_DIR']} 文件夹中没有找到任何 .jsonl 文件。")
        return
        
    print(f"🚀 开始执行【断点续传 + 强力防假死】批量 Style Transfer...")
    
    total_valid_across_files = 0
    total_errors_across_files = 0
    
    with open(CONFIG["ERROR_LOG_FILE"], 'a', encoding='utf-8') as f_error:
        
        for file_path in jsonl_files:
            filename = os.path.basename(file_path)
            base_name = os.path.splitext(filename)[0]
            
            output_path = os.path.join(CONFIG["OUTPUT_DIR"], filename)
            txt_output_path = os.path.join(CONFIG["OUTPUT_DIR"], f"{base_name}_comparison_log.txt")
            
            # 🔴 [核心新增] 断点续传逻辑：收集该文件已完成的 ID
            processed_ids = set()
            if os.path.exists(output_path):
                with open(output_path, 'r', encoding='utf-8') as check_f:
                    for line in check_f:
                        if line.strip():
                            try:
                                processed_ids.add(json.loads(line)["id"])
                            except:
                                pass
            
            if processed_ids:
                print(f"\n" + "="*60)
                print(f"📂 正在处理: {filename} (检测到历史记录，将跳过已完成的 {len(processed_ids)} 条数据)")
            else:
                print(f"\n" + "="*60)
                print(f"📂 正在全新处理: {filename}")
            
            file_valid_count = len(processed_ids) # 计入已完成的数量
            file_error_count = 0
            file_newly_processed = 0
            
            # 注意：这里改为了 'a' (追加模式)，确保不会覆盖之前辛苦跑出来的数据！
            with open(file_path, 'r', encoding='utf-8') as fin, \
                 open(output_path, 'a', encoding='utf-8') as fout, \
                 open(txt_output_path, 'a', encoding='utf-8') as ftxt:
                
                lines = fin.readlines()
                total_lines = len(lines)
                
                for i, line in enumerate(lines):
                    if not line.strip(): continue
                    record = json.loads(line)
                    
                    # 🔴 [核心新增] 如果这个 ID 已经成功跑过了，直接跳过！不消耗 API！
                    if record.get("id") in processed_ids:
                        continue
                        
                    is_success, styled_question, styled_answer, error_msg = process_single_record(record)
                    
                    final_record = {
                        "id": record.get("id"),
                        "taxonomy_id": record.get("taxonomy_id"),
                        "original_question": record.get("question", record.get("original_question", "")),
                        "styled_question": styled_question,
                        "info": record.get("info", {}),
                        "code": record.get("code", ""),
                        "original_answer": record.get("answer", record.get("original_answer", "")),
                        "styled_answer": styled_answer
                    }
                    
                    if not is_success:
                        error_record = {
                            "source_file": filename,
                            "error_reason": error_msg,
                            "failed_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "data": final_record 
                        }
                        f_error.write(json.dumps(error_record, ensure_ascii=False) + "\n")
                        f_error.flush()
                        file_error_count += 1
                        print(f"  [X] ID {final_record['id']} 转换彻底失败，已记录到 error_log.jsonl")
                    
                    fout.write(json.dumps(final_record, ensure_ascii=False) + "\n")
                    fout.flush()
                    
                    log_text = (
                        f"[{i+1}/{total_lines}] ID: {final_record['id']} (Taxonomy: {final_record['taxonomy_id']})\n"
                        f"  [Q-旧]: {final_record['original_question']}\n"
                        f"  [Q-新]: {final_record['styled_question']}\n"
                        f"  [A-旧]: {final_record['original_answer']}\n"
                        f"  [A-新]: {final_record['styled_answer']}\n" + "-" * 70 + "\n"
                    )
                    ftxt.write(log_text)
                    ftxt.flush()
                    
                    if is_success:
                        file_valid_count += 1
                        file_newly_processed += 1
                        
                    print(log_text.strip())

            total_valid_across_files += file_valid_count
            total_errors_across_files += file_error_count
            print(f"✅ 文件 {filename} 处理完成！(本次新增: {file_newly_processed}，文件总成功: {file_valid_count}，失败: {file_error_count})")

    print(f"\n🎉 批量风格转换大功告成！")
    print(f"   总计有效记录数: {total_valid_across_files} (含已完成缓存)")
    if total_errors_across_files > 0:
        print(f"⚠️ 发现 {total_errors_across_files} 条异常数据，请查看 '{CONFIG['ERROR_LOG_FILE']}'。")

if __name__ == "__main__":
    batch_process()
