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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', choices=['ucsd', 'valve', 'ucsd-v2-prefix'])
    parser.add_argument('--input', required=True, type=Path, help='UCSD v1 directory, Valve capture, or UCSD v2 gzip prefix')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    {'ucsd': ucsd, 'valve': valve, 'ucsd-v2-prefix': ucsd_v2_prefix}[args.source](args.input, args.out)


if __name__ == '__main__':
    main()
