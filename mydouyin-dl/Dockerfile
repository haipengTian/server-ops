FROM golang:1.24-alpine AS builder
WORKDIR /src
COPY go.mod main.go ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/mydouyin-dl .

FROM alpine:3.21
RUN apk add --no-cache ca-certificates wget
COPY --from=builder /out/mydouyin-dl /usr/local/bin/mydouyin-dl
USER nobody
EXPOSE 8096
ENTRYPOINT ["/usr/local/bin/mydouyin-dl"]
