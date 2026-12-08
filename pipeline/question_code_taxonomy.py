# -*- coding: utf-8 -*-
import json
import os

# ==================== 配置区域 ====================
INPUT_FILE = "questions_taxonomy_4351_arc.jsonl"
OUTPUT_FILE = "question_code_taxonomy_4351_arc.jsonl"

# ==================== 1. 公共代码头 ====================
COMMON_HEADER = """import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.util.selector

model = ifcopenshell.open(FILE_PATH)

def get_elem(global_id):
    try:
        return model.by_id(global_id)
    except:
        return None

def get_prop(elem, prop_name):
    if hasattr(elem, prop_name):
        return getattr(elem, prop_name)
    psets = ifcopenshell.util.element.get_psets(elem)
    for pset_name, props in psets.items():
        if prop_name in props:
            return props[prop_name]
    return None
"""

# ==================== 2. 代码模板库 (已修复) ====================
CODE_TEMPLATES = {
    # --- Category 1: 基础合规 ---
    "1.1": """
elem = get_elem("{Element[GlobalId]}")
print(elem.is_a())
""",
    "1.2": """
elem = get_elem("{Element[GlobalId]}")
print(elem.is_a("{target_type}"))
""",
    "1.3": """
e1 = get_elem("{Element_A[GlobalId]}")
e2 = get_elem("{Element_B[GlobalId]}")
print(e1.is_a() == e2.is_a())
""",
    "1.4": """
elems = model.by_type("{Target}")
print(len(elems))
""",
    "1.5": """
elems = model.by_type("{Target}")
print([e.GlobalId for e in elems])
""",

    # --- Category 2: 几何量测 ---
    "2.1": """
elem = get_elem("{Element[GlobalId]}")
print(get_prop(elem, "{prop_clean}"))
""",
    "2.2": """
elem = get_elem("{Element[GlobalId]}")
val = get_prop(elem, "{prop_clean}")
# [Fix] Changed > to >= to avoid paradox when comparing same values
print(float(val) >= float({val}))
""",
    "2.3": """
e1 = get_elem("{Element_A[GlobalId]}")
e2 = get_elem("{Element_B[GlobalId]}")
v1 = get_prop(e1, "{prop_clean}")
v2 = get_prop(e2, "{prop_clean}")
if float(v1) > float(v2): print("Element A")
elif float(v1) < float(v2): print("Element B")
else: print("Equal")
""",
    "2.4": """
elems = model.by_type("{type_name}")
total = 0.0
for e in elems:
    v = get_prop(e, "{prop_clean}")
    if v: total += float(v)
print(total)
""",
    "2.5": """
elems = model.by_type("{Element[Type]}")
res = []
threshold = float({val})
for e in elems:
    v = get_prop(e, "{prop_clean}")
    if v and float(v) > threshold: res.append(e.GlobalId)
print(res)
""",

    # --- Category 3: 语义属性 ---
    "3.1": """
elem = get_elem("{Element[GlobalId]}")
print(get_prop(elem, "{prop_clean}"))
""",
    "3.2": """
elem = get_elem("{Element[GlobalId]}")
val = get_prop(elem, "{prop_clean}")
print(str(val) == "{val}")
""",
    "3.3": """
e1 = get_elem("{Element_A[GlobalId]}")
e2 = get_elem("{Element_B[GlobalId]}")
v1 = get_prop(e1, "{prop_clean}")
v2 = get_prop(e2, "{prop_clean}")
print(v1 == v2)
""",
    "3.4": """
elems = model.by_type("{ReferenceElement[Type]}")
count = 0
for e in elems:
    v = get_prop(e, "{prop_clean}")
    if str(v) == "{val}": count += 1
print(count)
""",
    "3.5": """
elems = model.by_type("IfcProduct")
res = []
for e in elems:
    v = get_prop(e, "{prop_clean}")
    if str(v) == "{val}": res.append(e.GlobalId)
print(res)
""",

    # --- Category 4: 构造逻辑 (Fixed Prefix Issue) ---
    "4.1": """
subj = get_elem("{Subject[GlobalId]}")
ids = []
for rel in model.get_inverse(subj):
    if rel.is_a("IfcRel{Relation}"): 
        if hasattr(rel, "RelatedObjects"):
            for item in rel.RelatedObjects:
                if item.GlobalId != subj.GlobalId: ids.append(item.GlobalId)
        elif hasattr(rel, "RelatingObject"):
            if rel.RelatingObject.GlobalId != subj.GlobalId: ids.append(rel.RelatingObject.GlobalId)
print(ids)
""",
    "4.2": """
subj = get_elem("{Subject[GlobalId]}")
found = False
for rel in model.get_inverse(subj):
    if rel.is_a("IfcRel{Relation}"): 
        found = True
        break
print(found)
""",
    "4.3": """
e1 = get_elem("{Element_A[GlobalId]}")
e2 = get_elem("{Element_B[GlobalId]}")
def count_rel(e, rtype):
    return len([r for r in model.get_inverse(e) if r.is_a(rtype)])
print(count_rel(e1, "IfcRel{Relation}") > count_rel(e2, "IfcRel{Relation}"))
""",
    "4.4": """
subj = get_elem("{Subject[GlobalId]}")
count = 0
for rel in model.get_inverse(subj):
    if rel.is_a("IfcRel{Relation}"): 
        if hasattr(rel, "RelatedObjects"): count += len(rel.RelatedObjects)
print(count)
""",
    "4.5": """
subj = get_elem("{Subject[GlobalId]}")
ids = set()
for rel in model.get_inverse(subj):
    if rel.is_a("IfcRel{Relation}"): 
        if hasattr(rel, "RelatedObjects"):
            for o in rel.RelatedObjects: ids.add(o.GlobalId)
print(list(ids))
""",

    # --- Category 5: 空间定位 (Fixed Subject/Object Logic) ---
    "5.1": """
# [Fix] Use ConnectedObject (Element) to find its Container
elem = get_elem("{ConnectedObject[GlobalId]}")
container = ifcopenshell.util.element.get_container(elem)
if container: print(container.GlobalId)
else: print(None)
""",
    "5.2": """
# [Fix] Use ConnectedObject (Element) to check against Subject (Container)
elem = get_elem("{ConnectedObject[GlobalId]}")
container = ifcopenshell.util.element.get_container(elem)
target = "{Subject[GlobalId]}"
print(container.GlobalId == target if container else False)
""",
    "5.3": """
e1 = get_elem("{Element_A[GlobalId]}")
e2 = get_elem("{Element_B[GlobalId]}")
c1 = ifcopenshell.util.element.get_container(e1)
c2 = ifcopenshell.util.element.get_container(e2)
print(c1.GlobalId == c2.GlobalId if (c1 and c2) else False)
""",
    "5.4": """
# [Fix] Use Subject (Container) to find contained elements
space = get_elem("{Subject[GlobalId]}")
count = 0
if hasattr(space, "ContainsElements"):
    for rel in space.ContainsElements:
        count += len(rel.RelatedElements)
print(count)
""",
    "5.5": """
# [Fix] Use Subject (Container) to list contained elements
space = get_elem("{Subject[GlobalId]}")
ids = []
if hasattr(space, "ContainsElements"):
    for rel in space.ContainsElements:
        for el in rel.RelatedElements:
            ids.append(el.GlobalId)
print(ids)
"""
}

# ==================== 3. 核心逻辑：变量推导 ====================

STANDARD_KEYS = {"GlobalId", "Type", "Name"}

def derive_template_vars(tid, info):
    """
    根据 Taxonomy ID 和 info 字典，推导出缺失的模板变量。
    """
    vars = {}
    
    # --- Category 1 ---
    if tid == "1.2":
        if "Element" in info:
            vars["target_type"] = info["Element"].get("Type")
            
    # --- Category 2 & 3 (Geometry & Semantics) ---
    if tid.startswith("2.") or tid.startswith("3."):
        
        if tid == "3.5" and "Criteria" in info:
            criteria = info["Criteria"]
            if "=" in criteria:
                prop, val = criteria.split("=", 1)
                vars["prop_clean"] = prop.split(".")[-1] if "." in prop else prop
                vars["val"] = val
        else:
            target_node = info.get("Element") or info.get("Element_A") or info.get("ReferenceElement")
            
            if target_node:
                prop_keys = set(target_node.keys()) - STANDARD_KEYS
                if prop_keys:
                    raw_key = list(prop_keys)[0]
                    clean_key = raw_key.split(".")[-1] if "." in raw_key else raw_key
                    vars["prop_clean"] = clean_key
                    vars["val"] = target_node[raw_key]
        
        # 2.4 需要 type_name
        if tid == "2.4" and "Element" in info:
            vars["type_name"] = info["Element"].get("Type")
            
    return vars

def generate_dataset():
    if not os.path.exists(INPUT_FILE):
        print(f"❌ Input file not found: {INPUT_FILE}")
        return

    print(f"🚀 Processing {INPUT_FILE} -> {OUTPUT_FILE}...")
    
    with open(INPUT_FILE, 'r', encoding='utf-8') as fin, \
         open(OUTPUT_FILE, 'w', encoding='utf-8') as fout:
        
        count = 0
        success_count = 0
        
        for line in fin:
            if not line.strip(): continue
            count += 1
            
            try:
                record = json.loads(line)
                tid = record.get("taxonomy_id")
                info = record.get("info", {})
                
                template = CODE_TEMPLATES.get(tid)
                if not template:
                    print(f"⚠️ Warning: No template for {tid}")
                    continue
                
                # 1. 推导缺失变量
                derived_vars = derive_template_vars(tid, info)
                
                # 2. 合并变量
                fill_data = {**info, **derived_vars}
                
                # 3. 填充模板
                try:
                    code_body = template.format(**fill_data)
                except KeyError as k:
                    print(f"❌ Missing key {k} for {record['id']} (Taxonomy {tid})")
                    continue
                
                full_code = COMMON_HEADER + "\n" + code_body.strip()
                
                # 4. 构建记录
                new_record = {
                    "id": record["id"],
                    "taxonomy_id": record["taxonomy_id"],
                    "question": record["question"],
                    "code": full_code,
                    "info": record["info"]
                }
                
                fout.write(json.dumps(new_record, ensure_ascii=False) + "\n")
                success_count += 1
                
            except json.JSONDecodeError:
                print("❌ Invalid JSON line.")
                continue

    print(f"✅ Done! Processed {count} records, generated {success_count} code samples.")
    print(f"📂 Output saved to: {OUTPUT_FILE}")

if __name__ == "__main__":
    generate_dataset()