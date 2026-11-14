"""Ordered JSON table cells and explicit axes, without duplicate-label record loss."""
from __future__ import annotations

import json
from typing import Any

import pandas as pd


def _json_scalar(value: Any) -> Any:
    if hasattr(value, 'item'):
        return value.item()
    raise ValueError('Table contains an unsupported scalar type')


def _json_label(value: Any) -> Any:
    if isinstance(value, (tuple, list)):
        return [_json_label(part) for part in value]
    return None if value is None or pd.isna(value) else value


def display_table_column(value: Any) -> str:
    """Use the normalized label so blank and multilevel headers display stably."""
    if isinstance(value, list):
        return ' / '.join(display_table_column(part) for part in value)
    return '' if value is None else str(value)


def encode_table(frame: pd.DataFrame) -> dict[str, Any]:
    """Keep every cell and axis label; normalize missing cells to an empty string."""
    normalized = frame.astype(object).where(frame.notna(), '')
    payload = normalized.to_dict(orient='tight')
    for key in ('columns', 'index', 'column_names', 'index_names'):
        payload[key] = [_json_label(value) for value in payload[key]]
    payload.update(format='ordered-v2',
                   column_multiindex=isinstance(frame.columns, pd.MultiIndex),
                   index_multiindex=isinstance(frame.index, pd.MultiIndex))
    return json.loads(json.dumps(payload, ensure_ascii=False, allow_nan=False, default=_json_scalar))


def _axis(labels: list, names: list, multiindex: bool) -> pd.Index:
    # JSON arrays representing tuple labels must become hashable labels again.
    def label(value: Any) -> Any:
        return tuple(label(part) for part in value) if isinstance(value, list) else value

    values = [label(value) for value in labels]
    if multiindex:
        if not names or any(not isinstance(value, tuple) or len(value) != len(names) for value in values):
            raise ValueError('Serialized table axis levels are inconsistent')
        if not values:
            return pd.MultiIndex.from_arrays([[] for _ in names], names=[label(n) for n in names])
        return pd.MultiIndex.from_tuples(values, names=[label(n) for n in names])
    if len(names) != 1:
        raise ValueError('Serialized table axis names are inconsistent')
    return pd.Index(values, name=label(names[0]), tupleize_cols=False)


def decode_table(payload: dict[str, Any]) -> pd.DataFrame:
    """Read ordered-v2 tables and the original cloud split-cell checkpoints."""
    columns, index, data = (payload.get(key) for key in ('columns', 'index', 'data'))
    if not all(isinstance(value, list) for value in (columns, index, data)):
        raise ValueError('Serialized table axes or cells are malformed')
    if len(data) != len(index) or any(not isinstance(row, list) or len(row) != len(columns) for row in data):
        raise ValueError('Serialized table cell dimensions are inconsistent')
    if 'format' not in payload:
        # Preserve the original pandas inference for immutable historical hashes.
        return pd.DataFrame(data, columns=columns, index=index)
    if payload['format'] != 'ordered-v2':
        raise ValueError('Unsupported serialized table format')
    names = [payload.get('column_names'), payload.get('index_names')]
    flags = [payload.get('column_multiindex'), payload.get('index_multiindex')]
    if any(not isinstance(value, list) for value in names) or any(type(value) is not bool for value in flags):
        raise ValueError('Serialized table axis metadata is malformed')
    return pd.DataFrame(data, columns=_axis(columns, names[0], flags[0]),
                        index=_axis(index, names[1], flags[1]), dtype=object)


def legacy_table_hash_data(frame: pd.DataFrame | None) -> dict[str, Any] | None:
    """Recreate only historical hash material, never an API or persistence payload.

    Old hashes used last-label-wins dictionaries. Keep those immutable identities
    without emitting pandas warnings; all actual table serialization uses cells.
    """
    if frame is None or frame.empty:
        return None
    normalized = frame.fillna('')
    return {'columns': [str(column) for column in frame.columns],
            'rows': [dict(zip(normalized.columns, row))
                     for row in normalized.itertuples(index=False, name=None)]}
