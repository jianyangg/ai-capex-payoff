"""Pack a run of text pieces, in order, into chunks of at most a set number of characters.

Why this exists: the LLM reads one labelling unit at a time, and every unit
must fit within llm.unit_char_cap characters, whichever source it comes
from. Two places cut text to that size:

- the Spark job (src/spark/extract_ai_passages.py) packs neighbouring
  paragraphs of a filing into passages;
- src/llm/build_units.py packs the sentences of a long earnings-call
  speaker turn into pieces.

Both are the same problem, "pack pieces in order without passing the cap",
so both call pack_pieces below. One function means one rule for where a
unit may end and one rule for what is lost when a piece is too long.
"""

from typing import NamedTuple


class Chunk(NamedTuple):
    """One packed chunk of text."""

    first_piece: int  # index, within the pieces given, of the chunk's first piece
    text: str
    truncated: bool  # True if the chunk is one piece longer than the cap, cut at the cap


def close_chunk(first_piece: int, pieces: list[str], joiner: str, char_cap: int) -> Chunk:
    """Join the pieces of one chunk, cutting the text only if it must be.

    pack_pieces never lets a chunk of two or more pieces pass the cap, so the
    cut can only hit a chunk that is one oversized piece.
    """
    text = joiner.join(pieces)
    return Chunk(first_piece, text[:char_cap], len(text) > char_cap)


def pack_pieces(pieces: list[str], char_cap: int, joiner: str) -> list[Chunk]:
    """Pack `pieces`, in order, into chunks of at most `char_cap` characters.

    Greedy packing: keep adding pieces to the current chunk, and start a new
    chunk when the next piece would push it over the cap. Each piece lands
    in exactly one chunk and none is skipped, so the only text ever lost is
    the end of a piece that is longer than the cap all by itself.

    `joiner` goes between two pieces of the same chunk and counts towards
    the cap. Filing paragraphs are joined with a space; call sentences keep
    their own trailing whitespace and are joined with "" (see build_units.py).

    Example with a cap of 10 characters, joiner " " and pieces "aaaa",
    "bbbb", "cccc": "aaaa bbbb" is 9 characters and fits; adding " cccc"
    would make 14, so "cccc" starts the second chunk.
    """
    chunks: list[Chunk] = []
    chunk: list[str] = []
    chunk_start = 0
    chunk_chars = 0
    for index, piece in enumerate(pieces):
        chars_if_added = chunk_chars + len(joiner) + len(piece)
        if chunk and chars_if_added > char_cap:
            chunks.append(close_chunk(chunk_start, chunk, joiner, char_cap))
            chunk = []
        if not chunk:
            chunk_start, chunk_chars = index, len(piece)
        else:
            chunk_chars = chars_if_added
        chunk.append(piece)
    chunks.append(close_chunk(chunk_start, chunk, joiner, char_cap))
    return chunks
