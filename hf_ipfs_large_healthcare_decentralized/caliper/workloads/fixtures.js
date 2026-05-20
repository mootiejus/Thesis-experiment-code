'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const DETAIL_FIELDS = [
    'success',
    'record_id',
    'operation_index',
    'metadata_tx_ms',
    'object_io_ms',
    'hash_ms',
    'hash_verify_ms',
    'first_byte_ms',
    'end_to_end_ms',
    'upload_total_ms',
    'upload_commit_ms',
    'fixture_path',
    'fixture_profile',
    'file_ext',
    'actual_fixture_bytes',
    'serialized_record_bytes',
    'ipfs_add_cid',
    'ipfs_cat_bytes',
    'hash_match',
    'failure_stage',
    'ipfs_node',
    'sha256',
];

function msSince(start) {
    return Number(process.hrtime.bigint() - start) / 1_000_000;
}

function csvEscape(value) {
    if (value === undefined || value === null) {
        return '';
    }
    const text = String(value);
    if (/[",\r\n]/.test(text)) {
        return `"${text.replace(/"/g, '""')}"`;
    }
    return text;
}

function prepareDetailLog(logPath, workerIndex) {
    if (!logPath) {
        return;
    }
    fs.mkdirSync(path.dirname(logPath), { recursive: true });
    if (workerIndex === 0) {
        fs.writeFileSync(logPath, `${DETAIL_FIELDS.join(',')}\n`);
    }
}

function appendDetailLog(logPath, row) {
    if (!logPath) {
        return;
    }
    const line = DETAIL_FIELDS.map((field) => csvEscape(row[field])).join(',');
    fs.appendFileSync(logPath, `${line}\n`);
}

function operationIndex(workerIndex, totalWorkers, sequence) {
    return workerIndex + ((sequence - 1) * totalWorkers) + 1;
}

function fixturePath(recordType, targetBytes, index, fileExt) {
    return path.join('/workspace', 'generated', 'fixtures', recordType, String(targetBytes), `${String(index).padStart(6, '0')}.${fileExt}`);
}

function ensureFixture(filePath) {
    if (!fs.existsSync(filePath)) {
        throw new Error(`Missing fixture: ${filePath}`);
    }
    return fs.statSync(filePath);
}

function removeFixtureIfPresent(filePath) {
    fs.rmSync(filePath, { force: true });
}

function recordId(recordType, keyPrefix, index) {
    return `${recordType}:${keyPrefix}:${index}`;
}

function sha256File(filePath) {
    return new Promise((resolve, reject) => {
        const hash = crypto.createHash('sha256');
        const input = fs.createReadStream(filePath);
        input.on('data', (chunk) => hash.update(chunk));
        input.on('error', reject);
        input.on('end', () => resolve(hash.digest('hex')));
    });
}

function metadataSizeBytes(record) {
    return Buffer.byteLength(JSON.stringify(record), 'utf8');
}

module.exports = {
    DETAIL_FIELDS,
    appendDetailLog,
    ensureFixture,
    fixturePath,
    metadataSizeBytes,
    msSince,
    operationIndex,
    prepareDetailLog,
    recordId,
    removeFixtureIfPresent,
    sha256File,
};
