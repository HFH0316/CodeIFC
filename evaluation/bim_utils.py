# bim_utils.py
import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.util.selector

# 全局模型变量
model = None

def load_model(file_path):
    """
    动态加载新模型（必不可少）。
    每次处理新 IFC 文件前，调用此函数切换上下文。
    """
    global model
    try:
        model = ifcopenshell.open(file_path)
        return True
    except Exception as e:
        print(f"模型加载失败: {e}")
        return False

def get_elem(global_id):
    """安全获取实体，防止新模型中存在无效 ID"""
    if not model:
        raise ValueError("模型未加载，请先调用 load_model(file_path)")
    try:
        return model.by_id(global_id)
    except:
        return None

def extract_color(style_item):
    """带安全钳制的颜色提取器，防止新模型脏数据导致溢出"""
    if not hasattr(style_item, "Styles"): return None
    for style_assignment in style_item.Styles:
        if style_assignment.is_a("IfcPresentationStyleAssignment"):
            for style in style_assignment.Styles:
                if style.is_a("IfcSurfaceStyle"):
                    for s in style.Styles:
                        if s.is_a("IfcSurfaceStyleShading") or s.is_a("IfcSurfaceStyleRendering"):
                            c = s.SurfaceColour
                            # 安全钳制机制
                            r = max(0, min(255, int(c.Red * 255)))
                            g = max(0, min(255, int(c.Green * 255)))
                            b = max(0, min(255, int(c.Blue * 255)))
                            return "#{:02X}{:02X}{:02X}".format(r, g, b)
                            
        elif style_assignment.is_a("IfcSurfaceStyle"):
            for s in style_assignment.Styles:
                if s.is_a("IfcSurfaceStyleShading") or s.is_a("IfcSurfaceStyleRendering"):
                    c = s.SurfaceColour
                    r = max(0, min(255, int(c.Red * 255)))
                    g = max(0, min(255, int(c.Green * 255)))
                    b = max(0, min(255, int(c.Blue * 255)))
                    return "#{:02X}{:02X}{:02X}".format(r, g, b)
    return None

def get_prop(elem, prop_name):
    """最高优先级的原生属性解析，兼容所有 IFC 规范"""
    if not elem: 
        return None # 核心防御：防止新模型中找不到构件导致彻底崩溃

    # 1. 第一级：显式属性 (如 Name, GlobalId)
    if hasattr(elem, prop_name): 
        return getattr(elem, prop_name)

    # 2. 第二级：IFC 标准关联材质与颜色 (移至 Psets 之前，符合国际标准)
    if prop_name == "Type_Name":
        type_obj = ifcopenshell.util.element.get_type(elem)
        return type_obj.Name if type_obj else None

    if prop_name == "Material" and hasattr(elem, "HasAssociations"):
        for assoc in elem.HasAssociations:
            if assoc.is_a("IfcRelAssociatesMaterial"):
                mat = assoc.RelatingMaterial
                if mat.is_a("IfcMaterial"): return mat.Name
                elif mat.is_a("IfcMaterialLayerSetUsage"):
                    layers = [layer.Material.Name for layer in mat.ForLayerSet.MaterialLayers if layer.Material]
                    return ", ".join(layers)
                elif mat.is_a("IfcMaterialList"):
                    mats = [m.Name for m in mat.Materials]
                    return ", ".join(mats)
                    
    if prop_name == "Color":
        if hasattr(elem, "Representation") and elem.Representation:
            for rep in elem.Representation.Representations:
                if hasattr(rep, "Items"):
                    for item in rep.Items:
                        if hasattr(item, "StyledByItem") and item.StyledByItem:
                            for sbi in item.StyledByItem:
                                c = extract_color(sbi)
                                if c: return c
                                
        if hasattr(elem, "HasAssociations"):
            for assoc in elem.HasAssociations:
                if assoc.is_a("IfcRelAssociatesMaterial"):
                    mat = assoc.RelatingMaterial
                    mats = []
                    if mat.is_a("IfcMaterial"): mats.append(mat)
                    elif mat.is_a("IfcMaterialLayerSetUsage"):
                        mats.extend([layer.Material for layer in mat.ForLayerSet.MaterialLayers if layer.Material])
                    elif mat.is_a("IfcMaterialList"):
                        mats.extend(mat.Materials)
                    for m in mats:
                        if hasattr(m, "HasRepresentation") and m.HasRepresentation:
                            for m_rep in m.HasRepresentation:
                                if hasattr(m_rep, "Representations"):
                                    for sbi in m_rep.Representations:
                                        c = extract_color(sbi)
                                        if c: return c

    # 3. 第三级：深度遍历自定义属性集 Psets (最耗时，放在最后作为兜底)
    try:
        psets = ifcopenshell.util.element.get_psets(elem)
        for pset_name, props in psets.items():
            if prop_name in props: 
                return props[prop_name]
    except:
        pass # 防止 ifcopenshell 底层针对某些损坏的属性集抛出异常

    return None

def get_related_ids(rel, subj_id):
    if not rel: return []
    ids = []
    for i in range(len(rel)):
        val = rel[i]
        if isinstance(val, (list, tuple)):
            for item in val:
                if hasattr(item, "GlobalId") and item.GlobalId != subj_id: ids.append(item.GlobalId)
        elif hasattr(val, "GlobalId") and val.GlobalId != subj_id: ids.append(val.GlobalId)
    return ids