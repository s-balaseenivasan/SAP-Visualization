from __future__ import annotations

import csv
from pathlib import Path

from app.attachments.trace import TRACE_DATASET, attachments_for_trace_row


def _write_index(root: Path, paths: list[str]) -> None:
    folder = root / TRACE_DATASET
    folder.mkdir(exist_ok=True)
    with (folder / "_index.tsv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(("t_code", "relative_path", "size_bytes", "sha256"))
        writer.writerows((TRACE_DATASET, path, 100, "a" * 64) for path in paths)


def test_only_objects_from_the_selected_trace_row_are_listed(tmp_path: Path) -> None:
    _write_index(tmp_path, [
        "related_objects/LFA1_200160/vendor.pdf",
        "related_objects/BUS1001006_GP330314/material.pdf",
        "related_objects/BUS2012_57022674/order.pdf",
        "related_objects/BUS1001006_GP330313/other-material.pdf",
        "related_objects/LFA1_999999/other-vendor.pdf",
        "related_objects/LFA1_200160/../other-vendor.pdf",
    ])
    choices = attachments_for_trace_row(
        tmp_path, vendor="0000200160", component_material="GP330314",
        final_material="GP330314", purchase_order="0057022674",
    )
    assert [(file.linked_to, file.object_key) for file in choices] == [
        ("vendor", "200160"), ("material", "GP330314"), ("purchase_order", "57022674"),
    ]
    assert all(file.relative_path.startswith(f"{TRACE_DATASET}/related_objects/") for file in choices)


def test_attachment_handles_survive_index_reordering(tmp_path: Path) -> None:
    paths = ["related_objects/LFA1_200160/vendor.pdf", "related_objects/LFA1_200160/image.jpg"]
    _write_index(tmp_path, paths)
    criteria = {"vendor": "200160", "component_material": None, "final_material": None, "purchase_order": None}
    original = attachments_for_trace_row(tmp_path, **criteria)
    _write_index(tmp_path, paths[::-1])
    reordered = attachments_for_trace_row(tmp_path, **criteria)
    assert original == reordered[::-1]
    assert all(0 < file.attachment_id < 2**53 for file in original)
