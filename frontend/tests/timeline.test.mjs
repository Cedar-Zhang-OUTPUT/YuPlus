import test from 'node:test';
import assert from 'node:assert/strict';
import { parseScheduleTime, milestoneDates, timelineScale } from '../public/data/timeline.js';

test('dates retain day precision and datetime values retain minute precision', () => {
  assert.equal(parseScheduleTime('2027-01-05').label, '2027-01-05');
  assert.equal(parseScheduleTime('2027-01-05').hasTime, false);
  assert.equal(parseScheduleTime('2027-01-05T09:35').label, '2027-01-05 09:35');
  assert.equal(parseScheduleTime('2027-01-05 09:35:42').label, '2027-01-05 09:35');
  assert.equal(parseScheduleTime('2027-01-05T00:00').hasTime, true);
});

test('invalid calendar dates and out-of-range times are rejected', () => {
  for (const value of ['2027-02-29', '2027-02-30', '2027-13-01', '2027-01-05T24:00', '2027-01-05T09:60', '2027-01-05T09:30:60', 'tomorrow', '']) {
    assert.equal(parseScheduleTime(value), null, value);
  }
  assert.ok(parseScheduleTime('2028-02-29'));
});

test('zoned timestamps display in local time without changing date-only values', () => {
  const value = '2027-01-05T09:35:00+08:00';
  const local = new Date(value);
  const parsed = parseScheduleTime(value);
  assert.equal(parsed.value, Date.UTC(local.getFullYear(), local.getMonth(), local.getDate(), local.getHours(), local.getMinutes()));
  assert.equal(parseScheduleTime('2027-01-05').label, '2027-01-05');
});

test('minute intervals, day intervals and points coexist and sort chronologically', () => {
  const point = milestoneDates({data:{date:'2027-01-05T09:35'}});
  const range = milestoneDates({data:{start:'2027-01-05T10:15',end:'2027-01-05T11:45'}});
  const days = milestoneDates({data:{start:'2027-01-05',end:'2027-01-18'}});
  assert.equal(point.from, point.to);
  assert.equal(range.to-range.from, 90*60000);
  assert.equal(days.to-days.from, 13*86400000);
  assert.deepEqual([point,range,days].sort((a,b)=>a.from-b.from),[days,point,range]);
  const scale = timelineScale([point,range,days]);
  assert.ok(scale.min < days.from && scale.max > days.to);
  assert.equal(scale.last, '2027-01-18');
});

test('short schedules use timed ticks and preserve the exact final minute', () => {
  const range = milestoneDates({data:{start:'2027-01-05T10:15',end:'2027-01-05T11:45'}});
  const scale = timelineScale([range]);
  assert.equal(scale.minuteScale, true);
  assert.equal(scale.last, '2027-01-05 11:45');
  assert.ok(scale.ticks.every(t=>t.label.includes(':')));
  const single = timelineScale([milestoneDates({data:{date:'2027-01-05T10:15'}})]);
  assert.ok(single.max>single.min && single.ticks.length>0);
});

const { timelineViews, timelineItems, timelineGroupLabel, deliveryDateMatch } = await import('../public/data/timeline.js');
const schedule = () => ({timeline_groups:[{id:'mapping',name:'Mapping'},{id:'mr',name:'MR'},{id:'empty',name:'Empty'}],items:[
  {item_id:'a',data:{event:'Script',start:'2026-12-05',timeline_group_ids:['mapping']}},
  {item_id:'b',data:{event:'Script',start:'2026-12-10',timeline_group_ids:['mr']}},
  {item_id:'shared',data:{event:'Review',start:'2026-12-20',timeline_group_ids:['mapping','mr']}},
  {item_id:'undated',data:{event:'Pending',timeline_group_ids:['mr']}},
  {item_id:'old',data:{event:'Legacy'}}
]});
test('views count shared records once in total and retain undated and legacy items', () => {
  const p=schedule();
  assert.deepEqual(timelineViews(p).map(v=>[v.name,v.count]),[['总览',5],['Mapping',2],['MR',3],['Empty',0],['未分组',1]]);
  assert.deepEqual(timelineItems(p,'mr').map(i=>i.item_id),['b','shared','undated']);
  assert.deepEqual(timelineItems(p,'@ungrouped').map(i=>i.item_id),['old']);
  assert.deepEqual(timelineItems(p,'empty'),[]);
  assert.equal(timelineGroupLabel(p,p.items[2]),'共享 · Mapping / MR');
});
test('all views read the same shared record, including after rescheduling', () => {
  const p=schedule(); const shared=timelineItems(p,'mapping')[1];
  assert.strictEqual(shared,timelineItems(p,'mr')[1]);
  shared.data.start='2026-12-23';
  assert.equal(timelineItems(p,'mr')[1].data.start,'2026-12-23');
  assert.equal(timelineItems(p).length,5);
});
test('historical catalogs keep old names and unknown memberships remain discoverable', () => {
  const old=schedule(); const current=structuredClone(old); current.timeline_groups[0].name='Mapping film';
  assert.equal(timelineViews(old)[1].name,'Mapping');
  assert.equal(timelineViews(current)[1].name,'Mapping film');
  const legacy={items:[{data:{timeline_group_ids:['missing']}}]};
  assert.equal(timelineItems(legacy,'@ungrouped').length,1);
  assert.match(timelineGroupLabel(legacy,legacy.items[0]),/待核对/);
});
test('delivery suggestions respect production membership and reject ambiguous matches', () => {
  const p=schedule(); const d={granularity:'Script',timeline_group_ids:['mr']};
  assert.equal(deliveryDateMatch(d,p.items).item_id,'b');
  assert.equal(deliveryDateMatch({granularity:'Script'},p.items),null);
  assert.equal(deliveryDateMatch(d,[...p.items,p.items[1]]),null);
  assert.equal(deliveryDateMatch({granularity:'Review',timeline_group_ids:['mr']},p.items).item_id,'shared');
});
