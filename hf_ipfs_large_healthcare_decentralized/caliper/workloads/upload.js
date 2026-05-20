'use strict';

const fs = require('fs');
const { WorkloadModuleBase } = require('@hyperledger/caliper-core');
const { addFile } = require('./ipfs_client');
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

class UploadWorkload extends WorkloadModuleBase {
    async initializeWorkloadModule(workerIndex, totalWorkers, roundIndex, roundArguments, sutAdapter, sutContext) {
        await super.initializeWorkloadModule(workerIndex, totalWorkers, roundIndex, roundArguments, sutAdapter, sutContext);
        this.recordType = roundArguments.recordType;
        this.fixtureProfile = roundArguments.fixtureProfile;
        this.fileExt = roundArguments.fileExt;
        this.targetBytes = Number(roundArguments.targetBytes);
        this.contractId = roundArguments.contractId;
        this.createFunction = roundArguments.createFunction;
        this.invokerIdentity = roundArguments.invokerIdentity || 'User1';
        this.invokerMspId = roundArguments.invokerMspId || 'Org1MSP';
        this.requestTimeoutSeconds = Number(roundArguments.requestTimeoutSeconds || 900);
        this.keyPrefix = roundArguments.keyPrefix;
        this.latencyLogPath = roundArguments.latencyLogPath;
        this.ipfsApi = roundArguments.ipfsUploadApi;
        this.ipfsNode = roundArguments.ipfsUploadNode || 'ipfs0.org1';
        this.cidVersion = Number(roundArguments.cidVersion || 1);
        this.ipfsChunker = roundArguments.ipfsChunker || 'size-262144';
        this.sequence = 0;
        prepareDetailLog(this.latencyLogPath, this.workerIndex);
    }

    async submitTransaction() {
        this.sequence += 1;
        const index = operationIndex(this.workerIndex, this.totalWorkers, this.sequence);
        const filePath = fixturePath(this.recordType, this.targetBytes, index, this.fileExt);
        const id = recordId(this.recordType, this.keyPrefix, index);
        const totalStart = process.hrtime.bigint();

        // Caliper's fixed-load rate controller does not synchronise its
        // "stop submitting" signal across workers. After txNumber is hit,
        // each worker may grab one or two more transactions off its queue
        // before the stop reaches it. If we throw here (e.g. via
        // ensureFixture), Caliper treats it as an unexpected error,
        // terminates the worker, and aborts the round before any summary
        // is produced -- which means we lose all the *real* successful
        // transactions in this round too. Detect the overshoot upfront
        // and return cleanly with a non-fatal failure row so Caliper can
        // finish, write its summary table, and let the parser distinguish
        // these "overshoot_skip" rows from real failures.
        if (!fs.existsSync(filePath)) {
            const skipRow = makeOvershootRow(id, index, filePath, this.fixtureProfile, this.fileExt, this.ipfsNode, totalStart);
            appendDetailLog(this.latencyLogPath, skipRow);
            return null;
        }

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
            fixture_path: filePath,
            fixture_profile: this.fixtureProfile,
            file_ext: this.fileExt,
            actual_fixture_bytes: '',
            serialized_record_bytes: '',
            ipfs_add_cid: '',
            ipfs_cat_bytes: '',
            hash_match: '',
            failure_stage: '',
            ipfs_node: this.ipfsNode,
            sha256: '',
        };

        try {
            const stat = ensureFixture(filePath);
            row.actual_fixture_bytes = stat.size;

            const hashStart = process.hrtime.bigint();
            const sha256 = await sha256File(filePath);
            row.hash_ms = msSince(hashStart).toFixed(6);
            row.sha256 = sha256;

            const ipfsStart = process.hrtime.bigint();
            const addResult = await addFile(this.ipfsApi, filePath, {
                cidVersion: this.cidVersion,
                pin: true,
                chunker: this.ipfsChunker,
            });
            row.object_io_ms = msSince(ipfsStart).toFixed(6);
            row.ipfs_add_cid = addResult.cid;

            // serialized_record_bytes is an *estimate* of the on-ledger
            // record size. We use the current wall-clock timestamp here
            // (close to what the Fabric proposal will carry) so the byte
            // count reflects a realistic Unix-second value rather than a
            // hardcoded one. The chaincode rewrites the timestamp from
            // ctx.GetStub().GetTxTimestamp(), so this client-side number is
            // not authoritative -- it differs from the actual stored size
            // by at most a few bytes (timestamp digits, msp_id length).
            // Document this approximation when reporting results.
            const record = {
                record_id: id,
                type: this.recordType,
                cid: addResult.cid,
                sha256,
                size_bytes: stat.size,
                owner_msp: this.invokerMspId,
                timestamp: Math.floor(Date.now() / 1000),
            };
            row.serialized_record_bytes = metadataSizeBytes(record);

            const fabricStart = process.hrtime.bigint();
            const result = await this.sutAdapter.sendRequests({
                contractId: this.contractId,
                contractFunction: this.createFunction,
                invokerIdentity: this.invokerIdentity,
                invokerMspId: this.invokerMspId,
                contractArguments: [id, this.recordType, addResult.cid, sha256, String(stat.size)],
                readOnly: false,
                timeout: this.requestTimeoutSeconds,
            });
            row.upload_commit_ms = msSince(fabricStart).toFixed(6);
            row.metadata_tx_ms = row.upload_commit_ms;
            row.end_to_end_ms = msSince(totalStart).toFixed(6);
            row.upload_total_ms = row.end_to_end_ms;
            row.success = requestSucceeded(result) ? 1 : 0;
            row.failure_stage = row.success ? 'none' : 'fabric_submit';
            appendDetailLog(this.latencyLogPath, row);
            if (row.success) {
                removeFixtureIfPresent(filePath);
            }
            return result;
        } catch (err) {
            row.end_to_end_ms = msSince(totalStart).toFixed(6);
            row.upload_total_ms = row.end_to_end_ms;
            if (!row.failure_stage) {
                row.failure_stage = inferFailureStage(row);
            }
            appendDetailLog(this.latencyLogPath, row);
            throw err;
        }
    }
}

function inferFailureStage(row) {
    if (!row.actual_fixture_bytes) {
        return 'fixture_read';
    }
    if (!row.sha256) {
        return 'hash';
    }
    if (!row.ipfs_add_cid) {
        return 'ipfs_add';
    }
    return 'fabric_submit';
}

function makeOvershootRow(id, index, filePath, profile, ext, ipfsNode, totalStart) {
    return {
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
        fixture_path: filePath,
        fixture_profile: profile,
        file_ext: ext,
        actual_fixture_bytes: '',
        serialized_record_bytes: '',
        ipfs_add_cid: '',
        ipfs_cat_bytes: '',
        hash_match: '',
        failure_stage: 'overshoot_skip',
        ipfs_node: ipfsNode,
        sha256: '',
    };
}

function createWorkloadModule() {
    return new UploadWorkload();
}

module.exports.createWorkloadModule = createWorkloadModule;
