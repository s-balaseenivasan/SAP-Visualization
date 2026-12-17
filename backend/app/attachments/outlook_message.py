"""Reading an archived Outlook `.msg` well enough to show its text.

WHY THIS EXISTS. `.msg` is the LARGEST single attachment type in the
archive - measured 2026-12-07 over `Attachments/_index.tsv`: **4,290
files, 7.49 GiB, 49% of the 8,805-file store** (against 3,055 PDFs). No
browser renders one, so every such attachment reached the user as
"This file type opens outside the browser" and could only be read by
downloading it and owning Outlook. For an archive whose purpose is
retrieval, the largest category being unreadable in place is a gap.

OWNER DECISION, 2026-12-07: show the message's TEXT - subject, sender,
recipients, date and body - and keep the whole `.msg` as a single
download. Embedded attachments are NOT extracted or served; they are
counted and named so the user knows what the download contains. (The
measured example `001_FW_Utility_Payment_SL_July_2023_Vouchers.msg`
carries 8, including six payment-voucher PDFs; naming them is what tells
a reader the download is worth taking.)

NO NEW DEPENDENCY. `.msg` is an OLE2 / Compound File Binary container -
the same format as a legacy `.doc` - and its header, FAT, directory and
mini-stream are all documented. This module parses it with the standard
library alone. That was a deliberate choice: adding a parser dependency
to read ARCHIVED, ATTACKER-INFLUENCED bytes widens the attack surface and
the audit surface (`pip-audit` covers declared dependencies only, and an
undeclared one is invisible to it). Nothing here executes, decompresses
or follows anything from the file; it reads bytes at offsets and decodes
text.

⚠ EVERY READ IS BOUNDS-CHECKED AND BUDGETED, because the input is data
from an external system and may be truncated or hostile:

* sector and stream chains are followed with a visited-set, so a chain
  that loops cannot hang the request;
* every offset is checked against the file length before slicing;
* decoded text is capped (`MAX_TEXT_CHARS`), so a crafted file cannot
  make the response unbounded;
* anything unparseable raises `MessageUnreadable`, which the route turns
  into the ordinary download card. **A file that cannot be read is never
  presented as empty** - a blank body would be a false statement about
  the archive, the same error class as a silent quarantine.

This module NEVER modifies the file. It takes bytes and returns a value.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

#: OLE2 signature. A file without it is not a compound file at all.
_SIGNATURE: Final = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

#: Free/end-of-chain markers. Any sector id at or above this ends a chain.
_CHAIN_END: Final = 0xFFFFFFFA

#: A directory entry is 128 bytes; a name is at most 64 bytes of UTF-16.
_DIR_ENTRY_SIZE: Final = 128
_MAX_NAME_BYTES: Final = 64

#: The mini stream allocates in 64-byte units.
_MINI_SECTOR_SIZE: Final = 64

#: Hard ceilings. The archive's largest `.msg` is 12 MiB (measured), and a
#: body of 200,000 characters is already far longer than any real email;
#: both exist to bound a hostile file, not to trim a genuine one.
MAX_MESSAGE_BYTES: Final = 64 * 1024 * 1024
MAX_TEXT_CHARS: Final = 200_000
_MAX_CHAIN_SECTORS: Final = 2_000_000
_MAX_DIR_ENTRIES: Final = 100_000

#: MAPI property tags, as they appear in `__substg1.0_<TAG><TYPE>` stream
#: names. `001F` is Unicode text; `0102` is binary.
_TAG_SUBJECT: Final = "0037001F"
_TAG_SENDER_NAME: Final = "0C1A001F"
_TAG_SENDER_EMAIL: Final = "0C1F001F"
_TAG_TO: Final = "0E04001F"
_TAG_CC: Final = "0E03001F"
_TAG_BODY: Final = "1000001F"
_TAG_HEADERS: Final = "007D001F"
_TAG_ATTACH_NAME: Final = "3707001F"
_TAG_ATTACH_NAME_SHORT: Final = "3704001F"


class MessageUnreadable(ValueError):
    """This file could not be read as an Outlook message.

    Raised rather than returning an empty message: a blank body shown to
    a user is a statement that the email said nothing, which is a
    different fact about the archive from "this could not be parsed".
    """


@dataclass(frozen=True)
class EmbeddedAttachment:
    """One file carried inside the message. Named, never extracted."""

    filename: str
    size_bytes: int | None


@dataclass(frozen=True)
class OutlookMessage:
    """The readable text of an archived email."""

    subject: str | None
    sender: str | None
    recipients: str | None
    cc: str | None
    sent_at: datetime | None
    body: str | None
    attachments: tuple[EmbeddedAttachment, ...]
    #: True when the body was cut at `MAX_TEXT_CHARS`, so the screen can
    #: say so instead of silently showing a truncated email as complete.
    body_truncated: bool = False


def _u16(data: bytes, offset: int) -> int:
    if offset + 2 > len(data):
        raise MessageUnreadable("truncated: 16-bit read past end of file")
    return int(struct.unpack_from("<H", data, offset)[0])


def _u32(data: bytes, offset: int) -> int:
    if offset + 4 > len(data):
        raise MessageUnreadable("truncated: 32-bit read past end of file")
    return int(struct.unpack_from("<I", data, offset)[0])


def _u64(data: bytes, offset: int) -> int:
    if offset + 8 > len(data):
        raise MessageUnreadable("truncated: 64-bit read past end of file")
    return int(struct.unpack_from("<Q", data, offset)[0])


class _Compound:
    """Just enough OLE2 to find named streams and read their bytes."""

    def __init__(self, data: bytes) -> None:
        if len(data) < 512 or not data.startswith(_SIGNATURE):
            raise MessageUnreadable("not an OLE2 compound file")
        if len(data) > MAX_MESSAGE_BYTES:
            raise MessageUnreadable(
                f"message is {len(data)} bytes, over the "
                f"{MAX_MESSAGE_BYTES}-byte ceiling"
            )
        self._data = data
        shift = _u16(data, 30)
        if not 7 <= shift <= 20:  # 128 B .. 1 MiB
            raise MessageUnreadable(f"implausible sector shift {shift}")
        self._sector_size = 1 << shift
        self._mini_cutoff = _u32(data, 56)
        self._fat = self._read_fat()
        self._mini_fat = self._read_mini_fat()
        self._entries = self._read_directory()
        self._mini_stream = self._read_mini_stream()

    # -- sector arithmetic -------------------------------------------------

    def _sector_slice(self, sector: int) -> bytes:
        start = 512 + sector * self._sector_size
        end = start + self._sector_size
        if start < 512 or end > len(self._data):
            raise MessageUnreadable(f"sector {sector} lies outside the file")
        return self._data[start:end]

    def _chain(self, start: int, table: list[int]) -> list[int]:
        """Follow a sector chain, refusing to loop.

        A `visited` set is the point: a malformed or crafted file can
        contain a cycle, and following it would spin the request forever.
        """
        out: list[int] = []
        seen: set[int] = set()
        current = start
        while current < _CHAIN_END:
            if current in seen:
                raise MessageUnreadable("sector chain loops")
            if current >= len(table):
                raise MessageUnreadable("sector chain leaves the allocation table")
            if len(out) >= _MAX_CHAIN_SECTORS:
                raise MessageUnreadable("sector chain is implausibly long")
            seen.add(current)
            out.append(current)
            current = table[current]
        return out

    def _read_fat(self) -> list[int]:
        """The allocation table, including DIFAT-chained sectors.

        ⚠ THE FIRST VERSION STOPPED AT THE HEADER'S 109 ENTRIES and
        commented that the archive's messages do not need more. That was
        a guess, and measuring refuted it: **429 of 4,290 archived `.msg`
        files failed** with *"sector chain leaves the allocation table"* -
        every one a large message (12.9 MiB, 206 FAT sectors, 1 DIFAT
        sector). The header holds only the first 109 FAT sector ids; past
        that they continue in a DIFAT chain, and a reader that ignores it
        silently loses the biggest files in the category. Never assert
        what a format "does not need" without parsing the whole corpus.
        """
        count = _u32(self._data, 44)
        per_sector = self._sector_size // 4
        sectors: list[int] = []

        # The 109 ids carried in the header.
        for index in range(min(count, 109)):
            sector = _u32(self._data, 76 + 4 * index)
            if sector >= _CHAIN_END:
                break
            sectors.append(sector)

        # Then the DIFAT chain, each of whose sectors holds
        # (per_sector - 1) FAT ids plus a pointer to the next.
        difat = _u32(self._data, 68)
        difat_count = _u32(self._data, 72)
        seen: set[int] = set()
        while difat < _CHAIN_END and len(sectors) < count:
            if difat in seen or len(seen) > difat_count + 1:
                raise MessageUnreadable("DIFAT chain loops")
            seen.add(difat)
            block = self._sector_slice(difat)
            ids = struct.unpack_from(f"<{per_sector}I", block, 0)
            for sector in ids[:-1]:
                if sector >= _CHAIN_END:
                    break
                sectors.append(sector)
            difat = ids[-1]

        fat: list[int] = []
        for sector in sectors:
            fat.extend(struct.unpack_from(
                f"<{per_sector}I", self._sector_slice(sector), 0,
            ))
        if not fat:
            raise MessageUnreadable("no file allocation table")
        return fat

    def _read_mini_fat(self) -> list[int]:
        start = _u32(self._data, 60)
        if start >= _CHAIN_END:
            return []
        per_sector = self._sector_size // 4
        mini: list[int] = []
        for sector in self._chain(start, self._fat):
            mini.extend(struct.unpack_from(
                f"<{per_sector}I", self._sector_slice(sector), 0,
            ))
        return mini

    # -- directory ---------------------------------------------------------

    def _read_directory(self) -> dict[str, list[tuple[int, int]]]:
        """Map each entry name to its (start sector, size) pairs.

        A name may repeat - a message with several attachments has one
        `__substg1.0_3707001F` per attachment - so the value is a list,
        in the order the directory lists them.
        """
        start = _u32(self._data, 48)
        entries: dict[str, list[tuple[int, int]]] = {}
        self._root: tuple[int, int] | None = None
        seen = 0
        for sector in self._chain(start, self._fat):
            block = self._sector_slice(sector)
            for index in range(self._sector_size // _DIR_ENTRY_SIZE):
                if seen >= _MAX_DIR_ENTRIES:
                    raise MessageUnreadable("implausibly many directory entries")
                seen += 1
                base = index * _DIR_ENTRY_SIZE
                name_len = _u16(block, base + 64)
                if not 0 < name_len <= _MAX_NAME_BYTES:
                    continue
                name = block[base:base + name_len - 2].decode(
                    "utf-16-le", "replace",
                )
                entry_type = block[base + 66]
                entry_start = _u32(block, base + 116)
                entry_size = _u64(block, base + 120)
                if entry_type == 5:  # root storage: holds the mini stream
                    self._root = (entry_start, entry_size)
                elif entry_type == 2:  # a stream
                    entries.setdefault(name, []).append((entry_start, entry_size))
        if not entries:
            raise MessageUnreadable("compound file holds no streams")
        return entries

    def _read_mini_stream(self) -> bytes:
        if self._root is None:
            return b""
        start, size = self._root
        if start >= _CHAIN_END or size == 0:
            return b""
        joined = b"".join(
            self._sector_slice(s) for s in self._chain(start, self._fat)
        )
        return joined[:size]

    # -- public ------------------------------------------------------------

    def stream(self, name: str, occurrence: int = 0) -> bytes | None:
        """The bytes of one named stream, or None when it is absent."""
        found = self._entries.get(name)
        if not found or occurrence >= len(found):
            return None
        start, size = found[occurrence]
        if size == 0:
            return b""
        if size < self._mini_cutoff:
            chunks = [
                self._mini_stream[c * _MINI_SECTOR_SIZE:(c + 1) * _MINI_SECTOR_SIZE]
                for c in self._chain(start, self._mini_fat)
            ]
        else:
            chunks = [self._sector_slice(s) for s in self._chain(start, self._fat)]
        return b"".join(chunks)[:size]

    def count(self, name: str) -> int:
        return len(self._entries.get(name, ()))


def _text(raw: bytes | None) -> str | None:
    """Decode a MAPI Unicode property, trimming trailing NULs.

    Outlook NUL-terminates some of these (measured: the `To` stream of
    the FBL1N_1885 voucher message ends `\\x00`), and a stray NUL would
    render as a replacement glyph in the browser.
    """
    if raw is None:
        return None
    value = raw.decode("utf-16-le", "replace").replace("\x00", "").strip()
    return value or None


def _sent_at(headers: str | None) -> datetime | None:
    """The send time, taken from the RFC 822 `Date:` header.

    Read from the headers rather than a MAPI time property deliberately:
    the header is the time the message really carried, and parsing it
    with `email.utils` avoids re-implementing a date format. A header
    that cannot be parsed yields None - never a guessed date, which
    would be an invented business fact.
    """
    if not headers:
        return None
    from email.utils import parsedate_to_datetime

    for line in headers.splitlines():
        if line.lower().startswith("date:"):
            try:
                parsed = parsedate_to_datetime(line[5:].strip())
            except (TypeError, ValueError):
                return None
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=UTC)
            return parsed
    return None


def read_message(data: bytes) -> OutlookMessage:
    """Read an archived `.msg`, or raise `MessageUnreadable`.

    Never returns a partially-true message: if the container cannot be
    walked, the caller is told so and falls back to offering the file as
    a download.
    """
    compound = _Compound(data)

    body_raw = compound.stream(f"__substg1.0_{_TAG_BODY}")
    body = _text(body_raw)
    truncated = False
    if body is not None and len(body) > MAX_TEXT_CHARS:
        body = body[:MAX_TEXT_CHARS]
        truncated = True

    sender = _text(compound.stream(f"__substg1.0_{_TAG_SENDER_NAME}"))
    if sender is None:
        sender = _text(compound.stream(f"__substg1.0_{_TAG_SENDER_EMAIL}"))

    headers = _text(compound.stream(f"__substg1.0_{_TAG_HEADERS}"))

    names: list[EmbeddedAttachment] = []
    for tag in (_TAG_ATTACH_NAME, _TAG_ATTACH_NAME_SHORT):
        total = compound.count(f"__substg1.0_{tag}")
        for index in range(total):
            name = _text(compound.stream(f"__substg1.0_{tag}", index))
            if name and all(name != a.filename for a in names):
                names.append(EmbeddedAttachment(filename=name, size_bytes=None))
        if names:
            break  # the long name is authoritative; do not mix the two

    message = OutlookMessage(
        subject=_text(compound.stream(f"__substg1.0_{_TAG_SUBJECT}")),
        sender=sender,
        recipients=_text(compound.stream(f"__substg1.0_{_TAG_TO}")),
        cc=_text(compound.stream(f"__substg1.0_{_TAG_CC}")),
        sent_at=_sent_at(headers),
        body=body,
        attachments=tuple(names),
        body_truncated=truncated,
    )
    # A container we could walk but that yielded nothing readable is not
    # a message; say so rather than render an empty window.
    if message.subject is None and message.body is None and message.sender is None:
        raise MessageUnreadable("no subject, sender or body could be read")
    return message
