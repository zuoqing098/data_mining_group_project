import csv
import gzip
import json

from steam_project.audit import known_ucsd_date, valve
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
