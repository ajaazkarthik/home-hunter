#!/usr/bin/env python3
"""Run every test that works without private data:  python3 run_tests.py
The code is copied to a temporary folder first, with a temporary home folder and schedules read-only,
so a test can never change real data, reports or scheduled jobs. A sample buyer policy stands in for the private one.
Files that cannot pass without the private data are named in NEEDS_PRIVATE_DATA and reported, not hidden.

With the private data:  python3 run_tests.py --data ~/Projects/NSW_First_Home_Hunter   (works on a copy of data/ too)"""
import os, re, shutil, site, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SKIP = shutil.ignore_patterns('.git', 'data', 'reports', 'evidence', 'backups', 'review_data', '.venv*', '__pycache__', '*.sqlite*')
NEEDS_PRIVATE_DATA = {
    'preview_site/test_ai_rank.py',
    'preview_site/test_control_centre.py',
    'preview_site/test_criteria.py',
    'preview_site/test_discovery_scope.py',
    'preview_site/test_daily_changes.py',
    'preview_site/test_mine.py',
    'preview_site/test_review2_p1.py',
    'preview_site/test_sold_view.py',
    'preview_site/test_listing_map.py',
    'preview_site/test_presentation.py',
    'preview_site/test_suburb_map.py',
    'preview_site/test_suburb_movements.py',
    'preview_site/test_website.py',
    'test_home_review_agent.py',
    'test_property_query.py',
    'tests/test_additional_sources.py',
    'tests/test_broader_discovery.py',
    'tests/test_clearance.py',
    'tests/test_discovery.py',
    'tests/test_free_provider_review.py',
    'tests/test_housing_review.py',
    'tests/test_market_context.py',
    'tests/test_policy.py',
    'tests/test_price_history.py',
    'tests/test_property_feed.py',
    'tests/test_rea_master_screening.py',
    'tests/test_refresh_persistence.py',
    'tests/test_search_index_discovery.py',
    'tests/test_source_assessment.py',
    'tests/test_value_rank_gate.py',
    'tests/test_valuer_sales.py',
}


def main():
    passed, private, failed, count = [], [], [], 0
    full = Path(sys.argv[2]).expanduser() if sys.argv[1:2] == ['--data'] else None
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / 'code'; home = Path(tmp) / 'home'; home.mkdir()
        shutil.copytree(HERE, copy, ignore=SKIP)
        if full:
            # cp -c makes an instant copy-on-write clone on macOS.
            for d in ('data', 'evidence'):
                if (full / d).is_dir(): subprocess.run(['cp', '-cR', str(full / d), str(copy / d)], check=True)
            (copy / 'reports').mkdir(exist_ok=True)
            for f in [*(full / 'reports').glob('*.csv'), *(full / 'reports').glob('*current*')]:
                if f.is_file(): shutil.copy(f, copy / 'reports')
            # The schedule pages read these three files. Schedules stay read-only.
            jobs = home / 'Library/LaunchAgents'; jobs.mkdir(parents=True)
            for f in (Path.home() / 'Library/LaunchAgents').glob('com.priya.nsw-*.plist'):
                (jobs / f.name).write_text(f.read_text().replace(str(full), str(copy)))
            for f in [*full.glob('*.md'), *full.glob('*baseline*.json')]:
                if not (copy / f.name).exists(): shutil.copy(f, copy)
            for f in (full / 'local_buyer_site').glob('*.json'):
                if not (copy / 'preview_site' / f.name).exists(): shutil.copy(f, copy / 'preview_site')
        else: shutil.copytree(HERE / 'tests/policy', copy / 'data')
        env = {'PATH': os.environ['PATH'], 'HOME': str(home), 'PYTHONPATH': str(copy), 'PYTHONDONTWRITEBYTECODE': '1',
               'HOME_HUNTER_ROOT': str(copy), 'HOME_HUNTER_READ_ONLY': '1', 'PYTHONUSERBASE': site.getuserbase()}
        for f in sorted([*copy.glob('test_*.py'), *copy.glob('tests/test_*.py'), *copy.glob('preview_site/test_*.py')]):
            name = str(f.relative_to(copy))
            if name in NEEDS_PRIVATE_DATA and not full: private.append(name); continue
            try: r = subprocess.run([sys.executable, '-m', 'unittest', f.stem], cwd=f.parent, env=env, capture_output=True, text=True, timeout=90)
            except subprocess.TimeoutExpired: failed.append((name, 'took longer than 90 seconds')); continue
            n = re.search(r'Ran (\d+) test', r.stderr)
            if r.returncode == 0 and n and int(n[1]): passed.append(name); count += int(n[1])
            else: failed.append((name, r.stderr.strip()[-900:] or 'no tests ran'))
    for name, why in failed: print('FAILED', name, '\n', why, '\n')
    print(f'{count} tests passed in {len(passed)} files. {len(failed)} files failed.')
    if private: print(f'{len(private)} test files need the private data and were not run: ' + ', '.join(private))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
