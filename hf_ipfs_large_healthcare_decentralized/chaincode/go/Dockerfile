FROM golang:1.25-bookworm AS build
WORKDIR /src
COPY go.mod go.sum* ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -o /healthcare-files-chaincode .

FROM debian:bookworm-slim
COPY --from=build /healthcare-files-chaincode /usr/local/bin/healthcare-files-chaincode
EXPOSE 9999
ENTRYPOINT ["healthcare-files-chaincode"]
