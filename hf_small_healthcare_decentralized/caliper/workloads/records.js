'use strict';

const ASCII = 'ascii';

function makeFiller(prefix, length) {
    if (length <= 0) {
        return '';
    }
    const chunk = `${prefix.toUpperCase()}|`;
    const pieces = [];
    let total = 0;
    let index = 0;
    while (total < length) {
        const piece = `${chunk}${String(index).padStart(8, '0')}|`;
        pieces.push(piece);
        total += Buffer.byteLength(piece, ASCII);
        index += 1;
    }
    return Buffer.from(pieces.join(''), ASCII).subarray(0, length).toString(ASCII);
}

function textBytes(values) {
    return values.reduce((total, value) => total + Buffer.byteLength(value, ASCII), 0);
}

function distribute(total, weights) {
    const safeTotal = Math.max(0, total);
    const weightSum = weights.reduce((sum, value) => sum + value, 0);
    const values = weights.map((weight) => Math.floor((safeTotal * weight) / weightSum));
    let remainder = safeTotal - values.reduce((sum, value) => sum + value, 0);
    let index = 0;
    while (remainder > 0) {
        values[index % values.length] += 1;
        remainder -= 1;
        index += 1;
    }
    return values;
}

function buildEncounter(targetBytes, rowIndex, recordId) {
    const fixed = {
        encounter_type: 'E',
        department_code: 'D',
        status: 'C',
        diagnosis_code: 'I10'
    };
    const [triageLen, careLen, dischargeLen, primaryLen, secondaryLen] = distribute(
        targetBytes - textBytes(Object.values(fixed)),
        [15, 12, 10, 55, 8]
    );
    return {
        record_id: recordId,
        patient_id: 1000000 + rowIndex,
        provider_id: (rowIndex % 50) + 1,
        ...fixed,
        admission_time: `2026-01-01T00:00:${String(rowIndex % 60).padStart(2, '0')}Z`,
        discharge_time: `2026-01-01T00:05:${String(rowIndex % 60).padStart(2, '0')}Z`,
        triage_note: makeFiller(`ECT${rowIndex}`, triageLen),
        care_plan_note: makeFiller(`ECC${rowIndex}`, careLen),
        discharge_note: makeFiller(`ECD${rowIndex}`, dischargeLen),
        notes_primary: makeFiller(`ECP${rowIndex}`, primaryLen),
        notes_secondary: makeFiller(`ECS${rowIndex}`, secondaryLen)
    };
}

function buildLab(targetBytes, rowIndex, recordId) {
    const fixed = {
        test_code: 'T1',
        sample_type: 'B',
        unit: 'U',
        reference_range: 'R',
        abnormal_flag: 'N'
    };
    const lengths = distribute(targetBytes - textBytes(Object.values(fixed)), [1, 1, 1, 1, 1, 1, 1, 1]);
    return {
        record_id: recordId,
        patient_id: 2000000 + rowIndex,
        provider_id: (rowIndex % 50) + 1,
        ...fixed,
        collected_at: `2026-01-01T01:00:${String(rowIndex % 60).padStart(2, '0')}Z`,
        reported_at: `2026-01-01T01:05:${String(rowIndex % 60).padStart(2, '0')}Z`,
        result_value: Number(((rowIndex % 200) / 3.0 + 20.0).toFixed(2)),
        specimen_note: makeFiller(`LSP${rowIndex}`, lengths[0]),
        clinical_note: makeFiller(`LCL${rowIndex}`, lengths[1]),
        interpretation_note: makeFiller(`LIN${rowIndex}`, lengths[2]),
        quality_note: makeFiller(`LQU${rowIndex}`, lengths[3]),
        reference_note: makeFiller(`LRE${rowIndex}`, lengths[4]),
        followup_note: makeFiller(`LFO${rowIndex}`, lengths[5]),
        comments_a: makeFiller(`LCA${rowIndex}`, lengths[6]),
        comments_b: makeFiller(`LCB${rowIndex}`, lengths[7])
    };
}

function buildImaging(targetBytes, rowIndex, recordId) {
    const fixed = {
        study_uid: `1.2.3.${(rowIndex % 10) + 1}`,
        modality: 'M',
        body_part: 'H',
        accession_number: `A${rowIndex % 10}`,
        institution_name: 'H1',
        storage_reference: `S${rowIndex % 10}`,
        integrity_hash: `${rowIndex.toString(16).padStart(8, '0')}${rowIndex.toString(16).padStart(8, '0')}`
    };
    const [descriptionLen, metadataLen] = distribute(targetBytes - textBytes(Object.values(fixed)), [12, 88]);
    return {
        record_id: recordId,
        patient_id: 3000000 + rowIndex,
        provider_id: (rowIndex % 50) + 1,
        ...fixed,
        study_date: `2026-01-01T02:00:${String(rowIndex % 60).padStart(2, '0')}Z`,
        series_count: 12,
        instance_count: 480,
        description_short: makeFiller(`IMD${rowIndex}`, descriptionLen),
        extended_metadata_large: makeFiller(`IMM${rowIndex}`, metadataLen)
    };
}

function buildRecord(recordType, targetBytes, rowIndex, keyPrefix) {
    const recordId = `${recordType}:${keyPrefix}:${rowIndex}`;
    if (recordType === 'encounter') {
        return buildEncounter(targetBytes, rowIndex, recordId);
    }
    if (recordType === 'lab') {
        return buildLab(targetBytes, rowIndex, recordId);
    }
    if (recordType === 'imaging') {
        return buildImaging(targetBytes, rowIndex, recordId);
    }
    throw new Error(`Unknown record type: ${recordType}`);
}

function serializeRecord(record) {
    return JSON.stringify(record);
}

module.exports = {
    buildRecord,
    serializeRecord
};

