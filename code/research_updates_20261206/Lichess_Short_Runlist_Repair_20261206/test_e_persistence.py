from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
import json
from unittest.mock import patch

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import e_persistence as e


def fixture():
    rows = []
    def add(account, year, ys, board=0, ply=4):
        for y in ys:
            rows.append(dict(chooser=account, recipient=500+account, y=y, board=board,
                             ply=ply, month='2023-11' if year==1 else '2024-11', speed='blitz'))
    add(1,1,[1,0]); add(1,2,[1,1])
    add(2,1,[0,0,0,0]); add(2,2,[0,0])
    add(3,1,[1,1],board=200); add(3,2,[1,0],board=200)
    add(4,1,[1],ply=8); add(4,2,[0,0,0],ply=8)
    # Nonreturning reference players must enter the leave-account-out cells.
    add(10,1,[1]*8)
    add(11,1,[0,0],board=200); add(12,2,[0,1],board=200)
    add(13,1,[0],ply=8); add(14,2,[1,1],ply=8)
    # Never-conceding account2 must remain. Noncompetitive rows audit only.
    add(21,1,[1,0],board=-400)
    return rows


def oracle(rows):
    comp=[r for r in rows if r['board']>=-100]
    def yr(r):return 1 if r['month']<'2024-11' else 2
    def cell(r):
        stage=next((i for i,b in enumerate([4,6,8,10,20,40,80]) if r['ply']<=b),7)
        pos=2 if r['board']<=100 else (3 if r['board']<300 else 4)
        return yr(r),pos,stage,r['speed']
    ids=sorted({r['chooser'] for r in comp})
    stats=[]
    for account in ids:
        years=[[r for r in comp if r['chooser']==account and yr(r)==y] for y in (1,2)]
        if not all(years) or sum(map(len,years))<4:continue
        residuals=[]
        for obs in years:
            rr=[]
            for r in obs:
                others=[o for o in comp if o['chooser']!=account and cell(o)==cell(r)]
                if not others:raise RuntimeError('unsupported')
                rr.append(r['y']-sum(o['y'] for o in others)/len(others))
            residuals.append(np.mean(rr))
        stats.append([account,len(years[0]),sum(r['y'] for r in years[0]),len(years[1]),sum(r['y'] for r in years[1]),*residuals])
    return np.array(stats,float)


def load(db, rows):
    db.register('test_rows',pa.Table.from_pylist(rows))
    e.make_cells(db,'SELECT * FROM test_rows',authors=[999,1000])


class PersistenceTests(unittest.TestCase):
    def test_whole_account_leaveout_and_full_reference(self):
        rows=fixture(); expected=oracle(rows)
        with tempfile.TemporaryDirectory() as td, duckdb.connect() as db:
            load(db,rows); result=e.compute(db,td)
            actual=np.array(db.execute('SELECT chooser,n1,k1,n2,k2,adjusted1,adjusted2 FROM e1_rates ORDER BY chooser').fetchall())
            np.testing.assert_allclose(actual,expected,atol=1e-12)
            self.assertEqual(result['cohort']['accounts'],4)
            self.assertEqual(result['cohort']['no_prior_conceders'],1)
            self.assertEqual(result['main_opportunities'],len(rows))
            self.assertEqual(result['reference_competitive_opportunities'],len(rows)-2)
            raw1=expected[:,2]/expected[:,1];raw2=expected[:,4]/expected[:,3]
            self.assertAlmostEqual(result['estimates'][0]['unadjusted'],np.corrcoef(raw1,raw2)[0,1],12)
            self.assertAlmostEqual(result['estimates'][0]['adjusted'],np.corrcoef(expected[:,5],expected[:,6])[0,1],12)
            self.assertTrue(any(actual[:,5]<0),'Negative residuals must not be clipped.')
            # For account1 year1: other accounts contribute eight ones and four
            # zeroes, so residual is .5-8/12 = -1/6. Own observations are ALL gone.
            self.assertAlmostEqual(actual[0,5],-1/6,12)

    def test_unsupported_cohort_cell_fails_without_cohort_change(self):
        rows=[r for r in fixture() if r['chooser'] not in (11,12)]
        with tempfile.TemporaryDirectory() as td, duckdb.connect() as db:
            load(db,rows)
            with self.assertRaisesRegex(RuntimeError,'no other account'):
                e.compute(db,td)
            self.assertTrue((Path(td)/'report/CELL_SUPPORT.json').exists())
            self.assertFalse((Path(td)/'report/E1_PERSISTENCE.csv').exists())
            self.assertEqual(db.execute('SELECT count(*) FROM e1_cohort').fetchone()[0],4)

    def test_invalid_source_or_author_does_not_silently_drop_rows(self):
        for change in ({'speed':None},{'chooser':999}):
            rows=fixture();rows[0]=dict(rows[0],**change)
            with tempfile.TemporaryDirectory() as td, duckdb.connect() as db:
                load(db,rows)
                with self.assertRaises(RuntimeError):e.compute(db,td)

    def test_end_to_end_cached_sufficient_statistics_and_baseline_gate(self):
        rows=fixture(); manual=oracle(rows)
        weights=manual[:,1]+manual[:,3]
        raw1=manual[:,2]/manual[:,1];raw2=manual[:,4]/manual[:,3]
        weighted=lambda x,y: np.average((x-np.average(x,weights=weights))*(y-np.average(y,weights=weights)),weights=weights)/np.sqrt(np.average((x-np.average(x,weights=weights))**2,weights=weights)*np.average((y-np.average(y,weights=weights))**2,weights=weights))
        expected=dict(accounts=4,opportunities=int(weights.sum()),concessions=int(manual[:,2].sum()+manual[:,4].sum()),
                      prior_conceders=3,no_prior_conceders=1,raw_equal=float(np.corrcoef(raw1,raw2)[0,1]),raw_total_opportunity_weighted=float(weighted(raw1,raw2)))
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);panels=[]
            months=[f'{year}-{month:02}' for year,mm in [(2023,range(11,13)),(2024,range(1,13)),(2025,range(1,11))] for month in mm]
            schema=pa.schema([('chooser_user_id',pa.int64()),('disconnected_user_id',pa.int64()),('outcome_kind_draw',pa.int64()),('engine_eval_cp_disconnected',pa.float64()),('ply_count',pa.int64()),('month',pa.string()),('api_speed',pa.string())])
            for month in months:
                rr=[dict(chooser_user_id=r['chooser'],disconnected_user_id=r['recipient'],outcome_kind_draw=r['y'],engine_eval_cp_disconnected=r['board'],ply_count=r['ply'],month=r['month'],api_speed=r['speed']) for r in rows if r['month']==month]
                p=base/(month+'.parquet');pq.write_table(pa.Table.from_pylist(rr,schema=schema),p)
                panels.append(dict(path=str(p),month=month,sha256=e.sha(p),bytes=p.stat().st_size,rows=len(rr)))
            args=SimpleNamespace(workers=2,memory_gb=4)
            auth=dict(panels=panels,authors=[999,1000])
            with patch.object(e,'MAIN_N',len(rows)),patch.object(e,'MAIN_K',sum(r['y'] for r in rows)),patch.object(e,'REFERENCE',expected):
                first=e.run_family(args,auth,base/'run')
                self.assertFalse(first['sufficient_statistics_reused'])
                second=e.run_family(args,auth,base/'run')
                self.assertTrue(second['sufficient_statistics_reused'])
                self.assertEqual(first['estimates'],second['estimates'])
                bad=dict(expected,raw_equal=expected['raw_equal']+.1)
                with patch.object(e,'REFERENCE',bad),self.assertRaisesRegex(RuntimeError,'does not reproduce'):
                    e.run_family(args,auth,base/'run')
                self.assertFalse((base/'run/report/E1_PERSISTENCE.csv').exists())
                self.assertFalse((base/'run/report/RESULTS.json').exists())
                failure=json.loads((base/'run/report/FAILURE.json').read_text())
                self.assertEqual(failure['status'],'E1_FAILED_NO_CURRENT_ESTIMATE')


if __name__=='__main__':unittest.main()
