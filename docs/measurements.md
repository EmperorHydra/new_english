# Source loading and GPT authoring measurements

Measured on 2026-12-02 on an Apple M1 MacBook Air running macOS 26.6.2, native ARM64 Python 3.15.2 and macOS SDK 13.3. The real program computes and prints the unsigned sum of the bytes of an argument. A second workload generates a 4,102-record arithmetic module to exercise a larger source file.

## Serialized bytes and load time

| Workload | Representation | File bytes | Median warm load | P10–P90 |
| --- | --- | ---: | ---: | ---: |
| Checksum, 63 records | Packed `.s64` | 386 | 104.04 µs | 101.62–106.58 µs |
| | Compact numeric JSONL | 874 | 123.96 µs | 121.90–129.33 µs |
| | Compact mnemonic JSONL | 1,281 | 135.98 µs | 133.41–143.47 µs |
| Arithmetic, 4,102 records | Packed `.s64` | 25,386 | 7.537 ms | 7.423–8.052 ms |
| | Compact numeric JSONL | 66,468 | 8.313 ms | 8.199–8.729 ms |
| | Compact mnemonic JSONL | 113,599 | 10.731 ms | 10.473–11.005 ms |

Every representation has the same ordered IDs, opcodes and typed operands. Both text baselines use minified arrays with one newline per record. The harness verifies equality of all decoded records, warms each file three times, then rotates measurement order by sample. Each timed load opens, reads, decodes, validates operand types and checks ID uniqueness. The reported median and deciles describe batch means. The checksum run used 41 samples of 40 loads per format. The larger module used 21 samples of four.

These timings cover warm source ingestion in a running Python process. Code generation, executable launch, dynamic loading and cold-cache I/O are outside the timing interval. For the checksum, the packed source is 55.8% smaller than numeric JSONL and its measured median load is 16.1% shorter. Workload and host conditions affect the timings. The [checksum measurement](../benchmarks/m1-sumbytes.json) and [arithmetic measurement](../benchmarks/m1-arithmetic.json) contain the machine-readable results.

## Native artifact sizes

| Checksum artifact | Bytes |
| --- | ---: |
| A64 instruction stream, including frame and address expansions | 224 |
| Relocatable Mach-O object, including constants, symbols and relocations | 824 |
| Linked ARM64 executable on this SDK | 50,068 |

Both source representations generate the same object bytes. The executable links to libSystem and passed `codesign --verify` on the M1. Native execution printed `198` for `ABC`, `662` for `café` and `0` for the empty argument. Editing the accumulator seed changed the result for `ABC` to `199`.

## GPT authoring cost

| Exact text payload | Direction in an authoring session | `o200k_base` tokens |
| --- | --- | ---: |
| Entire mnemonic checksum program | Model writes | 603 |
| Entire numeric checksum program | Model writes | 534 |
| Replace the accumulator seed at record 32 | Model writes | 12 |
| Record 32 and its two neighbors from `inspect` | Model reads, if requested | 28 |
| Exact `spec li` response | Model reads, if requested | 115 |
| Entire mnemonic arithmetic workload | Model writes | 60,518 |
| Entire numeric arithmetic workload | Model writes | 48,227 |

The counter tokenizes the serialized text including its final newline. The optional read-side context in the checksum edit is 143 tokens if both tool responses are supplied. The same structured patch can target binary or text source. The tokenizer was the local VS Code Copilot `o200k_base` worker using its bundled vocabulary. A second adapter accepts the Python `tiktoken` implementation of that encoding. [OpenAI tokenizer definitions](https://github.com/openai/tiktoken/blob/main/tiktoken_ext/openai_public.py).

These are payload counts. Full session billing, prompt wrappers, reasoning, retries and task success require session traces and a specified model. The evaluation stage in the [plan](plan.md) covers those measurements.

## Reproduce

Run the following in the project directory. The inspection and schema queries capture the optional input context used above.

```sh
mkdir -p build
./sprig inspect examples/sumbytes.s64 --id 32 --context 1 > build/seed-context.jsonl
./sprig spec li > build/li-spec.json
tokenizer_dir='/Applications/Visual Studio Code.app/Contents/Resources/app/extensions/copilot/dist'
./sprig bench examples/sumbytes.s64 --samples 41 --batch 40 \
  --patch examples/start-at-one.patch.jsonl \
  --context build/seed-context.jsonl --context build/li-spec.json \
  --vscode-tokenizer "$tokenizer_dir"
python3 benchmarks/arithmetic.py | ./sprig bench - --samples 21 --batch 4 \
  --vscode-tokenizer "$tokenizer_dir"
```

`--tiktoken` selects an installed Python tokenizer. Omitting both tokenizer options still measures file sizes, latency and authored UTF-8 bytes. The reported token map is empty when counting is disabled.
