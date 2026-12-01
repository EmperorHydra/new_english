// Optional offline adapter to VS Code Copilot's installed tokenizer worker.
const fs = require("node:fs");
const path = require("node:path");
const { Worker } = require("node:worker_threads");

async function main() {
    const directory = path.resolve(process.argv[2]);
    const payloads = JSON.parse(fs.readFileSync(0, "utf8"));
    const worker = new Worker(path.join(directory, "tikTokenizerWorker.js"));
    let nextId = 0;
    function call(fn, args) {
        return new Promise((resolve, reject) => {
            worker.once("message", reply => reply.err ? reject(reply.err) : resolve(reply.res));
            worker.postMessage({id: nextId++, fn, args});
        });
    }
    try {
        const vocabulary = path.join(directory, "o200k_base.tiktoken");
        const handle = await call("init", [vocabulary, "o200k_base", true]);
        const counts = {};
        for (const [name, text] of Object.entries(payloads)) {
            const ids = await call("encode", [handle, text, false]);
            counts[name] = ids.length;
        }
        process.stdout.write(JSON.stringify(counts));
    } finally {
        await worker.terminate();
    }
}

main().catch(error => {
    console.error(error.message || String(error));
    process.exitCode = 1;
});
