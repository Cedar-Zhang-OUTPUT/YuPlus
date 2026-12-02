"""A project schedule is one versioned dataset; views never copy its items."""
import tempfile
import unittest
from pathlib import Path
from yuplus.app import App
from yuplus.core import YuError


class TimelineGroupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = App(Path(self.tmp.name))
        self.pid = self.app.execute('project.create', {'name':'Views'}, request_id='project')['data']['project_id']
        self.n = 0

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def call(self, command, payload):
        self.n += 1
        return self.app.execute(command, payload, project_id=None if command=='project.create' else self.pid, request_id=f'r_{self.n}')['data']

    def apply(self, *ops):
        return self.call('draft.apply', {'api_version':'1','command':'draft.apply','reason':'Arrange schedule','objects':list(ops),'decisions':[]})

    def item(self, key, groups=None, **data):
        if groups is not None: data['timeline_group_ids'] = groups
        return {'item_id':key,'data':data or {'event':key},'epistemic_kind':'hypothesis','source_refs':[],'dependencies':[]}

    def op(self, typ='milestones', base=None, **fields):
        return {'op_id':typ,'type_key':typ,'scope_key':'project','base_revision':base,**fields}

    def seed(self):
        return self.apply(self.op(timeline_groups=[{'id':'mapping','name':'Mapping'},{'id':'mr','name':'MR'}], set_items=[
            self.item('script',['mapping'],event='Script',start='2026-12-05',time_kind='date'),
            self.item('review',['mapping','mr'],event='Joint review',start='2026-12-20',time_kind='date'),
            self.item('unknown',event='Site visit',note='Date and production unconfirmed')]))['objects'][0]

    def show(self, obj, revision=None):
        return self.call('draft.show', {'object_id':obj['object_id'], **({'revision_id':revision} if revision else {})})

    def test_shared_item_rescheduled_once_and_old_revision_is_immutable(self):
        first=self.seed()
        changed=self.item('review',['mapping','mr'],event='Joint review',time_kind='date',start='2026-12-22')
        updated=self.apply(self.op(base=first['revision_id'],set_items=[changed]))['objects'][0]
        latest=self.show(first); old=self.show(first,first['revision_id'])
        self.assertEqual(len(latest['items']),3)
        self.assertEqual(latest['items'][1]['data']['start'],'2026-12-22')
        self.assertEqual(old['items'][1]['data']['start'],'2026-12-20')
        self.assertEqual(latest['timeline_groups'],old['timeline_groups'])
        self.assertEqual(self.app.db.execute("SELECT count(*) FROM objects WHERE type_key='milestones'").fetchone()[0],1)
        self.assertEqual(updated['version'],2)

    def test_rename_preserves_links_and_history_and_replay_is_noop(self):
        first=self.seed(); groups=[{'id':'mapping','name':'Mapping 影片'},{'id':'mr','name':'MR'}]
        second=self.apply(self.op(base=first['revision_id'],timeline_groups=groups))['objects'][0]
        self.assertEqual(self.show(first)['items'][0]['data']['timeline_group_ids'],['mapping'])
        self.assertEqual(self.show(first,first['revision_id'])['timeline_groups'][0]['name'],'Mapping')
        self.assertEqual(self.show(first)['timeline_groups'],groups)
        self.assertEqual(self.apply(self.op(base=second['revision_id'],timeline_groups=groups))['effect'],'noop')

    def test_old_schedule_needs_no_migration_and_empty_views_are_valid(self):
        first=self.apply(self.op(set_items=[self.item('legacy',event='Old event')]))['objects'][0]
        self.assertNotIn('timeline_groups',self.show(first))
        second=self.apply(self.op(base=first['revision_id'],timeline_groups=[{'id':'new','name':'Empty view'}]))['objects'][0]
        self.assertEqual(self.show(first)['items'][0]['data'],{'event':'Old event'})
        self.apply(self.op(base=second['revision_id'],timeline_groups=[]))

    def test_same_batch_delivery_links_work_in_either_order(self):
        for reverse in [False,True]:
            self.pid=self.call('project.create',{'name':str(reverse)})['project_id']
            schedule=self.op(timeline_groups=[{'id':'mapping','name':'Mapping'}])
            delivery=self.op('deliverables',set_items=[self.item('film',['mapping'],deliverable='Film')])
            self.apply(*([delivery,schedule] if reverse else [schedule,delivery]))

    def test_unknown_or_cross_project_group_rolls_back_the_whole_batch(self):
        self.seed()
        self.pid=self.call('project.create',{'name':'Other'})['project_id']
        with self.assertRaises(YuError) as error:
            self.apply(self.op(timeline_groups=[{'id':'local','name':'Local'}]), self.op('deliverables',set_items=[self.item('film',['mapping'],deliverable='Film')]))
        self.assertEqual(error.exception.code,'INVALID_ITEM_REFERENCE')
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM objects WHERE project_id=?',(self.pid,)).fetchone()[0],0)

    def test_group_removal_requires_reassigning_unchanged_schedule_and_deliveries(self):
        first=self.seed()
        delivery=self.apply(self.op('deliverables',set_items=[self.item('film',['mapping'],deliverable='Film')]))['objects'][0]
        op=self.op(base=first['revision_id'],timeline_groups=[{'id':'mr','name':'MR'}])
        with self.assertRaises(YuError):self.apply(op)
        op['set_items']=[self.item('script',[],event='Script'),self.item('review',['mr'],event='Joint review')]
        with self.assertRaises(YuError):self.apply(op)
        self.assertEqual(self.show(first)['revision_id'],first['revision_id'])
        self.apply(op,self.op('deliverables',base=delivery['revision_id'],set_items=[self.item('film',['mr'],deliverable='Film')]))
        self.assertEqual(self.show(first)['timeline_groups'],[{'id':'mr','name':'MR'}])

    def test_bad_catalog_and_wrong_object_type_rejected(self):
        catalogs=[[{'id':'same','name':'A'},{'id':'same','name':'B'}],
                  [{'id':'a','name':'Mapping'},{'id':'b','name':' mapping '}],
                  [{'id':'a','name':' '}], [{'id':'@all','name':'A'}]]
        for groups in catalogs:
            with self.subTest(groups=groups), self.assertRaises(YuError):self.apply(self.op(timeline_groups=groups))
        with self.assertRaises(YuError):self.apply(self.op('deliverables',timeline_groups=[]))
        with self.assertRaises(YuError):self.apply(self.op(set_items=[self.item('x',['a','a'],event='Duplicate')]))

    def test_stale_catalog_edit_rejected(self):
        first=self.seed()
        self.apply(self.op(base=first['revision_id'],timeline_groups=[{'id':'mapping','name':'New name'},{'id':'mr','name':'MR'}]))
        with self.assertRaises(YuError) as error:self.apply(self.op(base=first['revision_id'],timeline_groups=[]))
        self.assertEqual(error.exception.code,'BASE_REVISION_CONFLICT')

    def test_archive_cannot_leave_delivery_group_dangling(self):
        first=self.seed()
        self.apply(self.op('deliverables',set_items=[self.item('film',['mapping'],deliverable='Film')]))
        with self.assertRaises(YuError) as error:
            self.call('draft.delete',{'api_version':'1','command':'draft.delete','object_id':first['object_id'],'base_revision':first['revision_id'],'reason':'Hide schedule','decisions':[]})
        self.assertEqual(error.exception.code,'INVALID_ITEM_REFERENCE')
        self.assertIsNone(self.show(first)['archived_at'])
        self.assertEqual(len(self.show(first)['items']),3)

    def test_renaming_invalidates_consumers_of_affected_group_only(self):
        from yuplus.core import is_fresh
        first=self.seed()
        self.apply(self.op(base=first['revision_id'],timeline_groups=[{'id':'mapping','name':'Mapping film'},{'id':'mr','name':'MR'}]))
        self.assertFalse(is_fresh(self.app.db,self.pid,first['revision_id'],'*'))
        self.assertFalse(is_fresh(self.app.db,self.pid,first['revision_id'],'script'))
        self.assertFalse(is_fresh(self.app.db,self.pid,first['revision_id'],'review'))
        self.assertTrue(is_fresh(self.app.db,self.pid,first['revision_id'],'unknown'))

    def test_purge_retains_historical_group_references(self):
        first=self.seed()
        delivery=self.apply(self.op('deliverables',set_items=[self.item('film',['mapping'],deliverable='Film')]))['objects'][0]
        self.apply(self.op('deliverables',base=delivery['revision_id'],set_items=[self.item('film',[],deliverable='Film')]))
        plan=self.call('draft.purge',{'object_id':first['object_id']})
        self.assertFalse(plan['can_execute'])
        self.assertTrue(any('视图' in b['reason'] for b in plan['blockers']))

    def test_agent_scoped_contract_exposes_catalog_and_rejects_it_for_d14(self):
        import json
        import subprocess
        import sys
        from jsonschema import Draft202012Validator
        helper=Path(__file__).resolve().parents[1]/'skills/yuplus/scripts/inspect_contract.py'
        for typ in ['milestones','deliverables']:
            output=subprocess.run([sys.executable,str(helper),'command','draft.apply','--type',typ],capture_output=True,text=True,check=True)
            schema=json.loads(output.stdout)['schema']
            validator=Draft202012Validator(schema)
            payload={'api_version':'1','command':'draft.apply','reason':'Views','decisions':[],
                'objects':[self.op(typ,timeline_groups=[{'id':'mapping','name':'Mapping'}])]}
            self.assertEqual(validator.is_valid(payload),typ=='milestones')
            self.assertIn('timeline_group_ids',schema['$defs']['data_'+typ]['properties'])
