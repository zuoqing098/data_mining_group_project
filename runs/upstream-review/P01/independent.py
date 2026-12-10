import csv, json, math, sys, hashlib
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'checkpoint'))
from steam_project.audit import steam2021

def rows(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))

base = root / 'checkpoint/docs/data/steam2021'
apps = rows(base / 'apps.csv')
report = json.loads((base / 'audit.json').read_text(encoding='utf-8'))
checks = []
def check(name, actual, expected):
    ok = math.isclose(actual, expected, rel_tol=1e-12) if isinstance(actual, float) else actual == expected
    checks.append(dict(name=name, status='PASS' if ok else 'FAIL', actual=actual, expected=expected))

check('app_count', len(apps), 315)
for field, expected in [('reviews',21747371),('recommended',19022610),('valid_playtime_reviews',21721689)]:
    check('published_sum_'+field, sum(int(r[field]) for r in apps), expected)
check('all_app_mean_arithmetic', all(math.isclose(float(r['mean_playtime_hours']), float(r['playtime_sum'])/int(r['valid_playtime_reviews'])/60, rel_tol=1e-12) for r in apps), True)
check('all_app_recommend_rate_arithmetic', all(math.isclose(float(r['recommend_rate']),int(r['recommended'])/int(r['reviews']), rel_tol=1e-12) for r in apps), True)
check('bin_total',sum(int(r['reviews']) for r in rows(base/'playtime_bins.csv')),21721689)
check('year_total',sum(int(r['reviews']) for r in rows(base/'years.csv')),21747371)
check('language_total',sum(int(r['reviews']) for r in rows(base/'languages.csv')),21747371)
check('manifest_bytes',sum(int(r['bytes']) for r in rows(base/'files.csv')),4578317191)

def row(i, app, minutes):
    return {'review_id':i,'author.steamid':100+i,'app_id':app,'language':'english','app_name':str(app),'timestamp_created':1577836800,'timestamp_updated':1577836800,'votes_helpful':0,'votes_funny':0,'comment_count':0,'author.num_games_owned':1,'author.num_reviews':1,'author.playtime_forever':600.0,'author.playtime_at_review':minutes,'recommended':True,'steam_purchase':True,'received_for_free':False,'written_during_early_access':False}
source = root/'synthetic'
source.mkdir(exist_ok=True)
values=[0.,60.,None,-1.,float('inf'),float('-inf')]
pq.write_table(pa.Table.from_pylist([row(i,1,v) for i,v in enumerate(values)]),source/'0000.parquet')
pq.write_table(pa.Table.from_pylist([row(6,1,180.),row(7,2,None)],schema=pq.read_schema(source/'0000.parquet')),source/'0001.parquet')
steam2021(source,root/'synthetic-output')
actual=json.loads((root/'synthetic-output/audit.json').read_text())
check('synthetic_valid_rows',actual['playtime']['valid_rows'],3)
check('synthetic_invalid_rows',actual['playtime']['invalid_rows'],5)
check('synthetic_negative_or_missing_no_double_count',actual['playtime']['negative_or_missing_rows'],5)
out=rows(root/'synthetic-output/apps.csv')
check('synthetic_cross_shard_mean',float(out[0]['mean_playtime_hours']),240/3/60)
check('synthetic_no_valid_mean_blank',out[1]['mean_playtime_hours'],'')

raw=root/'0016.parquet'
if raw.exists():
    manifest=next(r for r in rows(base/'files.csv') if r['file']=='0016.parquet')
    check('actual_shard_bytes',raw.stat().st_size,int(manifest['bytes']))
    digest=hashlib.sha256(raw.read_bytes()).hexdigest()
    check('actual_shard_sha256',digest,manifest['sha256'])
    if digest==manifest['sha256']:
        table=pq.read_table(raw)
        check('actual_shard_rows',table.num_rows,int(manifest['rows']))
        (root/'actual-schema.txt').write_text(str(table.schema),encoding='utf-8')
        # The auditor globs only *.parquet in this directory; synthetic shards are nested.
        steam2021(root,root/'actual-output')
        observed=rows(root/'actual-output/apps.csv')
        counts={}
        for r in table.select(['app_id','recommended','author.playtime_at_review']).to_pylist():
            v=r['author.playtime_at_review']; a=counts.setdefault(str(r['app_id']),[0,0,0,0.])
            a[0]+=1; a[1]+=int(r['recommended'])
            if v is not None and math.isfinite(v) and v>=0: a[2]+=1; a[3]+=v
        check('actual_shard_independent_app_counts',all([int(r['reviews']),int(r['recommended']),int(r['valid_playtime_reviews']),float(r['playtime_sum'])]==counts[r['app_id']] for r in observed),True)
        check('actual_shard_independent_means',all(math.isclose(float(r['mean_playtime_hours']),counts[r['app_id']][3]/counts[r['app_id']][2]/60,rel_tol=1e-12) if counts[r['app_id']][2] else r['mean_playtime_hours']=='' for r in observed),True)
(root/'independent-results.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(checks,ensure_ascii=False,indent=2))
sys.exit(1 if any(c['status']=='FAIL' for c in checks) else 0)
