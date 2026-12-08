# -*- coding: utf-8 -*-
import json
import random
import logging
from collections import defaultdict

# ==================== 1. 全局配置区域 ====================
FILES = {
    "NODES": "4351_arc_nodes.json",
    "RELS": "4351_arc_relationships.json"
}
OUTPUT_FILE = "prompts_taxonomy_4351_arc.jsonl"

logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')

# ==================== 2. 数据管理类 ====================
class GraphDataManager:
    def __init__(self, nodes_file, rels_file):
        self.nodes = {} 
        self.indices = {
            "all": [],                       
            "by_type": defaultdict(list),    
            "dynamic_geo": defaultdict(list),
            "dynamic_pset": defaultdict(list),
            "dynamic_rels": defaultdict(lambda: defaultdict(list))
        }
        self._load_data(nodes_file, rels_file)

    def _load_data(self, nodes_file, rels_file):
        print("⏳ Loading Graph Data & Discovering Properties...")
        
        # --- 1. 加载节点 ---
        with open(nodes_file, 'r', encoding='utf-8-sig') as f:
            for item in json.load(f):
                n = item.get('n', item)
                nid = str(n.get('identity'))
                labels = n.get('labels', ["Unknown"])
                props = n.get('properties', {})
                
                if not props: continue

                self.nodes[nid] = {
                    "id": nid, 
                    "GlobalId": props.get("GlobalId"), 
                    "Name": props.get("Name"),
                    "Type": labels[0],
                    "props": props
                }
                
                self.indices["all"].append(nid)
                self.indices["by_type"][labels[0]].append(nid)
                
                for key in props.keys():
                    if key.startswith("BaseQuantities") or key in ["Width", "Height", "Length", "Area", "Volume", "Depth", "Perimeter", "GrossFootprintArea", "NetFootprintArea"]:
                        self.indices["dynamic_geo"][key].append(nid)
                    elif key.startswith("Pset") or key in ["Material", "Color", "FireRating", "IsExternal", "LoadBearing", "Reference", "Type_Name"]:
                        self.indices["dynamic_pset"][key].append(nid)

        # --- 2. 加载关系 ---
        with open(rels_file, 'r', encoding='utf-8-sig') as f:
            for item in json.load(f):
                p = item.get('p')
                if not p: continue
                for seg in p.get('segments', []):
                    r = seg['relationship']
                    src, tgt, rtype = str(r['start']), str(r['end']), r['type']
                    if src not in self.nodes or tgt not in self.nodes: continue
                    self.indices["dynamic_rels"][rtype][src].append(tgt)
                            
        print(f"✅ Loaded {len(self.nodes)} nodes.")
        print(f"   - Discovered {len(self.indices['dynamic_geo'])} geometry types.")
        print(f"   - Discovered {len(self.indices['dynamic_rels'])} relation types.")

    def get_full_node(self, nid):
        """[新增] 获取完整节点信息，供内部按需提取"""
        if nid not in self.nodes: return {}
        node = self.nodes[nid]
        base = {"GlobalId": node["GlobalId"], "Type": node["Type"], "Name": node.get("Name")}
        base.update(node['props'])
        return base

    def get_clean_node(self, nid):
        """保留原方法以兼容旧逻辑"""
        if nid not in self.nodes: return {}
        node = self.nodes[nid]
        cleaned = {"GlobalId": node["GlobalId"], "Type": node["Type"]}
        for k, v in node['props'].items():
            if v is not None and v != "":
                cleaned[k] = v     
        return cleaned

# ==================== 3. 指令生成类 (集成 Taxonomy) ====================
class TaxonomyGenerator:
    def __init__(self, mgr):
        self.mgr = mgr
        self.prompts = []
        
        # [A] 静态模板 (Category 1: 基础合规)
        self.STATIC_POOLS = {
            "1.1": [ # 事实检索
                "Generate a site inspection question asking to identify the specific type/class of element [GlobalId].", 
                "Generate a request to read the IFC definition or model tag of the element for the installation log.", 
                "Generate a question asking: 'What is the exact component classification of [GlobalId]?'"
            ],
            "1.2": [ # 真值验证
                "Generate a compliance check question: 'Is element [GlobalId] correctly tagged as {target_type}?'", 
                "Generate a verification request to confirm if the element matches the design specification of a '{target_type}'.", 
                "Generate a True/False question asking if the installer has identified this as a '{target_type}'."
            ],
            "1.3": [ # 比较对比
                "Generate a comparison question asking if Element A and Element B are of the same construction type.", 
                "Generate a question checking if the installation manual for Element A applies to Element B (Type consistency)."
            ],
            "1.4": [ # 统计聚合
                "Generate a quantity takeoff question asking for the total count of '{target_type}' required for the site.", 
                "Generate a request to count how many '{target_type}' units are present in the model."
            ],
            "1.5": [ # 拓扑推理
                "Generate a procurement list request: 'List all GlobalIds for elements of type {target_type}.'", 
                "Generate a command to retrieve the full manifest of '{target_type}' instances."
            ]
        }
        
        # [B] 通用模板 (Category 2-5)
        self.GENERIC_POOLS = {
            # --- 2. 几何量测 (Geometry) ---
            "2.1": [ # 事实检索
                "Generate a measurement question asking for the design value of '{prop_clean}'.", 
                "Generate a site check request: 'What is the specified {prop_clean} for this element?'", 
                "Generate a question retrieving the '{prop_clean}' for quantity survey purposes."
            ],
            "2.2": [ # 真值验证
                "Generate a tolerance check: 'Is the {prop_clean} greater than {val}?'", 
                "Generate a compliance question checking if the {prop_clean} meets the requirement (> {val}).", 
                "Generate a verification question: 'Does the element dimension {prop_clean} match the approximation of {val}?'"
            ],
            "2.3": [ # 比较对比
                "Generate a comparison question: 'Which element requires more material? (Compare {prop_clean})'", 
                "Generate a site decision question: 'Between Element A and B, which one has the larger {prop_clean}?'"
            ],
            "2.4": [ # 统计聚合
                "Generate a quantity takeoff question: 'Calculate the total {prop_clean} for all {type_name} elements.'", 
                "Generate a material estimation request summing up the {prop_clean} for the specified category."
            ],
            "2.5": [ # 拓扑推理
                "Generate a filtering request to list all elements with {prop_clean} exceeding {val}.", 
                "Generate a search query for large-scale items based on {prop_clean} threshold {val}."
            ],
            
            # --- 3. 语义属性 (Semantics) ---
            "3.1": [ # 事实检索
                "Generate a specification query asking for the '{prop_clean}' of the element.", 
                "Generate a material check question: 'What is the {prop_clean} specified for this component?'", 
                "Generate a question asking to read the property '{prop_clean}' from the product data."
            ],
            "3.2": [ # 真值验证
                "Generate a quality control question: 'Is the {prop_clean} of this element marked as {val}?'", 
                "Generate a compliance verification: 'Verify if the property {prop_clean} matches the spec {val}.'"
            ],
            "3.3": [ # 比较对比
                "Generate a consistency check: 'Do Element A and B share the same {prop_clean} specification?'", 
                "Generate a question asking to compare the {prop_clean} between two delivery items."
            ],
            "3.4": [ # 统计聚合
                "Generate a statistical question counting elements with specific spec: '{prop_clean} = {val}'.", 
                "Generate a request to count how many components are compliant with {prop_clean} being '{val}'."
            ],
            "3.5": [ # 拓扑推理
                "Generate a list request for all elements where '{prop_clean}' is specified as '{val}'.", 
                "Generate a search query to find all components with the property '{prop_clean}' set to '{val}'."
            ],

            # --- 4. 构造逻辑 (Construction/Relations) ---
            "4.1": [ 
                "Generate a question asking to identify the object linked to the element via '{rel_clean}'.", 
                "Generate a request to find what is connected to this element through the '{rel_clean}' relationship.", 
                "Generate a query to retrieve the ID of the component that has a '{rel_clean}' relation with the subject."
            ],
            "4.2": [ 
                "Generate a verification question: 'Does this element have any '{rel_clean}' connection?'", 
                "Generate a check to confirm if the element is linked to any object via '{rel_clean}'.", 
                "Generate a True/False question asking if the '{rel_clean}' relationship exists for this ID."
            ],
            "4.3": [ 
                "Generate a comparison question: 'Which of the two elements has more '{rel_clean}' connections?'", 
                "Generate a question comparing the targets linked by '{rel_clean}' for Element A and Element B.", 
                "Generate a query asking if Element A and Element B are connected to the same object via '{rel_clean}'."
            ],
            "4.4": [ 
                "Generate a statistical question counting the total number of objects linked via '{rel_clean}'.", 
                "Generate a request to count how many '{tgt_type}' elements are connected through '{rel_clean}'.", 
                "Generate a quantity check asking for the number of relationships of type '{rel_clean}' on this element."
            ],
            "4.5": [ 
                "Generate a list request: 'List all GlobalIds connected to this element via {rel_clean}.'", 
                "Generate a command to retrieve the full manifest of objects linked by '{rel_clean}'.", 
                "Generate a topology query to show the network of components defined by '{rel_clean}'."
            ],

            # --- 5. 空间定位 (Spatial) ---
            "5.1": [ 
                "Generate a location query asking which spatial container (via '{rel_clean}') the element belongs to.", 
                "Generate a request to find the location/parent object defined by the '{rel_clean}' relationship.", 
                "Generate a question asking 'Where is this element located?' based on '{rel_clean}'."
            ],
            "5.2": [ 
                "Generate a verification question: 'Is this element correctly located in {loc_name} (via {rel_clean})?'", 
                "Generate a conflict check to confirm if the element falls under the spatial node '{loc_name}'.", 
                "Generate a validation request asking if the spatial relationship '{rel_clean}' points to '{loc_name}'."
            ],
            "5.3": [ 
                "Generate a question checking if Element A and Element B share the same spatial parent via '{rel_clean}'.", 
                "Generate a logistics question: 'Are these two elements in the same zone defined by {rel_clean}?'", 
                "Generate a comparison asking if the spatial container for Element A is different from Element B."
            ],
            "5.4": [ 
                "Generate an inventory question counting the total items contained in '{loc_name}' via '{rel_clean}'.", 
                "Generate a progress tracking request: 'How many elements are spatially linked to {loc_name}?'", 
                "Generate a density check counting relationships of type '{rel_clean}' within the target zone."
            ],
            "5.5": [ 
                "Generate a pick-list request to list all GlobalIds contained in '{loc_name}' via '{rel_clean}'.", 
                "Generate a search query to find all assets belonging to the spatial node '{loc_name}'.", 
                "Generate a recursion request to list children elements under '{loc_name}' using relation '{rel_clean}'."
            ]
        }

    def clean_prop_name(self, raw_key):
        if "." in raw_key: return raw_key.split(".")[-1]
        return raw_key

    def clean_rel_name(self, raw_key):
        if raw_key.upper().startswith("IFCREL"): return raw_key[3:]
        return raw_key

    def _get_minimal_context(self, full_node, required_keys=[]):
        """只保留 GlobalId, Type, Name 和必要的属性"""
        minimal = {
            "GlobalId": full_node["GlobalId"],
            "Type": full_node["Type"],
            "Name": full_node.get("Name", "Unnamed")
        }
        for k in required_keys:
            if k in full_node:
                minimal[k] = full_node[k]
        return minimal

    def _add_raw(self, tid, ctx, instruction):
        """
        构建最终Prompt
        """
        task = (
            f"TASK: {instruction}\n\n"
            "### STRICT FORMATTING RULES ###\n"
            "1. USE THIS FORMAT ONLY WHEN REFERENCING A SPECIFIC OBJECT INSTANCE:\n"
            "   element(\"GlobalId\": \"<GUID_FROM_CONTEXT>\")\n"
            "2. DO NOT USE THIS FORMAT for statistical questions (e.g. 'How many elements...').\n"
            "3. DO NOT INVENT IDS. You MUST use the GlobalId provided in the [Context Data] JSON below.\n"
            "4. DO NOT use the example IDs shown below (like 'EXAMPLE_ID').\n\n"
            "### EXAMPLES (DO NOT COPY THESE IDS) ###\n"
            "RIGHT: Calculate the total GrossVolume of element(\"GlobalId\": \"3b2A$...\").\n"
            "RIGHT: Is element(\"GlobalId\": \"1xY9...\") external?\n"
            "WRONG: element(\"GlobalId\": \"12345\") (This ID does not exist)\n"
            "OUTPUT QUESTION ONLY IN ENGLISH."
        )
        self.prompts.append(json.dumps({"taxonomy_id": tid, "context": ctx, "task": task}, ensure_ascii=False))

    def _add_static(self, tid, ctx, **kwargs):
        templates = self.STATIC_POOLS.get(tid, ["Generate a question."])
        instruction = random.choice(templates).format(**kwargs)
        self._add_raw(tid, ctx, instruction)

    def _add_generic(self, tid, pool_key, ctx, **kwargs):
        templates = self.GENERIC_POOLS.get(pool_key, ["Generate a question."])
        instruction = random.choice(templates).format(**kwargs)
        self._add_raw(tid, ctx, instruction)

    def generate_all(self, limit=3):
        mgr = self.mgr
        all_ids = mgr.indices["all"]
        print("🚀 Generating Optimized Prompts with Data Cleaning...")

        # ==================== T1: Basic Compliance ====================
        for _ in range(limit):
            full_n = mgr.get_full_node(random.choice(all_ids))
            n_ctx = self._get_minimal_context(full_n)

            self._add_static("1.1", {"Element": n_ctx})
            self._add_static("1.2", {"Element": n_ctx}, target_type=full_n['Type'])
            
            if len(all_ids) > 1:
                full_a = mgr.get_full_node(random.choice(all_ids))
                full_b = mgr.get_full_node(random.choice(all_ids))
                self._add_static("1.3", {
                    "Element_A": self._get_minimal_context(full_a), 
                    "Element_B": self._get_minimal_context(full_b)
                })
            
            tt = random.choice(list(mgr.indices["by_type"].keys()))
            self._add_static("1.4", {"Target": tt}, target_type=tt)
            self._add_static("1.5", {"Target": tt}, target_type=tt)

        # ==================== T2: Geometry ====================
        for prop_key, nids in mgr.indices["dynamic_geo"].items():
            if len(nids) < 1: continue
            prop_clean = self.clean_prop_name(prop_key)
            
            selected_nids = random.sample(nids, min(len(nids), limit))
            for nid in selected_nids:
                full_n = mgr.get_full_node(nid)
                
                # [更改 - 数据清洗] 过滤掉 None 或 空值
                val = full_n.get(prop_key, None)
                if val is None or val == "": 
                    continue

                n_ctx = self._get_minimal_context(full_n, required_keys=[prop_key])
                
                self._add_generic("2.1", "2.1", {"Element": n_ctx}, prop_clean=prop_clean)
                self._add_generic("2.2", "2.2", {"Element": n_ctx}, prop_clean=prop_clean, val=val)
                self._add_generic("2.4", "2.4", {"Element": n_ctx}, prop_clean=prop_clean, type_name=full_n['Type'])
                self._add_generic("2.5", "2.5", {"Element": n_ctx}, prop_clean=prop_clean, val=val)

            if len(nids) >= 2:
                for _ in range(limit):
                    id_a, id_b = random.sample(nids, 2)
                    self._add_generic("2.3", "2.3", 
                                      {
                                          "Element_A": self._get_minimal_context(mgr.get_full_node(id_a), [prop_key]), 
                                          "Element_B": self._get_minimal_context(mgr.get_full_node(id_b), [prop_key])
                                      }, 
                                      prop_clean=prop_clean)

        # ==================== T3: Semantics ====================
        for prop_key, nids in mgr.indices["dynamic_pset"].items():
            if len(nids) < 1: continue
            prop_clean = self.clean_prop_name(prop_key)
            selected_nids = random.sample(nids, min(len(nids), limit))
            
            for nid in selected_nids:
                full_n = mgr.get_full_node(nid)
                
                # [更改 - 数据清洗] 过滤掉 None, "Unknown" 或 空值
                val = full_n.get(prop_key, None)
                if val is None or val == "Unknown" or val == "": 
                    continue

                n_ctx = self._get_minimal_context(full_n, required_keys=[prop_key])
                
                self._add_generic("3.1", "3.1", {"Element": n_ctx}, prop_clean=prop_clean)
                self._add_generic("3.2", "3.2", {"Element": n_ctx}, prop_clean=prop_clean, val=val)
                self._add_generic("3.4", "3.4", {"Criteria": f"{prop_clean}={val}", "ReferenceElement": n_ctx}, prop_clean=prop_clean, val=val)
                self._add_generic("3.5", "3.5", {"Criteria": f"{prop_clean}={val}"}, prop_clean=prop_clean, val=val)

            if len(nids) >= 2:
                for _ in range(limit):
                    id_a, id_b = random.sample(nids, 2)
                    self._add_generic("3.3", "3.3", 
                                      {
                                          "Element_A": self._get_minimal_context(mgr.get_full_node(id_a), [prop_key]), 
                                          "Element_B": self._get_minimal_context(mgr.get_full_node(id_b), [prop_key])
                                      }, 
                                      prop_clean=prop_clean)

        # ==================== T4 & T5: Relations ====================
        SPATIAL_KEYWORDS = ["SPATIAL", "CONTAINED", "AGGREGATES", "ASSIGNMENT", "BOUNDARY"]

        for rel_type, src_map in mgr.indices["dynamic_rels"].items():
            rel_clean = self.clean_rel_name(rel_type)
            if any(k in rel_type.upper() for k in SPATIAL_KEYWORDS):
                tax_prefix = "5"
                pool_prefix = "5"
            else:
                tax_prefix = "4"
                pool_prefix = "4"

            all_pairs = []
            for s, targets in src_map.items():
                for t in targets:
                    all_pairs.append((s, t))
            
            if not all_pairs: continue

            selected_pairs = random.sample(all_pairs, min(len(all_pairs), limit))
            for s_id, t_id in selected_pairs:
                full_s = mgr.get_full_node(s_id)
                full_t = mgr.get_full_node(t_id)
                
                ctx = {
                    "Subject": self._get_minimal_context(full_s), 
                    "ConnectedObject": self._get_minimal_context(full_t), 
                    "Relation": rel_clean
                }
                
                loc_fmt = f'element("GlobalId": "{full_t["GlobalId"]}")'
                
                self._add_generic(f"{tax_prefix}.1", f"{pool_prefix}.1", ctx, rel_clean=rel_clean)
                self._add_generic(f"{tax_prefix}.2", f"{pool_prefix}.2", ctx, rel_clean=rel_clean, loc_name=loc_fmt)
                self._add_generic(f"{tax_prefix}.4", f"{pool_prefix}.4", ctx, rel_clean=rel_clean, tgt_type=full_t['Type'], loc_name=loc_fmt)
                self._add_generic(f"{tax_prefix}.5", f"{pool_prefix}.5", ctx, rel_clean=rel_clean, loc_name=loc_fmt)

            src_keys = list(src_map.keys())
            if len(src_keys) >= 2:
                for _ in range(limit):
                    id_a, id_b = random.sample(src_keys, 2)
                    ctx = {
                        "Element_A": self._get_minimal_context(mgr.get_full_node(id_a)),
                        "Element_B": self._get_minimal_context(mgr.get_full_node(id_b)),
                        "Relation": rel_clean
                    }
                    self._add_generic(f"{tax_prefix}.3", f"{pool_prefix}.3", ctx, rel_clean=rel_clean)

        return self.prompts

if __name__ == "__main__":
    mgr = GraphDataManager(FILES["NODES"], FILES["RELS"])
    gen = TaxonomyGenerator(mgr)
    prompts = gen.generate_all(limit=3) 
    
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        for p in prompts: f.write(p + "\n")
        
    print(f"🎉 Generated {len(prompts)} formatted prompts.")