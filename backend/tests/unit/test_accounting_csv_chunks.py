import csv
import hashlib
import io

from scripts import import_accounting_packages as importer


def test_chunk_boundaries_preserve_quoted_line_breaks_and_the_last_record(tmp_path, monkeypatch):
    header = b"first,second\r\n"
    raw = header + b'1,"x\r\ny"\r\n2,"z""w"\r\n3,last'
    path = tmp_path / "shard.csv"
    path.write_bytes(raw)
    monkeypatch.setattr(importer, "_CHUNK_BYTES", 12)
    shard = importer.Shard(path.name, hashlib.sha256(raw).hexdigest(), 3, ())

    chunks = importer._chunk_plan(path, shard)

    assert [chunk.rows for chunk in chunks] == [2, 1]
    offset = len(header)
    recovered = []
    for chunk in chunks:
        assert chunk.start == offset
        payload = raw[offset:offset + chunk.length]
        assert hashlib.sha256(payload).hexdigest() == chunk.sha256
        recovered.extend(csv.reader(io.StringIO(payload.decode(), newline=""), strict=True))
        offset += chunk.length
    assert offset == len(raw)
    assert recovered == [["1", "x\r\ny"], ["2", 'z"w'], ["3", "last"]]
