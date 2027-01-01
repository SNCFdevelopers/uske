FROM golang:1.27-alpine AS build
WORKDIR /src
COPY go.mod go.sum main.go ./
RUN CGO_ENABLED=0 go build -trimpath -o /candidate .

FROM scratch
COPY --from=build /candidate /candidate
# No user means root, which regis refuses before any transform (deploy/kind/transform).
USER 65532:65532
ENTRYPOINT ["/candidate"]
