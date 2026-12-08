"""B1: three board regions, exact chooser absorption and joint-moment inference.

The frozen two-region R11 fit is reproduced before publishing new results.
Only aggregate sufficient statistics and estimates leave the private directory.
"""
from pathlib import Path
import os
for _v in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[_v] = '1'
import csv, hashlib, importlib.util, json, sys, time
from functools import lru_cache
from concurrent.futures import ProcessPoolExecutor
import multiprocessing as mp
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import duckdb

ROOT=Path(__file__).resolve().parent
VENDOR=ROOT/'vendor/b_regions'
MODELS=('baseline','three_regions')
REGIONS=('clearly_worse','modestly_worse','competitive')
PAPER_REGIONS=('clearly_worse','competitive')
N_EXPECTED=41513719
G_EXPECTED=3223436
Y_EXPECTED=570422
Z95=1.959963984540054

def require(ok,message):
    if not ok:raise RuntimeError(message)

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda:handle.read(8*1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def key(value):return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()

def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.partial')
    def clean(x):
        if isinstance(x,np.ndarray):return x.tolist()
        if isinstance(x,np.generic):return x.item()
        if isinstance(x,Path):return str(x)
        raise TypeError(type(x).__name__)
    tmp.write_text(json.dumps(value,indent=2,sort_keys=True,allow_nan=False,default=clean)+'\n')
    os.replace(tmp,path)

def load(path):return json.loads(Path(path).read_text())

def csv_out(path,rows):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(rows).to_csv(path,index=False)

def quote(x):return "'"+str(x).replace("'","''")+"'"

def parq(paths):return 'read_parquet(['+','.join(quote(p) for p in paths)+'],hive_partitioning=false)'

def connect(spill,memory,workers=1):
    Path(spill).mkdir(parents=True,exist_ok=True)
    d=duckdb.connect(config={'threads':str(workers),'memory_limit':str(memory)+'GB','temp_directory':str(spill)})
    d.execute('SET preserve_insertion_order=false');return d

@lru_cache(maxsize=1)
def frozen():
    """Isolate legacy absolute imports; retain the original numerical kernel."""
    def module(path,name):
        spec=importlib.util.spec_from_file_location(name,path)
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
    saved={n:sys.modules.get(n) for n in ('common','design')}
    try:
        common=module(VENDOR/'r11/common.py','b_regions_frozen_common');sys.modules['common']=common
        design=module(VENDOR/'r11/design.py','b_regions_frozen_design');sys.modules['design']=design
        engine=module(VENDOR/'r11/estimate.py','b_regions_frozen_estimate')
        report=module(VENDOR/'r11/report.py','b_regions_frozen_report')
        return design,engine,report
    finally:
        for n,m in saved.items():
            if m is None:sys.modules.pop(n,None)
            else:sys.modules[n]=m

def masks(d):
    p=d.position.to_numpy()
    return {'clearly_worse':p==0,'modestly_worse':p==1,'competitive':p>=2,'noncompetitive':p<2}

def design(d):
    """One union matrix; the baseline slice is bit-for-bit frozen R11."""
    old,_,_=frozen();x,n,ix=old.design(d)
    names=[n[j] for j in ix['column1']];columns=[x[:,j] for j in ix['column1']]
    indices={'baseline':list(range(len(names)))}
    def add(name,value):
        if name not in names:names.append(name);columns.append(np.asarray(value,float))
        return names.index(name)
    region=masks(d);stage=d.stage.to_numpy();H=old.gap_basis(d.gap)
    pos=[names.index('position_'+p) for p in old.POSITIONS[1:]]
    fe=[j for j,s in enumerate(names) if s.startswith(('month_','speed_'))]
    stage_ix=[];gap_ix=[];clock_ix=[]
    for r in REGIONS:
        for k in range(1,8):stage_ix.append(add('stage_'+old.STAGES[k]+':'+r,(stage==k)*region[r]))
        for j,s in enumerate(old.GAP_NAMES):gap_ix.append(add(s+':'+r,H[:,j]*region[r]))
        for side in ('c','d'):
            raw=d['clock_'+side].to_numpy(float);ok=np.isfinite(raw)&(raw>=0)
            clock_ix.append(add('log1p_clock_'+side+':'+r,np.log1p(np.where(ok,raw,0))*region[r]))
            clock_ix.append(add('missing_clock_'+side+':'+r,(~ok)*region[r]))
    price=[names.index(p) for p in names if any(p.startswith(s) for s in ('log_premium','missing_premium','log_rd_','missing_rd_'))]
    base=pos+stage_ix+fe
    indices['three_regions']=base+gap_ix+clock_ix+price
    require(tuple(indices)==MODELS,'Only baseline replay and the new three-region fit are authorized')
    require(all(len(v)==len(set(v)) for v in indices.values()),'Duplicate model columns')
    return np.column_stack(columns),names,indices

def moments(d,X,names):
    """Only means needed for coherent position changes and stage denominators."""
    old,_,_=frozen();values=[];labels=[]
    def add(n,x):labels.append(n);values.append(np.asarray(x,float))
    add('mean_y',100*d.y.to_numpy(float))
    for j,n in enumerate(names):
        if n.startswith(('position_','stage_','gap','log1p_clock_','missing_clock_')):
            add('mean_'+n,X[:,j])
    for k in range(1,8):add('global_stage_'+old.STAGES[k],d.stage.to_numpy()==k)
    H=old.gap_basis(d.gap)
    for j,n in enumerate(old.GAP_NAMES):add('global_'+n,H[:,j])
    for side in ('c','d'):
        raw=d['clock_'+side].to_numpy(float);ok=np.isfinite(raw)&(raw>=0)
        add('global_log1p_clock_'+side,np.log1p(np.where(ok,raw,0)))
        add('global_missing_clock_'+side,~ok)
    for r,mask in masks(d).items():
        base=mask&(d.stage.to_numpy()==0)
        add('baseline_n_'+r,base);add('baseline_y_'+r,100*d.y.to_numpy(float)*base)
    return np.column_stack(values),labels

def first(d):
    _,engine,_=frozen();X,names,indices=design(d);M,mnames=moments(d,X,names)
    start,count=engine.grouped(d.chooser.to_numpy());y=100*d.y.to_numpy(float)
    sums=dict(n=np.array(len(d)),g=np.array(len(count)),grants=np.array(d.y.sum()),sum_m=M.sum(axis=0),
              within_n=np.array(count[count>=2].sum()),within_g=np.array((count>=2).sum()))
    del M;engine.demean(X,y,start,count)
    sums.update(xx=X.T@X,xy=X.T@y)
    return sums,names,indices,mnames

def solve(first_parts,names,indices,mnames):
    _,engine,_=frozen();s={}
    for part in first_parts:
        for n,v in part.items():s[n]=s.get(n,0)+v
    fit={n:int(s[n]) for n in ('n','g','grants','within_n','within_g')}
    fit.update(moment_names=mnames,mean_m=s['sum_m']/fit['n'],fits={})
    for model,ix in indices.items():
        f=engine.solve(s['xx'][np.ix_(ix,ix)],s['xy'][ix]);f['names']=[names[j] for j in ix]
        fit['fits'][model]=f
    return fit

def second(d,fit):
    _,engine,_=frozen();X,names,indices=design(d);M,mnames=moments(d,X,names)
    require(mnames==fit['moment_names'],'Moment order changed')
    start,count=engine.grouped(d.chooser.to_numpy());y=100*d.y.to_numpy(float)
    centered=(np.add.reduceat(M,start,axis=0)-count[:,None]*fit['mean_m'])/fit['n'];del M
    engine.demean(X,y,start,count);answer={}
    for model,ix in indices.items():
        f=fit['fits'][model];W=X[:,ix];u=y-W@f['beta'];score=np.empty((len(count),len(ix)))
        for a in range(0,len(count),2048):
            b=min(a+2048,len(count));lo=start[a];hi=start[b] if b<len(count) else len(y)
            score[a:b]=np.add.reduceat(W[lo:hi]*u[lo:hi,None],start[a:b]-lo,axis=0)
        influence=np.column_stack([score@f['bread'],centered]);answer[model]=influence.T@influence
    return answer

class Model:
    def __init__(self,name,fit,cov):
        old,_,report=frozen();self.old=old;self.name=name;self.f=fit['fits'][name];self.k=len(self.f['names']);self.cov=cov
        values=np.r_[self.f['beta'],fit['mean_m']];labels=self.f['names']+fit['moment_names'];eye=np.eye(len(values))
        self.variables={n:report.Scalar(v,eye[j]) for j,(n,v) in enumerate(zip(labels,values))}
        self.zero=report.Scalar(0,np.zeros(len(values)))
        self.regions=('noncompetitive','competitive') if name=='baseline' else REGIONS
    def b(self,n):return self.variables[n]
    def pos(self,k):return self.b('position_'+self.old.POSITIONS[k]) if k else self.zero
    def stage(self,k,r):return self.b('stage_'+self.old.STAGES[k]+':'+r) if k else self.zero
    def gap(self,n,r):return self.b(n+':'+r)
    def h(self,v,r):return sum((w*self.gap(n,r) for n,w in zip(self.old.GAP_NAMES,self.old.gap_basis([v])[0])),self.zero)
    def baseline(self,r):return self.b('baseline_y_'+r)/self.b('baseline_n_'+r)
    def rate(self,k):
        """Set position, stage-region, gap-region AND clock-region together."""
        target=('competitive' if k>=2 else 'noncompetitive') if self.name=='baseline' else ('competitive' if k>=2 else self.old.POSITIONS[k])
        answer=self.b('mean_y')+self.pos(k)
        for j in range(1,5):answer-=self.b('mean_position_'+self.old.POSITIONS[j])*self.pos(j)
        for j in range(1,8):
            answer+=self.b('global_stage_'+self.old.STAGES[j])*self.stage(j,target)
            for r in self.regions:answer-=self.b('mean_stage_'+self.old.STAGES[j]+':'+r)*self.stage(j,r)
        for n in self.old.GAP_NAMES:
            answer+=self.b('global_'+n)*self.gap(n,target)
            for r in self.regions:answer-=self.b('mean_'+n+':'+r)*self.gap(n,r)
        if self.name=='three_regions':
            for n in ('log1p_clock_c','missing_clock_c','log1p_clock_d','missing_clock_d'):
                answer+=self.b('global_'+n)*self.b(n+':'+target)
                for r in self.regions:answer-=self.b('mean_'+n+':'+r)*self.b(n+':'+r)
        return answer
    def estimable(self,v):
        z=v.g[:self.k]/self.f['scale']
        return np.linalg.norm(self.f['null'].T@z)<=1e-7*max(np.linalg.norm(z),1e-10)
    def row(self,panel,label,v,region='',unit='percentage_points'):
        from scipy.special import ndtr
        row=dict(model=self.name,panel=panel,contrast=label,region=region,unit=unit)
        if not self.estimable(v):return dict(row,status='NOT_ESTIMABLE',estimate=None,se=None,ci95_low=None,ci95_high=None,p_value=None)
        variance=float(v.g@self.cov@v.g);require(variance>=-1e-9,'Negative contrast variance')
        se=float(np.sqrt(max(variance,0)));p=float(2*ndtr(-abs(v.v/se))) if se>1e-14 else float(abs(v.v)<1e-12)
        return dict(row,status='ESTIMATED',estimate=v.v,se=se,ci95_low=v.v-Z95*se,ci95_high=v.v+Z95*se,p_value=p)

def reports(fit,covs):
    old,_,_=frozen();rows=[];coefficients=[]
    gap_pairs=((100,-100),(0,-100),(100,0),(300,0),(-300,0))
    for name in MODELS:
        m=Model(name,fit,covs[name])
        for n in m.f['names']:coefficients.append(m.row('coefficients',n,m.b(n)))
        rates=[m.rate(k) for k in range(5)]
        for k,r in enumerate(rates):rows.append(m.row('A_rates',old.POSITIONS[k],r,unit='percent'))
        for k in range(1,5):rows.append(m.row('A_steps',old.POSITIONS[k]+' minus '+old.POSITIONS[k-1],rates[k]-rates[k-1]))
        rows.append(m.row('A_steps','clearly_better minus clearly_worse',rates[4]-rates[0]))
        late={};gaps={}
        for region in m.regions:
            for k in range(1,8):rows.append(m.row('B_stage',old.STAGES[k]+' minus 0_4',m.stage(k,region),region))
            late[region]=m.stage(7,region)-m.stage(6,region)
            rows.append(m.row('B_late','81_plus minus 41_80',late[region],region))
            try:
                base=m.baseline(region)
                rows.append(m.row('B_baseline','raw 0_4 rate',base,region,unit='percent'))
                rows.append(m.row('B_ratio','decline to 41_80 / raw 0_4 rate',-m.stage(6,region)/base,region,unit='ratio'))
            except ZeroDivisionError:rows.append(dict(model=name,panel='B_ratio',region=region,status='ZERO_BASELINE'))
            for hi,lo in gap_pairs:
                label='h(%+d) minus h(%+d)'%(hi,lo);gaps[(region,hi,lo)]=m.h(hi,region)-m.h(lo,region)
                rows.append(m.row('C_gap',label,gaps[(region,hi,lo)],region))
            for gap in range(-600,601,25):
                rows.append(m.row('C_curve','h(%+d) minus h(0)'%gap,m.h(gap,region)-m.h(0,region),region))
            if name=='three_regions':
                for n in ('log1p_clock_c','log1p_clock_d'):
                    rows.append(m.row('clocks',n,m.b(n+':'+region),region,unit='percentage_points_per_log1p_second'))
        lower='noncompetitive' if name=='baseline' else 'clearly_worse'
        rows.append(m.row('B_late_difference','competitive minus '+lower,late['competitive']-late[lower]))
        for hi,lo in gap_pairs:
            rows.append(m.row('C_difference','h(%+d) minus h(%+d)'%(hi,lo),gaps[('competitive',hi,lo)]-gaps[(lower,hi,lo)],'competitive minus '+lower))
    return rows,coefficients

def paper_rows(rows,panel=None):
    """Five position bins; the lower-region comparison uses clearly worse only.

    Modestly-worse observations and all their interactions remain in the model.
    Their stage/gap/clock results are retained in RESERVE, not paper panels.
    """
    return [r for r in rows if r['model']=='three_regions'
            and r.get('region')!='modestly_worse'
            and (panel is None or r['panel'].startswith(panel))]

def write_tables(report,rows,coefficients):
    report=Path(report)
    csv_out(report/'B1_ALL_CONTRASTS.csv',paper_rows(rows))
    csv_out(report/'B1_ALL_COEFFICIENTS.csv',[r for r in coefficients if r['model']=='three_regions'])
    for panel,prefix in [('A_','B1_PANEL_A'),('B_','B1_PANEL_B'),('C_','B1_PANEL_C'),('clocks','B1_CLOCKS')]:
        csv_out(report/(prefix+'.csv'),[r for r in paper_rows(rows,panel) if r['panel']!='C_curve'])
    csv_out(report/'B1_GAP_CURVES.csv',paper_rows(rows,'C_curve'))
    csv_out(report/'RESERVE/B1_MODESTLY_WORSE.csv',[r for r in rows if r['model']=='three_regions' and r.get('region')=='modestly_worse'])
    csv_out(report/'RESERVE/B1_BASELINE_CONTRASTS.csv',[r for r in rows if r['model']=='baseline'])
    csv_out(report/'RESERVE/B1_BASELINE_COEFFICIENTS.csv',[r for r in coefficients if r['model']=='baseline'])

def baseline_gate(fit,cov,path=None):
    old=load(path or VENDOR/'baseline_clock_pooled.json');f=fit['fits']['baseline'];k=len(f['names'])
    require(fit['n']==old['n'] and fit['g']==old['g'] and fit['grants']==old['grants'],'Baseline census differs from reviewed structure fit')
    require(f['names']==old['names'],'Baseline design names/order differ')
    beta=np.array(old['beta']);reference=np.array(old['covariance'])
    require(np.allclose(f['beta'],beta,rtol=1e-5,atol=1e-6),'Baseline coefficients fail replay')
    require(np.allclose(cov[:k,:k],reference,rtol=2e-5,atol=2e-7),'Baseline full covariance fails replay')
    return dict(status='PASSED',n=fit['n'],choosers=fit['g'],grants=fit['grants'],
                maximum_coefficient_difference=float(np.max(np.abs(f['beta']-beta))),
                maximum_covariance_difference=float(np.max(np.abs(cov[:k,:k]-reference))),reference_sha256=sha(path or VENDOR/'baseline_clock_pooled.json'))

def _write_npz(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.partial')
    with tmp.open('wb') as handle:np.savez_compressed(handle,**value)
    os.replace(tmp,path)

def _npz(path):
    with np.load(path,allow_pickle=False) as z:return {n:z[n] for n in z.files}

def cached(path,identity):
    receipt=Path(str(path)+'.json')
    if not Path(path).is_file() or not receipt.is_file():return False
    r=load(receipt)
    return r['identity']==identity and sha(path)==r['sha256']

def certify(path,identity):save(str(path)+'.json',dict(identity=identity,sha256=sha(path)))

def _bucket_task(task):
    phase,paths,output,identity,fit=task;started=time.monotonic();output=Path(output)
    if cached(output,identity):return dict(path=str(output),phase=phase,bucket=int(output.stem),seconds=0,reused=True)
    _,engine,_=frozen();d=engine.read_bucket(paths)
    result=first(d)[0] if phase==1 else second(d,fit)
    _write_npz(output,result);certify(output,identity)
    return dict(path=str(output),phase=phase,bucket=int(output.stem),seconds=time.monotonic()-started,reused=False)

def _project(task):
    record,output,identity,memory,authors=task;output=Path(output)
    if cached(output,identity):return str(output)
    old,_,_=frozen();d=connect(output.parent/'spill'/record['month'],memory)
    try:
        d.execute('CREATE VIEW src AS SELECT * FROM '+parq([record['path']]))
        # Authenticated material main panels already enforce pool/nonrematch/material rules.
        n,grants,bad=d.execute('''SELECT count(*),sum(outcome_kind_draw),count(*) FILTER(WHERE
          chooser_user_id IS NULL OR disconnected_user_id IS NULL OR outcome_kind_draw IS NULL OR outcome_kind_draw NOT IN (0,1)
          OR engine_eval_cp_disconnected IS NULL OR NOT isfinite(engine_eval_cp_disconnected)
          OR engine_eval_cp_disconnected<>floor(engine_eval_cp_disconnected)
          OR ply_count IS NULL OR ply_count<2 OR ply_count<>floor(ply_count)
          OR lower(api_speed) NOT IN ('ultrabullet','bullet','blitz','rapid','classical') OR api_speed IS NULL) FROM src''').fetchone()
        require(n==record['rows'] and bad==0,'Material projection violates source definitions: '+record['month'])
        if authors:
            ids=','.join(str(int(x)) for x in authors)
            require(d.execute('SELECT count(*) FROM src WHERE chooser_user_id IN ('+ids+') OR disconnected_user_id IN ('+ids+')').fetchone()[0]==0,'Author found in main panels')
        month=old.MONTHS.index(record['month'])
        q='''SELECT chooser_user_id::BIGINT chooser,outcome_kind_draw::TINYINT y,
        engine_eval_cp_disconnected::DOUBLE board,ply_count::INTEGER ply,
        CASE WHEN engine_eval_cp_disconnected>=300 THEN 4 WHEN engine_eval_cp_disconnected>=101 THEN 3
             WHEN engine_eval_cp_disconnected>=-100 THEN 2 WHEN engine_eval_cp_disconnected>=-299 THEN 1 ELSE 0 END::TINYINT "position",
        CASE WHEN ply_count<=4 THEN 0 WHEN ply_count<=6 THEN 1 WHEN ply_count<=8 THEN 2 WHEN ply_count<=10 THEN 3
             WHEN ply_count<=20 THEN 4 WHEN ply_count<=40 THEN 5 WHEN ply_count<=80 THEN 6 ELSE 7 END::TINYINT stage,
        (disconnected_elo-chooser_elo)::DOUBLE gap,chooser_clock_last_obs_s::DOUBLE clock_c,
        disconnected_clock_last_obs_s::DOUBLE clock_d,chooser_win_premium_v2::DOUBLE premium,
        chooser_pre_rd_v2::DOUBLE rd_c,disconnected_pre_rd_v2::DOUBLE rd_d,
        %d::TINYINT month_code,CASE lower(api_speed) WHEN 'ultrabullet' THEN 0 WHEN 'bullet' THEN 1
        WHEN 'blitz' THEN 2 WHEN 'rapid' THEN 3 WHEN 'classical' THEN 4 END::TINYINT speed_code FROM src'''%month
        output.parent.mkdir(parents=True,exist_ok=True);tmp=output.with_name(output.name+'.partial')
        d.execute('COPY ('+q+') TO '+quote(tmp)+' (FORMAT PARQUET,COMPRESSION ZSTD,ROW_GROUP_SIZE 122880)')
        os.replace(tmp,output);certify(output,identity);return str(output)
    finally:d.close()

def _run_family(args,auth,out):
    out=Path(out);report=out/'report';private=out/'PRIVATE';report.mkdir(parents=True,exist_ok=True)
    panels=auth['panels'];require(len(panels)==24 and sum(r['rows'] for r in panels)==N_EXPECTED,'B1 requires all 24 authenticated main panels')
    code=[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in [Path(__file__),*sorted((VENDOR/'r11').glob('*.py'))]]
    identity=key(dict(version=1,code=code,panels=[{k:r[k] for k in ('month','rows','sha256')} for r in panels],authors=auth['authors']))
    metadata=private/'CONFIG.json'
    if metadata.exists():require(load(metadata)['identity']==identity,'B1 checkpoint belongs to a different specification')
    save(metadata,dict(identity=identity))
    concurrency=min(int(args.workers),4,max(1,int(float(args.memory_gb)//2)))
    memory=max(.5,float(args.memory_gb)/concurrency)
    ctx=mp.get_context('spawn')
    projection=[(r,private/'projected'/(r['month']+'.parquet'),key([identity,'projection',r['month']]),memory,auth['authors']) for r in panels]
    print('B1: projecting authenticated material panels; workers='+str(concurrency),flush=True)
    with ProcessPoolExecutor(max_workers=concurrency,mp_context=ctx) as pool:paths=list(pool.map(_project,projection))
    partition=private/'by_chooser';receipt=private/'PARTITIONS.json';shards=256
    db=connect(private/'spill_summary',float(args.memory_gb),min(int(args.workers),4))
    try:
        db.execute('CREATE VIEW p AS SELECT * FROM '+parq(paths))
        n,grants,choosers=db.execute('SELECT count(*),sum(y)::BIGINT,count(DISTINCT chooser) FROM p').fetchone()
        require((n,grants,choosers)==(N_EXPECTED,Y_EXPECTED,G_EXPECTED),'B1 full census differs')
        csv_out(report/'B1_RAW_POSITION_STAGE.csv',db.execute('SELECT "position",stage,count(*) opportunities,sum(y)::BIGINT concessions,100*avg(y) rate_percent FROM p GROUP BY ALL ORDER BY ALL').fetchdf())
        csv_out(report/'B1_MISSINGNESS.csv',db.execute('SELECT '+','.join('count(*) FILTER(WHERE '+n+' IS NULL OR NOT isfinite('+n+') OR '+n+('<0' if n.startswith('clock') else '<=0')+') '+n+'_invalid' for n in ('clock_c','clock_d','premium','rd_c','rd_d'))+' FROM p').fetchdf())
        if receipt.exists():
            r=load(receipt);require(r['identity']==identity,'B1 partition identity changed')
            files=[partition/x['relative'] for x in r['files']]
            require(all(p.is_file() and sha(p)==x['sha256'] for p,x in zip(files,r['files'])),'B1 partition hash changed')
        else:
            # A crash between directory rename and receipt write must not block restart.
            if partition.exists():partition.rename(private/('by_chooser.unreceipted.'+str(time.time_ns())))
            tmp=private/'by_chooser.partial'
            if tmp.exists():tmp.rename(private/('by_chooser.interrupted.'+str(time.time_ns())))
            db.execute('COPY (SELECT *,((chooser%256+256)%256)::INTEGER bucket FROM p) TO '+quote(tmp)+' (FORMAT PARQUET,COMPRESSION ZSTD,PARTITION_BY(bucket),ROW_GROUP_SIZE 122880)')
            files=sorted(tmp.glob('bucket=*/*.parquet'));require(sum(pq.ParquetFile(p).metadata.num_rows for p in files)==N_EXPECTED,'B1 partitions lose rows')
            records=[dict(relative=str(p.relative_to(tmp)),sha256=sha(p)) for p in files]
            tmp.rename(partition);save(receipt,dict(identity=identity,files=records));files=[partition/r['relative'] for r in records]
    finally:db.close()
    grouped={}
    for path in files:grouped.setdefault(int(path.parent.name.split('=')[1]),[]).append(str(path))
    sample=pq.ParquetFile(files[0]).read().slice(0,1).to_pandas();_,names,indices=design(sample);_,mnames=moments(sample,*design(sample)[:2])
    timings=[];first_paths=[]
    for phase in (1,2):
        print('B1: chooser-cluster pass '+str(phase)+' of 2',flush=True)
        tasks=[(phase,ps,private/('pass'+str(phase))/(str(bucket)+'.npz'),key([identity,phase,bucket]),None if phase==1 else fit) for bucket,ps in sorted(grouped.items())]
        with ProcessPoolExecutor(max_workers=concurrency,mp_context=ctx) as pool:
            result=list(pool.map(_bucket_task,tasks))
        timings+=result
        if phase==1:
            first_paths=[r['path'] for r in result];fit=solve((_npz(p) for p in first_paths),names,indices,mnames)
        else:
            meat={}
            for r in result:
                for name,value in _npz(r['path']).items():meat[name]=meat.get(name,0)+value
    require(fit['g']>1,'Need two chooser clusters');covs={name:v*fit['g']/(fit['g']-1) for name,v in meat.items()}
    replay=baseline_gate(fit,covs['baseline']);save(report/'B1_BASELINE_REPLAY.json',replay)
    rows,coefficients=reports(fit,covs);write_tables(report,rows,coefficients)
    csv_out(report/'B1_MODEL_SUMMARY.csv',[dict(model=name,rows=fit['n'],choosers=fit['g'],columns=len(f['names']),rank=f['rank'],normal_equation_error=f['normal_equation_error']) for name,f in fit['fits'].items()])
    for name in MODELS:
        f=fit['fits'][name];save(report/('B1_COVARIANCE_'+name+'.json'),dict(names=f['names']+fit['moment_names'],beta=f['beta'],moment_means=fit['mean_m'],covariance=covs[name],scale=f['scale'],null=f['null']))
    save(report/'B1_METHOD.json',dict(status='COMPLETE',rows=fit['n'],choosers=fit['g'],concessions=fit['grants'],models=MODELS,
        regions={'competitive':'evaluation >= -100','modestly_worse':'-299 through -101','clearly_worse':'evaluation <= -300'},
        clock='log1p(nonnegative seconds) and missing indicators, separately in each region; this extends the old pooled-clock specification',
        covariance='chooser cluster G/(G-1), including singleton choosers; joint coefficient/composition covariance for adjusted rates and ratios',
        position_standardization='Set position and recompute stage, gap and clock region interactions together, averaging over all opportunities; no clipping',
        stage_base='plies 2-4; identical to old 0-4 label because validated sample contains no plies below 2',
        estimability='Non-estimable contrasts explicitly marked; no fake zero coefficients reported as identified',
        interpretation='Descriptive conditional associations; three-region extension does not identify causal mechanisms',
        primary_model='three_regions',baseline_purpose='Verification of the previously reviewed model, not an additional analysis for the paper',
        paper_regions=PAPER_REGIONS,position_panel='All five position bins retained in Panel A',
        modestly_worse='Retained with its own stage, gap and clock interactions; those results are reserved in RESERVE/B1_MODESTLY_WORSE.csv, outside paper Panels B and C',
        not_estimated=['without-x companion','pooled-gap companion'],
        focal_intervals='Pointwise asymptotic normal; no automatic multiplicity adjustment',shards=shards,workers=concurrency))
    save(report/'B1_TIMINGS.json',[{k:v for k,v in r.items() if k!='path'} for r in timings])
    return dict(status='COMPLETE',rows=fit['n'],baseline_replay='PASSED',report=str(report))

def run_family(args,auth,out):
    with frozen()[1].heartbeat('B1 three-region structure'):
        return _run_family(args,auth,out)
