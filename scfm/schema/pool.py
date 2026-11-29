"""Load the probed schema at runtime — no protoc, no generated code. §10.2."""
from __future__ import annotations

from google.protobuf import descriptor_pool, message_factory

from scfm.schema.probe import Files


class SchemaError(Exception):
    pass


def load_pool(files: Files) -> descriptor_pool.DescriptorPool:
    """Add files in dependency order (the exe stores them in any order)."""
    pool = descriptor_pool.DescriptorPool()
    pending = dict(files)
    while pending:
        ready = [n for n, f in pending.items() if all(d not in pending for d in f.dependency)]
        if not ready:
            raise SchemaError(f"circular imports among {sorted(pending)}")
        for name in ready:
            fdp = pending.pop(name)
            missing = [d for d in fdp.dependency if d not in files]
            if missing:
                raise SchemaError(f"{name} imports {missing}, not found in the exe")
            pool.AddSerializedFile(fdp.SerializeToString())
    return pool


def message_class(pool: descriptor_pool.DescriptorPool, full_name: str):
    return message_factory.GetMessageClass(pool.FindMessageTypeByName(full_name))
