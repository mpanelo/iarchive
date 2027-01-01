"""Reconcile real project report formats using invented identities and bytes only."""

import copy
from collections import Counter
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import reconcile as reconciliation
from reconcile import Blocked, LIMITS, load_input, main, reconcile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/cloud-probe"))
from originals import run_downloads, select_resources
import probe
import test_album as album_fixtures


class Response:
    status_code = 200
    headers = {"Content-Type": "application/octet-stream"}

    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass

    def iter_content(self, **_kwargs):
        yield self.content

    def close(self):
        pass


class VerificationDiagnosticTests(unittest.TestCase):
    def test_failures_hide_private_details(self):
        for code, raw, reason in (
            (1, b'{"error":"SECRET: Access is denied. (os error 5)"}', 'Access denied or read-only storage'),
            (2, b'{"operation":"verify","issues":["Drive identity changed: Primary disk numbers changed, SECRET, Secondary directory path changed"]}',
             'Primary disk numbers changed. Secondary directory path changed'),
            (2, b'{"operation":"verify","issues":["Drive identity changed: Secondary disk numbers now unavailable"]}',
             'Secondary disk numbers now unavailable'),
            (2, b'{"operation":"verify","issues":["source or bound secondary root/volume changed; no media was read"]}',
             'Drive or folder identity changed or unavailable'),
            (2, b'{"operation":"verify","issues":["Artifact publication failed: SECRET"],"file_errors":1}',
             'Verification records could not be published. File read errors: 1'),
            (1, b'SECRET invalid JSON', 'Unclassified verifier failure'),
            (2, b'{"operation":"verify","issues":["SECRET"],"missing_files":"SECRET"}', 'Unclassified verifier failure'),
        ):
            def fail(command, *, stdout, stderr, check):
                (stderr if code == 1 else stdout).write(raw)
                return subprocess.CompletedProcess(command, code)
            with self.subTest(code=code, reason=reason), patch.object(subprocess, 'run', side_effect=fail):
                with self.assertRaises(Blocked) as caught:
                    reconciliation.command_report(['synthetic'], 'Deep verification')
                self.assertEqual(str(caught.exception),
                                 f'Deep verification failed (exit {code}). {reason}. No saved manifest fallback.')


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        network = patch.object(socket, "socket", side_effect=AssertionError("Network forbidden"))
        network.start()
        self.addCleanup(network.stop)
        temporary = tempfile.TemporaryDirectory(prefix="iarchive-reconcile-",
                                                dir=Path(tempfile.gettempdir()).resolve())
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        account = "synthetic-account"
        observation = {"assets": [], "masters": [], "relations": []}
        urls, bodies, expectations = {}, {}, {}
        for suffix, variants in (("live", ("resOriginalRes", "resOriginalVidComplRes", "resJPEGFullRes")),
                                 ("photo", ("resOriginalRes",))):
            asset_id, master_id = f"full-asset-{suffix}", f"full-master-{suffix}"
            asset = {"recordType": "CPLAsset", "recordName": asset_id, "recordChangeTag": "asset-tag",
                     "fields": {"masterRef": {"recordName": master_id}}}
            master = {"recordType": "CPLMaster", "recordName": master_id,
                      "recordChangeTag": "master-tag", "fields": {}}
            for field in variants:
                owner = asset if field == "resJPEGFullRes" else master
                content = f"invented {suffix} {field}".encode()
                owner["fields"][field] = {"size": len(content), "fileChecksum": "OPAQUE_NOT_SHA256",
                                          "download_url_present": True}
                owner["fields"][field.removesuffix("Res") + "FileType"] = (
                    "com.apple.quicktime-movie" if field == "resOriginalVidComplRes" else "public.jpeg")
                url = f"https://cvws.icloud-content.com/{suffix}/{field}?token=SECRET_SIGNED_URL"
                urls[(owner["recordType"], owner["recordName"], field)] = url
                bodies[url] = content
            previews = getattr(self, 'preview_bytes', {})
            if getattr(self, 'include_previews', False) and (suffix == 'live' or (suffix, 'CPLAsset') in previews):
                for owner in (asset, master):
                    content = previews.get((suffix, owner['recordType']),
                                           f"invented {owner['recordType']} thumbnail".encode())
                    owner['fields']['resJPEGThumbRes'] = {'size': len(content), 'fileChecksum': 'OPAQUE_PREVIEW',
                                                         'download_url_present': True}
                    owner['fields']['resJPEGThumbFileType'] = 'public.jpeg'
                    url = f"https://cvws.icloud-content.com/{suffix}/{owner['recordType']}/thumb?token=SECRET_SIGNED_URL"
                    urls[(owner['recordType'], owner['recordName'], 'resJPEGThumbRes')] = url
                    bodies[url] = content
            observation["assets"].append(asset)
            observation["masters"].append(master)
            expectations[asset_id] = list(variants)
            if 'resJPEGThumbRes' in asset['fields']:
                expectations[asset_id].append('resJPEGThumbRes')
        # Exercise the actual capture boundary: account and structured zone must
        # come from probe.main(), not a hand-built approximation of its format.
        raw = []
        for record in (*observation["assets"], *observation["masters"]):
            item = {key: record[key] for key in ("recordName", "recordType", "recordChangeTag")}
            item["fields"] = {key: {"value": copy.deepcopy(value)} for key, value in record["fields"].items()}
            for field in record["fields"]:
                if field.endswith("Res"):
                    item["fields"][field]["value"]["downloadURL"] = urls[
                        (record["recordType"], record["recordName"], field)]
            raw.append(item)
        one_pass = [album_fixtures.count_response(2), {"records": raw}, {"records": []},
                    album_fixtures.count_response(2)]
        service = album_fixtures.AlbumTests().service(
            [{"records": [album_fixtures.album_record()]}] + copy.deepcopy(one_pass) * 2)
        service.data = {"dsInfo": {"dsid": account}}
        service.requires_2fa = service.requires_2sa = False
        service._get_webservice_url = lambda _name: album_fixtures.ROOT
        captured = self.root / "observed"
        captured.mkdir()
        output = io.StringIO()

        class Adapter:
            def send(self, *_args, **_kwargs):
                raise AssertionError("Unexpected transport request")

        modules = {"pyicloud_ipd": SimpleNamespace(PyiCloudService=lambda *_args, **_kwargs: service),
                   "requests.adapters": SimpleNamespace(HTTPAdapter=Adapter)}
        with patch.dict(sys.modules, modules), \
                patch.object(sys, "argv", ["probe.py", "album", "--album", album_fixtures.NAME, "--expected-assets", "2"]), \
                patch("probe.version", return_value=probe.PIN), \
                patch("probe.sys.stdin.isatty", return_value=True), \
                patch("probe.sys.stderr.isatty", return_value=True), \
                patch("builtins.input", return_value="READ ONLY ALBUM"), \
                patch("probe.getpass.getpass", return_value="fake@example.invalid"), \
                patch("probe.new_run", return_value=captured), patch("probe.logging.disable"), \
                patch("probe.discover_zones", return_value=({"private": [{
                    "zone_id": album_fixtures.ZONE, "deleted": False}], "shared": []}, [])), \
                redirect_stdout(output):
            self.assertEqual(probe.main(), 0)
        self.assertNotIn(account, output.getvalue())
        self.observation = json.loads((captured / "resource-report-private.json").read_text())
        self.assertEqual(self.observation["zone_id"], album_fixtures.ZONE)
        self.assertEqual(self.observation["account_id"], account)
        self.observation["expected_fields"] = expectations  # Known disposable-fixture expectations only.
        baseline = json.loads((captured / "album-private.json").read_text())
        plans = select_resources(baseline, baseline, urls, account, 2,
                                 {"resOriginalRes": 2, "resOriginalVidComplRes": 1, "resJPEGFullRes": 1}, 1024)
        if getattr(self, 'include_previews', False):
            # Fixture provenance is owner-qualified. The fixed original-download
            # experiment intentionally cannot select both same-named previews.
            for record in (*observation['assets'], *observation['masters']):
                if 'resJPEGThumbRes' not in record['fields']:
                    continue
                owner = next(asset for asset in observation['assets'] if record['recordName'] in
                             (asset['recordName'], asset['fields']['masterRef']['recordName']))
                template = next(plan['binding'] for plan in plans if plan['binding']['asset_id'] == owner['recordName'])
                resource = record['fields']['resJPEGThumbRes']
                binding = {**template, 'resource_record_type': record['recordType'],
                           'resource_record_id': record['recordName'], 'resource_record_change_tag': record['recordChangeTag'],
                           'resource_field': 'resJPEGThumbRes', 'resource_size': resource['size'],
                           'resource_file_type': 'public.jpeg', 'provider_checksum_opaque': resource['fileChecksum']}
                plans.append({'binding': binding, 'url': urls[(record['recordType'], record['recordName'], 'resJPEGThumbRes')]})
        run_downloads(None, plans, self.root, {}, self.write_json,
                      fetch=lambda _session, url, _offset: Response(bodies[url]))
        self.download = json.loads((self.root / "download-manifest-private.json").read_text())
        exe = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")) / "debug" / (
            "iarchive.exe" if os.name == "nt" else "iarchive")
        self.assertTrue(exe.is_file(), "Run cargo build --locked -p iarchive first.")
        state, first, second = (self.root / name for name in ("state", "first-reports", "second-reports"))
        self.exe, self.state, self.first, self.second = exe, state, first, second
        first.mkdir()
        second.mkdir()

        def run(*args):
            result = subprocess.run([str(exe), "--json", "--state-dir", str(state), *map(str, args)],
                                    capture_output=True, text=True, timeout=30, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        run("import", "--cycle", "synthetic", "--source", self.root / "copy-a")
        report = run("replicate", "--cycle", "synthetic", "--secondary", self.root / "copy-b",
                     "--primary-artifacts", first, "--secondary-artifacts", second, "--allow-unverified-devices")
        self.replica, _ = load_input(Path(report["artifact_bundles"][0]) / "manifest.jsonl", jsonl=True)
        self.initial_report = report

    @staticmethod
    def write_json(path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def compare(self):
        return reconcile(self.observation, self.download, self.replica)

    def codes(self):
        return {item["code"] for item in self.compare()["findings"]}

    def fresh_args(self, acknowledge=True):
        return SimpleNamespace(iarchive=self.exe, state_dir=self.state, primary_artifacts=self.first,
                               secondary_artifacts=self.second, allow_unverified_devices=acknowledge)

    def run_fresh_cli(self):
        paths = [self.root / name for name in ('observations.json', 'downloads.json', 'replica.jsonl')]
        self.write_json(paths[0], self.observation)
        self.write_json(paths[1], self.download)
        paths[2].write_text(''.join(json.dumps(record) + '\n' for record in self.replica), encoding='utf-8')
        args = ['reconcile.py', '--resource-report', str(paths[0]), '--download-manifest', str(paths[1]),
                '--replica-manifest', str(paths[2]), '--verify-local', '--iarchive', str(self.exe),
                '--state-dir', str(self.state), '--primary-artifacts', str(self.first),
                '--secondary-artifacts', str(self.second), '--allow-unverified-devices']
        output = io.StringIO()
        with patch.object(sys, 'argv', args), redirect_stdout(output):
            code = main()
        self.assertNotIn('SECRET_SIGNED_URL', output.getvalue())
        return code, json.loads(output.getvalue()), paths

    def test_fresh_check_reads_both_copies(self):
        media = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                 for folder in ('copy-a', 'copy-b') for p in (self.root / folder).iterdir()}
        for _ in range(2):
            code, result, inputs = self.run_fresh_cli()
            self.assertEqual(code, 0, result)
            self.assertEqual(result['mode'], 'FRESH_LOCAL_CHECK_WITH_RECORDED_CLOUD_EVIDENCE')
            self.assertEqual(result['findings'], [])
            self.assertEqual(result['summary']['matched_resources'], 4)
            self.assertEqual(result['limits']['fresh_local_bytes'], 'VERIFIED FOR MATCHED RESOURCES')
            self.assertEqual(result['limits']['physical_drive_independence'], 'NOT VERIFIED')
            self.assertEqual(result['limits']['cloud_coverage'], 'NOT VERIFIED')
            self.assertFalse(result['limits']['removal_approved'])
            self.assertGreater(result['verification']['run_id'], self.replica[0]['run_id'])
            self.assertEqual(result['input_sha256']['previous_replica_manifest'], hashlib.sha256(inputs[2].read_bytes()).hexdigest())
            for bundle in result['verification']['artifact_bundles']:
                manifest = Path(bundle) / 'manifest.jsonl'
                self.assertEqual(result['input_sha256']['replica_manifest'], hashlib.sha256(manifest.read_bytes()).hexdigest())
        self.assertEqual(media, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in media})
        with self.assertRaisesRegex(Blocked, 'Independent physical drives not verified'):
            reconciliation.fresh_replica(self.fresh_args(acknowledge=False), self.replica)

    def test_fresh_check_rejects_local_drift(self):
        for side in ('copy-a', 'copy-b'):
            root = self.root / side
            path = next(root.iterdir())
            content, stamp = path.read_bytes(), path.stat()
            for case in ('bytes', 'missing', 'extra', 'identity'):
                extra, moved = root / 'unexpected.jpg', self.root / (side + '-old')
                try:
                    if case == 'bytes':
                        path.write_bytes(b'x' * len(content))
                        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                    elif case == 'missing':
                        path.unlink()
                    elif case == 'extra':
                        extra.write_bytes(b'invented extra')
                    else:
                        root.rename(moved)
                        root.mkdir()
                        for source in moved.iterdir():
                            target = root / source.name
                            target.write_bytes(source.read_bytes())
                            os.utime(target, ns=(source.stat().st_atime_ns, source.stat().st_mtime_ns))
                    label = 'Primary' if side == 'copy-a' else 'Secondary'
                    reason = (f'{label} folder identifier changed' if case == 'identity' else
                              'Recorded archive' if side == 'copy-a' else
                              {'bytes': 'Content mismatches', 'missing': 'Missing files', 'extra': 'Extra files'}[case])
                    with self.subTest(side=side, case=case), self.assertRaisesRegex(Blocked, reason):
                        reconciliation.fresh_replica(self.fresh_args(), self.replica)
                    if case == 'bytes':
                        self.assertEqual(path.read_bytes(), b'x' * len(content), 'Verification must not repair media')
                finally:
                    if case == 'identity':
                        for target in root.iterdir():
                            target.unlink()
                        root.rmdir()
                        moved.rename(root)
                    extra.unlink(missing_ok=True)
                    if case in ('bytes', 'missing'):
                        path.write_bytes(content)
                        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))

    def test_verifier_outputs_must_be_fresh(self):
        execute = subprocess.run
        cases = {'state': 'State source scope', 'replay': 'new verification run', 'cycle': 'verification scope',
                 'root': 'verification scope', 'counters': 'verification completion',
                 'topology': 'physical topology', 'bundle': 'fresh artifact directory',
                 'manifest': 'manifest digest'}
        for case, finding in cases.items():
            def mutate(*args, **kwargs):
                result = execute(*args, **kwargs)
                self.assertEqual(result.returncode, 0)
                if 'verify' not in args[0] and case != 'state':
                    return result
                stream = kwargs['stdout']
                stream.seek(0)
                value = json.loads(stream.read())
                if case == 'state':
                    value['source'] = str(self.root / 'copy-b')
                elif case == 'replay':
                    value['run_id'] = self.replica[0]['run_id']
                elif case == 'cycle':
                    value['cycle'] = 'wrong-cycle'
                elif case == 'root':
                    value['secondary_root'] = str(self.root / 'copy-a')
                elif case == 'counters':
                    value['verified_files'] -= 1
                elif case == 'topology':
                    value['independent_physical_drives'] = 'VERIFIED BY OS TOPOLOGY'
                elif case == 'bundle':
                    value['artifact_bundles'][0] = str(self.root / 'copy-a')
                else:
                    (Path(value['artifact_bundles'][0]) / 'manifest.jsonl').write_text('{}\n', encoding='utf-8')
                stream.seek(0)
                stream.write(json.dumps(value).encode())
                stream.truncate()
                return result
            with self.subTest(case=case), patch.object(subprocess, 'run', side_effect=mutate), \
                    self.assertRaisesRegex(Blocked, finding):
                reconciliation.fresh_replica(self.fresh_args(), self.replica)

    def test_inputs_cannot_change_during_verification(self):
        execute = subprocess.run
        for name in ('observations.json', 'downloads.json', 'replica.jsonl'):
            def mutate(*args, **kwargs):
                result = execute(*args, **kwargs)
                if 'verify' in args[0]:
                    (self.root / name).write_text('{}', encoding='utf-8')
                return result
            with self.subTest(input=name), patch.object(subprocess, 'run', side_effect=mutate) as called:
                code, result, _ = self.run_fresh_cli()
                self.assertEqual(code, 1)
                self.assertEqual(called.call_count, 2, 'Preview and verification must precede this mutation')
                self.assertEqual(result['limits'], LIMITS)
                self.assertNotIn('matches', result)

    def test_findings_prevent_local_verification(self):
        self.observation['metadata_passes_match'] = False
        with patch.object(subprocess, 'run') as execute:
            code, result, _ = self.run_fresh_cli()
        self.assertEqual(code, 2)
        execute.assert_not_called()
        self.assertIn('observation_metadata_unstable', {f['code'] for f in result['findings']})
        self.assertFalse(result['verification']['attempted'])
        self.assertEqual(result['limits'], LIMITS)

    def test_only_independent_renumbering_matches(self):
        saved = {'source_identity': {'volume_id': 'a', 'root_id': 'first', 'physical_disks': [1]},
                 'secondary_identity': {'volume_id': 'b', 'root_id': 'second', 'physical_disks': [2]}}
        fresh = copy.deepcopy(saved)
        fresh['source_identity']['physical_disks'] = [2]
        fresh['secondary_identity']['physical_disks'] = [1]
        self.assertTrue(reconciliation.matches_saved_roots(saved, fresh))
        for field, value in [('physical_disks', [2]), ('physical_disks', None), ('physical_disks', []),
                             ('volume_id', 'another'), ('root_id', 'replacement')]:
            changed = copy.deepcopy(fresh)
            changed['secondary_identity'][field] = value
            with self.subTest(field=field, value=value):
                self.assertFalse(reconciliation.matches_saved_roots(saved, changed))

    def test_topology_needs_distinct_physical_disks(self):
        first = {'volume_id': 'volume-a', 'root_id': 'root-a', 'physical_disks': [1]}
        for disks, volume, expected in (([2], 'volume-b', True), ([1, 2], 'volume-b', False),
                                         ([], 'volume-b', False), (None, 'volume-b', False),
                                         ([2], 'volume-a', False), ([False], 'volume-b', False),
                                         ([-1], 'volume-b', False)):
            with self.subTest(disks=disks, volume=volume):
                self.assertEqual(reconciliation.independent(first, {**first, 'volume_id': volume,
                                 'root_id': 'root-b', 'physical_disks': disks}), expected)

    def test_records_match_without_media(self):
        for item in self.download["resources"]:
            item["zone_id"] = dict(reversed(list(item["zone_id"].items())))
        before = copy.deepcopy((self.observation, self.download, self.replica))
        for name in ("copy-a", "copy-b"):
            (self.root / name).rename(self.root / (name + "-offline"))
        result = self.compare()
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["summary"]["matched_resources"], 4)
        self.assertEqual(dict(Counter(item["resource_field"] for item in result["matches"])), {
            "resOriginalRes": 2, "resOriginalVidComplRes": 1, "resJPEGFullRes": 1})
        self.assertEqual({item["asset_id"] for item in result["matches"]}, {"full-asset-live", "full-asset-photo"})
        self.assertEqual(result["limits"], LIMITS)
        self.assertFalse(result["limits"]["removal_approved"])
        self.assertEqual(before, (self.observation, self.download, self.replica))
        for secret in ("SECRET_SIGNED_URL", "OPAQUE_NOT_SHA256", "synthetic_sha256"):
            self.assertNotIn(secret, json.dumps(result))

    def test_probe_account_gap_is_explicit(self):
        self.observation.pop("account_id")
        result = self.compare()
        self.assertIn("observation_account_unbound", {f["code"] for f in result["findings"]})
        self.assertEqual(result["matches"], [])
        self.assertEqual(result["limits"]["cloud_coverage"], "NOT VERIFIED")

    def test_zone_owner_binding_is_explicit(self):
        original = copy.deepcopy(self.download)
        zone = self.observation["zone_id"]
        for changed in ({**zone, "zoneName": "different-zone"},
                        {**zone, "ownerRecordName": "different-owner"},
                        {**zone, "futureIdentity": "different"}):
            self.download = copy.deepcopy(original)
            self.download["resources"][0]["zone_id"] = changed
            with self.subTest(zone=changed):
                self.assertIn("download_metadata_mismatch", self.codes())
                self.assertEqual(self.compare()["summary"]["matched_resources"], 3)
        self.download = original
        zone.pop("ownerRecordName")
        for item in self.download["resources"]:
            item["zone_id"].pop("ownerRecordName")
        result = self.compare()
        self.assertIn("observation_zone_owner_unbound", {f["code"] for f in result["findings"]})
        self.assertEqual(result["matches"], [])

    def test_provenance_requires_exact_metadata(self):
        original = copy.deepcopy(self.download)
        for field, value, code in (
            *((key, "different", "download_metadata_mismatch") for key in (
                "account_id", "database", "zone_id", "album_id", "asset_id", "asset_change_tag",
                "master_id", "master_change_tag", "resource_record_change_tag", "resource_file_type",
                "provider_checksum_opaque")),
            *((key, "different", "resource_not_downloaded") for key in (
                "resource_record_type", "resource_record_id", "resource_field")),
            ("resource_size", 999, "download_metadata_mismatch"),
            ("resource_size", True, "download_metadata_mismatch"),
        ):
            with self.subTest(field=field):
                self.download = copy.deepcopy(original)
                self.download["resources"][0][field] = value
                result = self.compare()
                self.assertIn(code, {f["code"] for f in result["findings"]})
                self.assertLess(result["summary"]["matched_resources"], 4)
        self.download = copy.deepcopy(original)
        self.download["resources"][0].update(copy_a="copy-a/renamed.jpg", copy_b="copy-b/renamed.jpg")
        self.assertIn("download_not_in_replica", self.codes(), "equal hashes cannot infer a new path")

    def test_recorded_bytes_require_complete_copies(self):
        original = copy.deepcopy(self.download)
        for field, value, code in (
            ("download_complete", False, "resource_download_incomplete"),
            ("copy_verified", False, "resource_download_incomplete"),
            ("downloaded_bytes", 1, "resource_download_incomplete"),
            *((key, "a" * 64, "recorded_replica_bytes_mismatch") for key in (
                "response_sha256", "copy_a_sha256", "copy_b_sha256")),
        ):
            with self.subTest(field=field):
                self.download = copy.deepcopy(original)
                self.download["resources"][0][field] = value
                self.assertIn(code, self.codes())
        self.download = original
        self.download["complete"] = False
        self.assertIn("download_manifest_incomplete", self.codes())
        self.download["complete"] = True
        original_file = copy.deepcopy(self.replica[1])
        for key, value in (("source_sha256", "c" * 64), ("byte_count", 1),
                           ("local_replica", "NOT VERIFIED"), ("role", "unknown")):
            with self.subTest(replica_field=key):
                self.replica[1] = {**original_file, key: value}
                self.assertIn("recorded_replica_bytes_mismatch", self.codes())
        self.replica[1] = original_file
        self.replica[1]["secondary_sha256"] = "b" * 64
        # An opaque provider value cannot substitute for any downloaded/local SHA-256.
        self.download["resources"][0]["provider_checksum_opaque"] = "b" * 64
        key = self.download["resources"][0]["resource_field"]
        owner = self.download["resources"][0]["resource_record_id"]
        next(r for r in self.observation["resources"] if r["record_id"] == owner and r["resource_field"] == key)[
            "provider_checksum_opaque"] = "b" * 64
        self.assertIn("recorded_replica_bytes_mismatch", self.codes())

    def test_missing_variants_and_extras_remain_findings(self):
        motion = next(i for i, r in enumerate(self.observation["resources"])
                      if r["resource_field"] == "resOriginalVidComplRes")
        self.observation["resources"].pop(motion)
        for asset in self.observation["assets"]:
            asset["resource_indices"] = [i - (i > motion) for i in asset["resource_indices"] if i != motion]
        codes = self.codes()
        self.assertTrue({"missing_expected_resource", "unmapped_download", "unmapped_replica_file"} <= codes)
        original = next(r for r in self.observation["resources"] if r["resource_field"] == "resOriginalRes")
        original["resource_field"] = "resFutureRes"
        original["role"] = "unknown"
        self.assertIn("unsupported_resource_metadata", self.codes())
        self.assertIn("missing_original_resource", self.codes())

    def test_observed_ownership_must_agree(self):
        original = copy.deepcopy(self.observation)
        changes = (
            (lambda v: v["resources"][0].update(asset_ids=["full-asset-live", "full-asset-photo"]),
             "ambiguous_resource_owner"),
            (lambda v: v["resources"][0].update(record_id="different-owner"), "resource_owner_mismatch"),
            (lambda v: v["assets"][0].update(resource_indices=[]), "resource_membership_mismatch"),
            (lambda v: v.update(metadata_passes_match=False), "observation_metadata_unstable"),
        )
        for change, code in changes:
            with self.subTest(code=code):
                self.observation = copy.deepcopy(original)
                change(self.observation)
                self.assertIn(code, self.codes())
                self.assertLess(self.compare()["summary"]["matched_resources"], 4)

    def test_ambiguous_mappings_never_merge(self):
        original = copy.deepcopy(self.download)
        self.download["resources"][1]["copy_a"] = self.download["resources"][0]["copy_a"]
        self.download["resources"][1]["copy_b"] = self.download["resources"][0]["copy_b"]
        result = self.compare()
        self.assertIn("ambiguous_download_binding", {f["code"] for f in result["findings"]})
        self.assertLessEqual(result["summary"]["matched_resources"], 2)
        self.download = original
        duplicate = copy.deepcopy(self.replica[1])
        duplicate["relative_path"] = duplicate["relative_path"].upper()
        self.replica.append(duplicate)
        self.assertIn("ambiguous_portable_path", self.codes())
        self.replica.pop()
        resource = copy.deepcopy(self.observation["resources"][0])
        index = len(self.observation["resources"])
        self.observation["resources"].append(resource)
        next(a for a in self.observation["assets"] if a["asset_id"] == resource["asset_ids"][0])[
            "resource_indices"].append(index)
        self.assertIn("ambiguous_resource_identity", self.codes())

    def test_preview_owners_remain_distinct(self):
        fixture = ReconcileTests()
        fixture.include_previews = True
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        for field in ('resJPEGLargeRes', 'resJPEGMedRes', 'resJPEGThumbRes', 'resVidMedRes', 'resVidSmallRes',
                      'resOriginalRes', 'resOriginalAltRes', 'resOriginalVidComplRes', 'resJPEGFullRes', 'resVidFullRes', 'resSidecarRes'):
            observation, downloads = copy.deepcopy((fixture.observation, fixture.download))
            for resource in observation['resources']:
                if resource['resource_field'] == 'resJPEGThumbRes':
                    resource['resource_field'] = field
            for resource in downloads['resources']:
                if resource['resource_field'] == 'resJPEGThumbRes':
                    resource['resource_field'] = field
            observation['expected_fields']['full-asset-live'].remove('resJPEGThumbRes')
            if field not in observation['expected_fields']['full-asset-live']:
                observation['expected_fields']['full-asset-live'].append(field)
            result = reconcile(observation, downloads, fixture.replica)
            with self.subTest(field=field):
                if field in ('resOriginalRes', 'resOriginalAltRes', 'resOriginalVidComplRes', 'resJPEGFullRes', 'resVidFullRes', 'resSidecarRes'):
                    self.assertIn('ambiguous_resource_identity', {item['code'] for item in result['findings']})
                    self.assertLess(result['summary']['matched_resources'], 6)
                    continue
                self.assertEqual(result['findings'], [])
                self.assertEqual(result['summary']['matched_resources'], 6)
                previews = [item for item in result['matches'] if item['resource_field'] == field]
                self.assertEqual({(item['resource_record_type'], item['resource_record_id']) for item in previews},
                                 {('CPLAsset', 'full-asset-live'), ('CPLMaster', 'full-master-live')})
                self.assertEqual(len({item['relative_path'] for item in previews}), 2)
                self.assertEqual(len({item['recorded_sha256'] for item in previews}), 2)
        duplicate = copy.deepcopy(next(item for item in fixture.observation['resources']
                                       if item['resource_field'] == 'resJPEGThumbRes'))
        index = len(fixture.observation['resources'])
        fixture.observation['resources'].append(duplicate)
        next(asset for asset in fixture.observation['assets'] if asset['asset_id'] == duplicate['asset_ids'][0])['resource_indices'].append(index)
        self.assertIn('ambiguous_resource_identity', fixture.codes())

    def test_cli_reports_bind_input_bytes(self):
        files = [self.root / name for name in ("observations.json", "downloads.json", "replica.jsonl")]
        self.write_json(files[0], self.observation)
        self.write_json(files[1], self.download)
        files[2].write_text("".join(json.dumps(record) + "\n" for record in self.replica), encoding="utf-8")
        args = ["reconcile.py", "--resource-report", str(files[0]), "--download-manifest", str(files[1]),
                "--replica-manifest", str(files[2])]
        for expected in (0, 2, 1):
            if expected == 2:
                self.observation["metadata_passes_match"] = False
                self.write_json(files[0], self.observation)
            if expected == 1:
                files[0].write_text('{"SECRET_SIGNED_URL":', encoding="utf-8")
            output = io.StringIO()
            with patch.object(sys, "argv", args), redirect_stdout(output):
                self.assertEqual(main(), expected)
            report = json.loads(output.getvalue())
            self.assertNotIn("SECRET_SIGNED_URL", output.getvalue())
            self.assertEqual(report["limits"], LIMITS)
            if expected == 0:
                self.assertEqual(report["input_sha256"], dict(zip(
                    ("resource_report", "download_manifest", "replica_manifest"),
                    (hashlib.sha256(path.read_bytes()).hexdigest() for path in files), strict=True)))

    def test_unsafe_or_malformed_inputs_are_refused(self):
        path = self.root / "invalid.json"
        for content in ('{"schema":1,"schema":1}', '{"value":NaN}', '{"schema":'):
            path.write_text(content, encoding="utf-8")
            with self.subTest(content=content), self.assertRaises((Blocked, ValueError)):
                load_input(path)
        path.write_text("{}\n\n", encoding="utf-8")
        with self.assertRaisesRegex(Blocked, "interrupted JSONL"):
            load_input(path, jsonl=True)
        with patch("reconcile.MAX_INPUT_BYTES", 1), self.assertRaisesRegex(Blocked, "bounded research"):
            load_input(path)
        for invalid in ("../escape", "copy-a/../escape", "C:/escape", "copy-a\\file", "copy-a//file"):
            changed = copy.deepcopy(self.download)
            changed["resources"][0]["copy_a"] = invalid
            with self.subTest(path=invalid), self.assertRaises(Blocked):
                reconcile(self.observation, changed, self.replica)
        for primary, secondary in (("copy-a", "copy-a"), ("COPY-A", "copy-a"), ("copy-a", "copy-a/nested")):
            with self.subTest(prefixes=(primary, secondary)), self.assertRaisesRegex(Blocked, "nonoverlapping"):
                reconcile(self.observation, self.download, self.replica, primary, secondary)
        for change in ({"record_type": "archive_summary"}, {"schema_version": True},
                       {"snapshot_type": "local_inventory_only"}):
            replica = copy.deepcopy(self.replica)
            replica[0].update(change)
            with self.subTest(header=change), self.assertRaisesRegex(Blocked, "deep replica manifest"):
                reconcile(self.observation, self.download, replica)
        observation = copy.deepcopy(self.observation)
        observation["zone_id"] = "PrimarySync"
        with self.assertRaisesRegex(Blocked, "JSON object"):
            reconcile(observation, self.download, self.replica)
        target, link = self.root / "evidence", self.root / "linked"
        target.mkdir()
        (target / "input.json").write_text("{}", encoding="utf-8")
        if os.name == "nt":
            subprocess.run(["cmd", "/C", "mklink", "/J", str(link), str(target)],
                           check=True, capture_output=True)
        else:
            link.symlink_to(target, target_is_directory=True)
        try:
            with self.assertRaisesRegex(Blocked, "link or reparse"):
                load_input(link / "input.json")
        finally:
            if os.name == "nt":
                link.rmdir()
            else:
                link.unlink()


if __name__ == "__main__":
    unittest.main()
