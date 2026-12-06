"""Inspect MP4 and MOV box structure without decoding media."""
import argparse
import bisect
import json
import struct
import sys
from typing import List, Optional

LIMIT = 64 * 1024 * 1024
CODES = ['box-size', 'box-overflow', 'trailing-bytes', 'no-moov', 'moov-last', 'faststart', 'fragmented', 'ftyp-not-first', 'ftyp', 'bad-box', 'stco-outside-mdat', 'no-mvhd', 'duration-zero', 'no-trak']
GRAMMAR = {(): {'moov', 'moof'}, ('moov',): {'trak', 'mvex'}, ('moov', 'trak'): {'mdia', 'edts'}, ('moov', 'trak', 'mdia'): {'minf'}, ('moov', 'trak', 'mdia', 'minf'): {'stbl', 'dinf'}, ('moof',): {'traf'}}


def valid(raw):
    return len(raw) == 4 and all(48 <= c <= 57 or 65 <= c <= 90 or 97 <= c <= 122 or c == 32 for c in raw)


def four(raw):
    if not valid(raw):
        return '0x' + raw.hex()
    value = raw.decode('ascii')
    return '"' + value + '"' if ' ' in value else value


def number(data):
    return int.from_bytes(data, 'big')


def input_problem(data: bytes, limit: int = LIMIT) -> Optional[str]:
    if len(data) > limit:
        return 'file is larger than 64 MiB'
    if len(data) < 8:
        return 'too short to be a box file'
    size = number(data[:4])
    if not valid(data[4:8]) or 2 <= size < 8 or size > len(data):
        return 'first 8 bytes are not a box header'
    if size == 1 and (len(data) < 16 or number(data[8:16]) < 16 or number(data[8:16]) > len(data)):
        return 'first 8 bytes are not a box header'
    return None


def analyze(data: bytes) -> dict:
    findings = []
    tracks = []
    def add(code, severity, message):
        findings.append({'code': code, 'severity': severity, 'message': message})
    def walk(start, end, path):
        result = []
        pos = start
        where = 'inside ' + '/'.join(path) if path else 'top level'
        while pos < end:
            remain = end - pos
            if remain < 8 or not valid(data[pos + 4:pos + 8]):
                add('trailing-bytes', 'warning', f'{where}: {remain} bytes after the last complete box at offset {pos} do not form a box header')
                break
            typ = data[pos + 4:pos + 8].decode('ascii')
            field = number(data[pos:pos + 4])
            header = 16 if field == 1 else 8
            if field == 1 and remain < 16:
                add('box-size', 'error', f'{where}: {typ} at offset {pos} has size 1 but only {remain} bytes remain for its 16-byte header; walking stops here')
                break
            size = number(data[pos + 8:pos + 16]) if field == 1 else (remain if field == 0 else field)
            if size < header:
                add('box-size', 'error', f'{where}: {typ} at offset {pos} has size {size}, smaller than its {header}-byte header; walking stops here')
                break
            overflow = size > remain
            if overflow:
                add('box-overflow', 'warning', f'{where}: {typ} at offset {pos} claims {size} bytes but only {remain} remain; FFmpeg clamps it to what is left')
            stop = min(pos + size, end)
            box = {'type': typ, 'offset': pos, 'size': size, 'header': header, 'end': stop, 'zero': field == 0, 'overflow': overflow, 'children': []}
            if typ in GRAMMAR.get(path, set()):
                box['children'] = walk(pos + header, stop, path + (typ,))
            result.append(box)
            pos = stop
        return result
    boxes = walk(0, len(data), ())
    def first(items, *types):
        return next((x for x in items if x['type'] in types), None)
    def child(box, *types):
        return first(box['children'], *types) if box else None
    def payload(box):
        return data[box['offset'] + box['header']:box['end']]
    def bad(box, text):
        add('bad-box', 'warning', f"{box['type']} at offset {box['offset']}: {text}")
    def versioned(box, kind):
        if not box:
            return (None, None)
        p = payload(box)
        n = len(p)
        if n < 4:
            bad(box, f'payload is {n} bytes, too short for its version field')
            return (None, None)
        v = p[0]
        if v not in (0, 1):
            bad(box, f'version {v} is not 0 or 1')
            return (None, None)
        need = (16 if v == 0 else 24) if kind == 'tkhd' else (20 if v == 0 else 32)
        if n < need:
            bad(box, f'payload is {n} bytes, version {v} needs {need}')
            return (None, None)
        off = 12 if v == 0 else 20
        return (number(p[off:off + 4]), None if kind == 'tkhd' else number(p[off + 4:need]))
    moov = first(boxes, 'moov')
    moof = first(boxes, 'moof')
    mdats = [b for b in boxes if b['type'] == 'mdat']
    if boxes:
        b = boxes[0]
        if b['type'] != 'ftyp':
            add('ftyp-not-first', 'warning', f"first box is {four(b['type'].encode('ascii'))}, not ftyp")
        else:
            p = payload(b)
            if len(p) < 8 or (len(p) - 8) % 4:
                bad(b, f'payload is {len(p)} bytes; needs 8 bytes plus a multiple of 4')
            else:
                brands = ' '.join(four(p[i:i + 4]) for i in range(8, len(p), 4)) or '(none)'
                add('ftyp', 'info', f'major brand {four(p[:4])}, minor version {number(p[4:8])}, compatible brands {brands}')
    mvhd = child(moov, 'mvhd')
    if moov and not mvhd and not moof:
        add('no-mvhd', 'warning', 'moov has no mvhd box')
    if mvhd:
        _, duration = versioned(mvhd, 'mvhd')
        if duration == 0 and not moof:
            add('duration-zero', 'warning', 'mvhd duration is 0 in a file with no moof')
    traks = [b for b in moov['children'] if b['type'] == 'trak'] if moov else []
    starts = [b['offset'] + b['header'] for b in mdats]
    for k, trak in enumerate(traks, 1):
        track_id, _ = versioned(child(trak, 'tkhd'), 'tkhd')
        mdia = child(trak, 'mdia')
        timescale, duration = versioned(child(mdia, 'mdhd'), 'mdhd')
        duration_s = None
        if timescale and duration is not None:
            ms = (duration * 1000 + timescale // 2) // timescale
            duration_s = f'{ms // 1000}.{ms % 1000:03d}'
        hdlr = child(mdia, 'hdlr')
        handler = None
        if hdlr:
            p = payload(hdlr)
            if len(p) < 12:
                bad(hdlr, f'payload is {len(p)} bytes, needs 12')
            else:
                handler = four(p[8:12])
        table = child(child(child(mdia, 'minf'), 'stbl'), 'stco', 'co64')
        chunks = None
        if table:
            p = payload(table)
            width = 4 if table['type'] == 'stco' else 8
            if len(p) < 8:
                bad(table, f'payload is {len(p)} bytes, needs 8')
            else:
                count = number(p[4:8])
                need = 8 + count * width
                if need > len(p):
                    bad(table, f'entry_count {count} needs {need} payload bytes, found {len(p)}')
                else:
                    chunks = count
                    if not moof:
                        entries = [number(p[i:i + width]) for i in range(8, need, width)]
                        invalid = []
                        for value in entries:
                            idx = bisect.bisect_right(starts, value) - 1
                            if idx < 0 or value >= mdats[idx]['end']:
                                invalid.append(value)
                        if invalid:
                            msg = f"trak {k}: {len(invalid)} of {count} chunk offsets in {table['type']} fall outside every mdat payload; first bad offset {invalid[0]}"
                            if starts and entries[0] < starts[0]:
                                delta = starts[0] - entries[0]
                                msg += f'; first offset {entries[0]} is {delta} bytes before the first mdat payload at {starts[0]}'
                                if delta == moov['size']:
                                    msg += '; equal to the size of moov: a moov moved to the front without patching the offset table'
                            add('stco-outside-mdat', 'error', msg)
        tracks.append({'trak': k, 'id': track_id, 'handler': handler, 'timescale': timescale, 'duration_s': duration_s, 'chunks': chunks})
    if moov and not moof and not traks:
        add('no-trak', 'error', 'moov has no trak box')
    if not moov:
        msg = 'no moov box: a player cannot find the track tables (FFmpeg reports "moov atom not found")'
        if boxes and boxes[-1]['type'] == 'mdat' and boxes[-1]['zero']:
            msg += '; mdat size field is 0, so it runs to the end of the file and hides any later box'
        elif any(b['overflow'] for b in mdats):
            msg += '; file ends inside mdat'
        add('no-moov', 'error', msg)
    elif moof:
        add('fragmented', 'info', 'moof present: fragmented file; the chunk-offset check is skipped')
    elif mdats:
        m, d = moov['offset'], mdats[0]['offset']
        if m > d:
            add('moov-last', 'warning', f'moov at offset {m} comes after mdat at offset {d}: not fast-start; a web player must fetch the end of the file first')
        elif m < d and not any(f['code'] == 'stco-outside-mdat' for f in findings):
            add('faststart', 'info', f'moov at offset {m} comes before mdat at offset {d} and every chunk offset lands inside an mdat payload')
    findings.sort(key=lambda f: CODES.index(f['code']))
    public_boxes = [{'index': i, 'type': four(b['type'].encode('ascii')), 'offset': b['offset'], 'size': b['size'], 'header': b['header']} for i, b in enumerate(boxes)]
    return {'findings': findings, 'boxes': public_boxes, 'tracks': tracks}


def format_text(name: str, result: dict) -> list:
    lines = [f"{name} {f['code']} {f['severity']}: {f['message']}" for f in result['findings']]
    for kind, keys in [('box', ('index', 'type', 'offset', 'size', 'header')), ('track', ('trak', 'id', 'handler', 'timescale', 'duration_s', 'chunks'))]:
        for row in result[kind + 'es' if kind == 'box' else 'tracks']:
            lines.append(name + ' ' + kind + ' ' + ' '.join(f"{key}={row[key] if row[key] is not None else '-'}" for key in keys))
    return lines


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog='mp4-layout-check')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('files', nargs='+')
    args = parser.parse_args(argv)
    inputs = []
    for name in args.files:
        try:
            with open(name, 'rb') as stream:
                data = stream.read(LIMIT + 1)
        except OSError:
            print(f'mp4-layout-check: {name}: cannot read file', file=sys.stderr)
            return 2
        problem = input_problem(data)
        if problem:
            print(f'mp4-layout-check: {name}: {problem}', file=sys.stderr)
            return 2
        inputs.append((name, data))
    results = [(name, analyze(data)) for name, data in inputs]
    if args.json:
        print(json.dumps({'files': [dict(result, file=name) for name, result in results]}, indent=2, sort_keys=True))
    else:
        for name, result in results:
            for line in format_text(name, result):
                print(line)
    return int(any(f['severity'] == 'error' for _, result in results for f in result['findings']))
