"""Builds the made-up sample files as bytes. Filler payload only; no real video."""
import struct

VIDEO_CHUNK = 600
AUDIO_CHUNK = 200


def box(typ, payload=b""):
    return struct.pack(">I", 8 + len(payload)) + typ + payload


def full(typ, version, flags, payload):
    return box(typ, bytes([version]) + flags.to_bytes(3, "big") + payload)


def ftyp(major, minor, compat):
    return box(b"ftyp", major + struct.pack(">I", minor) + b"".join(compat))


MATRIX = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def mvhd(timescale, duration, next_id):
    p = struct.pack(">IIII", 0, 0, timescale, duration) + struct.pack(">IH", 0x10000, 0x100)
    p += bytes(10) + MATRIX + bytes(24) + struct.pack(">I", next_id)
    return full(b"mvhd", 0, 0, p)


def tkhd(track_id, duration, width, height, volume):
    p = struct.pack(">IIIII", 0, 0, track_id, 0, duration) + bytes(8)
    p += struct.pack(">hhhH", 0, 0, volume, 0) + MATRIX + struct.pack(">II", width << 16, height << 16)
    return full(b"tkhd", 0, 3, p)


def mdhd(timescale, duration):
    return full(b"mdhd", 0, 0, struct.pack(">IIII", 0, 0, timescale, duration) + struct.pack(">HH", 0x55C4, 0))


def hdlr(handler, name):
    return full(b"hdlr", 0, 0, bytes(4) + handler + bytes(12) + name + b"\x00")


def stco(offsets):
    return full(b"stco", 0, 0, struct.pack(">I", len(offsets)) + b"".join(struct.pack(">I", o) for o in offsets))


def trak(track_id, handler, name, timescale, duration, movie_duration, offsets, wh, volume):
    stbl = box(b"stbl", stco(offsets))
    minf = box(b"minf", stbl)
    mdia = box(b"mdia", mdhd(timescale, duration) + hdlr(handler, name) + minf)
    return box(b"trak", tkhd(track_id, movie_duration, wh[0], wh[1], volume) + mdia)


def moov(payload_start, movie_duration=2000, fragmented=False):
    """Two tracks; chunks interleaved video, audio, video, audio, video, audio."""
    if fragmented:
        v_off, a_off = [], []
    else:
        step = VIDEO_CHUNK + AUDIO_CHUNK
        v_off = [payload_start + i * step for i in range(3)]
        a_off = [payload_start + i * step + VIDEO_CHUNK for i in range(3)]
    body = mvhd(1000, movie_duration, 3)
    body += trak(1, b"vide", b"VideoHandler", 12800, 25600 if not fragmented else 0, movie_duration, v_off, (160, 120), 0)
    body += trak(2, b"soun", b"SoundHandler", 44100, 88200 if not fragmented else 0, movie_duration, a_off, (0, 0), 0x100)
    if fragmented:
        trex = lambda tid: full(b"trex", 0, 0, struct.pack(">IIIII", tid, 1, 0, 0, 0))
        body += box(b"mvex", trex(1) + trex(2))
    return box(b"moov", body)


def mdat_payload():
    return (b"V" * VIDEO_CHUNK + b"A" * AUDIO_CHUNK) * 3


MP4_FTYP = ftyp(b"isom", 512, [b"isom", b"iso2", b"avc1", b"mp41"])


def base_mp4():
    head = MP4_FTYP + box(b"free")
    mdat = box(b"mdat", mdat_payload())
    return head + mdat + moov(len(head) + 8)


def fast_mp4():
    m_size = len(moov(0))
    start = len(MP4_FTYP) + m_size + 8 + 8
    return MP4_FTYP + moov(start) + box(b"free") + box(b"mdat", mdat_payload())


def naive_move_mp4():
    head = MP4_FTYP + box(b"free")
    m = moov(len(head) + 8)  # offsets for the original layout, never patched
    return MP4_FTYP + m + box(b"free") + box(b"mdat", mdat_payload())


def base_mov():
    head = ftyp(b"qt  ", 512, [b"qt  "]) + box(b"wide")
    return head + box(b"mdat", mdat_payload()) + moov(len(head) + 8)


def frag_mp4():
    head = ftyp(b"iso5", 512, [b"iso5", b"iso6", b"mp41"]) + moov(0, movie_duration=0, fragmented=True)
    out = head
    for seq in (1, 2):
        traf = box(b"traf", full(b"tfhd", 0, 0x020000, struct.pack(">I", 1)))
        out += box(b"moof", full(b"mfhd", 0, 0, struct.pack(">I", seq)) + traf)
        out += box(b"mdat", b"V" * 1200)
    out += box(b"mfra", full(b"mfro", 0, 0, struct.pack(">I", 16)))
    return out


def moov_offset(data):
    pos = 0
    while pos < len(data):
        size = struct.unpack(">I", data[pos:pos + 4])[0]
        if data[pos + 4:pos + 8] == b"moov":
            return pos
        pos += size
    raise ValueError("no moov")


def trunc_no_moov_mp4():
    b = base_mp4()
    return b[:moov_offset(b)]


def mdat_size0_mp4():
    b = bytearray(base_mp4())
    b[40:44] = b"\x00\x00\x00\x00"
    return bytes(b)


def tail_zeros_mp4():
    return base_mp4() + bytes(64)


SAMPLES = {
    "base.mp4": base_mp4,
    "fast.mp4": fast_mp4,
    "frag.mp4": frag_mp4,
    "base.mov": base_mov,
    "trunc-no-moov.mp4": trunc_no_moov_mp4,
    "naive-move.mp4": naive_move_mp4,
    "mdat-size0.mp4": mdat_size0_mp4,
    "tail-zeros.mp4": tail_zeros_mp4,
}

# in-memory only cases


def trunc_mid_mdat_mp4():
    return base_mp4()[:40 + 1200]


def mdat_64_mp4():
    payload = mdat_payload()
    mdat = struct.pack(">I", 1) + b"mdat" + struct.pack(">Q", 16 + len(payload)) + payload
    return MP4_FTYP + mdat + moov(len(MP4_FTYP) + 16)


def moov_oversize_mp4():
    b = bytearray(base_mp4())
    at = moov_offset(bytes(b))
    size = struct.unpack(">I", b[at:at + 4])[0]
    b[at:at + 4] = struct.pack(">I", size + 100)
    return bytes(b)


def write_samples(directory):
    """Write the 8 made-up sample files into directory; return their paths."""
    import os
    os.makedirs(directory, exist_ok=True)
    paths = []
    for name, build in SAMPLES.items():
        path = os.path.join(directory, name)
        with open(path, "wb") as handle:
            handle.write(build())
        paths.append(path)
    return paths


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        sys.stderr.write("usage: python3 -B -m tests.samplegen DIRECTORY\n")
        sys.exit(2)
    for written in write_samples(sys.argv[1]):
        print(written)
