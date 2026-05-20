'use strict';

function callBoolean(status, methodName) {
    if (status && typeof status[methodName] === 'function') {
        return Boolean(status[methodName]());
    }
    return undefined;
}

function txStatusSucceeded(status) {
    if (!status) {
        return false;
    }

    const knownMethods = ['IsSuccessful', 'isSuccessful', 'IsSuccess', 'isSuccess'];
    for (const methodName of knownMethods) {
        const result = callBoolean(status, methodName);
        if (result !== undefined) {
            return result;
        }
    }

    if (typeof status.GetStatus === 'function') {
        const value = String(status.GetStatus()).toLowerCase();
        return value === 'success' || value === 'successful';
    }

    if (Object.prototype.hasOwnProperty.call(status, 'status')) {
        const value = String(status.status).toLowerCase();
        return value === 'success' || value === 'successful';
    }

    if (Object.prototype.hasOwnProperty.call(status, 'result') && Object.prototype.hasOwnProperty.call(status, 'status')) {
        const value = String(status.result).toLowerCase();
        return value === 'success' || value === 'successful';
    }

    // Fail-closed: if none of the known TxStatus accessors match, we cannot
    // confirm success. Returning true here would mask real Caliper API
    // changes (e.g., a connector version bump that renames the success
    // accessor) as silent green metrics. A clear failure surfaces in the
    // smoke test instead.
    console.error('[status.js] no known success accessor on TxStatus object; treating as failure', Object.keys(status || {}));
    return false;
}

function requestSucceeded(result) {
    const statuses = Array.isArray(result) ? result : [result];
    return statuses.every(txStatusSucceeded);
}

module.exports.requestSucceeded = requestSucceeded;
