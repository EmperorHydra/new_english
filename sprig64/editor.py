"""Apply a transaction to stable record IDs, validating the complete result."""
from .arm64 import assemble
from .codec import as_row, from_row, is_binary, json_lines, record_id, unpack
from .errors import Fault


def edit(data, source, changes, patch_name):
    # Keep raw JSON rows editable even when the operand being repaired is invalid.
    if is_binary(data, source):
        rows = [(as_row(r), {**r.where, "file": source}) for r in unpack(data)]
    else:
        rows = [(row, {"line": n, "file": source}) for n, row in json_lines(data)]
    ids = []
    entries = {}
    for i, (row, where) in enumerate(rows):
        try:
            if not isinstance(row, list) or not row:
                raise Fault("record", "an editable record requires an ID")
            rid = record_id(row[0])
            if rid in entries:
                raise Fault("duplicate_id", f"ambiguous record ID {rid}", record=rid)
        except Fault as error:
            raise error.at(index=i, **where)
        ids.append(rid)
        entries[rid] = (row, where)
    try:
        for line, patch in json_lines(changes):
            where = {"file": patch_name, "line": line}
            try:
                if not isinstance(patch, list) or len(patch) < 2:
                    raise Fault("patch", "expected [action, target_id, ...]")
                action, target = patch[:2]
                target = record_id(target)
                if target not in entries:
                    raise Fault("missing_record", f"record {target} does not exist", record=target)
                if action == "replace" and len(patch) >= 3:
                    entries[target] = ([target, *patch[2:]], where)
                elif action == "delete" and len(patch) == 2:
                    ids.remove(target)
                    del entries[target]
                elif action in ("before", "after") and len(patch) == 3:
                    row = patch[2]
                    if not isinstance(row, list) or len(row) < 2:
                        raise Fault("patch", "insertion requires a complete new record")
                    rid = record_id(row[0])
                    if rid in entries:
                        raise Fault("duplicate_id", f"record {rid} already exists", record=rid)
                    ids.insert(ids.index(target) + int(action == "after"), rid)
                    entries[rid] = (row, where)
                else:
                    raise Fault("patch", "use replace, delete, before or after with its documented operands")
            except Fault as error:
                raise error.at(**where)
    except Fault as error:
        raise error.at(file=patch_name)
    records = []
    for i, rid in enumerate(ids):
        row, where = entries[rid]
        records.append(from_row(row, {**where, "index": i}))
    assemble(records)
    return records
