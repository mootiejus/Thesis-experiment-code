'use strict';

const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const https = require('https');
const path = require('path');

function msSince(start) {
    return Number(process.hrtime.bigint() - start) / 1_000_000;
}

function clientFor(protocol) {
    if (protocol === 'http:') {
        return http;
    }
    if (protocol === 'https:') {
        return https;
    }
    throw new Error(`Unsupported IPFS API protocol: ${protocol}`);
}

function requestText(apiBase, rpcPath, method = 'POST') {
    return new Promise((resolve, reject) => {
        const target = new URL(rpcPath, apiBase);
        const req = clientFor(target.protocol).request(target, { method }, (res) => {
            const chunks = [];
            res.on('data', (chunk) => chunks.push(chunk));
            res.on('end', () => {
                const body = Buffer.concat(chunks).toString('utf8');
                if (res.statusCode < 200 || res.statusCode >= 300) {
                    reject(new Error(`IPFS ${method} ${target.pathname} failed with ${res.statusCode}: ${body}`));
                    return;
                }
                resolve(body);
            });
        });
        req.on('error', reject);
        req.end();
    });
}

async function addFile(apiBase, filePath, options = {}) {
    const stat = fs.statSync(filePath);
    const boundary = `----hf-ipfs-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    const filename = path.basename(filePath);
    const pin = options.pin === false ? 'false' : 'true';
    const cidVersion = Number(options.cidVersion || 1);
    const chunker = options.chunker || 'size-262144';
    const rpcPath = `/api/v0/add?cid-version=${cidVersion}&pin=${pin}&progress=false&chunker=${encodeURIComponent(chunker)}`;
    const target = new URL(rpcPath, apiBase);
    const preamble = Buffer.from(
        `--${boundary}\r\n` +
        `Content-Disposition: form-data; name="file"; filename="${filename}"\r\n` +
        'Content-Type: application/octet-stream\r\n\r\n',
        'utf8',
    );
    const trailer = Buffer.from(`\r\n--${boundary}--\r\n`, 'utf8');
    const contentLength = preamble.length + stat.size + trailer.length;

    const responseText = await new Promise((resolve, reject) => {
        const req = clientFor(target.protocol).request(target, {
            method: 'POST',
            headers: {
                'Content-Type': `multipart/form-data; boundary=${boundary}`,
                'Content-Length': contentLength,
            },
        }, (res) => {
            const chunks = [];
            res.on('data', (chunk) => chunks.push(chunk));
            res.on('end', () => {
                const body = Buffer.concat(chunks).toString('utf8');
                if (res.statusCode < 200 || res.statusCode >= 300) {
                    reject(new Error(`IPFS add failed with ${res.statusCode}: ${body}`));
                    return;
                }
                resolve(body);
            });
        });
        req.on('error', reject);
        req.write(preamble);
        const input = fs.createReadStream(filePath);
        input.on('error', reject);
        input.on('end', () => req.end(trailer));
        input.pipe(req, { end: false });
    });

    const lines = responseText.trim().split(/\r?\n/).filter(Boolean);
    const parsed = lines.map((line) => JSON.parse(line));
    const final = parsed[parsed.length - 1];
    if (!final || !final.Hash) {
        throw new Error(`IPFS add response did not include a CID: ${responseText}`);
    }
    return {
        cid: final.Hash,
        name: final.Name || filename,
        size: Number(final.Size || stat.size),
        response: final,
    };
}

async function catAndHash(apiBase, cid) {
    const target = new URL(`/api/v0/cat?arg=${encodeURIComponent(cid)}&progress=false`, apiBase);
    const hash = crypto.createHash('sha256');

    return new Promise((resolve, reject) => {
        const requestStart = process.hrtime.bigint();
        const req = clientFor(target.protocol).request(target, { method: 'POST' }, (res) => {
            if (res.statusCode < 200 || res.statusCode >= 300) {
                const chunks = [];
                res.on('data', (chunk) => chunks.push(chunk));
                res.on('end', () => {
                    reject(new Error(`IPFS cat failed with ${res.statusCode}: ${Buffer.concat(chunks).toString('utf8')}`));
                });
                return;
            }

            let bytes = 0;
            let firstByteMs = null;
            let hashNs = 0n;
            res.on('data', (chunk) => {
                if (firstByteMs === null) {
                    firstByteMs = msSince(requestStart);
                }
                bytes += chunk.length;
                const hashStart = process.hrtime.bigint();
                hash.update(chunk);
                hashNs += process.hrtime.bigint() - hashStart;
            });
            res.on('error', reject);
            res.on('end', () => {
                resolve({
                    bytes,
                    sha256: hash.digest('hex'),
                    firstByteMs: firstByteMs === null ? msSince(requestStart) : firstByteMs,
                    hashMs: Number(hashNs) / 1_000_000,
                });
            });
        });
        req.on('error', reject);
        req.end();
    });
}

module.exports = {
    addFile,
    catAndHash,
    requestText,
};
