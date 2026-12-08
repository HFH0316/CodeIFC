# -*- coding: utf-8 -*-

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element
import os
import time
from py2neo import Graph, Node, Relationship, Subgraph

# ==============================================================================
# 1. 配置区域 (Configuration)
# ==============================================================================
CONFIG = {
    "IFC_FILE": os.getenv("IFC_PATH", "duplex_arc.ifc"),      # 你的 IFC 文件路径
    "DB_URI": os.getenv("NEO4J_URI", "bolt://localhost:7687"),
    "DB_USER": os.getenv("NEO4J_USER", "neo4j"),
    "DB_PASS": os.getenv("NEO4J_PASS", "YOUR_NEO4J_PASSWORD"),
}

# 初始化几何计算设置 (用于计算 BoundingBox)
settings = ifcopenshell.geom.settings()
settings.set(settings.USE_WORLD_COORDS, True)

# ==============================================================================
# 2. 基础工具函数 (Helper Functions)
# ==============================================================================

def init_graph_db():
    """连接数据库并清空现有数据 (开发环境用)"""
    print(f"🔌 连接 Neo4j: {CONFIG['DB_URI']} ...")
    graph = Graph(CONFIG['DB_URI'], auth=(CONFIG['DB_USER'], CONFIG['DB_PASS']))
    graph.delete_all()
    print("🗑️  数据库已清空 (Clean Slate).")
    return graph

def get_uid(entity):
    """获取唯一标识符"""
    if hasattr(entity, "GlobalId") and entity.GlobalId:
        return entity.GlobalId
    return f"{entity.is_a()}_{entity.id()}"

def calculate_bbox(entity):
    """计算构件的 Axis Aligned Bounding Box (AABB)"""
    try:
        if hasattr(entity, "Representation") and entity.Representation:
            shape = ifcopenshell.geom.create_shape(settings, entity)
            verts = shape.geometry.verts 
            xs = verts[0::3]
            ys = verts[1::3]
            zs = verts[2::3]
            return {
                "bbox_min_x": min(xs), "bbox_max_x": max(xs),
                "bbox_min_y": min(ys), "bbox_max_y": max(ys),
                "bbox_min_z": min(zs), "bbox_max_z": max(zs)
            }
    except:
        return None
    return None

def rgb_to_hex(rgb_tuple):
    """将 (1.0, 0.0, 0.0) 格式的 RGB 转为 #FF0000 字符串"""
    if not rgb_tuple: return None
    r, g, b = rgb_tuple
    return "#{:02x}{:02x}{:02x}".format(int(r * 255), int(g * 255), int(b * 255))

# ==============================================================================
# 3. 预处理映射 (Mapping Builders)
# ==============================================================================

def build_mappings(ifc_file):
    print("🔍 [预处理] 正在构建数据映射表 (Type, Material, Pset, Color)...")
    
    # --- A. 类型映射 ---
    type_map = {}
    for rel in ifc_file.by_type("IfcRelDefinesByType"):
        if rel.RelatingType and rel.RelatedObjects:
            for obj in rel.RelatedObjects:
                type_map[obj.id()] = rel.RelatingType

    # --- B. 材料映射 ---
    material_map = {}
    for rel in ifc_file.by_type("IfcRelAssociatesMaterial"):
        if rel.RelatingMaterial and rel.RelatedObjects:
            mat = rel.RelatingMaterial
            mat_name = "Unknown"
            if mat.is_a("IfcMaterial"):
                mat_name = mat.Name
            elif mat.is_a("IfcMaterialList") and mat.Materials:
                mat_name = ", ".join([m.Name for m in mat.Materials if m.Name])
            elif mat.is_a("IfcMaterialLayerSetUsage") and mat.ForLayerSet:
                layers = mat.ForLayerSet.MaterialLayers
                mat_name = ", ".join([l.Material.Name for l in layers if l.Material])
            
            for obj in rel.RelatedObjects:
                material_map[obj.id()] = mat_name

    # --- C. 属性与数量映射 (修复了覆盖问题) ---
    pset_map = {}
    for rel in ifc_file.by_type("IfcRelDefinesByProperties"):
        if not rel.RelatingPropertyDefinition or not rel.RelatedObjects:
            continue
            
        prop_def = rel.RelatingPropertyDefinition
        props_dict = {}
        
        # 获取属性集名称作为前缀，防止同名属性覆盖
        # 例如: "Pset_WallCommon"
        pset_prefix = prop_def.Name if prop_def.Name else "UnknownPset"

        # 1. 处理普通属性集 (Pset)
        if prop_def.is_a("IfcPropertySet"):
            for prop in prop_def.HasProperties:
                if prop.is_a("IfcPropertySingleValue") and prop.NominalValue:
                    # 关键修改：key 包含前缀
                    key = f"{pset_prefix}.{prop.Name}"
                    props_dict[key] = prop.NominalValue.wrappedValue
        
        # 2. 处理数量集 (Qto)
        elif prop_def.is_a("IfcElementQuantity"):
            for q in prop_def.Quantities:
                val = None
                if hasattr(q, "LengthValue"): val = q.LengthValue
                elif hasattr(q, "AreaValue"): val = q.AreaValue
                elif hasattr(q, "VolumeValue"): val = q.VolumeValue
                elif hasattr(q, "CountValue"): val = q.CountValue
                elif hasattr(q, "WeightValue"): val = q.WeightValue
                
                if val is not None:
                    # 关键修改：key 包含前缀
                    key = f"{pset_prefix}.{q.Name}"
                    props_dict[key] = val

        if props_dict:
            for obj in rel.RelatedObjects:
                eid = obj.id()
                if eid not in pset_map: pset_map[eid] = {}
                pset_map[eid].update(props_dict)

    # --- D. 颜色/样式映射 (新增) ---
    # 逻辑：构建 { RepresentationItem_ID : HexColorString }
    style_map = {}
    styled_items = ifc_file.by_type("IfcStyledItem")
    
    for item in styled_items:
        if not item.Item: continue # 必须关联几何对象
        
        rgb = None
        # 深度遍历样式层级
        for style_assign in item.Styles:
            if not style_assign.is_a("IfcPresentationStyleAssignment"): continue
            for style in style_assign.Styles:
                if not style.is_a("IfcSurfaceStyle"): continue
                for sub_style in style.Styles:
                    # Shading 包含 Rendering，都能提取颜色
                    if sub_style.is_a("IfcSurfaceStyleShading"):
                        col = sub_style.SurfaceColour
                        rgb = (col.Red, col.Green, col.Blue)
                        break
                if rgb: break
            if rgb: break
            
        if rgb:
            style_map[item.Item.id()] = rgb_to_hex(rgb)

    print(f"   ✅ 映射完成: 类型({len(type_map)}), 材料({len(material_map)}), 属性({len(pset_map)}), 颜色({len(style_map)})")
    return type_map, material_map, pset_map, style_map

# ==============================================================================
# 4. 核心逻辑：节点创建 (Node Creation)
# ==============================================================================

def get_node_color(entity, style_map):
    """尝试从构件的几何表达中查找颜色"""
    if not hasattr(entity, "Representation") or not entity.Representation:
        return None
    
    # 构件 -> Representation -> Representations List -> Items List
    # 我们检查是否有任何几何 Item 在 style_map 中有记录
    try:
        if entity.Representation.Representations:
            for rep in entity.Representation.Representations:
                if rep.Items:
                    for item in rep.Items:
                        if item.id() in style_map:
                            return style_map[item.id()] # 找到第一个颜色即返回
    except:
        pass
    return None

def create_node(entity, mappings, ifc_file):
    type_map, mat_map, pset_map, style_map = mappings
    uid = get_uid(entity)
    eid = entity.id()
    
    # 1. 基础属性
    props = {
        "GlobalId": uid,
        "ifc_step_id": eid,
        "Name": entity.Name if entity.Name else "",
        "IfcClass": entity.is_a()
    }
    
    # 2. 合并类型信息
    if eid in type_map:
        t = type_map[eid]
        props["Type_Name"] = t.Name if t.Name else ""
        props["Type_Entity"] = t.is_a()
        if hasattr(t, "Tag") and t.Tag:
            props["Type_Tag"] = t.Tag

    # 3. 合并材料信息
    if eid in mat_map:
        props["Material"] = mat_map[eid]

    # 4. 合并属性集 (已包含前缀修复)
    if eid in pset_map:
        props.update(pset_map[eid])
        
    # 5. 合并颜色信息 (新增)
    color = get_node_color(entity, style_map)
    if color:
        props["Color"] = color

    # 6. 几何包围盒
    if entity.is_a("IfcProduct"):
        bbox = calculate_bbox(entity)
        if bbox:
            props.update(bbox)

    node = Node(entity.is_a(), **props)
    return node, uid

# ==============================================================================
# 5. 核心逻辑：关系处理 (Relationship Processing)
# ==============================================================================

def process_relationship(rel_entity, node_map):
    rels = []
    info = rel_entity.get_info()
    source = None
    targets = []
    
    for k, v in info.items():
        if k.startswith("Relating") and hasattr(v, "GlobalId"):
            source = v
        elif k.startswith("Related"):
            if isinstance(v, (list, tuple)):
                targets.extend(v)
            elif hasattr(v, "GlobalId"):
                targets.append(v)
    
    if source and targets:
        src_uid = get_uid(source)
        if src_uid in node_map:
            src_node = node_map[src_uid]
            for tgt in targets:
                tgt_uid = get_uid(tgt)
                if tgt_uid in node_map:
                    tgt_node = node_map[tgt_uid]
                    rel_name = rel_entity.is_a().replace("IfcRel", "").upper()
                    rels.append(Relationship(src_node, rel_name, tgt_node))
    return rels

# ==============================================================================
# 6. 主程序
# ==============================================================================

def main():
    start_time = time.time()
    
    graph = init_graph_db()
    print(f"📂 加载文件: {CONFIG['IFC_FILE']} ...")
    ifc_file = ifcopenshell.open(CONFIG['IFC_FILE'])
    
    # 传入 mappings (现在包含 style_map)
    mappings = build_mappings(ifc_file)
    
    print("🚀 开始转换 (Fix: Pset Namespacing & Colors)...")
    
    # --- 阶段 1: 创建节点 ---
    node_map = {}
    nodes_list = []
    
    ignore_parent_types = [
        "IfcRelationship", "IfcTypeObject", "IfcPropertyDefinition",
        "IfcPresentationLayerAssignment", "IfcOwnerHistory", "IfcResource"
    ]

    all_roots = ifc_file.by_type("IfcRoot")
    
    for ent in all_roots:
        is_ignored = False
        for parent in ignore_parent_types:
            if ent.is_a(parent):
                is_ignored = True
                break
        if is_ignored: continue
            
        node, uid = create_node(ent, mappings, ifc_file)
        nodes_list.append(node)
        node_map[uid] = node
        
    print(f"      - 共生成 {len(nodes_list)} 个核心节点。")

    # --- 阶段 2: 建立关系 ---
    rel_list = []
    for rel_ent in ifc_file.by_type("IfcRelationship"):
        extracted_rels = process_relationship(rel_ent, node_map)
        rel_list.extend(extracted_rels)
        
    print(f"      - 共提取 {len(rel_list)} 条语义边。")

    # --- 阶段 3: 写入 ---
    print("💾 正在提交数据到 Neo4j...")
    tx = graph.begin()
    subgraph = Subgraph(nodes_list, rel_list)
    tx.create(subgraph)
    graph.commit(tx)

    end_time = time.time()
    duration = end_time - start_time
    print(f"✨ 转换完成! 总耗时: {duration:.2f} 秒")

if __name__ == "__main__":
    main()
