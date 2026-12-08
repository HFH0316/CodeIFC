import os
import json
import logging
import glob
import time
from py2neo import Graph

# 导入同级目录下的模块
import ifc2graph
import graph2prompt_taxonomy
import questions_taxonomy
import question_code_taxonomy
import validate_dataset

# ==================== USER CONFIGURATION ====================
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_AUTH = (
    os.getenv("NEO4J_USER", "neo4j"),
    os.getenv("NEO4J_PASS", "YOUR_NEO4J_PASSWORD"),
)

# 文件夹路径配置 (自动生成)
BASE_DIR = os.path.abspath(os.getenv("CODEIFC_WORK_DIR", "."))
DIRS = {
    "ifc": os.path.join(BASE_DIR, "ifc"),
    "nodes": os.path.join(BASE_DIR, "nodes"),
    "rels": os.path.join(BASE_DIR, "relationships"),
    "prompts": os.path.join(BASE_DIR, "prompts_taxonomy"),
    "questions": os.path.join(BASE_DIR, "questions_taxonomy"),
    "codes": os.path.join(BASE_DIR, "question_code_taxonomy"),
    "final": os.path.join(BASE_DIR, "question_code_raw")
}

logging.basicConfig(level=logging.INFO, format='%(asctime)s - PIPELINE - %(message)s')

def ensure_dirs():
    """确保所有输出文件夹存在"""
    for d in DIRS.values():
        if not os.path.exists(d):
            os.makedirs(d)

def step_1_run_ifc2graph(files):
    """
    Args:
        files (dict): 当前文件的路径字典
    """
    logging.info(">>> [1/5] Running ifc2graph.py ...")
    
    # 1.1 修改配置
    ifc2graph.CONFIG["IFC_FILE"] = files["ifc_input"]
    ifc2graph.CONFIG["DB_URI"] = NEO4J_URI
    ifc2graph.CONFIG["DB_USER"] = NEO4J_AUTH[0]
    ifc2graph.CONFIG["DB_PASS"] = NEO4J_AUTH[1]

    # 1.2 运行主程序
    ifc2graph.main()

    logging.info(">>> [1/5] Exporting Data from Neo4j to JSON ...")
    
    # 1.3 连接数据库并导出数据
    graph = Graph(NEO4J_URI, auth=NEO4J_AUTH)
    
    # 导出 Nodes (MATCH (n) RETURN n)
    nodes_data = []
    for record in graph.run("MATCH (n) RETURN n"):
        node = record["n"]
        node_obj = {
            "identity": node.identity,
            "labels": list(node.labels),
            "properties": dict(node)
        }
        nodes_data.append({"n": node_obj})
    
    with open(files["nodes_json"], "w", encoding="utf-8") as f:
        json.dump(nodes_data, f, ensure_ascii=False, indent=2)

    # 导出 Relationships (MATCH p=()-->() RETURN p)
    rels_data = []
    for record in graph.run("MATCH p=()-->() RETURN p"):
        path = record["p"]
        segments = []
        for rel in path.relationships:
            seg = {
                "start": {
                    "identity": rel.start_node.identity,
                    "labels": list(rel.start_node.labels),
                    "properties": dict(rel.start_node)
                },
                "relationship": {
                    "identity": rel.identity,
                    "start": rel.start_node.identity,
                    "end": rel.end_node.identity,
                    "type": type(rel).__name__,
                    "properties": dict(rel)
                },
                "end": {
                    "identity": rel.end_node.identity,
                    "labels": list(rel.end_node.labels),
                    "properties": dict(rel.end_node)
                }
            }
            segments.append(seg)
            
        rels_data.append({"p": {"segments": segments}})
        
    with open(files["rels_json"], "w", encoding="utf-8") as f:
        json.dump(rels_data, f, ensure_ascii=False, indent=2)
        
    logging.info(f"    Saved nodes to: {files['nodes_json']}")
    logging.info(f"    Saved relationships to: {files['rels_json']}")

def step_2_run_graph2prompt(files):
    logging.info(">>> [2/5] Running graph2prompt_taxonomy.py ...")
    
    # 修改全局变量 FILES 和 OUTPUT_FILE
    graph2prompt_taxonomy.FILES = {
        "NODES": files["nodes_json"],
        "RELS": files["rels_json"]
    }
    graph2prompt_taxonomy.OUTPUT_FILE = files["prompts_out"]
    
    # 重新初始化并运行
    mgr = graph2prompt_taxonomy.GraphDataManager(
        graph2prompt_taxonomy.FILES["NODES"], 
        graph2prompt_taxonomy.FILES["RELS"]
    )
    gen = graph2prompt_taxonomy.TaxonomyGenerator(mgr)
    prompts = gen.generate_all(limit=3)  # 您可以调整 limit
    
    with open(graph2prompt_taxonomy.OUTPUT_FILE, 'w', encoding='utf-8') as f:
        for p in prompts: f.write(p + "\n")
        
    logging.info(f"    Generated prompts: {files['prompts_out']}")

def step_3_run_questions(files):
    logging.info(">>> [3/5] Running questions_taxonomy.py ...")
    
    # 修改配置
    questions_taxonomy.CONFIG["INPUT_FILE"] = files["prompts_out"]
    questions_taxonomy.CONFIG["OUTPUT_FILE"] = files["questions_out"]
    
    # API credentials are read by questions_taxonomy.py from environment variables.
    
    if os.path.exists(files["questions_out"]):
        os.remove(files["questions_out"]) # 清除旧文件
        
    with open(questions_taxonomy.CONFIG["INPUT_FILE"], 'r', encoding='utf-8') as fin, \
         open(questions_taxonomy.CONFIG["OUTPUT_FILE"], 'w', encoding='utf-8') as fout:
        
        lines = fin.readlines()
        total_lines = len(lines)
        for i, line in enumerate(lines):
            if not line.strip(): continue
            
            # 调用模块内的生成函数
            question = questions_taxonomy.call_llm_with_retry(line)
            
            if question:
                data = json.loads(line)
                raw_context = data.get("context", {})
                minified_context = questions_taxonomy.clean_context_for_output(raw_context)
                record = {
                    "id": f"q_{i}",
                    "taxonomy_id": data.get("taxonomy_id"), 
                    "question": question,
                    "info": minified_context
                }
                fout.write(json.dumps(record, ensure_ascii=False) + "\n")
                fout.flush()
                # 打印进度，使用 print 而不是 logging 避免刷屏
                print(f"    Generating question {i+1}/{total_lines}...", end="\r")
            
            time.sleep(0.5) # 避免速率限制
            
    print("") # 换行
    logging.info(f"    Questions saved to: {files['questions_out']}")

def step_4_run_code_gen(files):
    logging.info(">>> [4/5] Running question_code_taxonomy.py ...")
    
    # 修改配置
    question_code_taxonomy.INPUT_FILE = files["questions_out"]
    question_code_taxonomy.OUTPUT_FILE = files["code_out"]
    
    # 运行
    question_code_taxonomy.generate_dataset()
    logging.info(f"    Codes saved to: {files['code_out']}")

def step_5_run_validate(files):
    logging.info(">>> [5/5] Running validate_dataset.py ...")
    
    # 修改配置
    validate_dataset.INPUT_FILE = files["code_out"]
    validate_dataset.OUTPUT_FILE = files["validate_out"]
    validate_dataset.REAL_IFC_PATH = files["ifc_input"]  # 关键：指向真实的 IFC 文件
    
    # 运行
    validate_dataset.validate()
    logging.info(f"    Final Validated Dataset: {files['validate_out']}")

def main():
    ensure_dirs()
    
    # 1. 自动搜索 ifc 文件夹下的所有 .ifc 文件
    ifc_pattern = os.path.join(DIRS["ifc"], "*.ifc")
    ifc_files = glob.glob(ifc_pattern)
    
    if not ifc_files:
        logging.error(f"❌ 在 {DIRS['ifc']} 中未找到 .ifc 文件")
        return

    logging.info(f"🔍 Found {len(ifc_files)} IFC files to process.")

    # 2. 遍历每个文件
    for idx, ifc_path in enumerate(ifc_files):
        # 提取基础文件名 (例如 "model.ifc" -> "model")
        filename_with_ext = os.path.basename(ifc_path)
        base_name = os.path.splitext(filename_with_ext)[0]
        
        logging.info("=" * 60)
        logging.info(f"🚀 Processing File [{idx+1}/{len(ifc_files)}]: {filename_with_ext}")
        logging.info("=" * 60)

        # 3. 为当前文件构建路径字典
        current_files = {
            "ifc_input": ifc_path,
            "nodes_json": os.path.join(DIRS["nodes"], f"{base_name}_nodes.json"),
            "rels_json": os.path.join(DIRS["rels"], f"{base_name}_relationships.json"),
            "prompts_out": os.path.join(DIRS["prompts"], f"prompts_taxonomy_{base_name}.jsonl"),
            "questions_out": os.path.join(DIRS["questions"], f"questions_taxonomy_{base_name}.jsonl"),
            "code_out": os.path.join(DIRS["codes"], f"question_code_taxonomy_{base_name}.jsonl"),
            "validate_out": os.path.join(DIRS["final"], f"question_code_{base_name}.jsonl")
        }

        try:
            step_1_run_ifc2graph(current_files)
            step_2_run_graph2prompt(current_files)
            step_3_run_questions(current_files)
            step_4_run_code_gen(current_files)
            step_5_run_validate(current_files)
            
            logging.info(f"✅ 完成文件: {base_name}")
            
        except Exception as e:
            logging.error(f"❌ 处理文件 {base_name} 时出错: {e}")
            import traceback
            traceback.print_exc()
            # 继续处理下一个文件，而不是直接退出
            continue

    logging.info("🏁 所有任务执行完毕！")

if __name__ == "__main__":
    main()
