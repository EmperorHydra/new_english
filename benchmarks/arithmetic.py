"""Emit a deterministic larger module for the source loading benchmark."""
import json


def operations():
    yield ["func", "main"]
    yield ["li", "x0", 1]
    yield ["li", "x2", 3]
    yield ["li", "x3", 0]
    for i in range(1024):
        yield ["addi", "x0", "x0", i]
        yield ["mul", "x0", "x0", "x2"]
        yield ["eor", "x3", "x3", "x0"]
        yield ["add", "x0", "x0", "x3"]
    yield ["ret"]
    yield ["end"]


if __name__ == "__main__":
    for rid, op in enumerate(operations(), 1):
        print(json.dumps([rid, *op], separators=(",", ":")))
