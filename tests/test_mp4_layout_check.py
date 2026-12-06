import contextlib
import io
import json
from pathlib import Path
import random
import struct
import tempfile
import unittest

from mp4_layout_check import analyze, format_text, input_problem, main, CODES
from tests.samplegen import SAMPLES, base_mp4, write_samples
from tests.cases import C
from tests.expected_cases import EXPECTED

ROOT = Path(__file__).resolve().parent.parent
# Binary samples are generated at test time so the repository stores only text.
_SAMPLE_TMP = None
SAMPLE_DIR = None


def setUpModule():
    global _SAMPLE_TMP, SAMPLE_DIR
    _SAMPLE_TMP = tempfile.TemporaryDirectory()
    SAMPLE_DIR = Path(_SAMPLE_TMP.name)
    write_samples(str(SAMPLE_DIR))


def tearDownModule():
    _SAMPLE_TMP.cleanup()


def cli(args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


class Tests(unittest.TestCase):
    def test_samples_match_builder(self):
        self.assertEqual(len(SAMPLES), 8)
        for name, build in SAMPLES.items():
            self.assertEqual((SAMPLE_DIR / name).read_bytes(), build())

    def test_input_too_short(self):
        self.assertEqual(input_problem(b'hello'), 'too short to be a box file')

    def test_input_not_box(self):
        self.assertEqual(input_problem(b'hello world, this is text'), 'first 8 bytes are not a box header')

    def test_input_too_large(self):
        self.assertEqual(input_problem(base_mp4(), limit=100), 'file is larger than 64 MiB')

    def test_input_bad_ext_first(self):
        self.assertEqual(input_problem(struct.pack('>I', 1) + b'ftyp' + struct.pack('>Q', 8) + bytes(8)), 'first 8 bytes are not a box header')

    def test_input_first_size_too_big(self):
        self.assertEqual(input_problem(struct.pack('>I', 999) + b'ftyp' + bytes(8)), 'first 8 bytes are not a box header')

    def test_input_first_size0_ok(self):
        self.assertIsNone(input_problem(struct.pack('>I', 0) + b'ftyp' + bytes(8)))

    def test_cli_missing_file(self):
        self.assertEqual(cli(['/nonexistent/x.mp4']), (2, '', 'mp4-layout-check: /nonexistent/x.mp4: cannot read file\n'))

    def test_cli_directory(self):
        self.assertEqual(cli([str(ROOT)]), (2, '', f'mp4-layout-check: {ROOT}: cannot read file\n'))

    def test_cli_gate_before_output(self):
        code, out, _ = cli([str(SAMPLE_DIR / 'fast.mp4'), '/nonexistent/x.mp4'])
        self.assertEqual((code, out), (2, ''))

    def test_cli_exit_codes(self):
        fast = str(SAMPLE_DIR / 'fast.mp4')
        bad = str(SAMPLE_DIR / 'naive-move.mp4')
        for paths, code in [([fast], 0), ([bad], 1), ([fast, bad], 1)]:
            self.assertEqual(cli(paths)[0], code)

    def test_cli_argument_order(self):
        frag = str(SAMPLE_DIR / 'frag.mp4')
        base = str(SAMPLE_DIR / 'base.mp4')
        lines = cli([frag, base])[1].splitlines()
        self.assertEqual(lines, sorted(lines, key=lambda line: not line.startswith(frag + ' ')))
        self.assertTrue(any(line.startswith(frag + ' ') for line in lines))
        self.assertTrue(any(line.startswith(base + ' ') for line in lines))

    def test_cli_json(self):
        code, out, err = cli(['--json', str(SAMPLE_DIR / 'naive-move.mp4')])
        doc = json.loads(out)
        self.assertEqual((code, err), (1, ''))
        obj = doc['files'][0]
        self.assertEqual(set(obj), {'boxes', 'file', 'findings', 'tracks'})
        self.assertEqual([f['code'] for f in obj['findings']], ['ftyp', 'stco-outside-mdat'])
        self.assertEqual(obj['tracks'][0], {'trak': 1, 'id': 1, 'handler': 'vide', 'timescale': 12800, 'duration_s': '2.000', 'chunks': 3})
        self.assertEqual(obj['boxes'][1], {'index': 1, 'type': 'moov', 'offset': 32, 'size': 574, 'header': 8})
        self.assertEqual(out, json.dumps(doc, indent=2, sort_keys=True) + '\n')
        self.assertIsNone(analyze(C['empty-trak'])['tracks'][0]['id'])

    def test_cli_no_args(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ex:
                main([])
        self.assertEqual(ex.exception.code, 2)

    def test_fuzz_smoke(self):
        rng = random.Random(0)
        for _ in range(500):
            data = bytearray(rng.choice(list(SAMPLES.values()))())
            for _ in range(rng.randint(1, 4)):
                pos = rng.randrange(len(data))
                data[pos] ^= 1 << rng.randrange(8)
            data = bytes(data[:rng.randint(8, len(data))])
            if input_problem(data) is None:
                result = analyze(data)
                for finding in result['findings']:
                    self.assertIn(finding['code'], CODES)
                    self.assertNotIn('\n', finding['message'])


def sample_test(name, expected_exit):
    def test(self):
        path = SAMPLE_DIR / name
        code, out, err = cli([str(path)])
        expected = (ROOT / 'samples' / (name + '.expected')).read_text().splitlines()
        expected = [str(path) + line[len('samples/' + name):] for line in expected]
        self.assertEqual((code, out.splitlines(), err), (expected_exit, expected, ''))
    return test


for method, name, code in [
    ('base_mp4', 'base.mp4', 0), ('fast_mp4', 'fast.mp4', 0),
    ('frag_mp4', 'frag.mp4', 0), ('base_mov', 'base.mov', 0),
    ('trunc_no_moov', 'trunc-no-moov.mp4', 1), ('naive_move', 'naive-move.mp4', 1),
    ('mdat_size0', 'mdat-size0.mp4', 1), ('tail_zeros', 'tail-zeros.mp4', 0),
]:
    setattr(Tests, 'test_sample_' + method, sample_test(name, code))


def case_test(name):
    def test(self):
        result = analyze(C[name])
        code, lines = EXPECTED[name]
        self.assertEqual(format_text('x.mp4', result), lines)
        self.assertEqual(int(any(f['severity'] == 'error' for f in result['findings'])), code)
    return test


for name in C:
    method = name.replace('-', '_')
    method = {'ftyp_hexbrand': 'ftyp_hex_brand', 'ftyp_nocompat': 'ftyp_no_compat', 'version1': 'version1_boxes', 'two_mdat': 'two_mdat_bisect'}.get(method, method)
    setattr(Tests, 'test_' + method, case_test(name))
