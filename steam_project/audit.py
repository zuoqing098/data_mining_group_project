"""Audit source coverage and generate a local review table without mixing playtime definitions."""
import argparse
import ast
import csv
import gzip
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

COLUMNS = ['game_id', 'user_id', 'review_id', 'recommended', 'playtime_minutes', 'playtime_basis',
           'created_at', 'updated_at', 'language', 'steam_purchase', 'game_title',
           'snapshot_minutes', 'received_for_free', 'written_during_early_access', 'refunded']


def objects(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8-sig') as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                yield ast.literal_eval(line)


def identifier(value):
    return str(value) if type(value) in {int, str} and str(value).strip() else None


def minutes(value):
    return value if type(value) in {int, float} and math.isfinite(value) and value >= 0 else None


def vote(value):
    return int(value) if type(value) is bool else None


def iso_timestamp(value):
    try:
        seconds = int(value)
        return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat() if seconds > 0 else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def known_ucsd_date(text):
    if not isinstance(text, str) or not re.search(r'\b\d{4}\b', text):
        return None
    value = re.sub(r'^(Posted|Last edited)\s+', '', text).rstrip('.')
    try:
        return datetime.strptime(value, '%B %d, %Y').date().isoformat()
    except ValueError:
        return None


def save(output, report, rows):
    output.mkdir(parents=True, exist_ok=True)
    (output / 'audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    with (output / 'reviews.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, COLUMNS, restval='')
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows):
    grouped = defaultdict(Counter)
    for row in rows:
        group = grouped[row['game_id']]
        group['rows'] += 1
        group['recommended'] += row['recommended']
        group['nonrecommended'] += 1 - row['recommended']
        group['zero_minutes'] += row['playtime_minutes'] == 0
        group['long_nonrecommended_at_10h'] += row['playtime_minutes'] >= 600 and row['recommended'] == 0
        if row.get('created_at') and row.get('updated_at'):
            group['timestamp_changed'] += row['created_at'] != row['updated_at']
    dates = sorted(row['created_at'] for row in rows if row.get('created_at'))
    hours = sorted(row['playtime_minutes'] / 60 for row in rows)
    def quantile(q):
        index = (len(hours) - 1) * q
        lower, upper = math.floor(index), math.ceil(index)
        return hours[lower] + (hours[upper] - hours[lower]) * (index - lower)

    return {'rows': len(rows), 'games': len(grouped), 'distinct_users': len({x['user_id'] for x in rows}),
            'date_range_known': [dates[0], dates[-1]] if dates else [],
            'date_missing': len(rows) - len(dates),
            'hour_quantiles': {str(q): quantile(q) for q in (0, .25, .5, .75, .9, .99, 1)} if hours else {},
            'per_game': dict(sorted(grouped.items()))}


def valve(capture, output):
    counters = Counter()
    fields = Counter()
    author_fields = Counter()
    pages = []
    pairs = defaultdict(list)
    by_id = defaultdict(list)
    for page in objects(capture):
        game = identifier(page.get('app_id'))
        entries = page['reviews']
        cell = {k: page.get(k) for k in ('app_id', 'title', 'start', 'end', 'page', 'rows', 'total_matching', 'fetched_utc')}
        cell['out_of_window'] = 0
        for raw in entries:
            counters['raw_rows'] += 1
            fields.update(raw.keys())
            author = raw.get('author') or {}
            author_fields.update(author.keys())
            user = identifier(author.get('steamid'))
            review = identifier(raw.get('recommendationid'))
            recommended = vote(raw.get('voted_up'))
            at_review = minutes(author.get('playtime_at_review'))
            lifetime = minutes(author.get('playtime_forever'))
            created = iso_timestamp(raw.get('timestamp_created'))
            updated = iso_timestamp(raw.get('timestamp_updated'))
            counters['missing_at_review'] += at_review is None
            counters['missing_snapshot_minutes'] += lifetime is None
            counters['missing_recommendation'] += recommended is None
            counters['missing_keys'] += not (user and review and game)
            counters['missing_created'] += created is None
            counters['missing_updated'] += updated is None
            counters['edited_observed'] += bool(created and updated and updated > created)
            counters['updated_before_created'] += bool(created and updated and updated < created)
            counters['lifetime_gt_at_review'] += at_review is not None and lifetime is not None and lifetime > at_review
            counters['lifetime_lt_at_review'] += at_review is not None and lifetime is not None and lifetime < at_review
            counters['lifetime_eq_at_review'] += at_review is not None and lifetime is not None and lifetime == at_review
            outside = bool(created and not page['start'] <= created[:10] <= page['end'])
            cell['out_of_window'] += outside
            if not (user and review and game and created) or outside or recommended is None or at_review is None:
                counters['ineligible_rows'] += 1
                continue
            by_id[review].append(dict(game_id=game, user_id=user, review_id=review,
                                      recommended=recommended, playtime_minutes=at_review,
                                      playtime_basis='at_review', created_at=created, updated_at=updated,
                                      language=raw.get('language'), steam_purchase=vote(raw.get('steam_purchase')),
                                      game_title=page.get('title'), snapshot_minutes=lifetime,
                                      received_for_free=vote(raw.get('received_for_free')),
                                      written_during_early_access=vote(raw.get('written_during_early_access')),
                                      refunded=vote(raw.get('refunded'))))
        pages.append(cell)
    for versions in by_id.values():
        fields_of_interest = ('game_id', 'user_id', 'recommended', 'playtime_minutes', 'created_at')
        counters['duplicate_review_rows'] += len(versions) - 1
        if len({tuple(row[k] for k in fields_of_interest) for row in versions}) > 1:
            counters['conflicting_review_ids'] += 1
            continue
        row = max(versions, key=lambda x: x['updated_at'] or '')
        pairs[row['user_id'], row['game_id']].append(row)
    rows = []
    for candidates in pairs.values():
        if len(candidates) > 1:
            counters['pairs_with_multiple_distinct_reviews'] += 1
            counters['rows_excluded_for_multiple_reviews'] += len(candidates)
        else:
            rows.append(candidates[0])
    matching_both = [r for r in rows if r['snapshot_minutes'] is not None]
    time_comparison = {'both_available': len(matching_both), 'thresholds': {}}
    for hours in (2, 5, 10, 20, 50, 100):
        limit = hours * 60
        time_comparison['thresholds'][str(hours)] = {
            'changed_class': sum((x['playtime_minutes'] >= limit) != (x['snapshot_minutes'] >= limit) for x in matching_both),
            'at_review_long_nonrecommended': sum(x['recommended'] == 0 and x['playtime_minutes'] >= limit for x in matching_both),
            'snapshot_long_nonrecommended': sum(x['recommended'] == 0 and x['snapshot_minutes'] >= limit for x in matching_both),
        }
    report = {'source': 'valve_app_reviews', 'playtime_basis': 'at_review', 'counts': dict(counters),
              'record_field_presence': dict(fields), 'author_field_presence': dict(author_fields),
              'pages': pages, 'analysis_table': summarize(rows), 'time_basis_comparison': time_comparison}
    save(output, report, rows)


def ucsd(directory, output):
    counts = Counter()
    fields = defaultdict(Counter)
    grouped_reviews = defaultdict(list)
    for author in objects(directory / 'australian_user_reviews.json.gz'):
        counts['raw_review_user_rows'] += 1
        user = identifier(author.get('user_id'))
        for review in author.get('reviews', []):
            counts['raw_reviews'] += 1
            fields['review'].update(review.keys())
            game = identifier(review.get('item_id'))
            label = vote(review.get('recommend'))
            created = known_ucsd_date(review.get('posted'))
            counts['review_dates_unknown'] += created is None
            counts['recommendation_missing'] += label is None
            if user and game and label is not None:
                grouped_reviews[user, game].append((label, created, known_ucsd_date(review.get('last_edited'))))
            else:
                counts['invalid_review_key_or_label'] += 1

    match = {}
    inconsistent = set()
    matched_review_users = {user for user, _ in grouped_reviews}
    item_games = set()
    item_users = set()
    for author in objects(directory / 'australian_users_items.json.gz'):
        counts['raw_item_user_rows'] += 1
        user = identifier(author.get('user_id'))
        if user:
            item_users.add(user)
        for item in author.get('items', []):
            counts['raw_user_items'] += 1
            fields['item'].update(item.keys())
            game = identifier(item.get('item_id'))
            if game:
                item_games.add(game)
            value = minutes(item.get('playtime_forever'))
            counts['item_playtime_invalid'] += value is None
            if user not in matched_review_users or (user, game) not in grouped_reviews:
                continue
            key = (user, game)
            if key in match and match[key][0] != value:
                inconsistent.add(key)
            if key not in match or match[key][0] is None:
                match[key] = (value, item.get('item_name'))

    for bundle in objects(directory / 'bundle_data.json.gz'):
        counts['bundles'] += 1
        counts['bundle_item_rows'] += len(bundle.get('items', []))
        fields['bundle'].update(bundle.keys())
    for game in objects(directory / 'steam_games.json.gz'):
        counts['v2_game_metadata_rows'] += 1
        fields['v2_game_metadata'].update(game.keys())

    counts['review_users_unique'] = len(matched_review_users)
    counts['item_users_unique'] = len(item_users)
    counts['item_games_unique'] = len(item_games)
    counts['review_users_in_items'] = len(matched_review_users & item_users)
    counts['candidate_review_pairs'] = len(grouped_reviews)
    counts['matched_pairs_before_filters'] = len(match)
    counts['matched_item_pairs_with_inconsistent_playtime'] = len(inconsistent)
    counts['matched_negative_rows_before_filters'] = sum(1 for key in match for value in grouped_reviews[key] if value[0] == 0)
    counts['matched_positive_rows_before_filters'] = sum(1 for key in match for value in grouped_reviews[key] if value[0] == 1)
    counts['eligible_negative_rows_before_join'] = sum(1 for values in grouped_reviews.values() for value in values if value[0] == 0)
    counts['eligible_positive_rows_before_join'] = sum(1 for values in grouped_reviews.values() for value in values if value[0] == 1)
    rows = []
    for (user, game), reviews in sorted(grouped_reviews.items()):
        unique = set(reviews)
        counts['review_duplicates_same_fields'] += len(reviews) - len(unique)
        if len(unique) != 1:
            counts['multiple_or_conflicting_review_pairs'] += 1
            continue
        playtime, title = match.get((user, game), (None, None))
        if (user, game) in inconsistent or playtime is None:
            continue
        label, created, updated = next(iter(unique))
        rows.append(dict(game_id=game, user_id=user, review_id=f'ucsd-v1:{len(rows) + 1}',
                         recommended=label, playtime_minutes=playtime,
                         playtime_basis='snapshot', created_at=created, updated_at=updated, game_title=title))
    report = {'source': 'ucsd_v1_join_and_related_files', 'playtime_basis': 'snapshot', 'counts': dict(counts),
              'fields': {k: dict(v) for k, v in fields.items()}, 'analysis_table': summarize(rows)}
    save(output, report, rows)


def ucsd_v2_prefix(path, output):
    counts = Counter()
    fields = Counter()
    apps = set()
    dates = []
    eof_note = 'complete_file'
    with gzip.open(path, 'rt', encoding='utf-8') as stream:
        while True:
            try:
                line = stream.readline()
            except EOFError:
                eof_note = 'truncated_compressed_prefix'
                break
            if not line or not line.endswith('\n'):
                break
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                row = ast.literal_eval(line)
            counts['readable_rows'] += 1
            fields.update(row.keys())
            if identifier(row.get('product_id')):
                apps.add(str(row['product_id']))
            counts['hours_invalid_or_missing'] += minutes(row.get('hours')) is None
            if row.get('date'):
                dates.append(str(row['date']))
    report = {'source': 'ucsd_v2_review_schema_probe', 'scope': eof_note,
              'compressed_bytes': path.stat().st_size, 'counts': dict(counts),
              'fields': dict(fields), 'games_observed': len(apps),
              'dates_as_stored': [min(dates), max(dates)] if dates else []}
    output.mkdir(parents=True, exist_ok=True)
    (output / 'audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


STEAM2021_SOURCE = {
    'dataset': 'Steam Reviews Dataset 2021 (najzeko, Kaggle) via HuggingFace mirror',
    'page': 'https://www.kaggle.com/datasets/najzeko/steam-reviews-2021',
    'mirror': 'https://huggingface.co/datasets/GianLucaSpagnolo/Steam_Reviews_Dataset_2021',
    'parquet_url': 'https://huggingface.co/datasets/GianLucaSpagnolo/Steam_Reviews_Dataset_2021/resolve/refs%2Fconvert%2Fparquet/default/train',
    'license': 'not stated on the mirror page; confirm before redistribution',
    'original_archive_bytes': 7771724101,
    'original_archive_note': 'zip size reported by the mirror API for Steam_Reviews_Dataset_2021.zip',
}

PLAYTIME_EDGES_HOURS = [0, 1, 2, 5, 10, 20, 50, 100, 500, 1000, 5000, math.inf]


def sha256_file(path, chunk=1 << 22):
    import hashlib
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(chunk), b''):
            digest.update(block)
    return digest.hexdigest()


def steam2021(directory, output):
    """Stream every parquet shard: source scale, coverage, label and time semantics."""
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq

    directory = Path(directory)
    shards = sorted(directory.glob('*.parquet'))
    if not shards:
        raise SystemExit('no parquet shards under %s' % directory)

    numeric = ['timestamp_created', 'timestamp_updated', 'votes_helpful', 'votes_funny',
               'comment_count', 'author.num_games_owned', 'author.num_reviews',
               'author.playtime_forever', 'author.playtime_at_review']
    flags = ['recommended', 'steam_purchase', 'received_for_free', 'written_during_early_access']
    columns = ['review_id', 'author.steamid', 'app_id', 'language', 'app_name'] + numeric + flags

    totals = Counter()
    nulls = Counter()
    languages = Counter()
    year_counts = {}
    files = []
    app_frames = []
    id_chunks, user_chunks, playtime_chunks, rec_chunks = [], [], [], []
    created_min = created_max = updated_min = updated_max = None

    for shard in shards:
        frame = pq.read_table(shard, columns=columns).to_pandas()
        files.append({'file': shard.name, 'bytes': shard.stat().st_size,
                      'rows': int(len(frame)), 'sha256': sha256_file(shard)})
        totals['rows'] += len(frame)
        for column in columns:
            nulls[column] += int(frame[column].isna().sum())
        for flag in flags:
            totals[flag + '_true'] += int(frame[flag].fillna(False).sum())
        languages.update(frame['language'].fillna('missing').value_counts().to_dict())
        created = pd.to_numeric(frame['timestamp_created'], errors='coerce')
        updated = pd.to_numeric(frame['timestamp_updated'], errors='coerce')
        if created.notna().any():
            created_min = int(created.min()) if created_min is None else min(created_min, int(created.min()))
            created_max = int(created.max()) if created_max is None else max(created_max, int(created.max()))
        if updated.notna().any():
            updated_min = int(updated.min()) if updated_min is None else min(updated_min, int(updated.min()))
            updated_max = int(updated.max()) if updated_max is None else max(updated_max, int(updated.max()))
        year = pd.to_datetime(created, unit='s', errors='coerce', utc=True).dt.year
        year_stats = (pd.DataFrame({'year': year, 'rec': frame['recommended'].fillna(False).astype(int)})
                      .groupby('year', dropna=True)['rec'].agg(['size', 'sum']))
        for year_value, stat in year_stats.iterrows():
            previous = year_counts.get(year_value, (0, 0))
            year_counts[year_value] = (int(previous[0]) + int(stat['size']), int(previous[1]) + int(stat['sum']))
        forever = pd.to_numeric(frame['author.playtime_forever'], errors='coerce')
        at_review = pd.to_numeric(frame['author.playtime_at_review'], errors='coerce')
        totals['forever_gt_at_review'] += int((forever > at_review).sum())
        totals['forever_eq_at_review'] += int((forever == at_review).sum())
        totals['forever_lt_at_review'] += int((forever < at_review).sum())
        totals['timestamp_changed'] += int((frame['timestamp_created'] != frame['timestamp_updated']).sum())
        id_chunks.append(frame['review_id'].to_numpy())
        user_chunks.append(frame['author.steamid'].to_numpy())
        playtime_chunks.append(at_review.to_numpy())
        rec_chunks.append(frame['recommended'].fillna(False).to_numpy().astype(bool))
        frame['valid_minutes'] = at_review.where(np.isfinite(at_review) & (at_review >= 0))
        app_frames.append(frame.groupby('app_id').agg(
            app_name=('app_name', 'first'),
            reviews=('review_id', 'size'),
            recommended=('recommended', 'sum'),
            zero_playtime=('author.playtime_at_review', lambda s: int((s.fillna(-1) == 0).sum())),
            playtime_sum=('valid_minutes', 'sum'),
            valid_playtime_reviews=('valid_minutes', 'count'),
        ).reset_index())

    apps = pd.concat(app_frames).groupby('app_id').agg(
        app_name=('app_name', 'first'),
        reviews=('reviews', 'sum'),
        recommended=('recommended', 'sum'),
        zero_playtime=('zero_playtime', 'sum'),
        playtime_sum=('playtime_sum', 'sum'),
        valid_playtime_reviews=('valid_playtime_reviews', 'sum'),
    ).reset_index()
    apps['nonrecommended'] = apps['reviews'] - apps['recommended']
    apps['recommend_rate'] = apps['recommended'] / apps['reviews']
    apps['review_share'] = apps['reviews'] / apps['reviews'].sum()
    denominator = apps['valid_playtime_reviews']
    apps['mean_playtime_hours'] = apps['playtime_sum'] / denominator.where(denominator > 0) / 60.0
    apps = apps.sort_values('reviews', ascending=False)

    review_ids = np.concatenate(id_chunks)
    users = np.concatenate(user_chunks)
    playtime = np.concatenate(playtime_chunks)
    recommended = np.concatenate(rec_chunks)
    unique_ids, id_counts = np.unique(review_ids, return_counts=True)
    valid_hours = playtime[np.isfinite(playtime) & (playtime >= 0)] / 60.0
    edges = PLAYTIME_EDGES_HOURS
    if len(valid_hours):
        index = np.digitize(valid_hours, edges[1:-1])
        bin_counts = np.bincount(index, minlength=len(edges) - 1)
        rec_mask = recommended[np.isfinite(playtime) & (playtime >= 0)]
        bin_rec = np.bincount(index, weights=rec_mask.astype(float), minlength=len(edges) - 1)
    else:
        bin_counts = np.zeros(len(edges) - 1, dtype=int)
        bin_rec = np.zeros(len(edges) - 1)

    def label(low, high):
        return ('<1h' if high == 1 else ('>=5,000h' if high == math.inf else '%g-%gh' % (low, high)))

    bins = [{'bin': label(low, high), 'low_hours': low, 'high_hours': (None if high == math.inf else high),
             'reviews': int(bin_counts[i]), 'recommended': int(bin_rec[i]),
             'recommend_rate': (float(bin_rec[i]) / bin_counts[i] if bin_counts[i] else None)}
            for i, (low, high) in enumerate(zip(edges[:-1], edges[1:]))]

    quantiles = {}
    if len(valid_hours):
        for q in (0, .25, .5, .75, .9, .99, 1):
            quantiles[str(q)] = float(np.quantile(valid_hours, q))

    years = [{'year': int(year), 'reviews': int(year_counts[year][0]),
              'recommended': int(year_counts[year][1]),
              'recommend_rate': (float(year_counts[year][1]) / year_counts[year][0] if year_counts[year][0] else None)}
             for year in sorted(k for k in year_counts if pd.notna(k))]

    total_bytes = sum(f['bytes'] for f in files)
    report = {
        'source': STEAM2021_SOURCE,
        'retrieved_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'scope': 'all downloaded parquet shards of the mirror conversion',
        'files': files,
        'scale': {
            'shards': len(files),
            'parquet_bytes': total_bytes,
            'parquet_mb': round(total_bytes / 1e6, 1),
            'parquet_mib': round(total_bytes / 2 ** 20, 1),
            'rows': int(totals['rows']),
            'original_zip_bytes': STEAM2021_SOURCE['original_archive_bytes'],
            'course_threshold_note': 'final.pdf states >99M; unit (MB, MiB, or million rows) is not defined, so no unit is assumed here',
        },
        'records': {
            'distinct_review_id': int(len(unique_ids)),
            'duplicate_review_id_rows': int(len(review_ids) - len(unique_ids)),
            'distinct_users': int(len(np.unique(users))),
            'distinct_apps': int(len(apps)),
        },
        'labels': {
            'recommended_true': int(totals['recommended_true']),
            'recommended_false': int(totals['rows'] - totals['recommended_true']),
            'recommend_rate': float(totals['recommended_true']) / totals['rows'] if totals['rows'] else None,
        },
        'playtime': {
            'field_used_for_analysis': 'author.playtime_at_review',
            'unit': 'minutes (as stored); converted to hours in analysis',
            'valid_rows': int(len(valid_hours)),
            'invalid_rows': int(len(playtime) - len(valid_hours)),
            'zero_minutes_rows': int((playtime == 0).sum()),
            'negative_or_missing_rows': int((~np.isfinite(playtime)).sum() + (playtime < 0).sum()),
            'hour_quantiles': quantiles,
            'forever_gt_at_review': int(totals['forever_gt_at_review']),
            'forever_eq_at_review': int(totals['forever_eq_at_review']),
            'forever_lt_at_review': int(totals['forever_lt_at_review']),
        },
        'time': {
            'created_utc': [iso_timestamp(created_min), iso_timestamp(created_max)],
            'updated_utc': [iso_timestamp(updated_min), iso_timestamp(updated_max)],
            'timestamp_changed_rows': int(totals['timestamp_changed']),
            'note': 'created is the review post time; updated changes when a review is edited. Both are UTC seconds.',
        },
        'flags': {flag + '_true': int(totals[flag + '_true']) for flag in flags},
        'nulls': {column: int(count) for column, count in sorted(nulls.items())},
        'research_notes': [
            'author.playtime_at_review is recorded at review time; author.playtime_forever is the snapshot value and must not be used as the event-time variable.',
            'recommended is the binary Steam vote, not a rating scale and not text sentiment.',
            'the mirror conversion supplies the same columns as the original CSV; the original archive is 7,771,724,101 bytes.',
            'coverage is limited to reviews the mirror contains; deleted or filtered reviews are not observable.',
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / 'audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    apps.to_csv(output / 'apps.csv', index=False, encoding='utf-8')
    pd.DataFrame(bins).to_csv(output / 'playtime_bins.csv', index=False, encoding='utf-8')
    pd.DataFrame(years).to_csv(output / 'years.csv', index=False, encoding='utf-8')
    pd.DataFrame(files).to_csv(output / 'files.csv', index=False, encoding='utf-8')
    pd.DataFrame([{'language': k, 'reviews': v} for k, v in languages.most_common()]).to_csv(
        output / 'languages.csv', index=False, encoding='utf-8')
    print(json.dumps({'rows': report['scale']['rows'], 'apps': report['records']['distinct_apps'],
                      'recommend_rate': report['labels']['recommend_rate'],
                      'parquet_mb': report['scale']['parquet_mb']}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', choices=['ucsd', 'valve', 'ucsd-v2-prefix', 'steam2021'])
    parser.add_argument('--input', required=True, type=Path, help='UCSD v1 directory, Valve capture, or UCSD v2 gzip prefix')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    {'ucsd': ucsd, 'valve': valve, 'ucsd-v2-prefix': ucsd_v2_prefix, 'steam2021': steam2021}[args.source](args.input, args.out)


if __name__ == '__main__':
    main()
