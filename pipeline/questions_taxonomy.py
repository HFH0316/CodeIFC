# -*- coding: utf-8 -*-
import json
import time
import os
from openai import OpenAI

# ==================== 配置 ====================
CONFIG = {
    "INPUT_FILE": "prompts_taxonomy_4x5x_only.jsonl",  # 上一个脚本生成的 Prompt 文件
    "OUTPUT_FILE": "questions_taxonomy_4x5x_only.jsonl", # 最终结果文件
    "API_KEY": os.getenv("DEEPSEEK_API_KEY", "YOUR_API_KEY_HERE"),
    "BASE_URL": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),   # 使用 DeepSeek 或其他兼容 OpenAI 协议的接口
    "MODEL": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
    "MAX_RETRIES": 3                          # API 调用失败时的最大重试次数
}

client = OpenAI(api_key=CONFIG["API_KEY"], base_url=CONFIG["BASE_URL"])

def call_llm_with_retry(prompt_data):
    """
    负责调用 LLM 并获取生成的问题文本。
    包含错误处理和重试机制，防止网络波动导致中断。
    """
    instruction = json.loads(prompt_data)
    
    # 构造发给 LLM 的用户消息
    user_msg = f"""
[Context Data]
{json.dumps(instruction.get('context', {}), indent=2)}

[Task]
{instruction.get('task', '')}
"""
    for attempt in range(CONFIG["MAX_RETRIES"]):
        try:
            response = client.chat.completions.create(
                model=CONFIG["MODEL"],
                messages=[
                    {"role": "system", "content": "You are a construction data expert. Generate a specific question based on the provided context."},
                    {"role": "user", "content": user_msg}
                ],
                temperature=0.7
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            print(f"⚠️ Error (Attempt {attempt+1}): {e}")
            time.sleep(2)
    return None

def clean_context_for_output(raw_context):
    """
    （保留原有的清理逻辑，具体实现取决于你的需求，
    这里假设它只返回最小化的、不含无关属性的上下文）
    """
    # 示例：直接返回，因为 prompts_taxonomy.jsonl 已经被优化过了
    # 如果需要进一步清理（比如移除 bbox），可以在这里写
    return raw_context

if __name__ == "__main__":
    if not os.path.exists(CONFIG["INPUT_FILE"]):
        print(f"❌ Input file not found: {CONFIG['INPUT_FILE']}")
        exit()

    print(f"🚀 Starting generation using {CONFIG['MODEL']}...")
    
    with open(CONFIG["INPUT_FILE"], 'r', encoding='utf-8') as fin, \
         open(CONFIG["OUTPUT_FILE"], 'w', encoding='utf-8') as fout:
        
        lines = fin.readlines()
        total = len(lines)
        
        for i, line in enumerate(lines):
            if not line.strip(): continue
            
            # 1. 调用 LLM 生成问题文本
            question = call_llm_with_retry(line)
            
            if question:
                data = json.loads(line)
                
                # 3. 扁平化/清洗 Context
                raw_context = data.get("context", {})
                minified_context = clean_context_for_output(raw_context)

                # [更改 - Schema 统一]
                # 不再使用 record.update(minified_context)
                # 而是将所有上下文信息封装到 'info' 字段中
                record = {
                    "id": f"q_{i}",
                    "taxonomy_id": data.get("taxonomy_id"), 
                    "question": question,
                    "info": minified_context  # 统一封装
                }
                
                # 4. 实时写入文件
                fout.write(json.dumps(record, ensure_ascii=False) + "\n")
                fout.flush()
                print(f"[{i+1}/{total}] {data.get('taxonomy_id')} -> Generated.")
            
            # 避免请求过快
            time.sleep(0.5)
            
    print("✅ Done!")
