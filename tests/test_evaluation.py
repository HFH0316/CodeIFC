import json,sys,tempfile,unittest,multiprocessing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evaluation'))
import score
import evaluator_fixed as e
import ifcopenshell
from unittest.mock import patch
import hashlib

class ComparatorTests(unittest.TestCase):
    def test_float_tolerance(self):
        self.assertTrue(e.compare_outputs('1','1.0000005')[0])
        self.assertFalse(e.compare_outputs('1','1.000002')[0])
        self.assertTrue(e.compare_outputs('0','0.0000005')[0])
    def test_types_and_case(self):
        self.assertFalse(e.compare_outputs('True','1')[0])
        self.assertTrue(e.compare_outputs('True','true')[0])
        self.assertFalse(e.compare_outputs('Wall','wall')[0])
    def test_list_order_and_multiplicity(self):
        self.assertTrue(e.compare_outputs('[1, 2, 2]','[2, 1]')[0])
        self.assertFalse(e.compare_outputs('[1, 2]','[2, 1]',list_mode='ordered')[0])
    def test_truncated_visible_prefix_only(self):
        self.assertTrue(e.compare_outputs("['a', ... and 2 more items]","['a','x','y']")[0])
        self.assertFalse(e.compare_outputs("['a', ... and 2 more items]","['a','x']")[0])
        self.assertFalse(e.compare_outputs("['a', ... and 2 more items]","['z','x','y']")[0])
        self.assertTrue(e.compare_outputs("['a','b', ... and 2 more items]","['b','a', ... and 2 more items]")[0])
    def test_program_preparation(self):
        self.assertEqual(e.prepare_code_for_execution('```python\nprint(1)\n```',True,'none')[0],'print(1)')
        self.assertEqual(e.prepare_code_for_execution('print(1))',False,'none')[0],'print(1))')

class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.r={'record_id':'a','source_record_id':1,'source_id':'model.ifc','taxonomy_id':'Cell 1.1',
                'question':'Question','reference_program':'print(1)','stored_answer':'1','context':'secret','gt_stdout':'1'}
    def test_model_projection(self):
        self.assertEqual(score.model_input(self.r),{'question':'Question'})
    def test_artifact_identity(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            benchmark=p/'benchmark.jsonl';benchmark.write_text('{}\n')
            source=p/'model.ifc';source.write_text('fixture')
            manifest = [{'source_id':'model.ifc','source_availability':'public_ifc_bench_clear','sha256':score.sha256_file(source)}]
            with patch.object(score, 'read_manifest', return_value=manifest), patch.object(score, 'BENCHMARK_SHA256', score.sha256_file(benchmark)):
                self.assertEqual(set(score.verify_artifacts(benchmark,p,'public_32')),{'model.ifc'})
                source.write_text('changed')
                with self.assertRaises(ValueError):score.verify_artifacts(benchmark,p,'public_32')
                benchmark.write_text('changed')
                with self.assertRaises(ValueError):score.verify_artifacts(benchmark,p,'available')
    def test_missing_duplicate_extra(self):
        with self.assertRaises(ValueError):score.make_tasks([self.r],[])
        with self.assertRaises(ValueError):score.make_tasks([self.r],[{'record_id':'a','candidate_program':''}]*2)
        with self.assertRaises(ValueError):score.make_tasks([self.r],[{'record_id':'b','candidate_program':''}])
    def test_no_reference_override(self):
        task=score.make_tasks([self.r],[{'record_id':'a','candidate_program':'print(2)','gt_code':'print(2)'}])[0]
        self.assertEqual(task['gt_code'],'print(1)');self.assertEqual(task['llm_code'],'print(2)')
    def test_invalid_json_is_not_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.jsonl';p.write_text('{}\nnot json\n')
            with self.assertRaises(ValueError):score.read_jsonl(p)
    def test_source_traversal(self):
        self.r['source_id']='../model.ifc'
        with self.assertRaises(ValueError):score.make_tasks([self.r],[{'record_id':'a','candidate_program':'print(1)'}])
    def test_denominator_and_unknown_gt(self):
        rows=[{'record_id':'a','normalized_pass':True,'strict_pass':False,'llm_success':True},
              {'record_id':'b','normalized_pass':False,'strict_pass':False,'llm_success':True,'is_valid_gt':False,'compare_method':'gt_failed'},
              {'record_id':'c','normalized_pass':False,'strict_pass':False,'llm_success':False,'is_valid_gt':True,'compare_method':'process_crashed'}]
        r=score.summarize(rows,['a','b','c'])
        self.assertEqual((r['denominator'],r['pass'],r['executable_but_wrong'],r['crash']),(3,1,1,1))
        self.assertEqual(r['normalized_pass_rate'],1/3);self.assertEqual(r['strict_pass'],0)
        self.assertEqual(r['missing_worker'],1)
        with self.assertRaises(ValueError):score.summarize(rows,['a','b','c','d'])

class WorkerTests(unittest.TestCase):
    def test_real_worker_and_missing_worker(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);ifcopenshell.file(schema='IFC4').write(str(root/'valid.ifc'))
            (root/'invalid.ifc').write_text('not an IFC file')
            tests=[('a','valid.ifc','print([1,2])','print([2,1])'),
                   ('b','valid.ifc','raise ValueError("GT")','print(1)'),
                   ('c','valid.ifc','print(1)','raise ValueError("candidate")'),
                   ('d','invalid.ifc','print(1)','print(1)'),
                   ('e','valid.ifc','print(1)','while True: pass')]
            tasks=[{'record_id':k,'id':k,'source_file':f,'taxonomy_id':'1.1','gt_code':gt,'llm_code':llm} for k,f,gt,llm in tests]
            rows,summary=score.run(tasks,root,root/'run',timeout=1);idx={x['record_id']:x for x in rows}
            self.assertTrue(idx['a']['normalized_pass']);self.assertFalse(idx['a']['strict_pass'])
            self.assertEqual(idx['b']['compare_method'],'gt_failed');self.assertTrue(idx['b']['llm_success'])
            self.assertEqual(idx['c']['compare_method'],'llm_failed')
            self.assertEqual(idx['d']['compare_method'],'process_crashed');self.assertTrue(idx['d']['is_valid_gt'])
            self.assertFalse(idx['e']['llm_success']);self.assertIn('TimeoutException',idx['e']['llm_error'])
            self.assertEqual(summary['denominator'],5)
            self.assertEqual(summary['pass']+summary['executable_but_wrong']+summary['crash'],5)
            self.assertEqual(summary['strict_pass'],0)

if __name__=='__main__':
    multiprocessing.set_start_method('spawn',force=True);unittest.main(verbosity=2)
