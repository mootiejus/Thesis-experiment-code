package main

import (
	"encoding/json"
	"fmt"
	"os"

	"github.com/hyperledger/fabric-chaincode-go/shim"
	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

type SmartContract struct {
	contractapi.Contract
}

type EncounterMetadata struct {
	RecordID       string `json:"record_id"`
	PatientID      int64  `json:"patient_id"`
	ProviderID     int    `json:"provider_id"`
	EncounterType  string `json:"encounter_type"`
	DepartmentCode string `json:"department_code"`
	AdmissionTime  string `json:"admission_time"`
	DischargeTime  string `json:"discharge_time"`
	Status         string `json:"status"`
	DiagnosisCode  string `json:"diagnosis_code"`
	TriageNote     string `json:"triage_note"`
	CarePlanNote   string `json:"care_plan_note"`
	DischargeNote  string `json:"discharge_note"`
	NotesPrimary   string `json:"notes_primary"`
	NotesSecondary string `json:"notes_secondary"`
}

type LabResultMetadata struct {
	RecordID           string  `json:"record_id"`
	PatientID          int64   `json:"patient_id"`
	ProviderID         int     `json:"provider_id"`
	TestCode           string  `json:"test_code"`
	SampleType         string  `json:"sample_type"`
	CollectedAt        string  `json:"collected_at"`
	ReportedAt         string  `json:"reported_at"`
	ResultValue        float64 `json:"result_value"`
	Unit               string  `json:"unit"`
	ReferenceRange     string  `json:"reference_range"`
	AbnormalFlag       string  `json:"abnormal_flag"`
	SpecimenNote       string  `json:"specimen_note"`
	ClinicalNote       string  `json:"clinical_note"`
	InterpretationNote string  `json:"interpretation_note"`
	QualityNote        string  `json:"quality_note"`
	ReferenceNote      string  `json:"reference_note"`
	FollowupNote       string  `json:"followup_note"`
	CommentsA          string  `json:"comments_a"`
	CommentsB          string  `json:"comments_b"`
}

type ImagingStudyHeader struct {
	RecordID              string `json:"record_id"`
	PatientID             int64  `json:"patient_id"`
	ProviderID            int    `json:"provider_id"`
	StudyUID              string `json:"study_uid"`
	Modality              string `json:"modality"`
	BodyPart              string `json:"body_part"`
	StudyDate             string `json:"study_date"`
	SeriesCount           int    `json:"series_count"`
	InstanceCount         int    `json:"instance_count"`
	AccessionNumber       string `json:"accession_number"`
	InstitutionName       string `json:"institution_name"`
	StorageReference      string `json:"storage_reference"`
	IntegrityHash         string `json:"integrity_hash"`
	DescriptionShort      string `json:"description_short"`
	ExtendedMetadataLarge string `json:"extended_metadata_large"`
}

func (s *SmartContract) CreateEncounter(ctx contractapi.TransactionContextInterface, recordJSON string) error {
	var record EncounterMetadata
	if err := json.Unmarshal([]byte(recordJSON), &record); err != nil {
		return fmt.Errorf("invalid encounter record: %w", err)
	}
	return putRecord(ctx, record.RecordID, recordJSON)
}

func (s *SmartContract) ReadEncounter(ctx contractapi.TransactionContextInterface, recordID string) (string, error) {
	return readRecord(ctx, recordID)
}

func (s *SmartContract) CreateLabResult(ctx contractapi.TransactionContextInterface, recordJSON string) error {
	var record LabResultMetadata
	if err := json.Unmarshal([]byte(recordJSON), &record); err != nil {
		return fmt.Errorf("invalid lab result record: %w", err)
	}
	return putRecord(ctx, record.RecordID, recordJSON)
}

func (s *SmartContract) ReadLabResult(ctx contractapi.TransactionContextInterface, recordID string) (string, error) {
	return readRecord(ctx, recordID)
}

func (s *SmartContract) CreateImagingStudy(ctx contractapi.TransactionContextInterface, recordJSON string) error {
	var record ImagingStudyHeader
	if err := json.Unmarshal([]byte(recordJSON), &record); err != nil {
		return fmt.Errorf("invalid imaging study record: %w", err)
	}
	return putRecord(ctx, record.RecordID, recordJSON)
}

func (s *SmartContract) ReadImagingStudy(ctx contractapi.TransactionContextInterface, recordID string) (string, error) {
	return readRecord(ctx, recordID)
}

func putRecord(ctx contractapi.TransactionContextInterface, recordID string, recordJSON string) error {
	if recordID == "" {
		return fmt.Errorf("record_id is required")
	}
	existing, err := ctx.GetStub().GetState(recordID)
	if err != nil {
		return err
	}
	if existing != nil {
		return fmt.Errorf("record already exists: %s", recordID)
	}
	return ctx.GetStub().PutState(recordID, []byte(recordJSON))
}

func readRecord(ctx contractapi.TransactionContextInterface, recordID string) (string, error) {
	recordBytes, err := ctx.GetStub().GetState(recordID)
	if err != nil {
		return "", err
	}
	if recordBytes == nil {
		return "", fmt.Errorf("record not found: %s", recordID)
	}
	return string(recordBytes), nil
}

func main() {
	chaincode, err := contractapi.NewChaincode(new(SmartContract))
	if err != nil {
		fmt.Fprintf(os.Stderr, "failed to create chaincode: %v\n", err)
		os.Exit(1)
	}

	server := &shim.ChaincodeServer{
		CCID:    os.Getenv("CHAINCODE_ID"),
		Address: os.Getenv("CHAINCODE_SERVER_ADDRESS"),
		CC:      chaincode,
		TLSProps: shim.TLSProperties{
			Disabled: true,
		},
	}

	if server.CCID == "" {
		fmt.Fprintln(os.Stderr, "CHAINCODE_ID is required")
		os.Exit(1)
	}
	if server.Address == "" {
		server.Address = "0.0.0.0:9999"
	}
	if err := server.Start(); err != nil {
		fmt.Fprintf(os.Stderr, "chaincode server failed: %v\n", err)
		os.Exit(1)
	}
}

