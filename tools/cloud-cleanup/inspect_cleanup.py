"""Summarize local cleanup evidence without account or media access."""

import argparse
from pathlib import Path
import re
import sys

from supervised import (CLOUD_MODE, ERRORS, Blocked, digest, evidence, postcheck_message,
                        safe_path, same_copies, verified_run)


def recoveries(outputs, plan_hash):
    names = set()
    for output in outputs:
        try:
            parent = safe_path(output / 'recovery')
        except FileNotFoundError:
            continue
        names.update(p.name for p in parent.iterdir() if re.fullmatch('[a-f0-9]{32}', p.name))
    verified, unavailable = [], 0
    for name in sorted(names):
        try:
            folders = tuple(safe_path(output / 'recovery' / name) for output in outputs)
            value = evidence.object_value(evidence.load_input(folders[0] / 'observations.json')[0])
            same_copies(folders, 'observations.json', value)
            same_copies(folders, 'complete.json', {'plan_sha256': plan_hash, 'observations_sha256': digest(value)})
            if (value['plan_sha256'] != plan_hash or value['outputs'] != list(map(str, folders))
                    or value['retry_allowed'] is not False or value['outcomes_changed'] is not False
                    or not isinstance(value.get('at'), str)):
                raise Blocked('Invalid recovery')
            verified.append(value)
        except ERRORS:
            # Omit unverified facts without hiding other, complete observations.
            unavailable += 1
    return verified, unavailable


def target_lines(observation, ids):
    targets = observation['targets']
    if len(targets) != len(ids) or {t['id'] for t in targets} != ids:
        raise Blocked('Invalid targets')
    lines = []
    for number, item in enumerate(sorted(targets, key=lambda t: t['id']), 1):
        flag = item['deletion_flag']
        deleted = 'set' if type(flag) is int and flag == 1 else 'not confirmed'
        parts = [f'Target {number} deletion flag {deleted}']
        for key, label in [('resources_match', 'resources'), ('asset_tag_matches', 'asset tag'),
                           ('master_tag_matches', 'master tag')]:
            if type(item[key]) is not bool:
                raise Blocked('Invalid match flag')
            parts.append(label + (' matched' if item[key] else ' differed'))
        lines.append(', '.join(parts))
    return lines


def report(path):
    try:
        summary, outputs, result, records = verified_run(path)
    except ERRORS:
        result = None
    if result is None:
        from cloud_workflow import recovery_input
        plan, outputs, draft = recovery_input(path)
        ids, plan_hash, records = set(draft.data()['selected']), plan.sha256, {}
        lines = ['Original outcome: UNRESOLVED; INSPECT MANUALLY',
                 'Removal requests: UNKNOWN; attempted intent recorded.',
                 'Outcome records are incomplete or inconsistent.']
    else:
        if result['mode'] != CLOUD_MODE:
            raise Blocked('No verified cloud result')
        ids, plan_hash = set(result['outcomes']), result['plan_sha256']
        lines = [f"Original outcome: {summary['state']}", f"Removal requests: {result['request_count']}"]
    if 'replies' in records:
        replies = records['replies']
        if len(replies) != len(ids) or {r['id'] for r in replies} != ids:
            raise Blocked('Invalid replies')
        for number, reply in enumerate(sorted(replies, key=lambda r: r['id']), 1):
            status = reply['status']
            if status not in ('accepted', 'rejected', 'unknown'):
                raise Blocked('Invalid status')
            lines.append(f'Target {number} recorded reply: {status}')
    else:
        lines.append('No verified reply saved.')
    stages = {'Request outcome unavailable': 'request',
              'Reply identities or outcomes uncertain': 'reply validation',
              'Exact postcondition not established': 'post-check (specific cause not recorded)',
              'Some request outcomes remain unresolved': 'unresolved reply'}
    if result is not None and not result['complete']:
        reason = postcheck_message(result['finding'])
        stage = stages.get(result['finding'], 'rejected reply' if summary['rejected'] else 'unknown')
        lines.append('Stopped at: ' + ('post-check - ' + reason if reason else stage))
    if 'postcheck' in records:
        post = records['postcheck']
        lines.append('Original post-check' if post.get('complete', True) is True else 'Original post-check incomplete')
        if 'targets' in post:
            lines.extend(target_lines(post, ids))
        else:
            lines.append('Target observations unavailable.')
        lines.append('Remaining album matched.' if post['remaining_album_matched'] is True else 'Album match unconfirmed.')
    else:
        lines.append('No verified original post-check saved.')
    observations, unavailable = recoveries(outputs, plan_hash)
    observations.sort(key=lambda item: item['at'])
    for number, observation in enumerate(observations, 1):
        lines.append(f'Later recovery {number} (album membership not checked)')
        lines.extend(target_lines(observation, ids))
    if not observations:
        lines.append('No recovery observations found.')
    if unavailable:
        lines.append(f'{unavailable} recovery record' + ('s' if unavailable != 1 else '') + ' could not be verified.')
    lines.append('Original outcomes unchanged. Never retry this draft.')
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path)
    args = parser.parse_args()
    try:
        path = args.run
        if path is None:
            answer = input('Cleanup directory printed after the attempt (Enter cancels): ').strip()
            if not answer:
                return 0
            if answer[0] in ("'", '"') and answer[-1] == answer[0]:
                answer = answer[1:-1]
            path = Path(answer)
        if '..' in path.parts:
            raise Blocked('Invalid directory')
        print(*report(path), sep='\n')
        return 0
    except (EOFError, KeyboardInterrupt):
        return 0
    except PermissionError:
        print('Access denied. Use the same account and elevation as the cleanup.', file=sys.stderr)
    except (*ERRORS, AttributeError):
        print('Cannot verify all three record copies. Check both drives and the cleanup directory. Do not retry cleanup.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
