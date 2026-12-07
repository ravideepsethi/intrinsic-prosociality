"""Primary exposure reruns: frozen projection and shared-player/date CR0."""
from pathlib import Path
from collections import Counter
import gc
import chess
import bootstrap as b
import model_kernel as m
import models

PRIMARY_WHERE = 'q.uniform_keep'
PRIMARY_N = 9736412

def subgroup_specs():
    specs=[('speed','speed_'+s,'q.speed='+b.c.quote(s)) for s in ('bullet','blitz','rapid','classical')]
    specs += [('rating','rating_under1200','q.recipient_rating<1200'),
      ('rating','rating_1200_1600','q.recipient_rating>=1200 AND q.recipient_rating<1600'),
      ('rating','rating_1600_2000','q.recipient_rating>=1600 AND q.recipient_rating<2000'),
      ('rating','rating_2000plus','q.recipient_rating>=2000'),
      ('prior','prior_none','q.fair_90=0'),
      ('prior','prior_choices_no_grant','q.fair_90>0 AND q.kind_90=0'),
      ('prior','prior_grant','q.kind_90>0')]
    specs += [('month','month_'+mo,'q.month_code='+str(k)) for k,mo in enumerate(b.MONTHS)]
    return specs

def repeated_where():
    return ('q.uniform_keep AND q.recipient_id IN '
      '(SELECT recipient_id FROM q WHERE uniform_keep GROUP BY recipient_id HAVING count(*)>=2)')

def material_from_fen(fen,ply):
    """Scientific parser copied unchanged from frozen closeout/material.py."""
    if fen is None or not str(fen).strip():return None,'missing_fen'
    try:
        if len(str(fen).split())!=6:return None,'invalid_fen'
        board=chess.Board(str(fen))
        if not board.is_valid():return None,'invalid_board'
        if ply is None or not b.np.isfinite(ply) or int(ply)!=ply or board.ply()!=int(ply):return None,'ply_mismatch'
        weights={chess.PAWN:1,chess.KNIGHT:3,chess.BISHOP:3,chess.ROOK:5,chess.QUEEN:9}
        return int(sum(v*(len(board.pieces(p,chess.WHITE))-len(board.pieces(p,chess.BLACK))) for p,v in weights.items())),'valid'
    except (ValueError,TypeError,OverflowError):return None,'invalid_fen'

def neutral(value):return value is not None and -4<value<4

def material_month(job):
    def build(tmp):
        db=b.connect(tmp,3.)
        try:
            b.view(db,'q',job['source']);b.view(db,'s',job['panel'])
            db.execute('CREATE VIEW month AS SELECT row_id,game_id,recipient_id,opponent_id,anchor_ms,received,y,reached FROM q WHERE month_code='+str(job['month_code']))
            n=db.execute('SELECT count(*) FROM month').fetchone()[0]
            check=db.execute('''SELECT count(*),count(DISTINCT q.row_id),count(*) FILTER(
              WHERE q.recipient_id IS DISTINCT FROM s.disconnected_user_id
              OR q.opponent_id IS DISTINCT FROM s.chooser_user_id
              OR q.anchor_ms IS DISTINCT FROM s.api_last_move_at_ms
              OR q.received IS DISTINCT FROM s.kind_draw
              OR NOT coalesce(isfinite(s.engine_eval_cp_disconnected),FALSE)
              OR s.engine_eval_cp_disconnected< -100) FROM month q JOIN s USING(game_id)''').fetchone()
            b.require(check==(n,n,0),'Material identity/label/board bridge failed: '+job['month'])
            b.copy(db,'SELECT q.row_id,s.fen_after_last_move,s.ply_count,q.received,q.y,q.reached FROM month q JOIN s USING(game_id) ORDER BY row_id',tmp/'fens_PRIVATE.parquet')
        finally:db.close()
        counts=Counter();totals={};seen=0
        schema=b.pa.schema([('row_id',b.pa.int64()),('material_white_minus_black',b.pa.int16()),('material_valid',b.pa.bool_()),('material_neutral',b.pa.bool_()),('material_status',b.pa.string())])
        with b.pq.ParquetWriter(tmp/'material.parquet',schema,compression='zstd') as writer:
            for batch in b.pq.ParquetFile(tmp/'fens_PRIVATE.parquet').iter_batches(batch_size=16384,use_threads=False):
                d=batch.to_pydict();parsed=[material_from_fen(f,p) for f,p in zip(d['fen_after_last_move'],d['ply_count'])]
                values=[x[0] for x in parsed];statuses=[x[1] for x in parsed];counts.update(statuses)
                valid=b.np.array([s=='valid' for s in statuses]);keep=b.np.array([neutral(v) for v in values])
                writer.write_table(b.pa.Table.from_pydict(dict(row_id=d['row_id'],material_white_minus_black=values,material_valid=valid,material_neutral=keep,material_status=statuses),schema=schema))
                seen+=batch.num_rows
                for label,mask in [('all',b.np.ones(batch.num_rows,bool)),('valid',valid),('strict_lt4',keep)]:
                    rec=totals.setdefault(label,dict(rows=0,received=0,y=0,reached=0));rec['rows']+=int(mask.sum())
                    for k in ('received','y','reached'):rec[k]+=int(b.np.asarray(d[k])[mask].sum())
        b.require(seen==n,'Material parser lost rows')
        b.save(tmp/'summary.json',dict(month=job['month'],rows=n,status_counts=dict(counts),flow=totals))
        return dict(rows=n)
    return b.stage(Path(job['output']),job['conf'],build,[job['source'],job['panel']])[1]

def prepare_material(a,run,conf,primary_source,primary_scores):
    panels=getattr(a,'material_panels',None)
    b.require(panels and len(panels)==24,'Item 1 requires 24 authenticated material panel records')
    b.require([r['month'] for r in sorted(panels,key=lambda r:r['month'])]==list(b.MONTHS),'Material months differ from frozen encoding')
    jobs=[dict(source=str(primary_source),panel=rec['path'],month=rec['month'],month_code=k,output=str(run/'PRIVATE/material_primary_months'/rec['month']),conf=conf) for k,rec in enumerate(sorted(panels,key=lambda r:r['month']))]
    b.c.mapped(material_month,jobs,min(2,a.workers),'Primary final-position material')
    summaries=[b.read(Path(j['output'])/'summary.json') for j in jobs]
    b.require(sum(x['rows'] for x in summaries)==PRIMARY_N,'Material months do not exhaust primary exposures')
    paths=[Path(j['output'])/'material.parquet' for j in jobs]
    def select(tmp):
        db=b.connect(tmp,max(2.,a.memory_gb-2.))
        try:
            b.view(db,'mat',paths);b.view(db,'q',primary_source);b.view(db,'s',primary_scores)
            b.require(db.execute('SELECT count(*) FROM (SELECT row_id FROM mat GROUP BY 1 HAVING count(*)<>1)').fetchone()[0]==0,'Duplicate material identities')
            b.require(db.execute('SELECT count(*) FROM q JOIN mat USING(row_id)').fetchone()[0]==PRIMARY_N,'Missing material identities')
            b.copy(db,'SELECT q.* FROM q JOIN mat USING(row_id) WHERE material_valid AND material_neutral ORDER BY q.row_id',tmp/'source.parquet')
            b.copy(db,'SELECT s.* FROM s JOIN mat USING(row_id) WHERE material_valid AND material_neutral ORDER BY s.row_id',tmp/'scores.parquet')
            b.require(b.rows(tmp/'source.parquet')==b.rows(tmp/'scores.parquet'),'Material scores lost rows')
        finally:db.close()
        return dict(rows=b.rows(tmp/'source.parquet'))
    folder,_=b.stage(run/'PRIVATE/material_primary_subset',conf,select,[primary_source,primary_scores]+paths)
    b.save(run/'report/ITEM1_MATERIAL_SCREEN.json',dict(status='COMPLETE',monthly=summaries,rows_before=PRIMARY_N,rows_after=b.rows(folder/'source.parquet'),rule='strict -4 < white-minus-black material < 4; P1/N3/B3/R5/Q9; valid six-field FEN and exact ply agreement',donor_history_changed=False,post_assignment_sensitivity=True,limitation='This restriction does not establish absence of selection, play bans or other channels.'))
    return folder/'source.parquet',folder/'scores.parquet'

def checked_fit(a,run,conf,source,scores,label,where=PRIMARY_WHERE,**kwargs):
    b.require('legacy' not in kwargs,'Primary reruns reject legacy-history flags')
    job=models.fit_one(a,run,conf,source,scores,label,where=where,legacy=False,**kwargs)
    b.require(job is not None,'Requested fit has fewer than 2,000 rows: '+label)
    result=b.read(Path(job['output'])/'result.json')
    for r in result['estimates']:
        b.require(r['history']=='uniform90_gap0','Nonprimary history reached fitted output')
        b.require(r['covariance']=='shared_account_OR_exposure_date_CR0','Covariance rule changed')
        b.require(abs(r['score_sd']-m.SD)<1e-14,'Score unit changed')
    if kwargs.get('balance'):b.require(len(result['joint_balance'])==1 and len(result['joint_balance'][0]['traits'])==8,'Eight-trait balance test missing')
    return job

def main_job(run,conf):
    return m.job_for(run,conf,'primary_main',run/'PRIVATE/model_inputs/primary_main/source.parquet',run/'PRIVATE/model_inputs/primary_main/scores.parquet',legacy=False)

def run_subgroups(a,run,conf,source,scores):
    counts=[];results=[]
    for family,tag,condition in subgroup_specs():
        label='primary_subgroup_'+tag
        src,sc=models.sample(a,run,conf,source,scores,label,PRIMARY_WHERE+' AND ('+condition+')',legacy=False)
        n=b.rows(src);counts.append(dict(family=family,subgroup=tag,n=n,status='SUPPORTED' if n>=2000 else 'UNSUPPORTED_LT_2000'))
        if n<2000:continue
        job=m.job_for(run,conf,label,src,sc,legacy=False);job.update(outcomes=['received'],iv=False)
        with b.heartbeat('Primary first stage '+tag):m.fit(job)
        fs=next(r for r in b.read(Path(job['output'])/'result.json')['estimates'] if r['term']=='first_stage')
        z=m.frozen.col(sc,'adjusted_A');d=m.frozen.col(src,'received');z=z-z.mean();d=d-d.mean();den=float(z@z)
        b.require(den>0,'Zero raw score variance in '+tag);raw=float(z@d)/den*100*m.SD
        results.append(dict(family=family,subgroup=tag,**fs,raw_first_stage_pp=raw,raw_minus_adjusted_pp=raw-fs['coefficient'],abs_difference_pp=abs(raw-fs['coefficient'])))
        del z,d;gc.collect();b.c.csv_out(run/'report/ITEM4_SUBGROUP_FIRST_STAGES.csv',results);m.export_models(run)
    for family in ('speed','rating','prior','month'):
        b.require(sum(r['n'] for r in counts if r['family']==family)==PRIMARY_N,'Subgroup partition loses primary rows: '+family)
    b.c.csv_out(run/'report/ITEM4_SUBGROUP_COUNTS.csv',counts)
    b.save(run/'report/ITEM4_SUMMARY.json',dict(status='COMPLETE',supported_subgroups=len(results),subgroup_support_threshold=2000,primary_rows=PRIMARY_N,score_unit=m.SD,
        all_adjusted_positive=all(r['coefficient']>0 for r in results),all_raw_positive=all(r['raw_first_stage_pp']>0 for r in results),
        all_lower_intervals_positive=all(r['ci95_low'] is not None and r['ci95_low']>0 for r in results),
        minimum_adjusted_first_stage_pp=min(r['coefficient'] for r in results),maximum_adjusted_first_stage_pp=max(r['coefficient'] for r in results),
        maximum_raw_adjusted_difference_pp=max(r['abs_difference_pp'] for r in results)))

def run_items(a,run,conf,source,scores,items):
    """Called only after the launcher's exact primary baseline replay gate."""
    run=Path(run);items=set(map(int,items));base=main_job(run,conf)
    b.require((Path(base['output'])/'result.json').is_file(),'Primary replay must precede item reruns')
    primary_source=Path(base['input']);primary_scores=Path(base['scores'])
    b.require(b.rows(primary_source)==b.rows(primary_scores)==PRIMARY_N,'Wrong primary model inputs')
    progress=run/'report/PRIMARY_ITEMS_COMPLETE.json'
    completed=list(b.read(progress).get('completed_items',[])) if progress.exists() else []
    def done(item):
        if item not in completed:completed.append(item)
        completed.sort()
        b.save(run/'report/PRIMARY_ITEMS_COMPLETE.json',dict(status='SELECTED_ITEMS_COMPLETE_SO_FAR',completed_items=completed,primary_rows=PRIMARY_N,
          history='90 days ending at exposure game start',covariance='shared_player_or_exposure_date_CR0',score_unit=m.SD))
    if 1 in items:
        src,sc=prepare_material(a,run,conf,primary_source,primary_scores)
        checked_fit(a,run,conf,src,sc,'primary_material_strict_lt4');done(1)
    if 2 in items:
        where=PRIMARY_WHERE+' AND s.n_B>=5 AND isfinite(s.adjusted_B) AND isfinite(s.expected_B)'
        before=checked_fit(a,run,conf,source,scores,'primary_before_only',where,score='B')
        alltime=checked_fit(a,run,conf,source,scores,'primary_alltime_before_supported',where)
        out=m.contrast(run,conf,alltime,before,'primary_alltime_minus_before',['first_stage','rf_y','iv_y'])
        b.c.csv_out(run/'report/ITEM2_PAIRED_CONTRASTS.csv',out);done(2)
    if 3 in items:
        noenv=checked_fit(a,run,conf,source,scores,'primary_without_environment',control_level='X0')
        for label,level in [('with_environment','X0_ENV_indicator'),('without_environment','X0')]:
            checked_fit(a,run,conf,source,scores,'primary_balance_'+label,control_level=level,balance=True)
        out=m.contrast(run,conf,base,noenv,'primary_environment_with_minus_without',['first_stage','rf_y','iv_y'])
        b.c.csv_out(run/'report/ITEM3_ENVIRONMENT_CONTRASTS.csv',out);done(3)
    if 4 in items:run_subgroups(a,run,conf,source,scores);done(4)
    if 5 in items:
        out=[]
        for tag,field in [('ever_prior','q.prior_choice_any_panel'),('recent_prior','q.fair_90>0')]:
            yes=checked_fit(a,run,conf,source,scores,'primary_'+tag+'_yes',PRIMARY_WHERE+' AND ('+field+')')
            no=checked_fit(a,run,conf,source,scores,'primary_'+tag+'_no',PRIMARY_WHERE+' AND NOT ('+field+')')
            b.require(b.rows(yes['input'])+b.rows(no['input'])==PRIMARY_N,'Prior-choice split loses rows')
            out+=m.contrast(run,conf,yes,no,'primary_'+tag+'_yes_minus_no',['first_stage','rf_y','iv_y'])
        b.c.csv_out(run/'report/ITEM5_PRIOR_CHOICE_CONTRASTS.csv',out)
        b.save(run/'report/ITEM5_DEFINITIONS.json',dict(ever='Earlier competitive chooser-side opportunity in observed panel; not lifetime experience',
          recent='Competitive chooser-side opportunity in 90 days ending at game start',contrasts='Yes minus no; joint shared-player-or-date covariance'));done(5)
    if 7 in items:
        where=repeated_where()
        pooled=checked_fit(a,run,conf,source,scores,'primary_repeated_pooled',where)
        within=checked_fit(a,run,conf,source,scores,'primary_repeated_recipient_FE',where,recipient_fe=True)
        left=b.read(Path(pooled['output'])/'result.json')['estimates'][0];right=b.read(Path(within['output'])/'result.json')['estimates'][0]
        b.require(left['row_set_sha256']==right['row_set_sha256'],'Pooled and recipient FE rows differ')
        out=m.contrast(run,conf,within,pooled,'primary_recipient_FE_minus_pooled',['first_stage','rf_y','iv_y'])
        b.c.csv_out(run/'report/ITEM7_RECIPIENT_FE_CONTRASTS.csv',out)
        b.save(run/'report/ITEM7_SAMPLE.json',dict(rows=left['n'],recipients=left['recipients'],row_set_sha256=left['row_set_sha256'],membership='At least two retained primary exposures; no spacing',history='90 days ending at each exposure game start'));done(7)
    m.export_models(run)
    return completed
