"""Rebuild the raw game sample from a pinned public Lichess Parquet revision."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO, RawIOBase
import json
from pathlib import Path
import random
import re
import struct
import time

import pyarrow as pa
import pyarrow.csv as arrow_csv
import pyarrow.parquet as pq
import requests


ROOT = Path(__file__).resolve().parent
REPOSITORY = "Lichess/standard-chess-games"
REVISION = "de4e636eddf568a9394cc01fb0b9e1da04a6babf"
MONTHS = ("2025-01", "2025-05", "2025-09")
SEED = 49127
SHARDS_PER_MONTH = 8
GROUPS_PER_SHARD = 6
ROWS_PER_GROUP = 1000
COLUMNS = [
    "Event", "Site", "Result", "WhiteTitle", "BlackTitle",
    "WhiteElo", "BlackElo", "UTCDate", "UTCTime", "Termination", "TimeControl",
]


def sample_digest(table):
    """Hash the ordered, uncompressed CSV representation of the Arrow values."""
    sink = pa.BufferOutputStream()
    arrow_csv.write_csv(table, sink)
    return sha256(sink.getvalue()).hexdigest()


def list_shards(month):
    year, month_number = month.split("-")
    url = (
        f"https://huggingface.co/api/datasets/{REPOSITORY}/tree/{REVISION}"
        f"/data/year={year}/month={month_number}"
    )
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    return sorted(
        (item for item in response.json() if item["path"].endswith(".parquet")),
        key=lambda item: item["path"],
    )


def read_range(session, url, start, end, size):
    """Read one closed byte interval and reject accidental whole-file downloads."""
    expected = f"bytes {start}-{end}/{size}"
    for attempt in range(3):
        try:
            with session.get(
                url, params={"range_key": f"{start}-{end}"},
                headers={"Range": f"bytes={start}-{end}",
                         "Accept-Encoding": "identity"},
                stream=True, timeout=(15, 45),
            ) as response:
                response.raise_for_status()
                if response.status_code != 206 or response.headers.get("Content-Range") != expected:
                    raise IOError(f"Expected HTTP 206 with Content-Range {expected}")
                data = response.content
                if len(data) != end - start + 1:
                    raise IOError("The server returned a truncated range")
                return data
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


class ProjectedFile(RawIOBase):
    """Expose fetched byte spans at their original offsets to PyArrow."""

    def __init__(self, size):
        self.size = size
        self.position = 0
        self.spans = {0: b"PAR1"}

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        self.position = (0, self.position, self.size)[whence] + offset
        return self.position

    def read(self, size=-1):
        start = self.position
        end = self.size if size == -1 else min(start + size, self.size)
        if end == start:
            return b""
        for base, data in self.spans.items():
            if base <= start and end <= base + len(data):
                self.position = end
                return data[start - base:end - base]
        raise IOError(f"Parquet requested an unfetched range: {start}–{end - 1}")


def sample_shard(month, item, seed):
    path, size = item["path"], item["size"]
    url = f"https://huggingface.co/datasets/{REPOSITORY}/resolve/{REVISION}/{path}"
    shard = f'{month}/{Path(path).stem}'
    with requests.Session() as session:
        tail = read_range(session, url, size - 8, size - 1, size)
        footer_length, magic = struct.unpack("<I4s", tail)
        if magic != b"PAR1" or not 0 < footer_length < 32 * 1024 ** 2:
            raise ValueError(f"Invalid Parquet footer in {shard}")
        footer_start = size - footer_length - 8
        footer = read_range(session, url, footer_start, size - 1, size)
        metadata = pq.read_metadata(BytesIO(b"PAR1" + footer))
        full_groups = [
            i for i in range(metadata.num_row_groups)
            if metadata.row_group(i).num_rows == ROWS_PER_GROUP
        ]
        # One random full group per consecutive segment of the shard.
        rng = random.Random(seed)
        groups = [
            rng.choice(full_groups[i * len(full_groups) // GROUPS_PER_SHARD:
                                   (i + 1) * len(full_groups) // GROUPS_PER_SHARD])
            for i in range(GROUPS_PER_SHARD)
        ]
        remote = ProjectedFile(size)
        remote.spans[footer_start] = footer
        fetched_bytes = len(tail) + len(footer)
        for i in groups:
            group = metadata.row_group(i)
            chunks = [group.column(j) for j in range(group.num_columns)]
            selected = [c for c in chunks if c.path_in_schema in COLUMNS]
            offsets = [c.dictionary_page_offset or c.data_page_offset for c in selected]
            start = min(offsets)
            end = max(offset + c.total_compressed_size
                      for offset, c in zip(offsets, selected)) - 1
            remote.spans[start] = read_range(session, url, start, end, size)
            fetched_bytes += end - start + 1
        reader = pq.ParquetFile(remote, metadata=metadata, pre_buffer=False)
        projected = []
        for i in groups:
            table = reader.read_row_group(i, columns=COLUMNS, use_threads=False)
            projected.append(
                table.append_column("source_shard", pa.array([shard] * len(table)))
                     .append_column("source_row_group", pa.array([i] * len(table), type=pa.int32()))
            )
    sample = pa.concat_tables(projected)
    manifest = {
        "month": month, "shard": shard, "path": path, "size_bytes": size,
        "git_blob_oid": item["oid"], "shard_rows": metadata.num_rows,
        "full_row_groups": len(full_groups), "sampled_row_groups": groups,
        "sampled_rows": len(sample), "range_payload_bytes": fetched_bytes,
    }
    print(f"{shard}: {len(sample):,} games", flush=True)
    return sample, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Rebuild the shipped sample")
    args = parser.parse_args()
    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    sample_path = data_dir / "raw_games.parquet"
    manifest_path = data_dir / "source_manifest.json"
    if sample_path.exists() and not args.refresh:
        print(f"Using existing sample at {sample_path}. Pass --refresh to rebuild it.")
        return

    rng = random.Random(SEED)
    jobs = []
    month_frames = {}
    for month in MONTHS:
        shards = list_shards(month)
        expected_parts = {int(re.search(r"-of-(\d+)\.parquet$", item["path"])[1]) for item in shards}
        if expected_parts != {len(shards)}:
            raise ValueError(f"Incomplete shard listing for {month}")
        month_frames[month] = len(shards)
        for index in sorted(rng.sample(range(len(shards)), SHARDS_PER_MONTH)):
            jobs.append((month, shards[index], rng.getrandbits(64)))

    with ThreadPoolExecutor(max_workers=6) as pool:
        samples = list(pool.map(lambda job: sample_shard(*job), jobs))
    table = pa.concat_tables([sample for sample, _ in samples])
    manifest = {
        "repository": REPOSITORY, "revision": REVISION, "license": "CC0-1.0",
        "seed": SEED, "month_shard_counts": month_frames,
        "shards_per_month": SHARDS_PER_MONTH, "groups_per_shard": GROUPS_PER_SHARD,
        "rows_per_group": ROWS_PER_GROUP, "source_columns": COLUMNS,
        "sampled_rows": len(table), "ordered_csv_sha256": sample_digest(table),
        "schema": {field.name: str(field.type) for field in table.schema},
        "shards": [record for _, record in samples],
    }
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        if previous["ordered_csv_sha256"] != manifest["ordered_csv_sha256"]:
            raise ValueError("The rebuilt sample differs from the recorded sample digest")
    temporary = sample_path.with_suffix(".parquet.tmp")
    pq.write_table(table, temporary, compression="zstd")
    temporary.replace(sample_path)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(table):,} games to {sample_path}")


if __name__ == "__main__":
    main()
