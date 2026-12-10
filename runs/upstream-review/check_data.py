"""Review existing data and published aggregates; no training or source edits."""
import hashlib, json, math, shutil, sys
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from run_checks import ROOT,OUT,PY,run,save

# Reproduce prior P01 finding in a new evidence directory; preserve historical files.
for name in ['independent.py','0016.parquet']:
    shutil.copyfile(ROOT/'runs/p01-review'/name,OUT/'P01'/name)
run('P01','independent',[PY,'-B',OUT/'P01/independent.py'],ROOT)

raw=OUT/'P02/raw';raw.mkdir()
shutil.copyfile(ROOT/'runs/p01-review/0016.parquet',raw/'0016.parquet')
run('P02','actual-parquet-read',[PY,'-m','steam_project.audit','steam2021','--input',raw,'--out',OUT/'P02/actual-output'],OUT/'P02/checkpoint')
actual=pq.read_table(raw/'0016.parquet').slice(0,101)
actual.to_pandas().to_csv(OUT/'P02/actual-prefix.csv',index=False)
run('P02','actual-csv-read',[PY,'-m','steam_project.import_2021','--input',OUT/'P02/actual-prefix.csv','--out',OUT/'P02/csv-output','--max-source-rows','100'],OUT/'P02/checkpoint')
save(OUT/'P02/input-provenance.json',{'file':'0016.parquet','sha256':hashlib.sha256((raw/'0016.parquet').read_bytes()).hexdigest(),'rows':pq.ParquetFile(raw/'0016.parquet').metadata.num_rows,'csv_note':'101-row prefix exported from actual mirror parquet, NOT independently downloaded Kaggle CSV'})

sys.path.insert(0,str(OUT/'shared-main/checkpoint'))
from steam_project.analysis import validate_curated,reviewer_split,_probability_metrics,wilson_interval

# Published aggregate invariants, not a full source reconstruction.
for task in ['P06','P07','P08a','P08b1','P08b2','P08c']:(OUT/task).mkdir(exist_ok=True)
b=pd.read_csv(ROOT/'reports/formal/descriptive/fixed_bins.csv')
pg=pd.read_csv(ROOT/'reports/formal/descriptive/fixed_bins_per_game.csv')
checks={'bin_rows_sum':int(b.n_reviews.sum()),'bin_positive_sum':int(b.n_recommended.sum()),'rates_equal_counts':bool(np.allclose(b.recommendation_rate,b.n_recommended/b.n_reviews)),'wilson_matches':all(np.allclose(wilson_interval(int(r.n_recommended),int(r.n_reviews)),[r.wilson_low,r.wilson_high]) for r in b.itertuples())}
checks['per_game_columns']=list(pg.columns)
checks['per_game_counts_equal_pooled']=bool(np.array_equal(pg.groupby('bin').n_reviews.sum().reindex(b.bin).to_numpy(),b.n_reviews.to_numpy()))
checks['per_game_equal_weight_rates_match']=bool(np.allclose(pg.groupby('bin').recommendation_rate.mean().reindex(b.bin),b.equal_game_rate))
save(OUT/'P06/aggregate-checks.json',checks)
q=pd.read_csv(ROOT/'reports/formal/quadrants/quadrant_sensitivity.csv')
save(OUT/'P07/aggregate-checks.json',{'thresholds':q.threshold.tolist(),'quadrants_close':bool((q[['long_negative','long_positive','short_negative','short_positive']].sum(axis=1)==q.n_reviews).all()),'negative_share':bool(np.allclose(q.long_negative/q.n_reviews,q.long_negative_share)),'negative_among_long':bool(np.allclose(q.long_negative/(q.long_negative+q.long_positive),q.negative_among_long)),'long_among_negative':bool(np.allclose(q.long_negative/(q.long_negative+q.short_negative),q.long_among_negative)),'note':'Aggregate invariants only; no full input reconstruction'})

p5=OUT/'P05/checkpoint/reports/formal/data'
m=json.loads((p5/'import_manifest.json').read_text(encoding='utf-8'))
c=pd.read_csv(p5/'coverage.csv'); s=pd.read_csv(p5/'source_files.csv'); a=pd.read_csv(ROOT/'docs/data/steam2021/files.csv')
z=s.merge(a,on='file',suffixes=('_new','_audit'))
cfg=json.loads((OUT/'P05/checkpoint/configs/formal-sample.json').read_text(encoding='utf-8'))
f=m['flow']
save(OUT/'P05/aggregate-checks.json',{'flow_closes':f['source_rows']-f['label_missing']-f['playtime_invalid']-f['time_invalid']-f['conflicting_rows']-f['exact_duplicate_rows']==f['curated_rows'],'coverage_rows':int(c.reviews.sum()),'games':len(c),'source_shards':len(s),'source_rows':int(s.source_rows.sum()),'source_hashes_equal_audit_manifest':bool(len(z)==17 and (z.sha256_new==z.sha256_audit).all()),'config_semantic_hash_matches':hashlib.sha256(json.dumps(cfg,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()==m['config_semantic_sha256'],'note':'17 source files not present; only 0016 independently rehashed this run'})

source=ROOT/'data/local/steam2021-model-data/steam2021-model-data/steam2021-model-4315814.parquet'
digest=hashlib.sha256(source.read_bytes()).hexdigest()
data=validate_curated(pd.read_parquet(source,columns=['game_id','user_id','review_id','recommended','playtime_minutes','playtime_basis']))
splits=reviewer_split(data)
counts={}
assignment=np.full(len(data),-1,dtype=np.int8)
for code,(name,idx) in enumerate(splits.items()):
    assert np.all(assignment[idx]==-1)
    assignment[idx]=code
    d=data.iloc[idx]
    counts[name]={'rows':len(d),'users':int(d.user_id.nunique()),'games':int(d.game_id.nunique()),'positive':int(d.recommended.sum()),'negative':int((1-d.recommended).sum())}
assert np.all(assignment>=0)
user_partitions=pd.DataFrame({'user_id':data.user_id,'partition':assignment}).drop_duplicates()
no_leak=not user_partitions.user_id.duplicated().any()
del user_partitions
# Local verification fingerprint, NOT an official P08a release.
ids=data.review_id.to_numpy(); order=sorted(range(len(ids)),key=lambda i:ids[i].encode('utf-8')); names=list(splits)
h=hashlib.sha256()
for i in order:h.update((json.dumps([ids[i],names[assignment[i]]],ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8'))
metrics=_probability_metrics(np.array([0,1]),np.array([.25,.75]))
single=_probability_metrics(np.array([1,1]),np.array([.25,.75]))
save(OUT/'P08a/local-data-checks.json',{'purpose':'Independent review evidence only, not model_split publication','rows':len(data),'input_sha256':digest,'local_reproduced_split_sha256':h.hexdigest(),'partition_counts':counts,'reviewer_disjoint':no_leak,'partitions_complete_disjoint':True,'published_split_sha256_available':False,'metric_pair':metrics,'metric_pair_expected_log_loss':-math.log(.75),'metric_pair_expected_brier':.0625,'pair_metric_check':bool(np.isclose(metrics['log_loss'],-math.log(.75)) and np.isclose(metrics['brier_score'],.0625) and metrics['roc_auc']==1),'single_class_metrics':single,'single_class_undefined_ok':all(single[k] is None for k in ['roc_auc','average_precision','average_precision_nonrecommended'])})
print('Completed independent aggregate, data contract, split and scorer checks; no model training.',flush=True)
