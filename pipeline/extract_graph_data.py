# -*- coding: utf-8 -*-
import json
import os
from py2neo import Graph

# ==================== 配置区域 ====================
CONFIG = {
    "DB_URI": os.getenv("NEO4J_URI", "bolt://localhost:7687"),
    "DB_USER": os.getenv("NEO4J_USER", "neo4j"),
    "DB_PASS": os.getenv("NEO4J_PASS", "YOUR_NEO4J_PASSWORD"),
    "MODEL_NAME": "4351_arc",          # 当前处理的模型名称前缀
}

# 输出文件夹配置
OUT_DIRS = {
    "nodes": "nodes",
    "rels": "relationships"
}

def setup_dirs():
    for d in OUT_DIRS.values():
        if not os.path.exists(d):
            os.makedirs(d)

def extract_graph():
    setup_dirs()
    
    print(f"🔌 正在连接 Neo4j 数据库: {CONFIG['DB_URI']} ...")
    try:
        graph = Graph(CONFIG['DB_URI'], auth=(CONFIG['DB_USER'], CONFIG['DB_PASS']))
    except Exception as e:
        print(f"❌ 数据库连接失败: {e}")
        return

    # 1. 提取 Nodes (节点)
    print("⏳ 正在提取节点数据 (Nodes)...")
    nodes_query = "MATCH (n) RETURN id(n) AS identity, labels(n) AS labels, properties(n) AS properties"
    nodes_data = []
    
    for record in graph.run(nodes_query):
        # 封装为 graph2prompt_taxonomy.py 期望的 {"n": {...}} 格式
        node_dict = {
            "identity": record["identity"],
            "labels": record["labels"],
            "properties": record["properties"]
        }
        nodes_data.append({"n": node_dict})
        
    nodes_file = os.path.join(OUT_DIRS["nodes"], f"{CONFIG['MODEL_NAME']}_nodes.json")
    with open(nodes_file, 'w', encoding='utf-8') as f:
        json.dump(nodes_data, f, ensure_ascii=False, indent=2)
    print(f"✅ 成功提取 {len(nodes_data)} 个节点，已保存至: {nodes_file}")

    # 2. 提取 Relationships (关系)
    print("⏳ 正在提取关系数据 (Relationships)...")
    rels_query = "MATCH (s)-[r]->(e) RETURN id(s) AS start, type(r) AS type, id(e) AS end, properties(r) AS properties"
    rels_data = []
    
    for record in graph.run(rels_query):
        # 封装为 graph2prompt_taxonomy.py 期望的 {"r": {...}} 格式
        rel_dict = {
            "type": record["type"],
            "start": record["start"],
            "end": record["end"],
            "properties": record["properties"]
        }
        rels_data.append({"r": rel_dict})

    rels_file = os.path.join(OUT_DIRS["rels"], f"{CONFIG['MODEL_NAME']}_relationships.json")
    with open(rels_file, 'w', encoding='utf-8') as f:
        json.dump(rels_data, f, ensure_ascii=False, indent=2)
    print(f"✅ 成功提取 {len(rels_data)} 条关系，已保存至: {rels_file}")

    print("\n🎉 数据提取全部完成！现在你可以运行 graph2prompt 相关的脚本了。")

if __name__ == "__main__":
    extract_graph()
