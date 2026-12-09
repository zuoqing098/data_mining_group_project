import csv
import gzip
import json

from steam_project.audit import known_ucsd_date, steam2021, valve
from steam_project.fetch import start_day


def test_valve_keeps_review_time_separate_and_reports_missing(tmp_path):
    def row(review, user, at_review, lifetime, recommended=True):
        author = {'steamid': user, 'playtime_forever': lifetime}
        if at_review is not None:
            author['playtime_at_review'] = at_review
        return {'recommendationid': review, 'author': author, 'voted_up': recommended,
                'timestamp_created': start_day('2025-10-10'), 'timestamp_updated': start_day('2025-10-11')}

    raw = tmp_path / 'capture.jsonl.gz'
    first = row('1', '10000000000000000', 300, 900, False)
    second = row('2', '10000000000000001', 0, 5)
    with gzip.open(raw, 'wt', encoding='utf-8') as stream:
        for index, entries in enumerate(([first, second, row('3', 'other', None, 100)], [first]), 1):
            stream.write(json.dumps({'app_id': '620', 'start': '2025-10-01', 'end': '2025-10-31',
                                     'page': index, 'reviews': entries}) + '\n')
    out = tmp_path / 'audit'
    valve(raw, out)
    report = json.loads((out / 'audit.json').read_text(encoding='utf-8'))
    with (out / 'reviews.csv').open(encoding='utf-8', newline='') as stream:
        table = list(csv.DictReader(stream))
    assert len(table) == 2
    assert table[0]['user_id'] == '10000000000000000'
    assert table[0]['playtime_minutes'] == '300'
    assert table[0]['snapshot_minutes'] == '900'
    assert table[1]['playtime_minutes'] == '0'
    assert report['counts']['missing_at_review'] == 1
    assert report['counts']['duplicate_review_rows'] == 1
    assert report['time_basis_comparison']['thresholds']['10']['changed_class'] == 1
    assert '10000000000000000' not in (out / 'audit.json').read_text(encoding='utf-8')


def test_ucsd_dates_keep_unknown_year_unresolved():
    assert known_ucsd_date('Posted November 5, 2011.') == '2011-11-05'
    assert known_ucsd_date('Posted November 5.') is None

def test_steam2021_audit_keeps_review_time_separate_and_counts_duplicates(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    columns = ['review_id', 'author.steamid', 'app_id', 'language', 'app_name',
               'timestamp_created', 'timestamp_updated', 'votes_helpful', 'votes_funny', 'comment_count',
               'author.num_games_owned', 'author.num_reviews', 'author.playtime_forever',
               'author.playtime_at_review', 'recommended', 'steam_purchase', 'received_for_free',
               'written_during_early_access']

    def row(review, user, app, at_review, forever, recommended, created=1577836800):
        return {'review_id': review, 'author.steamid': user, 'app_id': app, 'language': 'english',
                'app_name': 'game-%s' % app, 'timestamp_created': created, 'timestamp_updated': created,
                'votes_helpful': 0, 'votes_funny': 0, 'comment_count': 0, 'author.num_games_owned': 3,
                'author.num_reviews': 2, 'author.playtime_forever': forever,
                'author.playtime_at_review': at_review, 'recommended': recommended, 'steam_purchase': True,
                'received_for_free': False, 'written_during_early_access': False}

    rows = [row(1, 10, 100, 600.0, 900.0, True),
            row(2, 10, 100, 0.0, 5.0, False),
            row(3, 11, 200, None, 100.0, True),
            row(1, 10, 100, 600.0, 900.0, True)]
    table = pa.Table.from_pylist(rows, schema=pa.schema([
        ('review_id', pa.int64()), ('author.steamid', pa.int64()), ('app_id', pa.int64()),
        ('language', pa.string()), ('app_name', pa.string()),
        ('timestamp_created', pa.int64()), ('timestamp_updated', pa.int64()),
        ('votes_helpful', pa.int64()), ('votes_funny', pa.int64()), ('comment_count', pa.int64()),
        ('author.num_games_owned', pa.int64()), ('author.num_reviews', pa.int64()),
        ('author.playtime_forever', pa.float64()), ('author.playtime_at_review', pa.float64()),
        ('recommended', pa.bool_()), ('steam_purchase', pa.bool_()),
        ('received_for_free', pa.bool_()), ('written_during_early_access', pa.bool_())]))
    source = tmp_path / 'raw'
    source.mkdir()
    pq.write_table(table, source / '0000.parquet')
    extra = pa.Table.from_pylist([row(4, 10, 100, None, 120.0, False)], schema=table.schema)
    pq.write_table(extra, source / '0001.parquet')

    out = tmp_path / 'out'
    steam2021(source, out)
    report = json.loads((out / 'audit.json').read_text(encoding='utf-8'))
    apps = list(csv.DictReader((out / 'apps.csv').open(encoding='utf-8')))
    bins = list(csv.DictReader((out / 'playtime_bins.csv').open(encoding='utf-8')))

    assert report['scale']['rows'] == 5
    assert report['records'] == {'distinct_review_id': 4, 'duplicate_review_id_rows': 1,
                                 'distinct_users': 2, 'distinct_apps': 2}
    assert report['labels']['recommended_true'] == 3
    assert report['playtime']['valid_rows'] == 3
    assert report['playtime']['invalid_rows'] == 2
    assert report['playtime']['zero_minutes_rows'] == 1
    assert report['playtime']['forever_gt_at_review'] == 3
    assert report['playtime']['field_used_for_analysis'] == 'author.playtime_at_review'
    assert len(apps) == 2 and apps[0]['app_id'] == '100'
    assert (apps[0]['reviews'], apps[0]['valid_playtime_reviews']) == ('4', '3')
    assert float(apps[0]['mean_playtime_hours']) == (600 + 0 + 600) / 3 / 60
    assert (apps[1]['valid_playtime_reviews'], apps[1]['mean_playtime_hours']) == ('0', '')
    assert bins[0]['bin'] == '<1h' and bins[0]['reviews'] == '1'
