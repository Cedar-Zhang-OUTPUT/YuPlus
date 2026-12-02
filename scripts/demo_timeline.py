#!/usr/bin/env python3
"""Seed an isolated, fictional Mapping/MR schedule through the real CLI."""
import argparse
import json
from pathlib import Path
from demo_chain import Demo


def seed(data_dir):
    demo=Demo(data_dir)
    demo.project_id=demo.call('project.create',key='project',flags=('--name','Mapping × MR · 排期演示'))['data']['project_id']
    def item(key,event,groups=None,start=None,end=None,owners=None,note=None):
        data={'event':event,'owners':owners or []}
        if groups is not None:data['timeline_group_ids']=groups
        if start:data.update(time_kind='range' if end else 'date',start=start)
        if end:data['end']=end
        if note:data['note']=note
        return {'item_id':key,'data':data,'epistemic_kind':'suggestion','source_refs':[],'dependencies':[]}
    shared=item('joint_review','联合审片',['mapping','mr'],'2026-12-20',owners=['客户','主策'],note='两个制作内容共用同一节点；此项目为虚构演示。')
    items=[
        item('mapping_script','完整脚本',['mapping'],'2026-11-11',owners=['Mapping 策划']),
        item('mapping_review','影片审核',['mapping'],'2026-11-11','2026-12-20',['客户']),
        item('mr_script','完整脚本',['mr'],'2026-11-24',owners=['MR 策划']),
        item('mr_review','影片审核',['mr'],'2026-11-24','2026-12-20',['客户']),
        item('model','场景模型制作',['mapping','mr'],'2026-11-23','2026-12-04',['三维团队']),
        item('animation','动画制作',['mr'],'2026-11-25','2026-12-18',['动画团队']),
        shared,
        item('site','现场勘查',start='2026-12-08',note='制作内容归属待确认。'),
        item('equipment','MR 设备联调',['mr'],note='设备到场时间待确认，保留在 MR 视图。')]
    deliveries=[{'item_id':key,'epistemic_kind':'suggestion','source_refs':[],'dependencies':[],
        'data':{'deliverable':name,'granularity':'完整脚本','round_key':'r1','timeline_group_ids':[key]}}
        for key,name in [('mapping','Mapping 影片'),('mr','MR 影片')]]
    request={'api_version':'1','command':'draft.apply','reason':'创建虚构排期演示，不代表真实项目安排','decisions':[],
        'objects':[{'op_id':'schedule','type_key':'milestones','scope_key':'project','base_revision':None,
                    'timeline_groups':[{'id':'mapping','name':'Mapping'},{'id':'mr','name':'MR'},{'id':'onsite','name':'现场执行'}], 'set_items':items},
                   {'op_id':'deliveries','type_key':'deliverables','scope_key':'project','base_revision':None,'set_items':deliveries}]}
    first=demo.call('draft.apply',request=request,key='seed')['data']['objects'][0]
    shared['data']['start']='2026-12-22'
    shared['data']['note']='演示改期：12 月 20 日 → 12 月 22 日；在总览、Mapping、MR 中同步，历史 v1 保留原日期。'
    update={**request,'reason':'演示一次修改同步各视图','objects':[{'op_id':'schedule','type_key':'milestones','scope_key':'project','base_revision':first['revision_id'],'set_items':[shared]}]}
    latest=demo.call('draft.apply',request=update,key='reschedule')['data']['objects'][0]
    saved=demo.call('draft.show',flags=('--object',first['object_id']))['data']
    historical=demo.call('draft.show',flags=('--object',first['object_id'],'--revision',first['revision_id']))['data']
    assert len(saved['items'])==9 and saved['timeline_groups']==historical['timeline_groups']
    assert next(i for i in historical['items'] if i['item_id']=='joint_review')['data']['start']=='2026-12-20'
    assert next(i for i in saved['items'] if i['item_id']=='joint_review')['data']['start']=='2026-12-22'
    return {'project_id':demo.project_id,'object_id':first['object_id'],'revision_id':latest['revision_id'],'previous_revision_id':first['revision_id'],'data_dir':str(data_dir.resolve())}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=Path,required=True)
    args=parser.parse_args()
    if (args.data_dir/'yuplus.sqlite').exists():parser.error('Choose a new isolated directory; this demo does not modify existing datasets.')
    print(json.dumps(seed(args.data_dir),ensure_ascii=False,indent=2))
