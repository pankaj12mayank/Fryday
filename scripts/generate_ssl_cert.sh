#!/bin/sh
set -e
mkdir -p nginx/certs
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout nginx/certs/Fryday.key \
  -out nginx/certs/Fryday.crt \
  -subj "/C=US/ST=Enterprise/L=HQ/O=Fryday/CN=localhost"
echo "TLS certificate generated in nginx/certs/"
