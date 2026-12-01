"""케이스별 사용자 승인 정책의 결과 계약 (stdlib unittest)."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest

SOURCE = Path(__file__).with_name('qa_case.py')
spec = importlib.util.spec_from_file_location('qa_case', SOURCE)
qa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qa)
ANSWER = '격리 코덱스 검증자 대체해서 사용해 다만 3명에서 2명으로 줄여줘'


def approved():
    c = qa._ok_new_case()
    c['verify_policy'] = dict(minimum=2, allow_codex=True, from_round=1,
                              approval=ANSWER, approved_at=qa.now(), rounds_done=0)
    c['evidence'] = [e for e in c['evidence'] if e['kind'] != 'verifier']
    for r in (1, 2):
        c['verify']['history'][r - 1]['verifiers'] = 2
        c['evidence'] += [dict(kind='verifier', at='x', note='격리 검증', round=r,
                              verifier_id=v, core='yes') for v in ('codex-isolated-A', 'codex-isolated-B')]
    for e in qa.ev(c, 'report'):
        e['verify_policy'] = copy.deepcopy(c['verify_policy'])
    return c


def errors(c):
    return qa.validate(dict(schema_version=qa.SCHEMA_VERSION, cases=[c]))


class PolicyContract(unittest.TestCase):
    def cli(self, c, *args):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'ledger.json'
            path.write_text(json.dumps(dict(schema_version=qa.SCHEMA_VERSION, cases=[c])))
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    qa.main(['--file', str(path), *args])
                rc = 0
            except SystemExit as exc:
                rc = exc.code
            return rc, json.loads(path.read_text())['cases'][0], out.getvalue()

    def test_two_codex_yes_pass(self):
        self.assertEqual([], errors(approved()))

    def test_cli_policy_preserves_completed_rounds(self):
        c = qa._ok_new_case()
        qa._touch(c, 'B5', 'wip'); qa._touch(c, 'B6', 'unknown')
        before = copy.deepcopy(c['verify'])
        rc, saved, out = self.cli(c, 'verify-policy', c['id'], '--minimum', '2', '--allow-codex',
                                 '--from-round', '3', '--approval', ANSWER)
        self.assertEqual(0, rc, out)
        self.assertEqual(before, saved['verify'])
        p = saved['verify_policy']
        self.assertEqual((2, True, 3, ANSWER, 2),
                         (p['minimum'], p['allow_codex'], p['from_round'], p['approval'], p['rounds_done']))
        self.assertTrue(qa._is_ts(p['approved_at']))
        self.assertEqual(3, len(qa.panel_votes(saved, 2)))

    def test_completed_b5_only_future_round_can_receive_policy(self):
        c = qa._ok_new_case(); qa._touch(c, 'B6', 'unknown')
        rc, saved, out = self.cli(c, 'verify-policy', c['id'], '--minimum', '2', '--allow-codex',
                                 '--from-round', '3', '--approval', ANSWER)
        self.assertEqual(0, rc, out)
        self.assertEqual(c['verify'], saved['verify'])
        self.assertEqual([], errors(saved))
        self.assertEqual(3, len(qa.panel_votes(saved, 2)))

    def test_no_retroactive_cli(self):
        c = qa._ok_new_case()
        for rnd in ('0', '1', '2', '4'):
            rc, saved, _ = self.cli(c, 'verify-policy', c['id'], '--minimum', '2', '--allow-codex',
                                     '--from-round', rnd, '--approval', ANSWER)
            self.assertNotEqual(0, rc)
            self.assertNotIn('verify_policy', saved)

    def test_default_and_round_scope(self):
        c = approved()
        c['verify_policy'].update(from_round=2, rounds_done=1)
        self.assertEqual([], qa.panel_votes(c, 1))
        self.assertEqual(2, len(qa.panel_votes(c, 2)))
        self.assertTrue(qa.b5_verifier_problems(c))
        c.pop('verify_policy')
        self.assertEqual([], qa.panel_votes(c, 2))
        self.assertTrue(errors(c))

    def test_missing_or_invalid_votes_rejected(self):
        for change in ('one', 'none', 'identity', 'blank', 'no', 'unsure'):
            with self.subTest(change=change):
                c = approved()
                votes = qa.ev(c, 'verifier')
                if change in ('one', 'none'):
                    remove = votes[-1:] if change == 'one' else votes
                    c['evidence'] = [e for e in c['evidence'] if e not in remove]
                elif change in ('identity', 'blank'):
                    votes[-1]['verifier_id'] = None if change == 'identity' else '  '
                else:
                    votes[-1]['core'] = change
                self.assertTrue(errors(c))

    def test_invalid_policy_rejected_before_b5(self):
        for key, val in [('minimum', 0), ('minimum', True), ('minimum', 4), ('minimum', '2'),
                         ('allow_codex', 1), ('allow_codex', 'true'), ('from_round', 0),
                         ('from_round', True), ('from_round', '1'), ('approval', ''),
                         ('approval', '  '), ('approved_at', 'x'), ('rounds_done', True),
                         ('rounds_done', 1)]:
            with self.subTest(key=key, val=val):
                c = approved(); qa._touch(c, 'B5', 'wip'); qa._touch(c, 'B6', 'unknown')
                c['verify_policy'][key] = val
                self.assertTrue(errors(c))
        for val in (None, [], {}, 'approval'):
            c = approved(); c['verify_policy'] = val
            self.assertTrue(errors(c))

    def test_set_verify_and_pass(self):
        c = approved(); qa._touch(c, 'B5', 'wip'); qa._touch(c, 'B6', 'unknown')
        c['verify'].update(rounds=1, rounds_b5=1, clean_streak=1)
        c['verify']['history'] = c['verify']['history'][:1]
        rc, saved, out = self.cli(c, 'set-verify', c['id'], '--round', '2', '--mode', 'code_capture', '--high', '0')
        self.assertEqual(0, rc, out)
        rc, _, out = self.cli(saved, 'set-phase', c['id'], 'B5', 'pass')
        self.assertEqual(0, rc, out)
        for key in ('verify_policy',):
            c.pop(key)
        self.assertNotEqual(0, self.cli(c, 'set-verify', c['id'], '--round', '2', '--mode', 'code_capture', '--high', '0')[0])

    def test_cli_invalid_approval_and_policy_overwrite(self):
        c = qa._ok_new_case(); qa._touch(c, 'B5', 'wip'); qa._touch(c, 'B6', 'unknown')
        for minimum, answer in (('0', ANSWER), ('4', ANSWER), ('true', ANSWER), ('2', '  ')):
            rc, saved, _ = self.cli(c, 'verify-policy', c['id'], '--minimum', minimum,
                                     '--from-round', '3', '--approval', answer)
            self.assertNotEqual(0, rc)
            self.assertNotIn('verify_policy', saved)
        c = approved(); qa._touch(c, 'B5', 'wip'); qa._touch(c, 'B6', 'unknown')
        rc, saved, _ = self.cli(c, 'verify-policy', c['id'], '--minimum', '1',
                                 '--from-round', '3', '--approval', '새 승인')
        self.assertNotEqual(0, rc)
        self.assertEqual(c['verify_policy'], saved['verify_policy'])

    def test_set_verify_requires_real_votes_and_pass_requires_yes(self):
        for defect in ('one', 'none', 'identity', 'no', 'unsure'):
            c = approved(); qa._touch(c, 'B5', 'wip'); qa._touch(c, 'B6', 'unknown')
            votes = [e for e in qa.ev(c, 'verifier') if e['round'] == 2]
            if defect in ('one', 'none'):
                remove = votes[-1:] if defect == 'one' else votes
                c['evidence'] = [e for e in c['evidence'] if e not in remove]
            elif defect == 'identity':
                votes[-1].pop('verifier_id')
            else:
                votes[-1]['core'] = defect
            with self.subTest(defect=defect):
                self.assertNotEqual(0, self.cli(c, 'set-phase', c['id'], 'B5', 'pass')[0])
                if defect in ('one', 'none', 'identity'):
                    c['verify'].update(rounds=1, rounds_b5=1, clean_streak=1)
                    c['verify']['history'] = c['verify']['history'][:1]
                    self.assertNotEqual(0, self.cli(c, 'set-verify', c['id'], '--round', '2',
                                                 '--mode', 'code_capture', '--high', '0')[0])

    def test_report_registration_captures_policy(self):
        c = approved(); qa._touch(c, 'B6', 'unknown')
        with tempfile.NamedTemporaryFile(mode='w') as report:
            report.write('검증자 승인 정책: ' + json.dumps(c['verify_policy'], ensure_ascii=False)); report.flush()
            rc, saved, out = self.cli(c, 'add-evidence', c['id'], '--kind', 'report', '--path', report.name)
        self.assertEqual(0, rc, out)
        self.assertEqual(c['verify_policy'], qa.ev(saved, 'report')[-1]['verify_policy'])

    def test_policy_does_not_waive_device_or_minimum_rounds(self):
        for defect in ('device', 'rounds', 'high_device'):
            c = approved()
            if defect == 'device':
                for h in c['verify']['history']: h['mode'] = 'code_capture'
            elif defect == 'rounds':
                c['verify']['history'] = c['verify']['history'][1:]
            else:
                c['verify']['history'][0].update(high=1, found_by={'verifier': 1})
            self.assertTrue(errors(c))

    def test_report_snapshot_required(self):
        c = approved()
        qa.ev(c, 'report')[0].pop('verify_policy')
        self.assertTrue(errors(c))

    def test_human_close_keeps_policy_and_unanimity(self):
        c = approved(); qa._touch(c, 'B5', 'wip'); qa._touch(c, 'B6', 'unknown')
        c['verify'].update(rounds=3, rounds_b5=3, clean_streak=0)
        c['verify']['history'].append(qa._hist(3, verifiers=2))
        c['evidence'] += [dict(e, round=3) for e in qa.ev(c, 'verifier') if e['round'] == 2]
        rc, saved, out = self.cli(c, 'verify-close', c['id'], '--who', '사용자 종료 승인',
                                 '--why', '세 라운드 검증을 마쳤고 상한에서 종료하기로 결정했다')
        self.assertEqual(0, rc, out)
        self.assertEqual(c['verify_policy'], saved['verify_policy'])
        rc, _, out = self.cli(saved, 'set-phase', c['id'], 'B5', 'pass')
        self.assertEqual(0, rc, out)
        qa.ev(c, 'verifier')[-1]['core'] = 'unsure'
        self.assertNotEqual(0, self.cli(c, 'verify-close', c['id'], '--who', '종료',
                                     '--why', '세 라운드 검증을 마쳤고 상한에서 종료하기로 결정했다')[0])

    def test_stricter_policy_than_default(self):
        """기본 정족수가 2명이 된 뒤(2026-10-18)에도 승인으로 케이스 하나를 3명으로 올릴 수 있다."""
        c = approved()
        c['verify_policy'].update(minimum=3, allow_codex=False)
        for e in qa.ev(c, 'report'):
            e['verify_policy'] = copy.deepcopy(c['verify_policy'])
        c['evidence'] = [e for e in c['evidence'] if e['kind'] != 'verifier']
        for r in (1, 2):
            c['evidence'] += [dict(kind='verifier', at='x', note='격리 검증', round=r,
                                   verifier_id=v, core='yes') for v in ('A', 'B')]
        self.assertTrue(any('증거가 2명이다(≥3' in e for e in errors(c)), errors(c))
        for r in (1, 2):
            c['verify']['history'][r - 1]['verifiers'] = 3
            c['evidence'].append(dict(kind='verifier', at='x', note='격리 검증', round=r,
                                      verifier_id='C', core='yes'))
        self.assertEqual([], errors(c))


def mutation_audit():
    """임시 사본만 변이한다. normal tests 는 구현 텍스트를 검사하지 않는다."""
    source = SOURCE.read_text()
    start = source.index('def panel_votes(')
    end = source.index('\ndef last_round_split', start)
    refactor = source[:start] + """def _eligible_panel_vote(e, rnd, allow_codex):
    identity = e.get("verifier_id")
    return (e.get("round") == rnd and isinstance(identity, str) and bool(identity.strip())
            and (allow_codex or not is_codex_vote(e)))


def panel_votes(c, rnd):
    _, allow_codex = verifier_policy(c, rnd)
    return list(filter(lambda e: _eligible_panel_vote(e, rnd, allow_codex), ev(c, "verifier")))

""" + source[end:]
    def replace_once(text, old, new):
        assert text.count(old) == 1, (old, text.count(old))
        return text.replace(old, new, 1)
    variants = [
        ('normal', source, True),
        ('equivalent-helper-filter', refactor, True),
        ('original-defect-ignore-policy', replace_once(source, 'return p["minimum"], p["allow_codex"]',
                                                      'return REQUIRED_VERIFIERS, False'), False),
        ('refactored-defect-exclude-codex', replace_once(refactor,
             'and (allow_codex or not is_codex_vote(e)))', 'and not is_codex_vote(e))'), False),
        ('refactored-defect-ignore-round-scope', replace_once(refactor,
             'rnd >= p["from_round"]', 'True'), False),
        ('refactored-defect-no-unanimity', replace_once(refactor,
             'if votes and not all(e.get("core") == "yes" for e in votes):', 'if False:'), False),
        ('refactored-defect-skip-policy-validation', replace_once(refactor,
             'verification_override_errors(c) + verification_policy_errors(c)', 'verification_override_errors(c)'), False),
        ('delete-policy-fixture', source, False),
        ('delete-votes-fixture', source, False),
    ]
    test_source = Path(__file__).read_text()
    for name, variant, green in variants:
        tests = test_source
        if name == 'delete-policy-fixture':
            tests = replace_once(tests, '    return c\n', '    c.pop("verify_policy")\n    return c\n')
        elif name == 'delete-votes-fixture':
            tests = replace_once(tests, '    return c\n',
                                 '    c["evidence"] = [e for e in c["evidence"] if e["kind"] != "verifier"]\n    return c\n')
        with tempfile.TemporaryDirectory() as td:
            Path(td, 'qa_case.py').write_text(variant)
            target = Path(td, 'test_qa_verifier_policy.py'); target.write_text(tests)
            result = subprocess.run([sys.executable, str(target)], capture_output=True, text=True)
            observed = result.returncode == 0
            print(f'{name}: {"GREEN" if observed else "RED"} (exit {result.returncode})')
            if observed != green or (not green and 'FAILED (failures=' not in result.stderr):
                print(result.stdout + result.stderr)
                raise SystemExit('mutation audit expectation failed: ' + name)
    print('mutation audit PASS: 2 GREEN controls, 7 RED defects/deletions')


if __name__ == '__main__':
    if sys.argv[1:] == ['--mutation-audit']:
        mutation_audit()
    else:
        unittest.main()
