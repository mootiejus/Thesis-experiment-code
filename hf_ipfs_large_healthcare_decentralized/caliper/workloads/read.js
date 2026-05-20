'use strict';

const { WorkloadModuleBase } = require('@hyperledger/caliper-core');
const { addFile, catAndHash } = require('./ipfs_client');
const { requestSucceeded } = require('./status');
const {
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
} = require('./fixtures');

class ReadWorkload extends WorkloadModuleBase {
    async initializeWorkloadModule(workerIndex, totalWorkers, roundIndex, roundArguments, sutAdapter, sutContext) {
        await super.initializeWorkloadModule(workerIndex, totalWorkers, roundIndex, roundArguments, sutAdapter, sutContext);
        this.recordType = roundArguments.recordType;
        this.fixtureProfile = roundArguments.fixtureProfile;
        this.fileExt = roundArguments.fileExt;
        this.targetBytes = Number(roundArguments.targetBytes);
        this.contractId = roundArguments.contractId;
        this.createFunction = roundArguments.createFunction;
        this.readFunction = roundArguments.readFunction;
        this.uploadInvokerIdentity = roundArguments.uploadInvokerIdentity || 'User1';
        this.uploadInvokerMspId = roundArguments.uploadInvokerMspId || 'Org1MSP';
        this.readInvokerIdentity = roundArguments.readInvokerIdentity || 'User1';
        this.readInvokerMspId = roundArguments.readInvokerMspId || 'Org2MSP';
        this.requestTimeoutSeconds = Number(roundArguments.requestTimeoutSeconds || 900);
        this.keyPrefix = roundArguments.keyPrefix;
        this.preloadRows = Number(roundArguments.preloadRows);
        this.latencyLogPath = roundArguments.latencyLogPath;
        this.ipfsUploadApi = roundArguments.ipfsUploadApi;
        this.ipfsReadApi = roundArguments.ipfsReadApi;
        this.ipfsUploadNode = roundArguments.ipfsUploadNode || 'ipfs0.org1';
        this.ipfsReadNode = roundArguments.ipfsReadNode || 'ipfs1.org2';
        this.cidVersion = Number(roundArguments.cidVersion || 1);
        this.ipfsChunker = roundArguments.ipfsChunker || 'size-262144';
        this.sequence = 0;
        prepareDetailLog(this.latencyLogPath, this.workerIndex);
        if (this.workerIndex === 0) {
            await this.preloadRecords();
        }
    }

    async preloadRecords() {
        // Worker 0 preloads every record sequentially before any measured
        // read transaction starts. For the largest scenarios this is the
        // dominant single-threaded phase of the round (e.g. 10 x 1 GiB =
        // ~10 GiB pushed through Org1's kubo over a single HTTP connection
        // and then committed via 10 sequential Fabric submits). At those
        // sizes the preload can take several minutes, during which the
        // other workers sit idle waiting for the round to start. If you
        // see "worker did not become ready" errors at the 1 GiB scenario,
        // pre-validate by running a single-repeat 1 GiB scenario in
        // isolation first to confirm worker-init holds within Caliper's
        // round timeout.
        for (let index = 1; index <= this.preloadRows; index += 1) {
            const filePath = fixturePath(this.recordType, this.targetBytes, index, this.fileExt);
            const stat = ensureFixture(filePath);
            const sha256 = await sha256File(filePath);
            const addResult = await addFile(this.ipfsUploadApi, filePath, {
                cidVersion: this.cidVersion,
                pin: true,
                chunker: this.ipfsChunker,
            });
            const id = recordId(this.recordType, this.keyPrefix, index);
            const result = await this.sutAdapter.sendRequests({
                contractId: this.contractId,
                contractFunction: this.createFunction,
                invokerIdentity: this.uploadInvokerIdentity,
                invokerMspId: this.uploadInvokerMspId,
                contractArguments: [id, this.recordType, addResult.cid, sha256, String(stat.size)],
                readOnly: false,
                timeout: this.requestTimeoutSeconds,
            });
            if (!requestSucceeded(result)) {
                throw new Error(`Preload create failed for ${id}`);
            }
            removeFixtureIfPresent(filePath);
        }
    }

    async submitTransaction() {
        this.sequence += 1;
        const index = operationIndex(this.workerIndex, this.totalWorkers, this.sequence);
        const id = recordId(this.recordType, this.keyPrefix, index);
        const totalStart = process.hrtime.bigint();

        // Overshoot-skip path: see upload.js for the full rationale. If the
        // worker has run past the preloaded range under fixed-load
        // scheduling, log a non-fatal row and return cleanly so the round
        // can finish and produce a summary.
        if (index > this.preloadRows) {
            appendDetailLog(this.latencyLogPath, {
                success: 0,
                record_id: id,
                operation_index: index,
                metadata_tx_ms: '',
                object_io_ms: '',
                hash_ms: '',
                hash_verify_ms: '',
                first_byte_ms: '',
                end_to_end_ms: (Number(process.hrtime.bigint() - totalStart) / 1_000_000).toFixed(6),
                upload_total_ms: '',
                upload_commit_ms: '',
                fixture_path: fixturePath(this.recordType, this.targetBytes, index, this.fileExt),
                fixture_profile: this.fixtureProfile,
                file_ext: this.fileExt,
                actual_fixture_bytes: '',
                serialized_record_bytes: '',
                ipfs_add_cid: '',
                ipfs_cat_bytes: '',
                hash_match: '',
                failure_stage: 'overshoot_skip',
                ipfs_node: this.ipfsReadNode,
                sha256: '',
            });
            return null;
        }

        let logged = false;
        const row = {
            success: 0,
            record_id: id,
            operation_index: index,
            metadata_tx_ms: '',
            object_io_ms: '',
            hash_ms: '',
            hash_verify_ms: '',
            first_byte_ms: '',
            end_to_end_ms: '',
            upload_total_ms: '',
            upload_commit_ms: '',
            fixture_path: fixturePath(this.recordType, this.targetBytes, index, this.fileExt),
            fixture_profile: this.fixtureProfile,
            file_ext: this.fileExt,
            actual_fixture_bytes: '',
            serialized_record_bytes: '',
            ipfs_add_cid: '',
            ipfs_cat_bytes: '',
            hash_match: '',
            failure_stage: '',
            ipfs_node: this.ipfsReadNode,
            sha256: '',
        };

        try {
            const fabricStart = process.hrtime.bigint();
            const result = await this.sutAdapter.sendRequests({
                contractId: this.contractId,
                contractFunction: this.readFunction,
                invokerIdentity: this.readInvokerIdentity,
                invokerMspId: this.readInvokerMspId,
                contractArguments: [id],
                readOnly: true,
                timeout: this.requestTimeoutSeconds,
            });
            row.metadata_tx_ms = msSince(fabricStart).toFixed(6);
            if (!requestSucceeded(result)) {
                row.failure_stage = 'fabric_evaluate';
                row.end_to_end_ms = msSince(totalStart).toFixed(6);
                appendDetailLog(this.latencyLogPath, row);
                logged = true;
                return result;
            }

            const record = parseRecordResult(result);
            row.ipfs_add_cid = record.cid;
            row.sha256 = record.sha256;
            row.actual_fixture_bytes = record.size_bytes;
            row.serialized_record_bytes = metadataSizeBytes(record);

            const catStart = process.hrtime.bigint();
            const catResult = await catAndHash(this.ipfsReadApi, record.cid);
            row.object_io_ms = msSince(catStart).toFixed(6);
            row.first_byte_ms = catResult.firstByteMs.toFixed(6);
            row.ipfs_cat_bytes = catResult.bytes;
            row.hash_verify_ms = catResult.hashMs.toFixed(6);
            row.hash_match = catResult.sha256 === record.sha256 ? 'true' : 'false';
            row.end_to_end_ms = msSince(totalStart).toFixed(6);
            row.success = row.hash_match === 'true' && catResult.bytes === Number(record.size_bytes) ? 1 : 0;
            row.failure_stage = row.success ? 'none' : 'hash_verify';
            appendDetailLog(this.latencyLogPath, row);
            logged = true;
            if (!row.success) {
                throw new Error(`Hash or byte-count verification failed for ${id}`);
            }
            return result;
        } catch (err) {
            row.end_to_end_ms = msSince(totalStart).toFixed(6);
            if (!row.failure_stage) {
                row.failure_stage = inferFailureStage(row);
            }
            if (!logged) {
                appendDetailLog(this.latencyLogPath, row);
            }
            throw err;
        }
    }
}

function parseRecordResult(result) {
    const selected = Array.isArray(result) ? result[0] : result;
    if (selected && typeof selected.GetResult === 'function') {
        return parseRecordPayload(selected.GetResult());
    }
    if (selected && typeof selected.getResult === 'function') {
        return parseRecordPayload(selected.getResult());
    }
    const payload = selected && Object.prototype.hasOwnProperty.call(selected, 'result') ? selected.result : selected;
    return parseRecordPayload(payload);
}

function parseRecordPayload(payload) {
    if (Buffer.isBuffer(payload)) {
        return normalizeRecord(JSON.parse(payload.toString('utf8')));
    }
    if (payload instanceof Uint8Array) {
        return normalizeRecord(JSON.parse(Buffer.from(payload).toString('utf8')));
    }
    if (typeof payload === 'string') {
        return normalizeRecord(JSON.parse(payload));
    }
    if (payload && Buffer.isBuffer(payload.payload)) {
        return normalizeRecord(JSON.parse(payload.payload.toString('utf8')));
    }
    if (payload && typeof payload === 'object') {
        return normalizeRecord(payload);
    }
    throw new Error(`Could not parse Fabric read result: ${String(payload)}`);
}

function normalizeRecord(record) {
    return {
        record_id: record.record_id || record.RecordID,
        type: record.type || record.Type,
        cid: record.cid || record.CID,
        sha256: record.sha256 || record.SHA256,
        size_bytes: Number(record.size_bytes || record.SizeBytes),
        owner_msp: record.owner_msp || record.OwnerMSP,
        timestamp: Number(record.timestamp || record.Timestamp),
    };
}

function inferFailureStage(row) {
    if (!row.metadata_tx_ms) {
        return 'fabric_evaluate';
    }
    if (!row.ipfs_cat_bytes) {
        return 'ipfs_cat';
    }
    return 'hash_verify';
}

function createWorkloadModule() {
    return new ReadWorkload();
}

module.exports.createWorkloadModule = createWorkloadModule;
