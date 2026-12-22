"""Fetch Lichess move annotations for a prespecified subset of the core row groups."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import struct

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests

from fetch_data import ProjectedFile, read_range, sample_digest


DATA = Path(__file__).resolve().parent / "data"


def selected_groups(core_manifest, pilot):
    """Use disjoint row groups for the pilot and the formal analysis."""
    for shard in core_manifest["shards"]:
        groups = shard["sampled_row_groups"]
        if not pilot:
            yield shard, [groups[2], groups[4]]
        elif shard["shard"] == next(
            s["shard"] for s in core_manifest["shards"] if s["month"] == shard["month"]
        ):
            yield shard, [groups[0]]


def fetch_shard(repository, revision, shard, groups):
    size = shard["size_bytes"]
    uri = f"https://huggingface.co/datasets/{repository}/resolve/{revision}/{shard['path']}"
    with requests.Session() as session:
        tail = read_range(session, uri, size - 8, size - 1, size)
        footer_length, magic = struct.unpack("<I4s", tail)
        if magic != b"PAR1" or not 0 < footer_length < 32 * 1024 ** 2:
            raise ValueError(f"Invalid Parquet footer in {shard['shard']}")
        footer_start = size - footer_length - 8
        footer = read_range(session, uri, footer_start, size - 1, size)
        metadata = pq.read_metadata(BytesIO(b"PAR1" + footer))
        remote = ProjectedFile(size)
        remote.spans[footer_start] = footer
        total_bytes = len(tail) + len(footer)
        for index in groups:
            group = metadata.row_group(index)
            chunks = [group.column(j) for j in range(group.num_columns)]
            fields = {c.path_in_schema: c for c in chunks}
            site, moves = fields["Site"], fields["movetext"]
            start = site.dictionary_page_offset or site.data_page_offset
            end = (moves.dictionary_page_offset or moves.data_page_offset) + moves.total_compressed_size - 1
            remote.spans[start] = read_range(session, uri, start, end, size)
            total_bytes += end - start + 1
        reader = pq.ParquetFile(remote, metadata=metadata, pre_buffer=False)
        tables = [reader.read_row_group(i, columns=["Site", "movetext"], use_threads=False)
                  for i in groups]
    print(f"{shard['shard']}: {len(groups)} row group(s)", flush=True)
    return tables, total_bytes


def acquire(root, output, pilot=False, refresh=False):
    """Check row alignment against the core snapshot and save auditable Parquet inputs."""
    snapshot = output / "time_pressure_game_frame.parquet"
    annotations = output / "time_pressure_annotations.parquet"
    record = output / "time_pressure_manifest.json"
    if all(p.exists() for p in (snapshot, annotations, record)) and not refresh:
        print("Using the shipped time-pressure data. Pass --refresh to rebuild it.")
        return

    core_manifest = json.loads((root / "source_manifest.json").read_text(encoding="utf-8"))
    core_table = pq.read_table(root / "raw_games.parquet")
    if sample_digest(core_table) != core_manifest["ordered_csv_sha256"]:
        raise ValueError("The core snapshot failed its digest check")
    core = core_table.to_pandas()
    core_groups = core.groupby(["source_shard", "source_row_group"], sort=False)
    selection = list(selected_groups(core_manifest, pilot))
    jobs = [(core_manifest["repository"], core_manifest["revision"], shard, groups)
            for shard, groups in selection]
    with ThreadPoolExecutor(max_workers=6) as pool:
        downloaded = list(pool.map(lambda args: fetch_shard(*args), jobs))

    frames, texts, sources = [], [], []
    for (shard, groups), (tables, byte_count) in zip(selection, downloaded):
        sources.append({"shard": shard["shard"], "path": shard["path"],
                        "row_groups": groups, "range_payload_bytes": byte_count})
        for index, table in zip(groups, tables):
            part = core_groups.get_group((shard["shard"], index)).reset_index(drop=True).copy()
            values = table.to_pandas()
            if not part["Site"].equals(values["Site"]):
                raise ValueError(f"Game ID alignment failed for {shard['shard']} group {index}")
            part["has_clock_tag"] = values["movetext"].str.contains("[%clk ", regex=False, na=False)
            part["has_eval_tag"] = values["movetext"].str.contains("[%eval ", regex=False, na=False)
            frames.append(part)
            texts.append(values.loc[part["has_clock_tag"] & part["has_eval_tag"]])
    frame = pa.Table.from_pandas(pd.concat(frames, ignore_index=True), preserve_index=False)
    annotated = pa.Table.from_pandas(pd.concat(texts, ignore_index=True), preserve_index=False)
    manifest = {
        "repository": core_manifest["repository"], "revision": core_manifest["revision"],
        "license": core_manifest["license"], "pilot": pilot,
        "core_ordered_csv_sha256": core_manifest["ordered_csv_sha256"],
        "frame_rows": len(frame), "annotation_rows": len(annotated),
        "frame_ordered_csv_sha256": sample_digest(frame),
        "annotation_ordered_csv_sha256": sample_digest(annotated),
        "sources": sources,
    }
    if record.exists():
        old = json.loads(record.read_text(encoding="utf-8"))
        for field in ("frame_ordered_csv_sha256", "annotation_ordered_csv_sha256"):
            if manifest[field] != old[field]:
                raise ValueError(f"The revised snapshot differs on {field}")
    output.mkdir(parents=True, exist_ok=True)
    for path, table in ((snapshot, frame), (annotations, annotated)):
        temporary = path.with_suffix(".parquet.tmp")
        pq.write_table(table, temporary, compression="zstd")
        temporary.replace(path)
    record.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"{len(frame):,} candidate games; {len(annotated):,} have both annotation tags.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Rebuild the selected snapshot")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pilot-dir", type=Path, help="Output a disjoint feasibility sample here")
    args = parser.parse_args()
    acquire(DATA, args.pilot_dir or DATA, pilot=args.pilot_dir is not None, refresh=args.refresh)


if __name__ == "__main__":
    main()
