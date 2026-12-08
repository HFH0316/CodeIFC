"""Export the pinned converter's entity/property/relationship projection directly to JSON."""
import argparse
import ast
import hashlib
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element

DEFAULT_CONVERTER = Path(__file__).resolve().with_name('ifc2graph.py')
EXCLUDED = ('IfcRelationship', 'IfcTypeObject', 'IfcPropertyDefinition',
            'IfcPresentationLayerAssignment', 'IfcOwnerHistory', 'IfcResource')
FUNCTIONS = {'get_uid', 'calculate_bbox', 'rgb_to_hex', 'build_mappings',
             'get_node_color', 'create_node', 'process_relationship'}


def node_record(label, **properties):
    # Neo4j drops null-valued properties. STEP IDs are local endpoint identities.
    props = {k: v for k, v in properties.items() if v is not None}
    return {'n': {'identity': props['ifc_step_id'], 'labels': [label], 'properties': props}}


def relationship_record(src, label, dst):
    return {'r': {'start': src['n']['identity'], 'end': dst['n']['identity'],
                  'type': label, 'properties': {}}}


def converter_functions(path, mode):
    code = path.read_bytes()
    if hashlib.sha256(code).hexdigest() != '4b6048adf2b0dd0301f3935728fa6b46691632bf46e57a7b09cd98d5f275ca6b':
        raise ValueError('Unregistered converter source')
    tree = ast.parse(code)
    tree.body = [item for item in tree.body if isinstance(item, ast.FunctionDef)
                 and item.name in FUNCTIONS]
    assert {item.name for item in tree.body} == FUNCTIONS
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    scope = dict(ifcopenshell=ifcopenshell, settings=settings,
                 Node=node_record, Relationship=relationship_record)
    exec(compile(tree, str(path), 'exec'), scope)
    if mode == 'semantic-only':
        scope['calculate_bbox'] = lambda entity: None
    return scope


def extract(source, output, converter, mode):
    functions = converter_functions(converter, mode)
    start = time.perf_counter()
    model = ifcopenshell.open(str(source))
    mappings = functions['build_mappings'](model)
    nodes, by_uid = [], {}
    for entity in model.by_type('IfcRoot'):
        if any(entity.is_a(k) for k in EXCLUDED):
            continue
        node, uid = functions['create_node'](entity, mappings, model)
        nodes.append(node)
        by_uid[uid] = node
    edges = [edge for rel in model.by_type('IfcRelationship')
             for edge in functions['process_relationship'](rel, by_uid)]
    for name, records in [('nodes', nodes), ('edges', edges)]:
        with (output / (name + '.json')).open('w', encoding='utf-8') as stream:
            json.dump(records, stream, ensure_ascii=False, indent=2, allow_nan=False)
    return dict(seconds=time.perf_counter() - start, nodes=len(nodes), edges=len(edges))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--ifc', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--converter', type=Path, default=DEFAULT_CONVERTER)
    parser.add_argument('--mode', choices=('with-AABB', 'with-bbox', 'semantic-only'), required=True,
                        help='with-AABB includes six axis-aligned bounding-box fields; with-bbox is an alias')
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error('output directory already exists')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as build_dir:
        work = Path(build_dir) / 'facts'
        work.mkdir()
        info = extract(args.ifc, work, args.converter, args.mode)
        (work / 'measurement.json').write_text(json.dumps(info) + '\n', encoding='utf-8')
        work.rename(args.output)
