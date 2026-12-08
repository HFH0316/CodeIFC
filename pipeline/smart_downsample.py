# -*- coding: utf-8 -*-
import argparse
import os
import json
import random
import re
from collections import defaultdict, Counter

# ==================== 配置区域 ====================
INPUT_DIR = "style_transfer_clean_20"
OUTPUT_DIR = "style_transfer_balanced_v2"
MAX_PER_SUBTASK = 1200  # Maximum records retained per taxonomy cell.

def round_robin_sample(records_list, target_count):
    """基于文件源的轮询抽样 (Round-Robin)"""
    file_buckets = defaultdict(list)
    for r in records_list:
        file_buckets[r["source_file"]].append(r)
    
    for k in file_buckets:
        random.shuffle(file_buckets[k])
    
    sampled = []
    active_buckets = list(file_buckets.values())
    
    while len(sampled) < target_count and active_buckets:
        for bucket in active_buckets[:]:
            if bucket:
                sampled.append(bucket.pop(0))
                if len(sampled) >= target_count:
                    break
            else:
                active_buckets.remove(bucket)
                
    return sampled

def get_natural_sort_key(record):
    """
    核心黑科技：自然排序生成器 (Natural Sort Key)
    确保 source_file 相同的条件下，q_2 会排在 q_10 前面，而不是字符串的字典序。
    """
    src = record.get("source_file", "")
    id_str = str(record.get("id", ""))
    
    # 用正则提取 ID 中的数字部分
    num_match = re.search(r'\d+', id_str)
    id_num = int(num_match.group()) if num_match else 0
    
    return (src, id_num, id_str)

def balance_dataset_and_stat(input_dir=INPUT_DIR, output_dir=OUTPUT_DIR, max_per_subtask=MAX_PER_SUBTASK):
    os.makedirs(output_dir, exist_ok=True)
    records_by_tax = defaultdict(list)
    total_loaded = 0

    print(f"⏳ 正在加载数据并注入 Metadata...")
    for filename in os.listdir(input_dir):
        if not filename.endswith(".jsonl"): continue
        ifc_filename = filename.replace("question_code_", "").replace(".jsonl", ".ifc")
        
        with open(os.path.join(input_dir, filename), 'r', encoding='utf-8') as f:
            for line in f:
                if not line.strip(): continue
                try:
                    record = json.loads(line)
                    new_record = {"source_file": ifc_filename}
                    new_record.update(record)
                    
                    tid = new_record.get("taxonomy_id", "Unknown")
                    records_by_tax[tid].append(new_record)
                    total_loaded += 1
                except json.JSONDecodeError:
                    continue

    print(f"✅ 成功加载 {total_loaded} 条数据。开始二维分层抽样...\n")

    balanced_records = []
    for tid, records in sorted(records_by_tax.items()):
        sampled_records = round_robin_sample(records, max_per_subtask)
        balanced_records.extend(sampled_records)
        print(f"🎯 Taxonomy {tid}: 抽取了 {len(sampled_records)} 条数据.")

    # ==================== 新增功能：排序 ====================
    print("\n🔤 正在按照源文件名与 ID 进行自然排序 (Natural Sorting)...")
    balanced_records.sort(key=get_natural_sort_key)

    # ==================== 新增功能：统计与打印 ====================
    print("\n📊 最终数据集文件来源分布统计:")
    final_counts = Counter(r["source_file"] for r in balanced_records)
    
    # 按照数据量从大到小，若数据量相同则按文件名排序
    sorted_stats = sorted(final_counts.items(), key=lambda x: (-x[1], x[0]))
    
    print("-" * 50)
    for filename, count in sorted_stats:
        # 计算该文件在总数据集中的占比
        ratio = (count / len(balanced_records)) * 100
        print(f"   📄 {filename:<40} | {count:>5} 条 | 占比: {ratio:>5.2f}%")
    print("-" * 50)
    print(f"   🔍 总计包含独立 IFC 文件数: {len(final_counts)} 个")
    
    # ==================== 数据落盘 ====================
    output_file = os.path.join(output_dir, "bim_qa_dataset.jsonl")
    with open(output_file, 'w', encoding='utf-8') as f:
        for r in balanced_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print("\n🎉 数据处理完成！")
    print(f"🎯 最终数据量: {len(balanced_records)}")
    print(f"💾 有序数据集已保存至: {output_file}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Taxonomy-aware and source-file round-robin downsampling for IFC2Graph-Bench."
    )
    parser.add_argument("--input-dir", default=INPUT_DIR)
    parser.add_argument("--output-dir", default=OUTPUT_DIR)
    parser.add_argument("--max-per-taxonomy", type=int, default=MAX_PER_SUBTASK)
    args = parser.parse_args()

    balance_dataset_and_stat(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        max_per_subtask=args.max_per_taxonomy,
    )
