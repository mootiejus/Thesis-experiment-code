package main

import (
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"strings"

	"github.com/hyperledger/fabric-chaincode-go/shim"
	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

type SmartContract struct {
	contractapi.Contract
}

type FileRecord struct {
	RecordID  string `json:"record_id"`
	Type      string `json:"type"`
	CID       string `json:"cid"`
	SHA256    string `json:"sha256"`
	SizeBytes int64  `json:"size_bytes"`
	OwnerMSP  string `json:"owner_msp"`
	Timestamp int64  `json:"timestamp"`
}

var allowedFileTypes = map[string]bool{
	"encounter": true,
	"lab":       true,
	"imaging":   true,
}

func (s *SmartContract) PutFileRecord(ctx contractapi.TransactionContextInterface, recordID string, fileType string, cid string, sha256 string, sizeBytes string) error {
	if recordID == "" {
		return fmt.Errorf("record_id is required")
	}
	if !allowedFileTypes[fileType] {
		return fmt.Errorf("unsupported type: %s", fileType)
	}
	if cid == "" {
		return fmt.Errorf("cid is required")
	}
	if len(sha256) != 64 {
		return fmt.Errorf("sha256 must be 64 hex characters")
	}
	if !isHex(sha256) {
		return fmt.Errorf("sha256 must be hexadecimal")
	}

	exists, err := s.FileRecordExists(ctx, recordID)
	if err != nil {
		return err
	}
	if exists {
		return fmt.Errorf("file record already exists: %s", recordID)
	}

	size, err := strconv.ParseInt(sizeBytes, 10, 64)
	if err != nil || size <= 0 {
		return fmt.Errorf("size_bytes must be a positive integer")
	}
	mspID, err := ctx.GetClientIdentity().GetMSPID()
	if err != nil {
		return fmt.Errorf("failed to read client MSP ID: %w", err)
	}
	txTimestamp, err := ctx.GetStub().GetTxTimestamp()
	if err != nil {
		return fmt.Errorf("failed to read transaction timestamp: %w", err)
	}

	record := FileRecord{
		RecordID:  recordID,
		Type:      fileType,
		CID:       cid,
		SHA256:    strings.ToLower(sha256),
		SizeBytes: size,
		OwnerMSP:  mspID,
		Timestamp: txTimestamp.Seconds,
	}
	recordBytes, err := json.Marshal(record)
	if err != nil {
		return fmt.Errorf("failed to marshal file record: %w", err)
	}
	return ctx.GetStub().PutState(recordID, recordBytes)
}

func (s *SmartContract) GetFileRecord(ctx contractapi.TransactionContextInterface, recordID string) (string, error) {
	if recordID == "" {
		return "", fmt.Errorf("record_id is required")
	}
	recordBytes, err := ctx.GetStub().GetState(recordID)
	if err != nil {
		return "", err
	}
	if recordBytes == nil {
		return "", fmt.Errorf("file record not found: %s", recordID)
	}
	return string(recordBytes), nil
}

func (s *SmartContract) FileRecordExists(ctx contractapi.TransactionContextInterface, recordID string) (bool, error) {
	if recordID == "" {
		return false, fmt.Errorf("record_id is required")
	}
	recordBytes, err := ctx.GetStub().GetState(recordID)
	if err != nil {
		return false, err
	}
	return recordBytes != nil, nil
}

func isHex(value string) bool {
	for i := 0; i < len(value); i++ {
		c := value[i]
		if (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F') {
			continue
		}
		return false
	}
	return true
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
