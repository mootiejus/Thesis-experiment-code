'use strict';

const fs = require('fs');
const path = require('path');
const { WorkloadModuleBase } = require('@hyperledger/caliper-core');
const { buildRecord, serializeRecord } = require('./records');
const { requestSucceeded } = require('./status');

class ReadWorkload extends WorkloadModuleBase {
    async initializeWorkloadModule(workerIndex, totalWorkers, roundIndex, roundArguments, sutAdapter, sutContext) {
        await super.initializeWorkloadModule(workerIndex, totalWorkers, roundIndex, roundArguments, sutAdapter, sutContext);
        this.recordType = roundArguments.recordType;
        this.targetBytes = Number(roundArguments.targetBytes);
        this.createFunction = roundArguments.createFunction;
        this.readFunction = roundArguments.readFunction;
        this.contractId = roundArguments.contractId;
        this.invokerIdentity = roundArguments.invokerIdentity || 'User1';
        this.invokerMspId = roundArguments.invokerMspId || 'Org1MSP';
        this.requestTimeoutSeconds = Number(roundArguments.requestTimeoutSeconds || 300);
        this.keyPrefix = roundArguments.keyPrefix;
        this.preloadRows = Number(roundArguments.preloadRows);
        this.latencyLogPath = roundArguments.latencyLogPath;
        this.sequence = 0;
        if (this.latencyLogPath) {
            fs.mkdirSync(path.dirname(this.latencyLogPath), { recursive: true });
            fs.writeFileSync(this.latencyLogPath, '');
        }
        if (this.workerIndex === 0) {
            await this.preloadRecords();
        }
    }

    async preloadRecords() {
        for (let index = 1; index <= this.preloadRows; index += 1) {
            const record = buildRecord(this.recordType, this.targetBytes, index, this.keyPrefix);
            const result = await this.sutAdapter.sendRequests({
                contractId: this.contractId,
                contractFunction: this.createFunction,
                invokerIdentity: this.invokerIdentity,
                invokerMspId: this.invokerMspId,
                contractArguments: [serializeRecord(record)],
                readOnly: false,
                timeout: this.requestTimeoutSeconds
            });
            if (!requestSucceeded(result)) {
                throw new Error(`Preload create failed for ${record.record_id}`);
            }
        }
    }

    async submitTransaction() {
        this.sequence += 1;
        const rowIndex = ((this.sequence - 1) % this.preloadRows) + 1;
        const recordId = `${this.recordType}:${this.keyPrefix}:${rowIndex}`;
        const start = process.hrtime.bigint();
        try {
            const result = await this.sutAdapter.sendRequests({
                contractId: this.contractId,
                contractFunction: this.readFunction,
                invokerIdentity: this.invokerIdentity,
                invokerMspId: this.invokerMspId,
                contractArguments: [recordId],
                readOnly: true,
                timeout: this.requestTimeoutSeconds
            });
            const success = requestSucceeded(result);
            this.recordLatency(start, success);
            return result;
        } catch (err) {
            this.recordLatency(start, false);
            throw err;
        }
    }

    recordLatency(start, success) {
        if (!this.latencyLogPath) {
            return;
        }
        const elapsedMs = Number(process.hrtime.bigint() - start) / 1_000_000;
        fs.appendFileSync(this.latencyLogPath, `${success ? '1' : '0'},${elapsedMs.toFixed(6)}\n`);
    }
}

function createWorkloadModule() {
    return new ReadWorkload();
}

module.exports.createWorkloadModule = createWorkloadModule;
