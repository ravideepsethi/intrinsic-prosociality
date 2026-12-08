"""Primary-sample optional checks 8–11; frozen fits, explicit new calibration.

Imported only after the launcher installs the byte-frozen runtime on sys.path.
No data discovery, networking, or source mutation is performed by this module.
"""
from pathlib import Path
import gc
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import bootstrap as b
import model_kernel as m
import models

COMPLIER_TRAITS = ['recipient_rating','pre_games_90d','fair_90','kind_ever_90',
                  'no_fair_90','disconnect_90','receipt_90','bullet_share',
                  'blitz_share','rapid_share','classical_share']


def calibration_coefficients(z,t,y):
    """Generated-index coefficients/bread after common nuisance projection.

    This is the in-sample case of the frozen r7_math.generated_index formula.
    Inputs already have NH + ENV + assignment/date/hour-week effects removed.
    """
    zz=float(z@z);gram=t.T@t
    b.require(zz>1e-14,'No residual score variation in calibration')
    rank=int(np.linalg.matrix_rank(gram,tol=max(float(np.linalg.norm(gram,2)),1)*1e-12))
    b.require(rank==t.shape[1],'Eight-trait calibration is rank deficient')
    bread=np.linalg.inv(gram); beta=bread@(t.T@y)
    derivative=(z@t)/zz
    coefficient=float(derivative@beta)
    direct=float(z@y)/zz
    return dict(beta=beta,gradient_beta=bread@derivative,coefficient=coefficient,
                direct=direct,zz=zz,rank=rank)


def calibration_influence(z,t,y,fit):
    """Full first-order influence, including estimation of prediction weights."""
    predicted=t@fit['beta']; error=y-predicted
    fixed=z*(predicted-fit['coefficient']*z)/fit['zz']
    training=error*(t@fit['gradient_beta'])
    direct=z*(y-fit['direct']*z)/fit['zz']
    return fixed+training,fixed,direct


def _write_influence(path,actors,n,names,blocks):
    writer=None
    try:
        for lo in range(0,n,65536):
            hi=min(n,lo+65536)
            data={k:np.asarray(a[lo:hi]) for k,a in actors.items()}
            values=blocks(lo,hi)
            data.update({k:np.asarray(v) for k,v in zip(names,values)})
            batch=pa.table(data)
            if writer is None:writer=pq.ParquetWriter(path,batch.schema,compression='zstd')
            writer.write_table(batch)
    finally:
        if writer is not None:writer.close()


def score_regions(args,run,conf,source,scores):
    rows=[];contrasts=[]
    for score,minimum in [('competitive',5),('competitive',3),('noncompetitive',5)]:
        where=(f'q.uniform_keep AND s.n_{score}>={minimum} '
               f'AND isfinite(s.adjusted_{score}) AND isfinite(s.expected_{score})')
        label=f'primary_{score}_min{minimum}'
        own=models.fit_one(args,run,conf,source,scores,label+'_own',where,
                           score=score,legacy=False,minimum=minimum)
        pooled=models.fit_one(args,run,conf,source,scores,label+'_pooled_same_rows',where,
                              legacy=False)
        b.require(own is not None and pooled is not None,'Unsupported primary score comparison '+label)
        for j in (own,pooled):
            rr=b.read(Path(j['output'])/'result.json')['estimates']
            for r in rr:
                # Frozen kernel's unit wording called the common unit an SD.
                r=dict(r)
                if r['term']!='iv_y':r['units']='percentage points per common 0.04979005187533171 score unit'
                r.update(alternative_score=score,minimum_alternative_donors=minimum,
                         own_score=(j is own),histories='immediate 90 days; gap zero',spacing_days=0)
                rows.append(r)
        contrasts+=m.contrast(run,conf,own,pooled,label+'_own_minus_pooled',
                              ['first_stage','rf_y','iv_y'])
    b.c.csv_out(run/'report/ITEM08_SCORE_REGIONS.csv',rows)
    b.c.csv_out(run/'report/ITEM08_SCORE_CONTRASTS.csv',contrasts)


def _primary_selected(args,run,conf,source,scores,label):
    return models.sample(args,run,conf,source,scores,label,'q.uniform_keep',legacy=False)


def complier_traits(args,run,conf,source,scores):
    src,sc=_primary_selected(args,run,conf,source,scores,'optional_complier')
    def build(tmp):
        job=m.job_for(run,conf,'primary_complier_traits',src,sc)
        base,groups,actors,targets,meta,events=m.build_buffer(job,tmp)
        n=len(base);width=len(targets);extra=len(COMPLIER_TRAITS)
        # Force the augmented design to disk; never hold two full owned buffers.
        v=m.disk.disk_matrix(tmp/'augmented.dat',n,base.shape[1]+extra)
        for lo in range(0,n,65536):
            hi=min(n,lo+65536)
            v[lo:hi,:width]=base[lo:hi,:width]
            v[lo:hi,width+extra:]=base[lo:hi,width:]
        del base;gc.collect()
        raw_d=m.frozen.col(src,'received').astype(float);descriptions={}
        for k,name in enumerate(COMPLIER_TRAITS):
            if name=='kind_ever_90':x=m.frozen.col(src,'kind_90')>0
            elif name=='no_fair_90':x=m.frozen.col(src,'fair_90')==0
            elif name.endswith('_share'):x=m.frozen.col(src,'speed')==name[:-6]
            else:x=m.frozen.col(src,name)
            x=np.asarray(x,float);b.require(np.isfinite(x).all(),'Missing complier trait '+name)
            descriptions[name]=dict(all_exposures=float(x.mean()),
                draw_recipients=float(x[raw_d==1].mean()))
            for lo in range(0,n,65536):v[lo:lo+65536,width+k]=raw_d[lo:lo+65536]*x[lo:lo+65536]
            del x
        res,rank,diag=m.project(v,groups,width+extra,tmp);del v,groups;gc.collect()
        z=res[:,targets.index('z')];d=res[:,targets.index('received')]
        den=float(z@d);b.require(abs(den)>1e-12,'No first stage for complier means')
        weights=z*raw_d
        b.require(float(weights.sum())>0,'Complier weights have nonpositive signed total')
        negative=float(-weights[weights<0].sum()/weights.sum())
        del weights,raw_d
        points=np.array([float(z@res[:,width+k])/den for k in range(extra)])
        names=['complier_'+x for x in COMPLIER_TRAITS]
        influence=tmp/'influence_PRIVATE.parquet'
        def blocks(lo,hi):
            return [z[lo:hi]*(res[lo:hi,width+k]-points[k]*d[lo:hi])/den for k in range(extra)]
        _write_influence(influence,actors,n,names,blocks)
        V=m.covariance(influence,names,run/'PRIVATE/covariance/primary_complier_traits',4.)
        result=[dict(meta,trait=name,units='natural trait units',
                     history='uniform90_gap0',spacing_days=0,
                     negative_weight_absolute_mass_over_signed_total=negative,
                     treatment_margin='residualized score times receipt; negative weights retained',
                     **descriptions[name],**m.inference90(points[k],V[k,k]))
                for k,name in enumerate(COMPLIER_TRAITS)]
        b.save(tmp/'result.json',dict(rows=result,covariance=V.tolist(),trait_order=COMPLIER_TRAITS,
                                     numerical_diagnostics=diag,control_rank=rank))
        del z,d,res,actors;gc.collect()
        for name in ('design.dat','augmented.dat','residual.dat'):(tmp/name).unlink(missing_ok=True)
        return dict(n=n,traits=extra)
    out,_=b.stage(run/'PRIVATE/optional/compliers',conf,build,[src,sc])
    result=b.read(out/'result.json');b.save(run/'report/ITEM09_COMPLIERS.json',result)
    b.c.csv_out(run/'report/ITEM09_COMPLIERS.csv',result['rows'])


def calibration(args,run,conf,source,scores):
    src,sc=_primary_selected(args,run,conf,source,scores,'optional_calibration')
    def build(tmp):
        # All eight tested traits are omitted from nuisance controls exactly as
        # in independent balance. With full controls the fitted-index slope is
        # zero by construction and is not an informative calibration.
        job=m.job_for(run,conf,'primary_eight_trait_calibration',src,sc,balance=True)
        v,groups,actors,targets,meta,events=m.build_buffer(job,tmp)
        res,rank,diag=m.project(v,groups,len(targets),tmp);del v,groups;gc.collect()
        traits=m.balance_traits(job);b.require(len(traits)==8,'Expected eight primary 90-day traits')
        z=res[:,targets.index('z')]
        trait_idx=[targets.index(x) for x in traits]
        # Traits are contiguous in frozen build_buffer; retain a disk view.
        b.require(trait_idx==list(range(trait_idx[0],trait_idx[0]+8)),'Trait columns are not contiguous')
        T=res[:,trait_idx[0]:trait_idx[0]+8]
        fits={name:calibration_coefficients(z,T,res[:,targets.index(name)]) for name in ('y','received')}
        names=[prefix+'_'+name for name in fits for prefix in ('generated','fixed_rule','direct')]
        def blocks(lo,hi):
            values=[]
            for name,fit in fits.items():
                values.extend(calibration_influence(z[lo:hi],T[lo:hi],res[lo:hi,targets.index(name)],fit))
            return values
        influence=tmp/'influence_PRIVATE.parquet'
        _write_influence(influence,actors,len(res),names,blocks)
        V=m.covariance(influence,names,run/'PRIVATE/covariance/primary_eight_trait_calibration',4.)
        rows=[]
        for k,(name,fit) in enumerate(fits.items()):
            j=3*k;den=fit['direct'];g=fit['coefficient']
            ratio=None
            if abs(den)>1e-14:
                grad=np.array([1/den,-g/(den*den)])
                vv=V[np.ix_([j,j+2],[j,j+2])]
                ratio=m.inference90(g/den,float(grad@vv@grad),100.)
            rows.append(dict(meta,outcome=name,traits=traits,units='percentage points per common score unit',
                score_unit=m.SD,**m.inference90(g,V[j,j],100*m.SD),
                conditional_fixed_rule_SE_pp=m.inference90(g,V[j+1,j+1],100*m.SD)['standard_error'],
                direct_nohistory_association=m.inference90(den,V[j+2,j+2],100*m.SD),
                share_of_same_nuisance_direct_association_percent=ratio,
                prediction_rule_uncertainty_included=True,training='same rows, NH+ENV+primary fixed effects',
                outer='NH+ENV+primary fixed effects; all eight history traits omitted',
                interpretation='observed-history calibration before controlling those traits; not a bound on unobserved selection',
                full_primary_projection_would_be_zero_by_construction=True))
        b.save(tmp/'result.json',dict(rows=rows,covariance=V.tolist(),influence_order=names,
                                     numerical_diagnostics=diag,control_rank=rank))
        del z,T,res,actors;gc.collect()
        for name in ('design.dat','residual.dat'):(tmp/name).unlink(missing_ok=True)
        return dict(n=rows[0]['n'],traits=8,outcomes=2)
    out,_=b.stage(run/'PRIVATE/optional/calibration',conf,build,[src,sc])
    result=b.read(out/'result.json');b.save(run/'report/ITEM10_EIGHT_TRAIT_CALIBRATION.json',result)
    b.c.csv_out(run/'report/ITEM10_EIGHT_TRAIT_CALIBRATION.csv',result['rows'])


def donor_summary(args,run,conf,source,scores):
    def build(tmp):
        db=b.connect(tmp,args.memory_gb-2)
        try:
            b.view(db,'q',source);b.view(db,'s',scores)
            counts=db.execute('SELECT count(*),count(DISTINCT q.row_id) FROM q JOIN s USING(row_id) WHERE q.uniform_keep').fetchone()
            expected=db.execute('SELECT count(*) FROM q WHERE uniform_keep').fetchone()[0]
            b.require(counts==(expected,expected),'Missing or duplicate primary donor rows')
            row=db.execute('''SELECT count(*) exposures,median(s.n_A)::DOUBLE median_other_decisions,
              avg(s.n_A)::DOUBLE mean_other_decisions,sum(s.n_A)::BIGINT total_donor_links,
              sum(s.n_B)::BIGINT strictly_before_links,sum(s.n_C)::BIGINT strictly_after_links,
              avg(s.n_C::DOUBLE/s.n_A) mean_exposure_after_share,
              median(s.n_C::DOUBLE/s.n_A) median_exposure_after_share,
              sum(s.n_C)::DOUBLE/sum(s.n_A) donor_link_after_share,
              sum(s.n_A-s.n_B-s.n_C)::BIGINT links_during_exposure,
              count(*) FILTER(WHERE s.n_A<5 OR s.n_B<0 OR s.n_C<0 OR s.n_A<s.n_B+s.n_C
                OR s.n_A IS NULL OR s.n_B IS NULL OR s.n_C IS NULL) invalid_counts
              FROM q JOIN s USING(row_id) WHERE q.uniform_keep''').fetchdf().iloc[0].to_dict()
            b.require(row.pop('invalid_counts')==0,'Invalid primary donor counts')
            row={k:(int(v) if k.endswith(('links','exposures')) else float(v)) for k,v in row.items()}
            b.save(tmp/'result.json',dict(status='COMPUTED',**row,spacing_days=0,
                definition='Exposure-weighted primary n_A; n_B strictly before game start; n_C strictly after anchor; pair excluded',
                warning='Donor links are reused across exposures and are not counts of unique games'))
            return dict(exposures=expected)
        finally:db.close()
    out,_=b.stage(run/'PRIVATE/optional/donor_summary',conf,build,[source,scores])
    b.save(run/'report/ITEM11_DONOR_SUMMARY.json',b.read(out/'result.json'))


def run_items(args,run,conf,source,scores,items):
    actions={8:score_regions,9:complier_traits,10:calibration,11:donor_summary}
    for number in sorted(set(map(int,items))&set(actions)):
        b.log('Optional primary check '+str(number))
        actions[number](args,Path(run),conf,source,scores)
