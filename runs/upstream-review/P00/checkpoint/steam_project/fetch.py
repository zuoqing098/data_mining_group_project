"""Fetch a bounded, auditable set of Steam review pages into local storage."""
import argparse
import gzip
import json
import time
from datetime import date, datetime, time as midnight, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

API = 'https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/'


def start_day(value):
    return int(datetime.combine(date.fromisoformat(value), midnight.min, timezone.utc).timestamp())


def fetch(config, destination, proxy):
    if destination.exists():
        raise FileExistsError(f'Choose a fresh snapshot path: {destination}')
    pages = config['pages_per_cell']
    size = config['rows_per_page']
    if type(pages) is not int or pages < 1 or type(size) is not int or not 1 <= size <= 100:
        raise ValueError('pages_per_cell must be positive and rows_per_page must be within 1–100')
    destination.parent.mkdir(parents=True, exist_ok=True)
    opener = build_opener(ProxyHandler({'https': proxy}) if proxy else ProxyHandler())
    cells = []
    capture = datetime.now(timezone.utc).isoformat()
    partial = destination.with_name(destination.name + '.part')
    with gzip.open(partial, 'xt', encoding='utf-8', newline='\n') as stream:
        for app, title in config['apps'].items():
            for first, last in config['windows']:
                start = start_day(first)
                end = start_day((date.fromisoformat(last) + timedelta(days=1)).isoformat()) - 1
                if end < start:
                    raise ValueError(f'Invalid dates: {first}, {last}')
                params = {'appid': int(app), 'filter': 1, 'languages': ['all'], 'review_type': 0,
                          'purchase_type': 1, 'num_per_page': size, 'cursor': '*',
                          'date_range_start': start, 'date_range_end': end,
                          'filter_offtopic_activity': config['filter_offtopic_activity']}
                for page in range(1, pages + 1):
                    url = API + '?' + urlencode({'input_json': json.dumps(params, separators=(',', ':'))})
                    try:
                        with opener.open(Request(url, headers={'User-Agent': 'Steam-playtime-course-study/1.0'}), timeout=20) as response:
                            result = json.load(response)['response']
                    except HTTPError as error:
                        if error.code == 429:
                            raise RuntimeError(f'Valve rate limit reached. Retry later with a fresh path. Partial capture: {partial}') from error
                        raise
                    rows = result.get('reviews', [])
                    if not isinstance(rows, list):
                        raise ValueError(f'Unexpected review response for {app}')
                    metadata = {'app_id': app, 'title': title, 'start': first, 'end': last,
                                'page': page, 'rows': len(rows), 'total_matching': result.get('total_matching'),
                                'fetched_utc': datetime.now(timezone.utc).isoformat()}
                    stream.write(json.dumps({**metadata, 'reviews': rows}, ensure_ascii=False) + '\n')
                    cells.append(metadata)
                    print(f'{app} {first} page {page}: {len(rows)}', flush=True)
                    cursor = result.get('cursor')
                    time.sleep(0.75)
                    if not rows or not cursor or cursor == params['cursor']:
                        break
                    params['cursor'] = cursor
    partial.replace(destination)
    manifest = {'api': API, 'capture_started_utc': capture, 'config': config, 'pages': cells,
                'complete_for_configured_requests': True}
    destination.with_name(destination.name + '.manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=Path('configs/pilot.json'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--proxy', help='Optional HTTPS proxy URL, e.g. http://127.0.0.1:7890')
    args = parser.parse_args()
    fetch(json.loads(args.config.read_text(encoding='utf-8-sig')), args.output, args.proxy)


if __name__ == '__main__':
    main()
