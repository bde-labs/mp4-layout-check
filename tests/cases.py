import struct, sys


from tests.samplegen import *
F = MP4_FTYP
def moov_with(body): return box(b"moov", body)
def tr(**kw):
    return trak(kw.get("id",1), b"vide", b"VideoHandler", kw.get("ts",12800), kw.get("du",25600), 2000, kw.get("off",[48]), (160,120), 0)
def mvhd_v1(ts, du):
    p = struct.pack(">QQIQ", 0, 0, ts, du) + struct.pack(">IH", 0x10000, 0x100) + bytes(10) + MATRIX + bytes(24) + struct.pack(">I", 2)
    return full(b"mvhd", 1, 0, p)
def mdhd_v1(ts, du): return full(b"mdhd", 1, 0, struct.pack(">QQIQ", 0, 0, ts, du) + struct.pack(">HH", 0x55C4, 0))
def tkhd_v1(tid): return full(b"tkhd", 1, 3, struct.pack(">QQIIQ", 0, 0, tid, 0, 2000) + bytes(8) + struct.pack(">hhhH",0,0,0,0) + MATRIX + struct.pack(">II",0,0))
def co64(offs): return full(b"co64", 0, 0, struct.pack(">I", len(offs)) + b"".join(struct.pack(">Q", o) for o in offs))
MD = box(b"mdat", b"x" * 100)   # at 32 when right after ftyp: payload 40..140
def trak_custom(tkhd_b, mdhd_b, hdlr_b, table):
    return box(b"trak", tkhd_b + box(b"mdia", mdhd_b + hdlr_b + box(b"minf", box(b"stbl", table))))
C = {}
C["trunc-mid-mdat"] = trunc_mid_mdat_mp4()
C["mdat-64"] = mdat_64_mp4()
C["moov-oversize"] = moov_oversize_mp4()
C["box-size-small"] = F + struct.pack(">I", 4) + b"free" + bytes(8)
C["box-size-ext-cut"] = F + struct.pack(">I", 1) + b"mdat" + bytes(4)
C["box-size-ext-small"] = F + struct.pack(">I", 1) + b"mdat" + struct.pack(">Q", 12) + bytes(8)
C["nested-overflow"] = F + MD + moov_with(mvhd(1000, 2000, 2) + struct.pack(">I", 500) + b"trak" + bytes(8))
C["nested-trailing"] = F + MD + moov_with(mvhd(1000, 2000, 2) + tr(off=[40]) + b"\x00\x01\x02\x03\x04")
C["ftyp-not-first"] = box(b"free") + F + MD + moov_with(mvhd(1000,2000,2) + tr(off=[48]))
C["ftyp-short"] = box(b"ftyp", b"isom\x00\x00") + MD
C["ftyp-odd"] = box(b"ftyp", b"isom" + bytes(4) + b"is") + MD
C["ftyp-hexbrand"] = box(b"ftyp", b"\xa9xyz" + bytes(4) + b"mp41") + MD
C["ftyp-nocompat"] = box(b"ftyp", b"M4V " + struct.pack(">I", 1)) + MD
v1 = box(b"moov", mvhd_v1(1000, 5_000_000_000) + trak_custom(tkhd_v1(7), mdhd_v1(48000, 96000), hdlr(b"soun", b"S"), co64([40])))
C["version1"] = F + box(b"mdat", b"x"*100) + v1
C["mvhd-bad-version"] = F + MD + moov_with(full(b"mvhd", 2, 0, bytes(96)) + tr(off=[40]))
C["mvhd-short"] = F + MD + moov_with(full(b"mvhd", 0, 0, bytes(10)) + tr(off=[40]))
C["no-mvhd"] = F + MD + moov_with(tr(off=[40]))
C["duration-zero"] = F + MD + moov_with(mvhd(1000, 0, 2) + tr(off=[40]))
C["no-trak"] = F + MD + moov_with(mvhd(1000, 2000, 2))
C["short-fields"] = F + MD + moov_with(mvhd(1000,2000,2) + trak_custom(full(b"tkhd",0,3,bytes(8)), full(b"mdhd",0,0,bytes(4)), full(b"hdlr",0,0,bytes(4)), stco([40])))
C["stco-short"] = F + MD + moov_with(mvhd(1000,2000,2) + trak_custom(tkhd(1,2000,0,0,0), mdhd(1000,2000), hdlr(b"vide",b"V"), full(b"stco",0,0,struct.pack(">I",5)+struct.pack(">I",40))))
C["co64-outside"] = F + MD + moov_with(mvhd(1000,2000,2) + trak_custom(tkhd(1,2000,0,0,0), mdhd(1000,2000), hdlr(b"vide",b"V"), co64([40, 5000])))
C["moov-first-bad-offset"] = F + moov_with(mvhd(1000,2000,2) + tr(off=[9999])) + MD
C["no-mdat"] = F + moov_with(mvhd(1000,2000,2) + tr(off=[48]))
C["empty-trak"] = F + MD + moov_with(mvhd(1000,2000,2) + box(b"trak"))
C["timescale-zero"] = F + MD + moov_with(mvhd(1000,2000,2) + tr(ts=0, off=[40]))
C["bad-top-type"] = F + MD + struct.pack(">I", 8) + b"mo-v"
C["nested-size0"] = F + MD + moov_with(mvhd(1000,2000,2) + struct.pack(">I", 0) + b"udta" + bytes(4))
C["two-mdat"] = F + box(b"mdat", b"a"*20) + box(b"mdat", b"b"*20) + moov_with(mvhd(1000,2000,2) + tr(off=[40, 70, 60]))
